// A finger that moves first can draw from an editable atom or pan a view.
// Use the editor's drag threshold so a gesture never does both.
export const dragDistance=6;

// SVG labels, wide arrow paths and note buttons share one lookup. Only
// the currently rendered elements own their preview handlers.
const previews=new WeakMap();
export function bindTouchPreview(target,show,hide){
  previews.set(target,{show,hide});
  target.addEventListener('pointerdown',start);
}

function start(down){
  if(down.pointerType!=='touch' || !down.isPrimary || down.button!==0)return;
  const target=down.currentTarget;
  const {pointerId,clientX,clientY}=down;
  const controller=new AbortController();
  const capture={signal:controller.signal,capture:true};
  let phase='pending',current=null;

  function preview(next,point){
    if(next===current)return;
    if(current)previews.get(current).hide();
    current=next;
    if(current)previews.get(current).show({
      target:current,pointerType:'touch',clientX:point.clientX,clientY:point.clientY
    });
  }
  const timer=setTimeout(()=>{
    if(!target.isConnected || !target.getClientRects().length)return controller.abort();
    phase='preview';
    preview(target,down);
  },450);

  // A resize or another finger can dismiss the hint before this finger
  // lifts. A recognized hold still owns the gesture until release.
  function dismiss(){
    clearTimeout(timer);
    if(phase==='pending')return controller.abort();
    if(phase==='preview'){
      phase='dismissed';
      preview(null);
    }
  }
  window.addEventListener('pointerdown',()=>phase==='released' ? controller.abort() : dismiss(),capture);
  window.addEventListener('pointermove',event=>{
    if(phase==='released' || event.pointerId!==pointerId)return;
    if(phase==='pending'){
      if(Math.hypot(event.clientX-clientX,event.clientY-clientY)>=dragDistance)dismiss();
      return;
    }
    // Capture keeps events on the starting element. Keep the editor's
    // drag dormant and look under the finger for a new match instead.
    event.stopPropagation();
    if(phase!=='preview')return;
    let next=document.elementFromPoint(event.clientX,event.clientY);
    while(next && !previews.has(next))next=next.parentElement;
    preview(next,event);
  },capture);
  for(const type of ['pointerup','pointercancel']){
    window.addEventListener(type,event=>{
      if(event.pointerId!==pointerId)return;
      dismiss();
      if(type==='pointercancel' || phase==='pending')return controller.abort();
      // A release over another target can send the compatibility click
      // to a common ancestor. Guard through touchend or until a new tap.
      phase='released';
      setTimeout(()=>controller.abort(),600);
    },capture);
  }
  window.addEventListener('lostpointercapture',event=>{
    if(event.pointerId===pointerId && event.target===target)dismiss();
  },capture);
  for(const type of ['blur','resize','keydown']){
    window.addEventListener(type,dismiss,{signal:controller.signal});
  }
  window.addEventListener('pagehide',()=>{
    dismiss();
    controller.abort();
  },{signal:controller.signal});

  target.addEventListener('contextmenu',event=>event.preventDefault(),capture);
  // Suppress native focus and the release click only after recognition.
  // A short tap and a swipe keep their normal browser behavior.
  for(const type of ['touchmove','touchend']){
    target.addEventListener(type,event=>{
      if(phase!=='pending' && event.touches.length<2 && event.cancelable)event.preventDefault();
    },{...capture,passive:false});
  }
  for(const type of ['mousedown','click']){
    window.addEventListener(type,event=>{
      if(phase==='pending' || !event.detail)return;
      event.preventDefault();
      event.stopImmediatePropagation();
    },capture);
  }
}
