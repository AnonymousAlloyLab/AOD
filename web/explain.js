import {describeReference,matchingMentions,references} from './explanation-links.js';
import {explanationPreview} from './explanation-preview.js';

// Keep credentials outside the dialogue, DOM attributes and browser storage.
const $=id=>document.getElementById(id);
const dialog=$('explainDialog'), model=$('explainModel'), key=$('explainKey');
const send=$('explainSend'), forget=$('explainForget'), output=$('explainResult');
const form=$('aiAccount'), password=$('aiPassword'), answer=$('aiAnswer');
const keys=new Map();
const notes=new WeakMap();
let selected,active;

function element(tag,text,cls=''){
  const node=document.createElement(tag);
  node.className=cls;
  node.textContent=text;
  return node;
}

function stop(){
  notes.get(active?.note.firstChild)?.preview.clear();
  active?.request.abort();
  active=null;
  key.value='';
  form.reset();
  $('aiUser').textContent='';
  output.replaceChildren();
  $('explainData').textContent='';
  $('explainSettings').hidden=true;
}

function close(){
  if(dialog.open) dialog.close();
  stop();
}

export function clearExplanation(){
  close();
  for(const note of document.querySelectorAll('.explainNote')){
    notes.get(note)?.dispose();
    note.remove();
  }
}

function forgetKeys(){
  keys.clear();
  key.value='';
  if(active?.models?.length)controls();
}
window.addEventListener('pagehide',()=>{close();forgetKeys()});
dialog.onclose=()=>{if(!dialog.open)stop()};
$('explainClose').onclick=close;
forget.onclick=()=>{forgetKeys();key.focus()};

async function post(path,data,signal,secret){
  const headers={'Content-Type':'application/json'};
  if(secret) headers['X-AOD-Key']=secret;
  const response=await fetch('/api/'+path,{
    // The page's no-referrer policy can otherwise turn Origin into null on a same-origin POST.
    method:'POST',body:JSON.stringify(data),headers,signal,redirect:'error',
    mode:'same-origin',referrerPolicy:'same-origin'
  });
  const result=await response.json();
  if(response.status===401)result.signIn=true;
  return result;
}

function controls(){
  const {provider,managed}=active.models.find(m=>m.id===selected);
  const {account}=active;
  const busy=!!(active.busy||active.authBusy);
  const guest=account && !account.username;
  send.disabled=busy||!!guest||(!managed&&!key.value.trim());
  send.parentElement.hidden=!!guest;
  model.disabled=busy;
  key.disabled=busy||!!managed;
  $('explainKeyField').hidden=!!managed;
  $('explainKeyRow').hidden=!!managed&&!keys.size;
  forget.disabled=busy||(!keys.size&&!key.value);
  send.classList.toggle('busy',!!active.busy);
  send.textContent=active.busy?'Explaining…':'Send to '+provider;
  $('aiAccess').hidden=!account;
  form.hidden=!guest;
  $('aiSignedIn').hidden=!account?.username;
  $('aiUser').textContent=account?.username||'';
  for(const id of ['aiToggle','aiSubmit','aiLogout'])$(id).disabled=busy;
  $('explainCost').textContent=account ? 'Up to '+account.dailyLimit+' requests per day · Resets at midnight UTC' :
    'Your provider may charge per request.';
  $('explainKeyLabel').textContent=provider+' API key';
  const content=active.input.kind==='pair'?
    'the exercise, submitted rule, original example with its labels and your current edit':
    'the exercise and the displayed example, without answers or predictions';
  $('explainDisclosure').textContent=provider+' receives '+content+
    (managed?'. AOD uses its configured '+provider+' key.':'. AOD forwards your key for this request.');
}

function accountError(message=''){
  $('aiError').textContent=message;
  $('aiError').hidden=!message;
}

function registration(create){
  accountError();
  $('aiHeading').textContent=create?'Create an AI account':'Sign in for AI';
  $('aiToggle').textContent=create?'Sign in':'Create account';
  $('aiSubmit').textContent=create?'Create account':'Sign in';
  password.autocomplete=create?'new-password':'current-password';
  $('aiVerify').hidden=answer.disabled=!create;
  answer.required=create;
  answer.value='';
}

async function authenticate(action){
  const session=active;
  if(!session?.account||session.authBusy||session.busy)return;
  const fields=action==='logout'?{}:{username:$('aiUsername').value,password:password.value};
  if(action==='register')fields.answer=answer.value;
  accountError();
  error();
  session.authBusy=true;
  controls();
  try {
    const result=await post('auth/'+action,fields,session.request.signal);
    if(active!==session)return;
    if(result.error){accountError(result.error);return}
    session.account.username=result.username;
    form.reset();
    registration(false);
  } catch {
    if(active===session)accountError('Could not reach the account service. Try again.');
  } finally {
    if(active===session){
      session.authBusy=false;
      controls();
      if(!$('aiError').hidden)$('aiError').scrollIntoView({block:'nearest'});
      else (session.account.username?send:$('aiUsername')).focus();
    }
  }
}
$('aiToggle').onclick=()=>{registration($('aiVerify').hidden);$('aiUsername').focus()};
form.onsubmit=event=>{
  event.preventDefault();
  authenticate($('aiVerify').hidden?'login':'register');
};
$('aiLogout').onclick=()=>authenticate('logout');

