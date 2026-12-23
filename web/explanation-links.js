// Resolve references against the snapshot the user previewed. Text offsets
// belong to the browser, so Unicode prose needs no provider-supplied indices.
const atomPattern=/\b\w+\$\d+\b/g;
const same=(a,b)=>a.length===b.length && a.every((v,i)=>v===b[i]);
const rows=field=>field?.tuples || field?.sampleTuples || [];
const contains=(frame,atom)=>Object.values(frame.sets).some(s=>s.members.includes(atom));

export function describeReference(ref){
  const where={original:"Original",edited:"Your edit",instance:"Example"}[ref.world];
  const name=ref.relation ? ref.relation+" · "+ref.row.join(" → ") : ref.row[0];
  return where+" · Frame "+ref.frame+" · "+name;
}

// A single arrow can bundle many fields or rows. Use only rows in the
// selected tree. An identical row on its peer may be described there too.
export function matchingMentions(targets,{world,frames,atom,rows}){
  const indices=[];
  for (const [i,ref] of targets.entries()){
    if (frames[ref.world]!==ref.frame) continue;
    const match=ref.relation ?
      rows?.some(r=>r.field===ref.relation && same(r.row,ref.row)) :
      atom===ref.row[0];
    if (match) indices.push(i);
  }
  const first=indices.findIndex(i=>targets[i].world===world);
  return {indices,first:Math.max(0,first)};
}

// Prefer the frame named near this occurrence, then the frame evaluated
// by Alloy. A model can point to another frame explicitly via its link.
function states(evidence,part,context){
  const named=[...context.matchAll(/\b(original|edit|edited|contrast)\b/gi)].at(-1)?.[1].toLowerCase();
  // In pair explanations scene and details describe the original, while
  // check asks about the edit. Don't borrow an absent row from its peer.
  const world=evidence.instance ? "instance" : named ? (named==="original"?"original":"edited") :
    part==="check" ? "edited" : "original";
  const number=Number([...context.matchAll(/\bframe\s+(\d+)/gi)].at(-1)?.[1]);
  const view=evidence[world];
  const rank=f=>f.frame===view.observedFrame ? 0 : 1;
  return view.frames.filter(f=>Number.isNaN(number) || f.frame===number)
    .sort((a,b)=>rank(a)-rank(b)).map(frame=>({world,frame}));
}

function validLink(evidence,ref){
  if (!["original","edited","instance"].includes(ref.world) || !Number.isInteger(ref.frame) ||
      !Array.isArray(ref.row) || typeof ref.phrase!=="string" || !ref.phrase.trim()) return false;
  const frame=evidence[ref.world]?.frames[ref.frame-1];
  if (!frame) return false;
  if (!ref.relation) return same(ref.row,[ref.phrase]) && contains(frame,ref.phrase);
  return rows(frame.fields[ref.relation]).some(row=>same(row,ref.row));
}

// Support explicit arrows and unambiguous direct relation names even if
// the provider supplied only plain text. Never infer a path or a reverse.
function directEdge(candidates,tuple,verb){
  const arrow=/^(?:→|->|points to|links to|connects to)$/i.test(verb);
  for (const {world,frame} of candidates){
    const found=[];
    for (const [relation,field] of Object.entries(frame.fields)){
      if (!arrow && ![relation,relation.split(".").at(-1)].some(s=>s.toLowerCase()===verb.toLowerCase())) continue;
      for (const row of rows(field)){
        if (same(row,tuple)) found.push({world,frame:frame.frame,relation,row});
      }
    }
    if (found.length) return found.length===1 ? found[0] : null;
  }
}

// Ranges never nest. For example, in “Person$0 teaches Class$2” both
// names are independent buttons and the verb selects the directed arrow.
// When one phrase describes multiple arrows, offer each full row separately.
export function references(evidence,part,text,links=[]){
  const spans=[], extra=[];
  const context=i=>states(evidence,part,text.slice(0,i));
  const refs=links.filter(ref=>ref.part===part && validLink(evidence,ref));
  const names=[...text.matchAll(atomPattern)];
  for (const match of names){
    const [atom]=match, start=match.index;
    let ref=refs.find(r=>!r.relation && r.phrase===atom);
    if (!ref){
      const location=context(start).find(({frame})=>contains(frame,atom));
      if (!location) continue;
      ref={world:location.world,frame:location.frame.frame,relation:"",row:[atom]};
    }
    spans.push({start,end:start+atom.length,ref});
  }
  const overlaps=(a,b)=>a.start<b.end && b.start<a.end;
  for (const ref of refs.filter(r=>r.relation)){
    const i=text.indexOf(ref.phrase);
    if (i<0 || text.indexOf(ref.phrase,i+1)>=0) continue;
    const phrase=ref.phrase.replace(/^\w+\$\d+\s*|\s*\w+\$\d+$/g,"").trim();
    const start=i+ref.phrase.indexOf(phrase);
    const span={start,end:start+phrase.length,ref};
    if (!phrase || spans.some(s=>overlaps(s,span)) || refs.some(r=>r!==ref && r.relation && r.phrase===ref.phrase)) {
      extra.push(ref);
    } else spans.push(span);
  }
  const gapAt=i=>text.slice(names[i-1].index+names[i-1][0].length,names[i].index);
  for (let i=1;i<names.length;i++){
    const a=names[i-1], b=names[i];
    const gap=gapAt(i);
    const verb=gap.trim();
    const tuple=[a[0],b[0]];
    // Treat A → B → C as one ordered tuple. B may label the arrow
    // without being either endpoint in the diagram.
    if (/^(→|->)$/.test(verb)){
      while(i+1<names.length && /^(→|->)$/.test(gapAt(i+1).trim())) tuple.push(names[++i][0]);
    }
    if (!verb || verb.length>45 || refs.some(r=>r.relation && gap.includes(r.phrase))) continue;
    const start=a.index+a[0].length+gap.indexOf(verb);
    const span={start,end:start+verb.length};
    if (spans.some(s=>overlaps(s,span))) continue;
    const ref=directEdge(context(start),tuple,verb);
    if (ref)spans.push({...span,ref});
  }
  spans.sort((a,b)=>a.start-b.start);
  return {spans,extra};
}
