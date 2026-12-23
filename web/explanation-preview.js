import {matchingMentions} from './explanation-links.js';
import {bindTouchPreview} from './touch-preview.js';

// Test the label, not the bounding box of a long routed arrow. Hit
// testing also accounts for scrolled canvases, sticky bars and dialogs.
function visible(element){
  const label=element.querySelector('.ie-box,.ie-edge-label') || element;
  const {x,y,width,height}=label.getBoundingClientRect();
  return element.contains(document.elementFromPoint(x+width/2,y+height/2));
}

function part(tag,text,cls=''){
  const node=document.createElement(tag);
  node.textContent=text;
  node.className=cls;
  return node;
}

function diagramTip(tip,{world,frame,relation,row},evidence){
  const place={original:'Original',edited:'Your edit',instance:'Example'}[world];
  const state=evidence[world].frames[frame-1];
  tip.append(part('div',place+(evidence.temporal?' · Frame '+frame:''),'overline'));
  const names=part('div','','previewRow');
  names.append(part('code',row[0]));
  // Match the tree. Middle arguments label a single directed arrow.
  if(relation)names.append(' → ',part('code',row.at(-1)));
  const detail=relation ? [relation,...row.slice(1,-1)] :
    Object.keys(state.sets).filter(s=>state.sets[s].members.includes(row[0]));
  tip.append(names,part('div',detail.join(' · '),'previewField'));
}

// Copy a short passage around the actual match, even when a name occurs
// several times in a paragraph. Never insert provider HTML into the page.
function mentionTip(tip,button,count){
  const context=button.closest('p');
  let before='',after='';
  if(context){
    const range=document.createRange();
    range.selectNodeContents(context);
    range.setEndBefore(button);
    const start=range.toString().length;
    before=context.textContent.slice(0,start).split(/(?<=[.!?])\s+/).at(-1);
    after=context.textContent.slice(start+button.textContent.length).split(/(?<=[.!?])\s+/)[0];
  }
  tip.append(part('div','AI explanation'+(count>1?' · '+count+' mentions':''),'overline'),
    before.length>86?'…'+before.slice(-82):before,part('mark',button.textContent),
    after.length>110?after.slice(0,106)+'…':after);
}

function showTip(event,render,group){
  const tip=part('div','','explainPreviewTip');
  tip.setAttribute('aria-hidden','true');
  render(tip);
  const dialog=event.target.closest('dialog[open]');
  (dialog || document.body).append(tip);
  const {width,height}=tip.getBoundingClientRect();
  const {clientX:x,clientY:y}=event;
  const limit=document.documentElement.clientWidth-width-10;
  const anchor=event.target.querySelector('.ie-edge-label') || event.target.closest('.ie-node,button');
  const box=anchor?.getBoundingClientRect();
  const right=(box?.right ?? x)+14, left=(box?.left ?? x)-width-14;
  // Put excerpts beside the arrow when possible so both ends stay visible.
  let tx=x-width/2, ty=(box?.bottom ?? y)+12;
  if(event.pointerType==='touch'){
    // Leave room for the fingertip. On a small tree, keep both endpoints
    // in view by placing the excerpt just outside the canvas.
    const above=Math.min(box?.top ?? y,y-32)-height-12;
    const below=Math.max(box?.bottom ?? y,y+32)+12;
    const canvas=group?.closest('.ie-canvas').getBoundingClientRect();
    if(canvas && y-canvas.top<180 && canvas.top>=height+20)ty=Math.min(above,canvas.top-height-10);
    else if(canvas && canvas.bottom-y<180 && canvas.bottom+height+20<=innerHeight)ty=Math.max(below,canvas.bottom+10);
    else ty=above>=8 ? above : below;
  }else if(event.target instanceof SVGElement && (right<=limit || left>=10)){
    tx=right<=limit ? right : left;
    ty=y-height/2;
  }else if(ty+height>innerHeight-8){
    ty=(box?.top ?? y)-height-12;
  }
  tip.style.left=Math.max(10,Math.min(tx,limit))+'px';
  tip.style.top=Math.max(8,Math.min(ty,innerHeight-height-8))+'px';
  return tip;
}

// Each inline note owns its diagram subscription and shares it with the
// dialog copy. Transient marks are independent of the click selection.
export function explanationPreview(card,targets,evidence,diagram){
  const buttons=card.querySelectorAll('button[data-target]');
  let dismiss;
  function clear(){
    dismiss?.();
    dismiss=null;
  }
  function preview(event,words,destinations,render,edge){
    for(const word of words)word.classList.add('is-preview');
    let timer,tip,title;
    if(!destinations.some(visible)){
      // Keep the browser's built-in arrow title from covering the excerpt.
      title=edge?.querySelector('title');
      title?.remove();
      if(event.pointerType==='touch')tip=showTip(event,render,edge);
      else timer=setTimeout(()=>{
        if(event.target.isConnected)tip=showTip(event,render);
      },180);
    }
    const controller=new AbortController();
    // Pointer exit handles scrolling away. A queued scroll event from a
    // synchronized sibling canvas can arrive after the pointer enters.
    for(const type of ['blur','resize','pointerdown','keydown']){
      window.addEventListener(type,clear,{signal:controller.signal});
    }
    dismiss=()=>{
      controller.abort();
      clearTimeout(timer);
      tip?.remove();
      if(title)edge.prepend(title);
      for(const word of words)word.classList.remove('is-preview');
      diagram.preview(null);
    };
  }

  function bind(note){
    function enter(event,button){
      clear();
      const ref=targets[button.dataset.target];
      preview(event,[button],diagram.preview(ref),tip=>diagramTip(tip,ref,evidence));
    }
    note.onpointerover=event=>{
      const button=event.target.closest('button[data-target]');
      if(button && event.pointerType!=='touch' && !event.buttons)enter(event,button);
    };
    for(const button of note.querySelectorAll('button[data-target]')){
      bindTouchPreview(button,event=>enter(event,button),clear);
    }
    note.onpointerout=note.onpointercancel=event=>{
      if(event.pointerType!=='touch')clear();
    };
  }
  function hover(group){
    clear();
    if(!group)return;
    const {indices,first}=matchingMentions(targets,group);
    if(!indices.length)return;
    const words=indices.map(i=>buttons[i]);
    preview(group.event,words,words,tip=>mentionTip(tip,words[first],words.length),group.element);
  }
  return {bind,hover,clear};
}