function error(message){
  $('explainError').hidden=!message;
  $('explainError').textContent=message||'';
}

model.onchange=()=>{
  selected=model.value;
  const choice=active.models.find(m=>m.id===selected);
  key.value=choice.managed?'':keys.get(choice.provider)||'';
  const rules=choice.compatible?active.compatibleInstructions:active.instructions;
  $('explainData').textContent=rules+'\n\n'+JSON.stringify(active.evidence,null,2);
  error();
  controls();
};
key.oninput=()=>{error();controls()};

function overview(evidence){
  const root=$('explainFacts');
  const world=evidence.original||evidence.instance;
  const original=evidence.kind==='pair';
  const verdict=allowed=>allowed?'allows':'rules out';
  const intro=original?
    'The submitted rule '+verdict(world.studentAccepts)+' this example. The exercise '+verdict(world.referenceAccepts)+' it.':
    'Look at the objects and their connections. You decide whether they fit the exercise.';
  root.replaceChildren(element('p',intro));
  const frame=world.frames[world.observedFrame-1];
  const counts=Object.entries(frame.sets).map(([name,s])=>name+' ('+s.count+')');
  const time=evidence.temporal?'Frames '+world.framesThroughObservation.join(' → ')+' · ':'';
  root.append(element('p',time+counts.join(' · '),'small'));
  const sampled=[world,evidence.edited].some(w=>w?.frames.some(f=>
    Object.values(f.fields).some(field=>!field.complete)));
  if(sampled)root.append(element('p','Large relations use exact totals and a sample of connections.','small'));
}

function copyNote(card){
  // The dialog and inline copy share one set of validated targets. Keep
  // the link handler when reopening a previously generated explanation.
  const copy=card.cloneNode(true);
  copy.querySelector('.explainMatches')?.remove();
  copy.querySelectorAll('.is-preview').forEach(b=>b.classList.remove('is-preview'));
  copy.onclick=card.onclick;
  notes.get(card).preview.bind(copy);
  return copy;
}

function showMentions(card,targets,selection){
  const {indices,first}=matchingMentions(targets,selection);
  if (!indices.length) return;
  const buttons=card.querySelectorAll('button[data-target]');
  const matches=indices.map(i=>buttons[i]);
  const {expanded,back}=selection;
  const bar=element('div','','explainMatches');
  bar.setAttribute('role','group');
  bar.setAttribute('aria-label','Matching mentions');
  const status=element('span','');
  status.setAttribute('role','status');
  function control(text,cls,label,click){
    const b=element('button',text,cls);
    b.type='button';
    b.setAttribute('aria-label',label);
    b.title=label;
    b.onclick=click;
    return b;
  }

  function escape(event){
    if(event.key!=='Escape')return;
    event.preventDefault();
    back(true);
  }
  card.addEventListener('keydown',escape);
  const returnButton=control('↓ Back to diagram','explainBack','Back to diagram',()=>back());
  bar.append(returnButton,status);
  if (matches.length>1) {
    bar.append(control('‹','explainPrevious','Previous mention',()=>show(-1)),
      control('›','explainNext','Next mention',()=>show(1)));
  }
  card.prepend(bar);
  for(const match of matches)match.classList.add('is-mentioned');
  let current=first, pending;
  function show(step){
    matches[current].removeAttribute('aria-current');
    current=(current+step+matches.length)%matches.length;
    const match=matches[current];
    match.setAttribute('aria-current','true');
    status.textContent=matches.length===1?'1 mention':(current+1)+' of '+matches.length;
    // Diagram selection can open change lists and the edit inspector in
    // this frame. Scroll after those handlers, only for the latest click.
    cancelAnimationFrame(pending);
    pending=requestAnimationFrame(()=>{
      if(!match.isConnected || !bar.isConnected)return;
      if(!step)returnButton.focus({preventScroll:true});
      match.scrollIntoView({block:'center',inline:'nearest'});
    });
  }
  function start(){show(0)}
  if(expanded){
    // The page outside a modal diagram is inert until its figure returns.
    expanded.addEventListener('close',start,{once:true});
    expanded.close();
  }else start();
  return ()=>{
    card.removeEventListener('keydown',escape);
    expanded?.removeEventListener('close',start);
    cancelAnimationFrame(pending);
    bar.remove();
    matches[current].removeAttribute('aria-current');
    for(const match of matches)match.classList.remove('is-mentioned');
  };
}

