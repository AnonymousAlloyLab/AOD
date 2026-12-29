const $=id=>document.getElementById(id);
const fields={exact:'Exact edit',locations:'Edit locations',count:'Edit count',semantic:'Bounded semantics'};
const menus=[
  {key:'original',label:'Original AOD',color:'#985016',shape:'circle'},
  {key:'local',label:'Local mutations',color:'#4d5faf',shape:'rect'},
  {key:'expanded',label:'Expanded mutations',color:'#007660',shape:'path'}
];
const fmt=n=>(+n).toLocaleString('en-US');
const percent=(n,total)=>(100*n/total).toFixed(2)+'%';
let data,q=8,series,pairs,total;
const el=(tag,text,styles='')=>{
  const a=document.createElement(tag);
  a.textContent=text;a.className=styles;return a;
};
function svg(tag,attrs,parent,text){
  const a=document.createElementNS('http://www.w3.org/2000/svg',tag);
  for(const [k,v] of Object.entries(attrs))a.setAttribute(k,v);
  if(text!==undefined)a.textContent=text;
  parent.append(a);
  return a;
}
function dot(parent,s,x,y,size){
  const r=size;
  const shape=s.shape==='circle'?{cx:x,cy:y,r}:s.shape==='rect'?{x:x-r,y:y-r,width:r*2,height:r*2}:
    {d:`M${x-r*1.25} ${y}l${r*1.25} ${-r*1.25} ${r*1.25} ${r*1.25} ${-r*1.25} ${r*1.25}Z`};
  return svg(s.shape,{...shape,fill:s.color,stroke:'white','stroke-width':1.1},parent);
}
function rounds(next){
  q=next;
  for(const [i,b] of [...$('rounds').children].entries())b.setAttribute('aria-pressed',String(i===q));
  const top=Math.max(...series.flatMap(s=>s.rows.map(r=>100*r.count/total)));
  const limit=[1,1.6,2,3,4,5,10,20,40,60,80,100].find(n=>n>=top);
  for(const [field,title] of Object.entries(fields)){
    const node=$(field);
    const chart=node.querySelector('svg');
    const values=node.querySelector('.values');
    const max=field==='semantic'?100:limit;
    const x=i=>54+48*i,y=n=>153-135*(100*n/total)/max;
    chart.replaceChildren();values.replaceChildren();
    node.querySelector('.overline').textContent='Q'+q;
    svg('title',{},chart,`${title} at Q${q}. `+series.map(s=>s.label+' '+percent(s.rows[q][field],total)).join(', '));
    for(let i=0;i<=4;i++){
      const level=153-i*135/4;
      svg('line',{x1:54,y1:level,x2:438,y2:level,stroke:'#dce5e9'},chart);
      svg('text',{x:46,y:level+4,'text-anchor':'end'},chart,+(max*i/4).toFixed(3)+'%');
    }
    svg('line',{x1:x(q),x2:x(q),y1:10,y2:157,stroke:'#7a929f','stroke-dasharray':'3 3'},chart);
    for(let i=0;i<=8;i++)svg('text',{x:x(i),y:177,'text-anchor':'middle',class:i===q?'selected':''},chart,'Q'+i);
    for(const s of series){
      const points=s.rows.map((r,i)=>[x(i),y(+r[field])]);
      svg('polyline',{fill:'none',stroke:s.color,'stroke-width':2.7,'stroke-linejoin':'round',points:points.map(p=>p.join(',')).join(' ')},chart);
      for(const [i,[px,py]] of points.entries()){
        const mark=dot(chart,s,px,py,i===q?5.3:3.4);
        svg('title',{},mark,`${s.label} · Q${i} · ${fmt(s.rows[i][field])} of ${fmt(total)}`);
      }
      const info=el('div','');
      const n=s.rows[q][field];
      const tag=el('span',s.label,s.key);
      info.append(tag,el('b',percent(n,total)),el('small',fmt(n)+' cases'));
      values.append(info);
    }
  }
  const table=$('transitions');table.replaceChildren();
  $('pairTitle').textContent='Expanded versus local at Q'+q;
  for(const item of pairs.filter(r=>r.round==='Q'+q)){
    const row=el('tr',''),change=+item.delta_pp;
    row.append(el('td',fields[item.metric]),el('td',fmt(item.both)),el('td',fmt(item.gained)),
               el('td',fmt(item.lost)),el('td',(change>0?'+':'')+change.toFixed(2)+' pp',
               change>0?'positive':change<0?'negative':''));
    table.append(row);
  }
}
function cohort(){
  const choice=$('cohort').value;
  const archive=choice==='archive',current=choice==='current';
  const report=key=>data[current?key+'_v383':key];
  const comparison=archive?'archive':current?'changes_v383':'changes';
  pairs=data[comparison]||[];
  const old=key=>data.historical.filter(r=>r.menu===key&&r.scoring==='archive');
  const rows=archive?[old('aod'),old('mutations')]:[report('original'),report('local')];
  if(pairs.length===36){
    if(archive){
      rows.push(Array.from({length:9},(_,i)=>Object.fromEntries(pairs.filter(r=>r.round==='Q'+i).map(r=>[r.metric,r.studio]))));
    }else rows.push(report('expanded'));
  }
  series=rows.map((rows,i)=>({...menus[i],rows}));
  total=+rows[0][0].total;
  $('legend').replaceChildren();
  for(const s of series){
    const tag=el('b','',s.key);
    const g=svg('svg',{viewBox:'0 0 28 14','aria-hidden':true},tag);
    svg('path',{d:'M1 7H27',stroke:s.color,'stroke-width':2.5},g);
    dot(g,s,14,7,4.8);tag.append(s.label);$('legend').append(tag);
  }
  $('study').textContent=current?'CanDis v3.8.3 · Rescored dialogues':archive?'Archived operator repairs':'ACGN v3.8 · Original study';
  $('scoring').textContent=archive?
    'The archived operator edit is the target. All four measures require that repair to be available. Each rate uses 2,236 cases.':current?
    'The primary CanDis v3.8.3 reference determines edit scores. All 42,820 dialogues per menu retain their original questions, answers and bounded checks.':
    'Each rate uses the same 42,820 submissions. Edit scores use the primary v3.8 reference. Semantic recovery is checked independently.';
  $('csv').href='/api/download?report='+comparison;
  $('csv').download=archive?'archived-2236.csv':current?'expanded-42820-v3.8.3.csv':'expanded-42820.csv';
  document.querySelector('.paired').hidden=!pairs.length;
  $('reportStatus').hidden=series.length===3;
  $('reportStatus').textContent=series.length===3?'':'Expanded results will appear after the full run is scored.';
  rounds(q);
}
async function init(){
  const res=await fetch('/api/reports');
  if(!res.ok)throw Error('Report data unavailable');
  data=await res.json();
  const query=new URLSearchParams(location.search);
  if(['archive','full'].includes(query.get('cohort')))$('cohort').value=query.get('cohort');
  if(/^[0-8]$/.test(query.get('q')))q=Number(query.get('q'));
  for(let i=0;i<=8;i++){
    const b=el('button','Q'+i);b.onclick=()=>rounds(i);$('rounds').append(b);
  }
  for(const [field,title] of Object.entries(fields)){
    const box=el('section','','card'),header=el('div','','row spread');
    box.id=field;
    header.append(el('h2',title),el('span','','overline'));box.append(header);
    const chart=svg('svg',{viewBox:'0 0 460 193',role:'img',class:'chart'},box);
    chart.addEventListener('click',ev=>{
      const p=new DOMPoint(ev.clientX,ev.clientY).matrixTransform(chart.getScreenCTM().inverse());
      rounds(Math.max(0,Math.min(8,Math.round((p.x-54)/48))));
    });
    box.append(el('div','','values'));$('charts').append(box);
  }
  $('cohort').onchange=cohort;
  cohort();
}
init().catch(e=>{$('reportStatus').hidden=false;$('reportStatus').textContent=e.message});
