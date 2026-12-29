import {renderInstance,renderPair} from './editor.js';
import {bestQuestion,changes,narrow,survivors} from './dialogue.js';
import {explainExample,clearExplanation} from './explain.js';

const $=id=>document.getElementById(id);
const el=(tag,text='',cls='')=>{const e=document.createElement(tag);e.className=cls;e.textContent=text;return e};
const btn=(text,action,cls='link')=>{const b=el('button',text,cls);b.onclick=action;return b};
const row=(...items)=>{const r=el('div','','row spread wrap');r.append(...items);return r};
const count=n=>n.toLocaleString('en-US');
const noun=(n,word)=>count(n)+' '+word+(n===1?'':'s');
const role=s=>({UNDERCONSTRAINED:'Underconstrained',OVERCONSTRAINED:'Overconstrained',BOTH:'Both directions',CORRECT:'Correct'})[s];
const basis=s=>({DEFAULT:'Original bounds',ORIGINAL_SAT:'Reclassified at original scope',WIDER_SAT:'Reclassified at wider scope',WIDTH_SAT:'Reclassified at a different integer width',LATER_SAT:'Reclassified at a later state'})[s];
const badge=r=>el('span',role(r.status),'badge '+r.status);
const label=b=>b?'Accept':'Reject';
const clone=x=>structuredClone(x);
const DEMO=59861;
const saved=new Map();
const sessionKey=(id,mode)=>id+':'+mode;
const fileStem=s=>'aod-'+s.r.id+(s.mode==='aod'?'':'-'+s.mode);
let meta, page=0, searchId=0, openId=0, current, timer, pairDiagram, questionDiagram;
function error(e) {
  $('error').hidden=!e;
  $('error').textContent=e?.message||'';
  if(e)$('error').scrollIntoView({block:'center'});
}
async function api(route,data) {
  const res=await fetch('/api/'+route,data?{
    method:'POST',mode:'same-origin',referrerPolicy:'same-origin',
    headers:{'Content-Type':'application/json'},body:JSON.stringify(data)
  }:{});
  const out=await res.json();
  if(!res.ok)throw Error(out.error||'Local server unavailable');
  return out;
}
function request(s,route,args){
  return api(route,{id:s.r.id,mode:s.mode,...args});
}
function scrollMain(){window.scrollTo(0,0)}
const bar=document.querySelector('.bar');
new ResizeObserver(()=>{
  document.documentElement.style.setProperty('--bar-offset',bar.offsetHeight+8+'px');
}).observe(bar);
function stepScroll(){if($('case').getBoundingClientRect().top<0)$('editStep').closest('.steps').scrollIntoView({block:'start'})}
function dialog(title,...content){
  $('dialogTitle').textContent=title;
  $('detail').replaceChildren(...content);
  $('modal').showModal();
  $('modal').scrollTop=0;
}
function tasks(){
  const items=$('group').value ? meta.tasks[$('group').value] : [...new Set(Object.values(meta.tasks).flat())].sort((a,b)=>+a.slice(3)- +b.slice(3));
  $('predicate').replaceChildren(new Option('All tasks',''),...items.map(p=>new Option(p,p)));
}
function highlight(){
  for(const b of $('list').querySelectorAll('[data-id]'))b.setAttribute('aria-current',String(+b.dataset.id===current?.r.id));
}
async function search(n=0) {
  const rev=++searchId;
  const params=new URLSearchParams({page:n,q:$('query').value});
  for(const id of ['group','predicate','status','basis'])params.set(id,$(id).value);
  try {
    const out=await api('search?'+params);
    if(rev!==searchId)return;
    page=n;
    const total=Math.ceil(out.total/out.size);
    $('matches').textContent=count(out.total)+' of '+count(meta.total);
    $('page').textContent=total?'Page '+count(page+1)+' of '+count(total):'No results';
    $('prev').disabled=!page;
    $('next').disabled=page+1>=total;
    const items=out.items.map(r=>{
      const b=btn('',()=>choose(r.id),'');
      b.dataset.id=r.id;
      b.append(row(el('span',r.group+' / '+r.predicate,'qname'),el('span','#'+r.id,'small')),
        el('code',r.excerpt||'Empty predicate','excerpt'),row(badge(r),el('span',r.basis==='DEFAULT'?'':'Revised','small')));
      b.title=r.path;
      return b;
    });
    if(!items.length){
      const empty=el('div','','empty');
      empty.append(el('b','No matching submissions'),el('span','Try a different search or remove a filter.'),
        btn('Clear filters',()=>{$('clear').click();$('query').focus()}));
      items.push(empty);
    }
    $('list').replaceChildren(...items);
    $('list').scrollTop=0;
    highlight();
  } catch(e){error(e)}
}
// On narrow screens the submission list is a drawer over the page.
const drawerLayout=matchMedia('(max-width:965px)');
drawerLayout.addEventListener('change',()=>drawer(false));
function drawer(open){
  if($('aside').classList.contains('open')===open)return;
  $('aside').classList.toggle('open',open);
  $('shade').classList.toggle('open',open);
  bar.inert=open;
  document.querySelector('main').inert=open;
  $('browse').setAttribute('aria-expanded',String(open));
  if(drawerLayout.matches)$(open?'hide':'browse').focus({preventScroll:true});
}
function choose(id) {
  drawer(false);
  if(location.hash!=='#'+id)location.hash=id;
  else openCase();
}
function fresh(r,mode,from){
  return {r,mode,edited:clone(from?.edited??r.edited),accept:from?.accept??!r.accept,
          answers:[],screen:1,version:0,busy:false};
}
function selectSession(r,from){
  const mode=$('repairMenu').value,key=sessionKey(r.id,mode);
  current=saved.get(key)||fresh(r,mode,from);
  saved.set(key,current);
  error(null);
  showCase();
}
async function openCase(){
  const rev=++openId, id=Number(location.hash.slice(1))||DEMO;
  error(null);
  try{
    const r=saved.get(sessionKey(id,$('repairMenu').value))?.r||await api('case?id='+id);
    if(rev!==openId)return;
    $('case').hidden=false;
    $('save').disabled=false;
    $('loading').hidden=true;
    selectSession(r);
    scrollMain();
  } catch(e){
    if(rev!==openId)return;
    error(e);
    // Without an earlier submission to fall back on, offer a way forward.
    if(!current){
      $('loading').hidden=true;
      $('error').append(' ',btn('Open the worked example',()=>choose(DEMO)));
    }
  }
}
function showCase(){
  const r=current.r;
  $('menuHint').textContent={
    aod:r.id===DEMO?'Worked example with 15 operator changes.':'Can include source edits, peer formulas and cardinality constraints.',
    mutations:'Operator changes in this submission only.',
    studio:'AlloyStudio grammar · Operator and structural edits without peer formulas.'
  }[current.mode];
  document.title=r.group+' / '+r.predicate+' · AOD #'+r.id;
  $('crumb').replaceChildren(el('span',r.group+' / '+r.predicate,'mono'),el('span','#'+r.id,'small'),badge(r));
  $('prompt').textContent=r.prompt;
  $('meta').textContent=[basis(r.basis),'Scope '+r.scope,r.bitwidth+'-bit integers',
    ...(r.schema.temporal?['1–10 steps','Evaluate at t = '+r.time]:[])].join('  ·  ');
  $('source').replaceChildren(el('span','pred ','kw'),r.predicate+' { '+r.body.trim()+' }');
  $('beforeTitle').textContent=r.status==='CORRECT'?'Comparison instance':r.accept?'Missing instance':'Faulty instance';
  $('beforeLabel').textContent=label(r.accept);
  $('beforeLabel').className=r.accept?'yes':'no';
  $('beforeHint').textContent=r.status==='CORRECT'?'The submission and reference both reject this output.':
    r.accept?'The submission rejects this valid output.':'The submission allows this invalid output.';
  $('instructions').textContent='Edit the contrast, label it, then answer the follow-up questions.';
  $('foot').textContent=r.path+'  ·  Exercise description from AlloyStudio';
  editor();
  showScreen(current.screen);
  highlight();
}
function editor(){
  const s=current;
  pairDiagram=renderPair($('before'),$('after'),s.r.schema,s.r.original,s.edited,x=>{s.edited=x;invalidate()});
  editStatus();
}
function invalidate(){
  const s=current;
  clearExplanation();
  s.version++;s.busy=false;s.answers=[];s.analysis=null;s.verdict=null;s.recovery=null;s.review=null;s.question=null;s.rounds=null;
  error(null);editStatus();
}
function editStatus(){
  const s=current;
  $('accept').setAttribute('aria-pressed',String(s.accept));
  $('reject').setAttribute('aria-pressed',String(!s.accept));
  const delta=changes(s.r.original,s.edited);
  const n=delta.reduce((v,d)=>v+(d.add?d.add.length+d.remove.length:1),0);
  $('delta').textContent=n?noun(n,'change')+' across the instance.':'The instances match. Make an edit before continuing.';
  for(const id of ['start','continue']){
    $(id).disabled=!n||s.busy;
    $(id).classList.toggle('busy',s.busy);
    $(id).textContent=s.busy?'Evaluating in Alloy…':s.analysis?'Resume dialogue →':'Start questions →';
  }
  nav();
}
function nav(){
  ['editStep','askStep','resultStep'].forEach((id,i)=>{
    $(id).setAttribute('aria-current',String(current.screen===i+1));
    $(id).disabled=i>0&&!current.analysis;
  });
}
function showScreen(n){
  clearExplanation();
  current.screen=n;
  nav();
  $('editPane').hidden=n!==1;
  $('workPane').hidden=n===1;
  if(n>1)draw();
}
function next(s) {
  s.question=bestQuestion(s.analysis.questions,s.pool,new Set(s.answers.map(a=>a.question)));
  s.screen=s.question?2:3;
  s.verdict=null;s.recovery=null;s.review=null;
}
async function start(){
  const s=current;
  if(s.busy)return;
  if(s.analysis){showScreen(s.question?2:3);stepScroll();return}
  const rev=++s.version;
  error(null);s.busy=true;editStatus();
  try{
    const out=await request(s,'analyze',{edited:s.edited});
    if(s.version!==rev)return;
    if((out.mode??'aod')!==s.mode)throw Error('Restart the local AOD server to use this repair menu.');
    s.analysis=out;
    s.pool=survivors(out,s.r.accept,s.accept);
    s.rounds=[s.pool];
    s.answers=[];
    next(s);
    // A missing split can mean all formulas already agree. Only actual
    // separating questions should appear as an adaptive follow-up.
    if(!s.question && s.pool.length>1 && current===s){
      s.busy=false;showScreen(3);stepScroll();await check();return;
    }
    if(current===s){showScreen(s.screen);stepScroll()}
  }catch(e){if(current===s&&s.version===rev)error(e)}
  finally{if(s.version===rev){s.busy=false;if(current===s)editStatus()}}
}
function answer(yes){
  const s=current;
  if(!s.question||s.busy)return;
  s.version++;
  s.answers.push({question:s.question,accept:yes});
  s.pool=narrow(s.pool,s.question.bits,yes);
  s.rounds.push(s.pool);
  next(s);showScreen(s.screen);stepScroll();
}
function undo(){
  const s=current;
  if(!s.answers.length)return;
  s.version++;
  s.question=s.answers.pop().question;
  s.rounds.pop();s.pool=s.rounds.at(-1);
  s.verdict=null;s.recovery=null;s.review=null;s.busy=false;
  showScreen(2);stepScroll();
}
function extra(s) {
  return s.analysis.questions.find(q=>!s.answers.some(a=>a.question===q));
}
function askExtra(s){
  const q=extra(s);
  if(!q)return;
  s.question=q;s.screen=2;s.verdict=null;
}
function indices(s,pool){return pool.map(k=>s.analysis.options[k].index)}
async function score(s,proposal=null){
  if(!s.r.hasTarget||(!proposal&&s.recovery)||!s.rounds)return;
  const rev=s.version;
  const x=await request(s,'recovery',{proposal,rounds:s.rounds.map(pool=>indices(s,pool))});
  if(rev===s.version)s.recovery=x;
}
async function check(){
  const s=current,rev=++s.version;
  s.busy=true;error(null);editStatus();draw();
  try{
    const out=await request(s,'check',{indices:indices(s,s.pool)});
    if(rev!==s.version)return;
    if(out.result==='split'){
      const bits=Array(s.analysis.options.length).fill('?');
      s.pool.forEach((k,j)=>bits[k]=out.bits[j]);
      s.question={instance:out.instance,bits:bits.join(''),solver:true};
      s.screen=2;
    } else {s.verdict=out;await score(s)}
  }catch(e){if(current===s&&rev===s.version)error(e)}
  finally{if(rev===s.version){s.busy=false;if(current===s){editStatus();showScreen(s.screen)}}}
}
function draw(){
  const s=current;
  clearExplanation();
  const viewing=s.screen===2&&s.question;
  $('questionCard').hidden=!viewing;
  $('resultCard').hidden=!!viewing;
  $('trail').replaceChildren();
  s.rounds.forEach((pool,i)=>{
    const v=el('span');
    v.append(el('b',pool.length),i?' after Q'+i:' fit the pair');
    if(i)$('trail').append(el('span','→','arrow'));
    $('trail').append(v);
  });
  $('undo').disabled=s.busy||!s.answers.length;
  if(viewing){
    const yes=narrow(s.pool,viewing.bits,true).length;
    $('practice').hidden=!!viewing.solver||!!(yes && yes<s.pool.length);
    $('round').textContent='Follow-up '+(s.answers.length+1)+(viewing.solver?' · Alloy witness':
        !yes||yes===s.pool.length?' · Extra example':'');
    questionDiagram=renderInstance($('witness'),s.r.schema,viewing.instance);
  } else result(s);
  recoveryPanel(s);
  history(s);
  repairs(s,viewing);
}
function result(s){
  const panel=$('resultCard');
  panel.replaceChildren(el('div','Current result','overline'));
  const more=(text,cls='')=>panel.append(el('p',text,cls));
  if(s.verdict){
    const ok=s.verdict.result==='equivalent';
    panel.append(el('h2',ok?'Bounded agreement':'A counterexample remains'));
    more(ok?'Every remaining formula agrees with the reference at the displayed bounds and observation time.':
      'The surviving formulas agree with each other but differ from the reference on the example below.',ok?'notice good':'notice bad');
    if(!ok){
      more('Reference label · '+label(s.verdict.reference));
      const note=el('div');
      const world=el('div');
      panel.append(btn('Explain this counterexample',()=>explainExample(s.r.id,'witness',s.verdict.instance,note,diagram)),note,world);
      const diagram=renderInstance(world,s.r.schema,s.verdict.instance);
    }
    panel.append(el('h3','Exercise reference'),el('pre',s.r.oracle.trim()));
  }else if(!s.pool.length){
    panel.append(el('h2','No candidate fits every label'));
    if(!s.analysis.proposed)more('This menu generated no changes for the submitted predicate. Choose a different repair menu to try other edits.');
    else if(!s.analysis.options.length)more('No proposal passed evaluation in Alloy. Try a different repair menu.');
    else more('Try another repair menu, undo an answer or edit the instance to explore another path.');
  }else if(s.question){
    panel.append(el('h2','Questions still available'));
    more('These formulas match the examples so far. Answer the next question to test them.');
    panel.append(btn('Continue questions →',()=>showScreen(2),'primary'));
  }else{
    panel.append(el('h2',s.pool.length===1?'One candidate remains':'No split in the sample'));
    more('Ask Alloy to search beyond the sample. It will return a new question if candidates differ, or check their shared behavior against the reference.');
    const b=btn(s.busy?'Checking in Alloy…':'Check in Alloy',check,'primary');
    b.disabled=s.busy;b.classList.toggle('busy',s.busy);panel.append(b);
  }
  if(!s.question&&!s.busy&&extra(s)) {
    panel.append(btn('Practice on another instance',()=>{askExtra(s);showScreen(2)}));
  }
}
// Score after the pool has been chosen. Neither the proposed answer nor the
// CanDis reference enters the example bank or the candidate filtering logic.
function tally(result) {
  const t=el('div','','tally');
  for(const [key,name] of [['count','Count'],['locations','Locations'],['exact','Exact edits']]){
    t.append(el('span',name+' · '+(result[key]?'recovered':'unrecovered'),result[key]?'good':''));
  }
  return t;
}
function describe(result){
  if(!result.forms)return 'No formula fits all answers. No recovery credit.';
  if(result.exact)return 'Exact match to the primary CanDis edit.';
  if(result.nearestId!=null)return 'Matches another equally near reference (#'+result.nearestId+').';
  if(result.forms>1)return noun(result.forms,'distinct repair')+' remain. Exact recovery requires one.';
  return 'The repair differs from every nearest CanDis reference.';
}
function proposal(s){
  return s.draft??={body:s.r.body.trim(),support:s.r.suffix.slice(1).trim()};
}
function draftPanel(s){
  const d=el('details','','proposal');
  d.open=!!s.editing;
  d.append(el('summary','Try your own repair'));
  d.ontoggle=()=>{if(d.isConnected)s.editing=d.open};
  d.append(el('p','Compare a source edit even if the menu missed it. This checks normalized tokens only. It does not run your code or change the dialogue.','small'));
  const draft=proposal(s);
  const fields=[];
  for(const [name,caption] of [['body','Predicate body'],['support','Helper declarations (optional)']]){
    const field=el('textarea');
    field.spellcheck=false;
    field.rows=name==='body'?5:3;
    field.value=draft[name];
    field.maxLength=8192;
    field.oninput=()=>{draft[name]=field.value};
    const label=el('label',caption);
    label.append(field);d.append(label);
    fields.push(field);
  }
  const action=btn('Compare my repair',async()=>{
    action.disabled=true;
    fields.forEach(field=>field.readOnly=true);
    const submitted={...draft};
    try{
      await score(s,submitted);
      if(current===s&&s.screen===3)recoveryPanel(s);
    }catch(e){if(s===current)error(e)}
    finally{action.disabled=false;fields.forEach(field=>field.readOnly=false)}
  },'primary');
  action.id='compareDraft';
  d.append(action);
  return d;
}
function checkNote(status){
  if(status==='ok')return 'Alloy found no difference from the exercise reference within the displayed bounds.';
  if(status==='different')return 'Alloy found a counterexample to this reference at the displayed bounds.';
  if(status==='timeout')return 'The bounded Alloy check timed out. The token comparison is still available.';
  return 'No completed bounded check is available for this reference.';
}
function recoveryPanel(s){
  const panel=$('editRecovery');
  panel.replaceChildren();
  panel.hidden=s.screen!==3||!s.r.hasTarget;
  if(panel.hidden)return;
  panel.append(row(el('h2','Edit recovery'),el('span','CanDis '+meta.acgnRelease,'tag')));
  const data=s.recovery?.v38;
  if(!data){
    panel.append(el('p','Compare the surviving formulas with the closest CanDis references, or write your own repair first.','small'));
    const reveal=btn('Compare edits',async()=>{
      reveal.disabled=true;
      try{await score(s);if(s===current)recoveryPanel(s)}
      catch(e){if(s===current)error(e)}
      finally{reveal.disabled=false}
    },'');
    reveal.id='compareEdits';
    reveal.disabled=s.busy;
    panel.append(reveal,draftPanel(s));
    return;
  }
  const v=data.scores.at(-1), a=s.recovery.archive;
  panel.append(el('p','Primary reference #'+data.primary.id+' · '+noun(data.edits.length,'token edit')+
    ' · CanDis distance '+data.distance,'small'));
  panel.append(el('h3','From your answers'),el('p',describe(v)),tally(v));
  const evaluated=new Set(s.analysis.options.map(x=>x.index));
  const matches=data.matches.filter(x=>evaluated.has(x.index));
  if(!matches.length){
    panel.append(el('p','The evaluated menu contains no nearest reference. You can still try your own edit.','small'));
  }else if(!matches.some(x=>x.ref===data.primary.id)){
    panel.append(el('p','The menu includes another tied reference. The primary edit is outside the evaluated menu.','small'));
  }
  if(data.manual){
    const manual=el('div','','manualOutcome');
    manual.id='manualResult';
    manual.append(el('h3','Your last submitted repair'),el('p',describe(data.manual.score)),tally(data.manual.score));
    panel.append(manual);
  }
  panel.append(draftPanel(s));
  const source=el('pre',data.primary.body.trim(),'targetCode');
  if(data.primary.support.trim())source.append('\n\n'+data.primary.support.trim());
  panel.append(el('h3','Derived target'),source);
  if(data.nearest[0].bounded!=='ok')panel.append(el('p',checkNote(data.nearest[0].bounded),'notice bad'));
  const n=data.nearest.length;
  panel.append(el('p',n===1?'One reference has the minimum CanDis distance.':
    count(n)+' references tie for closest. The first by alias, then file path, is primary. Other exact matches are reported separately.','small'));
  const inspect=btn(n===1?'View edits and source ↗':'Explore all '+n+' references ↗',()=>inspectTargets(s,data));
  inspect.id='exploreTargets';
  panel.append(inspect);
  if(a){
    const section=el('section','','archived');
    section.append(el('h3','Archived operator repair'),el('pre',a.body.trim(),'targetCode'),
      tally(s.recovery.scores.at(-1)),el('p','Historical study · Changed token indices '+a.sites.join(', '),'small'));
    panel.append(section);
  }
}
function inspectTargets(s,data){
  const choose=el('select');
  choose.id='targetChoice';
  choose.setAttribute('aria-label','Nearest reference');
  for(const [i,x] of data.nearest.entries()){
    choose.add(new Option('#'+x.id+' · '+x.name+(i===0?' · Primary':''),x.id));
  }
  const content=el('section','','targetDetail');
  dialog('Nearest references',choose,content);
  choose.onchange=async()=>{
    const ref=+choose.value;
    content.replaceChildren(el('p','Loading source edits…'));
    try{
      const x=await request(s,'target',{ref});
      if(+choose.value!==ref)return;
      const r=x.reference;
      const before=el('pre',s.r.body.trim()+(s.r.suffix.slice(1).trim()?'\n\n'+s.r.suffix.slice(1).trim():''));
      const after=el('pre',r.body.trim()+(r.support.trim()?'\n\n'+r.support.trim():''));
      content.replaceChildren(el('p',r.source+' · '+r.operator,'small'),
        el('h3','Submitted body and helpers'),before,el('h3','Reference body and helpers'),after,
        el('p',checkNote(x.bounded),x.bounded==='ok'?'small':'notice bad'),
        btn('↓ Download repaired .als',()=>download('aod-'+s.r.id+'-reference-'+r.id+'.als',x.source)),
        el('h3',noun(x.edits.length,'derived token edit')),
        el('p','Positions start at zero in the original body or helper section. Insertions use the gap before the named position.','small'));
      const list=el('ol','','operations');
      for(const edit of x.edits){
        const item=el('li');
        const site=(edit.section==='body'?'Body':'Helpers')+' '+(edit.op==='insert'?'gap ':'token ')+edit.at;
        item.append(el('span',site,'small'),el('code',edit.op));
        if(edit.old!=null)item.append(el('del',edit.old));
        if(edit.new!=null)item.append(el('ins',edit.new));
        list.append(item);
      }
      content.append(list);
    }catch(e){if(+choose.value===ref)content.replaceChildren(el('p',e.message,'bad'))}
  };
  choose.onchange();
}
function history(s){
  const h=$('history');h.replaceChildren(el('h2','Your evidence'));
  h.append(el('p','Original · '+label(s.r.accept)+'   /   Edited · '+label(s.accept),'small'));
  h.append(el('p','The submission would '+label(s.analysis.student[0]).toLowerCase()+' the original and '+label(s.analysis.student[1]).toLowerCase()+' your edit.','small'));
  if(s.review){
    const msg=s.review.map((accepted,i)=>(i?'Q'+i:'Edit')+' · '+label(accepted)).join('   /   ');
    h.append(el('p','Reference labels','overline'),el('p',msg,'small'));
  }else{
    const review=btn('Compare my labels with the reference',async()=>{
      const rev=s.version;
      review.disabled=true;
      try{
        const result=await request(s,'review',{instances:[s.edited,...s.answers.map(a=>a.question.instance)]});
        if(rev===s.version){s.review=result;if(s===current)history(s)}
      }catch(e){if(s===current)error(e)}
      finally{review.disabled=false}
    });
    h.append(review);
  }
  for(const [i,a] of s.answers.entries()){
    const d=el('details','','answer');
    d.append(el('summary','Q'+(i+1)+' · '+label(a.accept)+' · '+s.rounds[i+1].length+' left'));
    const v=el('div'),note=el('div');
    let diagram;
    d.append(btn('Explain this question',()=>explainExample(s.r.id,'question',a.question.instance,note,diagram)),note,v);
    d.ontoggle=()=>{if(d.open&&!diagram)diagram=renderInstance(v,s.r.schema,a.question.instance)};
    h.append(d);
  }
}
function highlightBody(original,body){
  const split=s=>s.split(/(\s+|->|!=|!in|<=>|=>|[\w]+)/).filter(t=>t&&!/^\s+$/.test(t));
  const a=split(original), b=split(body), pre=el('pre');
  if(a.length!==b.length||!b.length){pre.textContent=body||'{}';return pre}
  let pos=0;
  for(let i=0;i<b.length;i++){
    const start=body.indexOf(b[i],pos);
    pre.append(body.slice(pos,start),a[i]!==b[i]?el('mark',b[i]):b[i]);
    pos=start+b[i].length;
  }
  pre.append(body.slice(pos));return pre;
}
function sourceEdits(edits){
  const details=el('details','','candidateEdits'),list=el('ol','','operations');
  details.append(el('summary',noun(edits.length,'source edit')),list);
  for(const {action,subject,start,end,before,after} of edits){
    const item=el('li');
    item.append(el('span',action+' · '+subject,'small'),el('code','['+start+', '+end+')'));
    if(before)item.append(el('del',before));
    if(after)item.append(el('ins',after));
    list.append(item);
  }
  details.append(el('p','Offsets count characters from zero in the original predicate body, including whitespace. The end is excluded.','small'));
  return details;
}
function repairs(s,q){
  const root=$('repairs');
  root.replaceChildren(el('h2',noun(s.pool.length,'matching formula')));
  root.append(el('p',s.analysis.options.length+' evaluated from '+s.analysis.proposed+' proposals. '+(q?'Predictions refer to this question.':'Only formulas consistent with your labels are shown.'),'small'));
  if(q&&s.pool.length){
    const n=narrow(s.pool,q.bits,true).length;
    root.append(el('p',n+' would accept · '+(s.pool.length-n)+' would reject','small'));
  }
  const titles={mutation:'Operator edit',studio:'AlloyStudio edit',peer:'Peer submission',constraint:'Cardinality constraint',unchanged:'Unchanged source'};
  for(const k of s.pool){
    const a=s.analysis.options[k],d=el('div','','candidate');
    const y=q&&q.bits[k]==='1';
    const tools=el('div','','row');
    if(q)tools.append(el('span',label(y),'label '+(y?'good':'bad')));
    if(s.r.hasTarget&&s.screen===3)tools.append(btn('Use as draft',()=>{
      proposal(s).body=a.body;
      s.editing=true;
      recoveryPanel(s);
      $('editRecovery').querySelector('textarea').focus();
    }));
    tools.append(btn('↓ .als',()=>saveModel(s,a)));
    d.append(row(el('span',titles[a.kind]),tools),highlightBody(s.r.body,a.body));
    if(a.edits?.length)d.append(sourceEdits(a.edits));
    root.append(d);
  }
}
function download(name,text){
  const a=el('a');
  a.download=name;a.href=URL.createObjectURL(new Blob([text],{type:'text/plain;charset=utf-8'}));
  a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000);
}
function saveModel(s,a){
  const r=s.r;
  const scope=' for '+r.scope+' but '+r.bitwidth+' Int'+(r.schema.temporal?', 1..10 steps':'');
  const check='after '.repeat(r.time)+'(aodProposed iff '+r.predicate+'c)';
  const menu=s.mode==='aod'?'AOD':'AOD '+s.mode;
  const origin='// '+menu+' candidate '+a.index+' ('+a.kind+'). Check at the recorded observation time (ACGN '+meta.acgnRelease+').';
  const code=r.source+'\n'+origin+'\npred aodProposed {\n'+a.body+'\n}\ncheck aodAgreement { '+check+' }'+scope+'\n';
  download(fileStem(s)+'-'+a.index+'.als',code);
}
async function exportJSON(){
  const s=current,r=s.r;
  if(s.analysis)try{await score(s)}catch(e){if(s===current)error(e);return}
  const x={version:2,acgnRelease:meta.acgnRelease,mode:s.mode,grammar:s.analysis?.grammar??null,
    id:r.id,path:r.path,sha256:r.sha256,label:r.status,basis:r.basis,scope:r.scope,bitwidth:r.bitwidth,
    time:r.time,body:r.body,original:{instance:r.original,accept:r.accept},edited:{instance:s.edited,accept:s.accept},
    changes:changes(r.original,s.edited),answers:s.answers.map(a=>({instance:a.question.instance,accept:a.accept,by:'user'})),
    reviewedLabels:s.review||null,candidates:s.analysis?.options,rounds:s.rounds?.map((pool,i)=>({round:i,indices:indices(s,pool),recovery:s.recovery?.scores[i]})),
    archive:s.recovery?.archive,v38:s.recovery?.v38||null,check:s.verdict||null};
  download(fileStem(s)+'.json',JSON.stringify(x,null,2)+'\n');
}
function model(){
  const r=current.r;
  const section=el('details');
  section.append(el('summary','Historical AlloyStudio hints ('+r.trace.length+')'));
  section.append(el('p','These AST operations are guidance from an earlier nearest-reference comparison. AOD uses the ACGN classification throughout.'));
  for(const op of r.trace)section.append(el('pre',[op.kind,op.old,op.new?'→ '+op.new:'',op.term].filter(Boolean).join('  ')));
  dialog('Model · #'+r.id,el('p',r.path,'small'),el('pre',r.prefix+r.body+r.suffix),
    btn('Download original .als including the reference',()=>download(r.path.split('/').at(-1),r.source)),section);
}
$('showModel').onclick=model;
$('help').onclick=()=>dialog('Output-directed debugging',$('guide').content.cloneNode(true));
$('close').onclick=()=>$('modal').close();
// Close on a press outside the dialog, but not when a text selection ends there.
let outside=false;
$('modal').onpointerdown=e=>{
  const box=$('modal').getBoundingClientRect();
  outside=e.target===$('modal')&&(e.clientX<box.left||e.clientX>box.right||e.clientY<box.top||e.clientY>box.bottom);
};
$('modal').onclick=()=>{if(outside)$('modal').close();outside=false};
$('save').onclick=exportJSON;
$('explainPair').onclick=()=>explainExample(current.r.id,'pair',current.edited,$('pairNote'),pairDiagram);
$('explainQuestion').onclick=()=>explainExample(current.r.id,'question',current.question.instance,$('questionNote'),questionDiagram);
$('group').onchange=()=>{tasks();search()};
for(const id of ['predicate','status','basis'])$(id).onchange=()=>search();
$('query').oninput=()=>{clearTimeout(timer);timer=setTimeout(()=>search(),170)};
$('clear').onclick=()=>{for(const k of ['query','group','status','basis'])$(k).value='';tasks();search()};
$('prev').onclick=()=>search(page-1);$('next').onclick=()=>search(page+1);
$('browse').onclick=()=>drawer(true);
$('hide').onclick=$('shade').onclick=()=>drawer(false);
document.addEventListener('keydown',e=>{if(e.key==='Escape')drawer(false)});
$('repairMenu').onchange=()=>selectSession(current.r,current);
$('demo').onclick=()=>{$('repairMenu').value='aod';choose(DEMO)};
$('reset').onclick=()=>{
  saved.delete(sessionKey(current.r.id,current.mode));
  selectSession(current.r);scrollMain();
};
$('accept').onclick=()=>{if(!current.accept){current.accept=true;invalidate()}};
$('reject').onclick=()=>{if(current.accept){current.accept=false;invalidate()}};
$('copy').onclick=()=>{current.edited=clone(current.r.original);invalidate();editor()};
$('restore').onclick=()=>{current.edited=clone(current.r.edited);current.accept=!current.r.accept;invalidate();editor()};
$('start').onclick=$('continue').onclick=start;
$('yes').onclick=()=>answer(true);$('no').onclick=()=>answer(false);$('undo').onclick=undo;
$('jumpInstance').onclick=()=>{
  if(current.screen===3)showScreen(1);
  const view=current.screen===1?$('before'):$('witness');
  const card=view.closest('.card');
  if(card)card.scrollIntoView({block:'start'});
};
$('editStep').onclick=()=>showScreen(1);
$('askStep').onclick=()=>showScreen(current.question?2:3);
$('resultStep').onclick=()=>showScreen(3);
window.addEventListener('hashchange',openCase);
async function init(){
  meta=await api('meta');
  $('release').textContent='ACGN '+meta.acgnRelease;
  for(const g of Object.keys(meta.tasks))$('group').add(new Option(g,g));
  for(const option of $('status').options){
    const n=meta.counts[option.value]??(option.value==='FAULT'?meta.total-meta.counts.CORRECT:meta.total);
    option.textContent+=' · '+count(n);
  }
  tasks();await Promise.all([search(),openCase()]);
}
init().catch(error);