function render(data,choice,links=[]){
  const {note,evidence,diagram}=active;
  const card=element('section','','explainNote');
  const targets=[];
  function button(text,ref){
    const b=element('button',text,ref.relation?'explainEdge':'explainAtom');
    b.type='button';
    b.setAttribute('aria-label',text+' · Locate in diagram · '+describeReference(ref));
    b.dataset.target=targets.length;
    targets.push(ref);
    return b;
  }
  card.append(element('div',choice.label+' · AI explanation','overline'));
  for(const [field,title] of [['scene','What you see'],['details','What to notice'],['check','Think it through']]){
    const text=data[field],p=element('p','');
    const {spans,extra}=references(evidence,field,text,links);
    let start=0;
    for(const span of spans){
      p.append(text.slice(start,span.start),button(text.slice(span.start,span.end),span.ref));
      start=span.end;
    }
    p.append(text.slice(start));
    card.append(element('h3',title),p);
    if(extra.length){
      const arrows=element('div','','explainEdges');
      for(const ref of extra)arrows.append(button(describeReference(ref),ref));
      card.append(arrows);
    }
  }
  const help=matchMedia('(any-pointer: coarse)').matches ?
    'Hold an underlined phrase, object or arrow. Slide to preview other matches. Lift to dismiss or tap to jump.' :
    'Hover over an underlined phrase, object or arrow to preview the match. Select it to jump between the explanation and diagram.';
  card.append(element('p',(targets.length ? help : 'Check the details against the diagram.')+' AI can make mistakes.','small'));
  let release,clearMatches;
  card.onclick=event=>{
    const link=event.target.closest('button[data-target]');
    if(!link)return;
    const index=Number(link.dataset.target);
    const origin=note.querySelectorAll('button[data-target]')[index];
    if(!origin)return;
    close();
    release=diagram.locate(targets[index],origin);
    if(!release)origin.focus();
  };
  notes.get(note.firstChild)?.dispose();
  note.replaceChildren(card);
  const preview=explanationPreview(card,targets,evidence,diagram);
  preview.bind(card);
  const detach=diagram.listen({
    hover:preview.hover,
    select(selection){
      preview.clear();
      clearMatches?.();
      clearMatches=selection && showMentions(card,targets,selection);
    }
  });
  notes.set(card,{preview,dispose(){
    detach();
    preview.clear();
    clearMatches?.();
    if(release)release();
  }});
  output.replaceChildren(copyNote(card));
}

send.onclick=async()=>{
  const session=active;
  if(!session||send.disabled)return;
  const choice=session.models.find(m=>m.id===selected);
  const secret=choice.managed?null:key.value.trim();
  if(secret)keys.set(choice.provider,secret);
  session.busy=true;
  error();
  controls();
  try {
    const res=await post('explain',{...session.input,model:selected},session.request.signal,secret);
    if(active!==session)return;
    if(res.signIn && session.account){
      session.account.username=null;
      registration(false);
      accountError('Your session expired. Sign in again to send this request.');
      return;
    }
    if(res.error){error(res.error);return}
    if(res.model!==selected||!res.explanation) throw Error();
    render(res.explanation,choice,res.links);
    dialog.scrollTop=0;
  } catch {
    if(active===session)error('The request did not finish. Check the local server and your connection.');
  } finally {
    if(active===session){
      session.busy=false;
      controls();
      if(!$('explainError').hidden)$('explainError').scrollIntoView({block:'nearest'});
    }
  }
};

export async function explainExample(id,kind,instance,note,diagram){
  close();
  // Freeze exactly the example the user previews. A new case, question
  // or edit invalidates the request, including a response already in flight.
  const session={input:{id,kind,instance:structuredClone(instance)},note,diagram,request:new AbortController()};
  active=session;
  $('explainTitle').textContent={pair:'Understand the example',question:'Read the question',witness:'Read the counterexample'}[kind];
  $('explainContext').textContent='#'+id+' · Optional AI help';
  $('explainFacts').textContent='Preparing a local preview…';
  $('explainPreview').open=false;
  if(note.firstChild)output.replaceChildren(copyNote(note.firstChild));
  error();
  dialog.showModal();
  dialog.scrollTop=0;
  try {
    const preview=await post('explain/preview',session.input,session.request.signal);
    if(active!==session)return;
    if(preview.error){$('explainFacts').textContent=preview.error;return}
    overview(preview.evidence);
    if(!preview.models.length){
      $('explainFacts').append(element('p','AI requests are disabled on this installation.','small'));
      return;
    }
    const {models,evidence,instructions,compatibleInstructions,account}=preview;
    Object.assign(session,{models,evidence,instructions,compatibleInstructions,account});
    registration(false);
    $('aiQuestion').textContent=preview.account?.question||'';
    model.replaceChildren(...preview.models.map(m=>new Option(
      m.label+(m.id===preview.defaultModel?' · Default':''),m.id)));
    model.value=preview.models.some(m=>m.id===selected)?selected:preview.defaultModel;
    model.onchange();
    $('explainSettings').hidden=false;
  } catch {
    if(session===active)$('explainFacts').textContent='Could not prepare this example. Check the AOD server.';
  }
}
