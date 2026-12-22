// The question policy sees candidate predictions and the user's answers only.
export function survivors(analysis, original, edited) {
  return analysis.options.map((_,i)=>i).filter(i=>
    analysis.before[i]===String(+original) && analysis.after[i]===String(+edited));
}

export function narrow(indices,bits,yes) {
  return indices.filter(i=>bits[i]===String(+yes));
}

export function bestQuestion(bank,pool,used) {
  let score=0, best=null;
  for(const q of bank) {
    if (used.has(q)) continue;
    const yes=narrow(pool,q.bits,true).length;
    const balance=Math.min(yes,pool.length-yes);
    if(balance>score) {score=balance;best=q;}
  }
  return best;
}

export function changes(original,edited) {
  const delta=[];
  const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
  for(let t=0;t<Math.max(original.frames.length,edited.frames.length);t++) {
    const a=original.frames[t]||{}, b=edited.frames[t]||{};
    for(const name of new Set([...Object.keys(a),...Object.keys(b)])) {
      const add=(b[name]||[]).filter(x=>!(a[name]||[]).some(y=>same(x,y)));
      const remove=(a[name]||[]).filter(x=>!(b[name]||[]).some(y=>same(x,y)));
      if(add.length||remove.length)delta.push({frame:t,name,add,remove});
    }
  }
  if(original.frames.length!==edited.frames.length)delta.push({framesFrom:original.frames.length,framesTo:edited.frames.length});
  if(original.loop!==edited.loop)delta.push({loopFrom:original.loop,loopTo:edited.loop});
  return delta;
}
