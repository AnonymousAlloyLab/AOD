// Keep credentials outside the dialogue, DOM attributes and browser storage.
const $=id=>document.getElementById(id);
const dialog=$('explainDialog'), model=$('explainModel'), key=$('explainKey');
const send=$('explainSend'), forget=$('explainForget'), output=$('explainResult');
const keys=new Map();
let selected='gpt-6.2-sol', active;

function element(tag,text,cls=''){
  const node=document.createElement(tag);
  node.className=cls;
  node.textContent=text;
  return node;
}

function stop(){
  active?.request.abort();
  active=null;
  key.value='';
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
  for(const note of document.querySelectorAll('.explainNote')) note.remove();
}

function forgetKeys(){
  keys.clear();
  key.value='';
  if(active) controls();
}
window.addEventListener('pagehide',()=>{close();forgetKeys()});
dialog.onclose=()=>{if(!dialog.open)stop()};
$('explainClose').onclick=close;
forget.onclick=()=>{forgetKeys();key.focus()};

async function post(path,data,signal,secret){
  const headers={'Content-Type':'application/json'};
  if(secret) headers['X-AOD-Key']=secret;
  const response=await fetch('/api/explain'+path,{
    method:'POST',body:JSON.stringify(data),headers,signal,redirect:'error',mode:'same-origin'
  });
  return response.json();
}

function controls(){
  const {provider}=active.models.find(m=>m.id===selected);
  const busy=!!active.busy;
  send.disabled=busy||!key.value.trim();
  model.disabled=key.disabled=busy;
  forget.disabled=busy||(!keys.size&&!key.value);
  send.classList.toggle('busy',busy);
  send.textContent=busy?'Explaining…':'Send to '+provider;
  $('explainKeyLabel').textContent=provider+' API key';
  const content=active.input.kind==='pair'?
    'the exercise, submitted rule, original example with its labels and your current edit':
    'the exercise and the displayed example, without answers or predictions';
  $('explainDisclosure').textContent=provider+' receives '+content+
    '. The local server forwards your key for this request.';
}

function error(message){
  $('explainError').hidden=!message;
  $('explainError').textContent=message||'';
}

model.onchange=()=>{
  selected=model.value;
  const choice=active.models.find(m=>m.id===selected);
  key.value=keys.get(choice.provider)||'';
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

function render(data,choice){
  const card=element('section','','explainNote');
  card.append(element('div',choice.label+' · AI explanation','overline'));
  for(const [field,title] of [['scene','What you see'],['details','What to notice'],['check','Think it through']]){
    card.append(element('h3',title),element('p',data[field]));
  }
  card.append(element('p','Check the details against the diagram. AI can make mistakes.','small'));
  output.replaceChildren(card);
  active.note.replaceChildren(card.cloneNode(true));
}

send.onclick=async()=>{
  const session=active;
  if(!session||send.disabled)return;
  const choice=session.models.find(m=>m.id===selected);
  const secret=key.value.trim();
  keys.set(choice.provider,secret);
  session.busy=true;
  error();
  controls();
  try {
    const res=await post('',{...session.input,model:selected},session.request.signal,secret);
    if(active!==session)return;
    if(res.error){error(res.error);return}
    if(res.model!==selected||!res.explanation) throw Error();
    render(res.explanation,choice);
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

export async function explainExample(id,kind,instance,note){
  close();
  // Freeze exactly the example the user previews. A new case, question
  // or edit invalidates the request, including a response already in flight.
  const session={input:{id,kind,instance:structuredClone(instance)},note,request:new AbortController()};
  active=session;
  $('explainTitle').textContent={pair:'Understand the example',question:'Read the question',witness:'Read the counterexample'}[kind];
  $('explainContext').textContent='#'+id+' · Optional AI help';
  $('explainFacts').textContent='Preparing a local preview…';
  $('explainPreview').open=false;
  if(note.firstChild)output.replaceChildren(note.firstChild.cloneNode(true));
  error();
  dialog.showModal();
  dialog.scrollTop=0;
  try {
    const preview=await post('/preview',session.input,session.request.signal);
    if(active!==session)return;
    if(preview.error){$('explainFacts').textContent=preview.error;return}
    session.models=preview.models;
    model.replaceChildren(...preview.models.map(m=>new Option(
      m.label+(m.id==='gpt-6.2-sol'?' · Recommended':''),m.id)));
    model.value=selected;
    model.onchange();
    overview(preview.evidence);
    $('explainData').textContent=preview.instructions+'\n\n'+JSON.stringify(preview.evidence,null,2);
    $('explainSettings').hidden=false;
  } catch {
    if(session===active)$('explainFacts').textContent='Could not prepare this example. Check the local AOD server.';
  }
}
