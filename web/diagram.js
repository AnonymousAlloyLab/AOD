import {diagramEditor} from "./diagram-edit.js";

// A directed spanning forest gives every atom one position, including shared
// children. The other links retain their direction and run in separate lanes.
const natural = new Intl.Collator("en", {numeric:true}).compare;
const unique = xs => [...new Set(xs)];
let serial = 0;
function svg(tag, attrs, text) {
  const e = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name,value] of Object.entries(attrs)) e.setAttribute(name,value);
  if (text != null) e.textContent = text;
  return e;
}
function html(tag, cls, text) {
  const e = document.createElement(tag);
  e.className = "ie-" + cls;
  if (text != null) e.textContent = text;
  return e;
}
const sign = {added:"+", removed:"−", changed:"Δ"};
const pairKey = (from,to) => JSON.stringify([from,to]);

// Compare whole frames before applying either tree's viewport filters. A
// signature can contain an atom whose name starts with a different type.
export function compareFrames(schema, original, edited) {
  const nodes = new Map(), edges = new Map(), entries = [];
  const roots = new Set(schema.sigs.filter(s=>!s.parents.length).map(s=>s.name));
  function memberships(frame) {
    const sets = new Map();
    for (const {name} of schema.sigs) {
      for (const atom of frame[name]) {
        if (!sets.has(atom)) sets.set(atom,new Set());
        sets.get(atom).add(name);
      }
    }
    return sets;
  }
  const before = memberships(original), after = memberships(edited);
  for (const atom of unique([...before.keys(),...after.keys()]).sort(natural)) {
    const a = before.get(atom), b = after.get(atom);
    const sets = new Map();
    for (const name of a || []) if (!b?.has(name)) sets.set(name,"removed");
    for (const name of b || []) if (!a?.has(name)) sets.set(name,"added");
    if (!sets.size) continue;
    const kind = !a ? "added" : !b ? "removed" : "changed";
    // A top-level signature entry is the atom itself. Keep subtype and
    // subset entries separate, just as in the exported dialogue.
    for (const [name,action] of sets) {
      if (roots.has(name)) {
        entries.push({kind:action,atom,text:"Atom · "+atom+" ("+name+")"});
        sets.delete(name);
      } else entries.push({kind:action,atom,text:atom+" ∈ "+name});
    }
    nodes.set(atom,{kind,sets});
  }

  // Preserve direction, relation name and every middle column. Index the
  // tuples once so a dense branch does not require a pairwise scan.
  for (const {name} of schema.fields) {
    const a = new Set(original[name].map(row=>JSON.stringify(row)));
    const b = new Set(edited[name].map(row=>JSON.stringify(row)));
    for (const [rows,other,kind,side] of [[original[name],b,"removed","before"],[edited[name],a,"added","after"]]) {
      for (const row of rows) {
        const key = pairKey(row[0],row.at(-1));
        if (!edges.has(key)) edges.set(key,{before:new Set(),after:new Set(),changes:[]});
        const group = edges.get(key);
        group[side].add(name);
        if (other.has(JSON.stringify(row))) continue;
        const entry = {kind,field:name,row,text:name+" · "+row.join(" → ")};
        entries.push(entry);
        group.changes.push(entry);
      }
    }
  }
  function edge(from,to,relation) {
    const group = edges.get(pairKey(from,to));
    const changes = group.changes.filter(c=>!relation || c.field===relation);
    if (!changes.length) return;
    const present = fields => relation ? fields.has(relation) : fields.size;
    const kind = !present(group.before) ? "added" : !present(group.after) ? "removed" : "changed";
    return {kind,changes};
  }
  const groupChanged = [...edges.values()].some(g=>g.changes.length && g.before.size && g.after.size);
  return {nodes,edge,entries,groupChanged};
}

function differences(diff,state,visit,links,side) {
  const details = html("details","diff-details");
  const summary = html("summary","diff-summary");
  const {entries} = diff;
  const count=n=>n.toLocaleString("en-US");
  const title=html("span","diff-title");
  summary.append(title);
  const kinds = new Set(entries.map(e=>e.kind));
  if ([...diff.nodes.values()].some(n=>n.kind==="changed") || diff.groupChanged) kinds.add("changed");
  const legend = html("span","diff-legend");
  for (const [kind,label] of [["added","Added"],["removed","Removed"],["changed","Changed"]]) {
    if (kinds.has(kind)) legend.append(html("span","key ie-"+kind,sign[kind]+" "+label));
  }
  summary.append(legend);
  const filters=html("div","change-filters");
  filters.setAttribute("role","group");
  filters.setAttribute("aria-label","Filter changes");
  const filterButton=(text,related)=>{
    const button=html("button",related ? "related-changes" : "all-changes",text);
    button.type="button";
    button.append(html("span","change-count"));
    button.onclick=()=>links.filter(related,side);
    filters.append(button);
    return button;
  };
  const all=filterButton("All changes",false), related=filterButton("Related",true);
  all.lastChild.textContent=count(entries.length);
  all.setAttribute("aria-label","All changes ("+count(entries.length)+")");
  all.title="Show all changes in both lists";
  const list = html("ul","diff-list");
  const nav=html("div","change-nav");
  const status=html("span","note");
  status.setAttribute("role","status");
  nav.hidden=true;
  nav.append(status);
  for (const [label,direction] of [["↑ Previous",-1],["Next ↓",1]]) {
    const button=html("button","step-change",label);
    button.type="button";
    button.setAttribute("aria-label",direction===1 ? "Next matching change" : "Previous matching change");
    button.onclick=()=>links.step(direction);
    nav.append(button);
  }
  details.append(summary,nav,list);
  // Render just the visible rows. Their values address the full comparison
  // even when keyboard navigation skips thousands of unrelated changes.
  const buttons=new Map();
  let subset=null;
  function populate() {
    if (!details.open || list.childElementCount) return;
    if (subset?.length===0) {
      list.append(html("li","empty","No changes for this selection."));
      return;
    }
    for (const index of subset || entries.keys()) {
      const {kind,text}=entries[index];
      const line = html("li",kind);
      const button = html("button","visit-change");
      button.type="button";
      button.value=index;
      buttons.set(index,button);
      button.tabIndex=list.childElementCount ? -1 : 0;
      button.title="Locate in both trees";
      button.setAttribute("aria-label","Locate "+kind+" "+text);
      button.setAttribute("aria-pressed","false");
      button.append(html("span","sign",sign[kind]),html("span","change-text",text));
      line.append(button);
      list.append(line);
    }
  }
  // A single tab stop keeps the trees reachable past thousands of tuples.
  function tabStop(button) {
    const previous=list.querySelector('button[tabindex="0"]');
    if (previous) previous.tabIndex=-1;
    button.tabIndex=0;
  }
  list.onfocusin=event=>{
    if (event.target.matches("button")) tabStop(event.target);
  };
  list.onkeydown=event=>{
    const row=event.target.closest("li");
    if (!row) return;
    const next={ArrowUp:row.previousElementSibling,ArrowDown:row.nextElementSibling,
                Home:list.firstElementChild,End:list.lastElementChild}[event.key];
    if (next===undefined) return;
    event.preventDefault();
    next?.firstElementChild.focus();
  };
  list.onclick=event=>{
    const button=event.target.closest("button");
    if (button) visit(Number(button.value));
  };
  let selected=[], position=0;
  function reveal(center=false) {
    if (!details.open) return;
    populate();
    for (const index of selected) buttons.get(index).setAttribute("aria-pressed","true");
    if (!selected.length) return;
    const row=buttons.get(selected[position]);
    if (selected.length>1) row.setAttribute("aria-current","true");
    tabStop(row);
    // Scroll just the list. Keep focus in the SVG or its edit inspector.
    const area=list.getBoundingClientRect(), rect=row.getBoundingClientRect();
    if (center || rect.top<area.top+1 || rect.bottom>area.bottom-1) {
      list.scrollTop+=rect.top-area.top+(rect.height-area.height)/2;
    }
  }
  function select({selectedRows,position:current,expand,scope,filtered,direction}) {
    buttons.get(selected[position])?.removeAttribute("aria-current");
    for (const index of selected) buttons.get(index)?.setAttribute("aria-pressed","false");
    const next=direction?.indices ?? (filtered ? scope.related : null);
    if (next!==subset) {
      subset=next;
      buttons.clear();
      list.replaceChildren();
      list.scrollTop=0;
    }
    filters.hidden=!scope;
    all.setAttribute("aria-pressed",String(!direction && !filtered));
    related.setAttribute("aria-pressed",String(!direction && filtered));
    if (scope) {
      related.lastChild.textContent=count(scope.related.length);
      related.setAttribute("aria-label","Changes related to "+scope.label+" ("+count(scope.related.length)+")");
      related.title="Show only changes involving "+scope.label+" in both lists";
    }
    const n=subset?.length ?? entries.length;
    const labelForDirection={incoming:"Incoming",outgoing:"Outgoing",loop:"Self-loops"};
    const subject=direction ? labelForDirection[direction.kind]+" · "+direction.atom : filtered ? scope.label : "";
    title.textContent=count(n)+(n===1 ? " change" : " changes")+(subject ? " · "+subject : "");
    list.setAttribute("aria-label",direction ? subject+" changes" :
      filtered ? "Changes related to "+scope.label : "All changes in the displayed frames");
    selected=selectedRows;
    position=current;
    nav.hidden=selected.length<2;
    const label=filtered && selected.length<n ? "Direct " : "Match ";
    status.textContent=nav.hidden ? "" : label+(position+1)+" of "+selected.length;
    details.classList.toggle("ie-matched",!!direction || filtered || selected.length>0);
    if (expand) details.open=true;
    // When starting in a tree or stepping through matches, discard any
    // previous scroll offset so equal-width lists line up on the same row.
    reveal(expand || selected.length>1);
  }
  details.open=!!state.showChanges;
  details.ontoggle=()=>reveal();
  return {details,list,buttons,filters,select};
}

// Only adjust filters that exclude the requested item. A tuple can be
// absent from the other frame even when its directed relation still exists.
export function revealChange(schema,{frame,view},entry) {
  if (!view.source && !view.relation) return false;
  const {atom,field,row}=entry;
  if (row) {
    if (!frame[field].some(t=>t[0]===row[0] && t.at(-1)===row.at(-1))) return false;
    if ((!view.source || view.source===row[0]) && (!view.relation || view.relation===field)) return false;
    if (view.source) view.source=row[0];
    if (view.relation) view.relation=field;
  } else {
    if (view.source===atom || !schema.sigs.some(s=>frame[s.name].includes(atom))) return false;
    const related=fields=>fields.flatMap(f=>frame[f.name]).filter(t=>t.includes(atom));
    const visible=t=>!view.source || t[0]===view.source;
    let rows=related(schema.fields.filter(f=>!view.relation || f.name===view.relation));
    if (rows.some(visible)) return false;
    if (view.relation && !rows.length) {
      view.relation="";
      rows=related(schema.fields);
    }
    // Prefer a single branch for dense instances. Only an isolated atom
    // needs all source and relation filters cleared.
    if (view.source && !rows.some(visible)) view.source=rows[0]?.[0] || "";
  }
  return true;
}

function tuples(schema, frame) {
  const pairs = new Map();
  for (const field of schema.fields) {
    for (const row of frame[field.name]) {
      const from = row[0], to = row.at(-1);
      const key = pairKey(from,to);
      if (!pairs.has(key)) pairs.set(key,{from,to,rows:[]});
      pairs.get(key).rows.push({field:field.name,row});
    }
  }
  return [...pairs.values()].sort((a,b)=>natural(a.from,b.from)||natural(a.to,b.to));
}
function describe(rows,change) {
  // For a changed bundle show a changed row on this side first. The
  // inspector and the comparison list retain the exact tuples.
  const changed = new Map();
  if (change?.kind === "changed") {
    for (const c of change.changes) changed.set(c.row,c.kind);
  }
  return unique(rows.map(r=>r.field)).map(field=>{
    const tuples = rows.filter(r=>r.field===field).map(r=>r.row);
    const row = tuples.find(r=>changed.has(r)) || tuples[0];
    const name = field.split(".").at(-1);
    const mark = changed.has(row) ? sign[changed.get(row)]+" " : "";
    if (row.length===2) return mark+name;
    const middle = row.slice(1,-1).join(" → ");
    const extra = change ? " ("+tuples.length+")" : " +"+(tuples.length-1);
    return name+" · "+mark+middle+(tuples.length>1 ? extra : "");
  }).join(" / ");
}
function graph(schema, frame, ids, pairs, diff, relation) {
  const nodes = new Map();
  for (const atom of ids) {
    const types = schema.sigs.filter(s=>frame[s.name].includes(atom));
    const root = types.find(s=>!s.parents.length);
    const change = diff?.nodes.get(atom);
    const tags = types.map(s=>s.name).filter(t=>t!==atom.split("$")[0] || change?.sets?.has(t));
    if (root?.ordered) tags.push("Rank "+(frame[root.name].indexOf(atom)+1));
    const lines = [];
    for (const tag of tags) {
      const kind = change?.sets?.get(tag);
      const last = lines.at(-1);
      if (kind) lines.push({kind,text:sign[kind]+" "+tag});
      else if (last && !last.kind && last.text.length+tag.length<=17) last.text+=" · "+tag;
      else lines.push({text:tag});
    }
    const name = change ? sign[change.kind]+" "+atom : atom;
    const w = Math.max(86,name.length*8+24,...lines.map(l=>l.text.length*6.8+22));
    const color = schema.sigs.filter(s=>!s.parents.length).indexOf(root)%5;
    nodes.set(atom,{atom,name,change,tags,lines,w,h:34+16*lines.length,color});
  }
  const edges = pairs.map(({from,to,rows})=>{
    const change = diff?.edge(from,to,relation);
    const label = (change ? sign[change.kind]+" " : "") + describe(rows,change);
    const a = nodes.get(from), b = nodes.get(to);
    return {a,b,rows,label,change,w:Math.ceil(label.length*6.75)+14};
  });
  return {nodes:[...nodes.values()], edges};
}

// Only endpoints determine direction. Keep self-loops in a separate bucket
// and keep the original change IDs for list-to-tree navigation.
export function arrowDirection(atom,from,to) {
  if (from===atom) return to===atom ? "loop" : "outgoing";
  if (to===atom) return "incoming";
}

export function directionChanges(entries,views,{atom,kind}) {
  const indices=[];
  entries.forEach(({row,field,kind:action},i)=>{
    if (!row || arrowDirection(atom,row[0],row.at(-1))!==kind) return;
    const {relation}=views[action==="added" ? 1 : 0].view;
    if (!relation || relation===field) indices.push(i);
  });
  return indices;
}

// First determine what each side actually shows. Filtering one diagram
// never adds or removes nodes or tuples in its neighbor.
function project(schema, {frame,view}, diff, direction, retainAtom) {
  const all=tuples(schema,frame);
  const ids=unique(schema.sigs.flatMap(s=>frame[s.name])).sort(natural);
  const sources=unique(all.map(e=>e.from));
  const fields=schema.fields.filter(f=>frame[f.name].length).map(f=>f.name);
  const dense=all.length>14 || ids.length>16;
  if (view.source && !sources.includes(view.source)) delete view.source;
  if (view.relation && !fields.includes(view.relation)) delete view.relation;
  if (dense && sources.length && view.source==null) view.source=sources[0];
  // Looking into an atom must include sources outside the current branch.
  // Leave view.source untouched so clearing the direction restores it.
  const available=view.relation ? all.map(e=>({...e,rows:e.rows.filter(r=>r.field===view.relation)}))
    .filter(e=>e.rows.length) : all;
  const pairs=direction ? available.filter(e=>arrowDirection(direction.atom,e.from,e.to)===direction.kind) :
    view.source ? available.filter(e=>e.from===view.source) : available;
  const rows=pairs.flatMap(e=>e.rows);
  const pinned=[view.source,view.edit?.atom,retainAtom].filter(a=>ids.includes(a));
  const shown=direction ? ids.filter(atom=>atom===direction.atom || pairs.some(e=>e.from===atom || e.to===atom)) :
    view.source || view.relation ? unique([...rows.flatMap(r=>r.row),...pinned]).sort(natural) : ids;
  const total=all.reduce((n,e)=>n+e.rows.length,0);
  const count=(n,total,word)=>(n===total?n:n+" of "+total)+" "+word+(total===1?"":"s");
  const summary=count(shown.length,ids.length,"atom")+" · "+count(rows.length,total,"tuple");
  return {sources,fields,dense,pairs,available,direction,summary,data:graph(schema,frame,shown,pairs,diff,view.relation)};
}

// Route the union once. Only geometry is shared: each SVG keeps its own
// labels, change marks, tuple identities and pointer targets.
export function planDiagrams(schema, views, diff, direction, retainAtom) {
  const scenes=views.map(view=>project(schema,view,diff,direction));
  // If the user changed both relation filters while inspecting a direction,
  // keep the selected atom visible without adding unrelated arrows.
  if (retainAtom && !scenes.some(s=>s.data.nodes.some(n=>n.atom===retainAtom))) {
    views.forEach((view,i)=>{ scenes[i]=project(schema,view,diff,direction,retainAtom); });
  }
  const nodes=new Map(), edges=new Map();
  for (const {data} of scenes) {
    for (const {atom,tags,w,h} of data.nodes) {
      if (nodes.has(atom)) nodes.get(atom).shared=true;
      else nodes.set(atom,{atom,w,h,tags:[],ins:[],outs:[],children:[]});
      const n=nodes.get(atom);
      n.w=Math.max(n.w,w);
      n.h=Math.max(n.h,h);
      n.tags.push(...tags);
    }
    for (const edge of data.edges) {
      const key=pairKey(edge.a.atom,edge.b.atom);
      if (!edges.has(key)) {
        const a=nodes.get(edge.a.atom), b=nodes.get(edge.b.atom);
        const e={a,b,w:edge.w};
        edges.set(key,e);
        a.outs.push(e);
        b.ins.push(e);
      } else {
        const e=edges.get(key);
        e.w=Math.max(e.w,edge.w);
      }
    }
  }
  // Under an incoming filter all sources share one target. Arrange them
  // as a single branch pointing into that atom, with common sources first.
  const arrows=[...edges.values()];
  const box=direction?.kind==="incoming" && arrows.length>1 ?
    branches(arrows.sort((a,b)=>Number(!!b.a.shared)-Number(!!a.a.shared)),[],true) :
    layout({nodes:[...nodes.values()],edges:arrows});
  for (const scene of scenes) {
    scene.box=box;
    for (const node of scene.data.nodes) {
      const n=nodes.get(node.atom);
      Object.assign(node,{x:n.x,y:n.y,w:n.w,h:n.h,root:n.depth===0 || (n.depth==null && n.outs.length>0)});
    }
    for (const edge of scene.data.edges) {
      const {cx,cy,d}=edges.get(pairKey(edge.a.atom,edge.b.atom));
      Object.assign(edge,{cx,cy,d});
    }
  }
  return scenes;
}

function shelf(isolated,width,y) {
  let x = 0, rowHeight = 0;
  for (const n of isolated) {
    if (x && x+n.w+20>Math.max(360,width)) { y+=rowHeight+12; rowHeight=x=0; }
    n.x=x+n.w/2+10;
    n.y=y;
    rowHeight=Math.max(rowHeight,n.h);
    x+=n.w+12;
  }
  return y+rowHeight;
}

// Keep the common endpoint at the top left, with a column of neighbors.
function branches(edges,isolated,incoming=false) {
  const root=incoming ? edges[0].b : edges[0].a;
  const leaf=e=>incoming ? e.a : e.b;
  root.depth=0;
  root.y=16; root.x=root.w/2+10;
  const loop=edges.find(e=>leaf(e)===root);
  const trunk=root.x+Math.max(root.w/2+18,(loop?.w||0)/2+10);
  const gap=Math.max(...edges.map(e=>e.w))+34;
  const right=trunk+gap;
  const wide=right+Math.max(...edges.map(e=>leaf(e).w))+10;
  let y=16;
  for (const e of edges) {
    const b=leaf(e);
    if(b===root) {
      e.cy=root.y+root.h+24;
      e.cx=root.x;
      e.d="M"+(root.x-root.w/2)+" "+(root.y+root.h/2)+" H2 V"+e.cy+" H"+root.x+" V"+(root.y+root.h);
      continue;
    }
    b.x=right+b.w/2; b.y=y;
    e.cx=trunk+gap/2; e.cy=y+b.h/2;
    const x=root.x+root.w/2, mid=root.y+root.h/2;
    e.d=incoming ? "M"+right+" "+e.cy+" H"+trunk+" V"+mid+" H"+x :
      "M"+x+" "+mid+" H"+trunk+" V"+e.cy+" H"+right;
    y+=b.h+14;
  }
  const left=Math.min(-3,...edges.map(e=>e.cx-e.w/2-6));
  const height=shelf(isolated,wide,y)+10;
  const boundary=Math.max(wide,...isolated.map(n=>n.x+n.w/2+8));
  return [left,0,boundary-left,height];
}

// If a dense branch has a few shared children and many one-sided leaves,
// route the common subtree first. Stack the remaining leaves below it on
// one outside track so the two versions are visible together at first.
function extraLeaves(nodes,edges,root,leaves) {
  const extra=new Set(leaves.map(e=>e.b));
  const keep=n=>!extra.has(n) && (n.shared || n.ins.length || n.outs.length);
  root.outs=root.outs.filter(e=>!extra.has(e.b));
  const [left,top,width,height]=layout({
    nodes:nodes.filter(keep),edges:edges.filter(e=>!extra.has(e.b))
  },root);
  const trunk=left-12;
  const gap=Math.max(...leaves.map(e=>e.w))+38;
  let y=height, right=left+width;
  for (const e of leaves) {
    const b=e.b;
    b.x=trunk+gap+b.w/2;
    b.y=y;
    e.cx=trunk+gap/2;
    e.cy=y+b.h/2;
    e.d="M"+root.x+" "+root.y+" V4 H"+trunk+" V"+e.cy+" H"+(trunk+gap);
    right=Math.max(right,trunk+gap+b.w+10);
    y+=b.h+14;
  }
  const isolated=nodes.filter(n=>!n.shared && !n.ins.length && !n.outs.length);
  y=shelf(isolated,right,y);
  right=Math.max(right,...isolated.map(n=>n.x+n.w/2+8));
  return [trunk-8,top,right-trunk+8,y+10];
}

function layout({nodes,edges},preferred) {
  const isolated = nodes.filter(n=>!(n.ins.length+n.outs.length));
  if (edges.length>3 && edges.every(e=>e.a===edges[0].a)) return branches(edges,isolated);
  if (!preferred) {
    for (const root of nodes) {
      if (!root.shared || root.outs.length<6) continue;
      const leaves=root.outs.filter(e=>!e.b.shared && e.b.ins.length===1 && !e.b.outs.length);
      if (leaves.length>=5 && leaves.length<root.outs.length) return extraLeaves(nodes,edges,root,leaves);
    }
  }
  const pool = nodes.filter(n=>n.ins.length+n.outs.length);
  const priority = n=>n.tags.some(t=>["Init","Entry","begin"].includes(t));
  pool.sort((a,b)=>Number(b===preferred)-Number(a===preferred) || Number(b.ins.every(e=>e.a===b))-Number(a.ins.every(e=>e.a===a)) ||
    Number(priority(b))-Number(priority(a)) || b.outs.length-a.outs.length || natural(a.atom,b.atom));
  const roots = [], ranks = [];
  for (const root of pool) {
    if (root.depth!=null) continue;
    root.depth = 0;
    roots.push(root);
    const queue = [root];
    for (const n of queue) {
      const rank = ranks[n.depth] ??= {nodes:[],tracks:0};
      rank.nodes.push(n);
      for (const e of n.outs) {
        if (e.b.depth!=null) continue;
        e.tree = true;
        e.b.depth = n.depth+1;
        e.b.incoming = e;
        n.children.push(e.b);
        queue.push(e.b);
      }
    }
  }
  // Reserve the widest of the atom, the incoming label and its descendants.
  function measure(n) {
    const loop=n.outs.find(e=>e.b===n);
    n.extra=loop ? Math.max(10,loop.w+32-n.w/2) : 0;
    const head = Math.max(n.w+28,(n.incoming?.w||0)+12)+n.extra;
    n.span = Math.max(head,n.children.reduce((v,c)=>v+measure(c),0));
    return n.span;
  }
  function place(n,left) {
    n.x = left+(n.span-n.extra)/2;
    let x = left+(n.span-n.children.reduce((v,c)=>v+c.span,0))/2;
    for (const child of n.children) { place(child,x); x+=child.span; }
  }
  let width = 0;
  for (const n of roots) {measure(n);place(n,width);width+=n.span;}
  // Non-tree links leave via the gaps beside the boxes. Each uses a free
  // horizontal track below its endpoint rank and a separate outside column.
  const lanes = {"-1":0,"1":0};
  for (const e of edges.filter(e=>!e.tree)) {
    const {a,b} = e;
    e.side = a.x+b.x<width?-1:1;
    e.start = ranks[a.depth].tracks++;
    if (a.depth!==b.depth) {
      e.end = ranks[b.depth].tracks++;
      e.lane = ++lanes[e.side];
    }
  }
  let y = 12;
  for (const r of ranks) {
    for (const n of r.nodes) n.y = y;
    y += Math.max(...r.nodes.map(n=>n.h));
    r.track = y+25;
    y += r.tracks*25+74;
  }
  if (ranks.length) y-=66;
  // Disconnected atoms form a compact, naturally ordered shelf.
  y=shelf(isolated,width,y);
  const path = points=>points.map(([x,y],i)=>(i?"L":"M")+x+" "+y).join(" ");
  const ports = new Map();
  function port(n,side) {
    const key = n.atom+":"+side;
    const p = ports.get(key)||0;
    ports.set(key,p+1);
    const dy = [0,-8,8,-4,4,-12,12][p%7];
    return [n.x+side*n.w/2,n.y+n.h/2+dy];
  }
  for (const e of edges) {
    const {a,b,side} = e;
    const ay = a.y+a.h;
    if (e.tree) {
      const bend = b.y-36;
      const mid = (ranks[a.depth].track-25+bend)/2;
      e.d = "M"+a.x+" "+ay+" C"+a.x+" "+mid+" "+b.x+" "+mid+" "+b.x+" "+bend+" V"+b.y;
      e.cx=b.x; e.cy=b.y-24;
    } else {
      const sy = ranks[a.depth].track+25*e.start;
      e.cy=sy;
      if (a===b) {
        const p=port(a,1), end=a.x+16;
        e.cx=end+e.w/2+4;
        const far=Math.max(p[0]+10,e.cx+e.w/2+6);
        e.d=path([p,[far,p[1]],[far,sy],[end,sy],[end,ay]]);
      } else if (a.depth===b.depth) {
        e.cx=(a.x+b.x)/2;
        // Use the bottom ports for siblings so even adjacent boxes have
        // enough space between bends for the relation name.
        e.d=path([[a.x,ay],[a.x,sy],[b.x,sy],[b.x,b.y+b.h]]);
      } else {
        const ty=ranks[b.depth].track+25*e.end;
        const p=port(a,side), q=port(b,side);
        const sx=p[0]+side*10, tx=q[0]+side*10;
        const outer=(side<0?0:width)+side*(e.lane*11+9);
        e.cx=(sx+outer)/2;
        e.d=path([p,[sx,p[1]],[sx,sy],[outer,sy],[outer,ty],[tx,ty],[tx,q[1]],q]);
      }
    }
  }
  const right = Math.max(width+lanes[1]*11+12,...nodes.map(n=>n.x+n.w/2),...edges.map(e=>e.cx+e.w/2));
  const left = Math.min(-lanes[-1]*11-12,...edges.map(e=>e.cx-e.w/2));
  return [left-6,0,right-left+12,y+12];
}

function picture(data,box,interactive) {
  const id = "ie-tip-"+(++serial);
  const chart = svg("svg",{class:"ie-graph",viewBox:box.join(" "),role:"img",
    "aria-label":data.nodes.length+" atoms and "+data.edges.length+" directed connections. Details in sets and relations below."});
  const defs=svg("defs",{});
  if (interactive) {
    // A reciprocal neighbor has one rim split between the two directions.
    const rim=svg("linearGradient",{id:id+"-both"});
    rim.append(svg("stop",{offset:".5","data-direction":"incoming"}),
      svg("stop",{offset:".5","data-direction":"outgoing"}));
    defs.append(rim);
    chart.style.setProperty("--ie-both","url(#"+rim.id+")");
  }
  for (const kind of unique(["plain",...data.edges.map(e=>e.change?.kind || "plain")])) {
    const marker = svg("marker",{id:id+"-"+kind,markerWidth:6,markerHeight:6,refX:5.9,refY:3,orient:"auto"});
    marker.append(svg("path",{class:"ie-"+kind,d:"M0 0L6 3L0 6Z",fill:"var(--diff-line, #476777)"}));
    defs.append(marker);
  }
  chart.append(defs);
  // Keep wide line targets behind all labels, including when a path
  // crosses another arrow's label. The label always wins that click.
  const hits=svg("g",{class:"ie-hits","aria-hidden":"true"});
  if (interactive) chart.append(hits);
  const labels=[];
  for (const [i,e] of data.edges.entries()) {
    const link = svg("g",{class:"ie-edge","data-from":e.a.atom,"data-to":e.b.atom,"data-count":e.rows.length});
    const kind = e.change?.kind || "plain";
    if (e.change) {
      link.dataset.diff=kind;
      link.classList.add("ie-"+kind);
      link.setAttribute("aria-description",e.change.changes.map(c=>c.kind+" "+c.text).join(". "));
    }
    const label = svg("g",{id:id+"-label-"+i,class:"ie-label ie-"+kind});
    label.append(svg("rect",{class:"ie-edge-label",x:e.cx-e.w/2,y:e.cy-10,width:e.w,height:19,rx:5}),
      svg("text",{x:e.cx,y:e.cy+3.5},e.label));
    link.append(svg("title",{},e.rows.map(r=>r.field+" · "+r.row.join(" → ")).join("\n")),
      svg("path",{d:e.d,fill:"none",stroke:"#476777","stroke-width":1.55,"stroke-linejoin":"round","marker-end":"url(#"+id+"-"+kind+")"}),
      label);
    if (interactive) {
      const hit=svg("path",{class:"ie-hit",d:e.d,fill:"none"});
      hit.onclick=()=>link.onclick();
      hits.append(hit);
    }
    labels.push(svg("use",{class:"ie-"+kind,href:"#"+label.id,"aria-hidden":"true","pointer-events":"none"}));
    chart.append(link);
  }
  // Repaint label boxes above crossings without duplicating their text in the DOM.
  chart.append(...labels);
  for (const n of data.nodes) {
    const node=svg("g",{class:"ie-node ie-palette-"+n.color,"data-atom":n.atom,
      "data-root":String(n.root)});
    if (n.change) {
      node.dataset.diff=n.change.kind;
      node.classList.add("ie-"+n.change.kind);
      const description = n.change.kind==="changed" ?
        [...n.change.sets].map(([set,kind])=>kind+" membership in "+set).join(". ") : n.change.kind+" atom";
      node.setAttribute("aria-description",description);
    }
    node.append(svg("rect",{class:"ie-box",x:n.x-n.w/2,y:n.y,width:n.w,height:n.h,rx:9}),
      svg("text",{x:n.x,y:n.y+21},n.name));
    n.lines.forEach(({text,kind},i)=>node.append(svg("text",{
      class:kind ? "ie-tags ie-"+kind : "ie-tags",x:n.x,y:n.y+37+i*16
    },text)));
    chart.append(node);
  }
  return chart;
}

export function diagram(schema,frame,state,actions,wide,{scene,diff,camera,refresh,links,visit}) {
  const {data,box,sources,fields,dense,pairs}=scene;
  const figure=html("figure","diagram");
  const head=html("div","head");
  const summary=html("span","note",scene.summary);
  const canvas=html("div","canvas");
  canvas.tabIndex=0;
  canvas.setAttribute("role","region");
  canvas.setAttribute("aria-label","Instance diagram");
  const tools=html("div","wrap");
  const controls=html("div","wrap");
  head.append(summary,tools);
  figure.append(head,controls,canvas);
  const side=actions ? 1 : 0;
  const changes=diff?.entries.length ? differences(diff,state,visit,links,side) : null;
  if (diff) {
    if (diff.context) canvas.before(html("span","note ie-frame-diff",diff.context));
    links.setList(side,changes);
    if (changes) canvas.before(changes.details);
    else canvas.before(html("span","note ie-match",schema.temporal ? "No changes in the displayed frames" : "No changes"));
  }
  const bind = actions && diagramEditor({figure, canvas, schema, frame, state, actions, html, links});
  if (diff && !actions) {
    const gesture=matchMedia("(any-pointer: coarse)").matches ?
      "Hold to preview · Tap to compare · Drag to pan" : "Hover or select to compare · Drag to pan";
    const linked=html("div","linked",gesture);
    canvas.before(linked);
  }
  if (links && diff) {
    const footer=html("div","comparison");
    const selection=html("span","selection");
    selection.setAttribute("role","status");
    const peer=html("button","peer",actions ? "↑ Original" : "Your edit ↓");
    peer.type="button";
    footer.append(selection,peer);
    canvas.after(footer);
  }
  function filter(key,options,title) {
    const control=html("select",key);
    control.setAttribute("aria-label","Filter diagram by "+key);
    control.add(new Option(title,""));
    for (const option of options) control.add(new Option(option,option));
    const suspended=key==="source" && scene.direction;
    control.value=suspended ? "" : state[key] || "";
    if (suspended) {
      control.disabled=true;
      control.title="Clear the direction filter to return to the selected source";
    }
    control.onchange=()=>{
      links?.beforeFilter(state.edit);
      state[key]=control.value;
      state.edit=null;
      refresh(null,scene.direction?.atom || state.source || null,scene.direction);
    };
    controls.append(control);
  }
  if (dense || state.source) filter("source",sources,"All sources");
  if (fields.length>1 || state.relation) filter("relation",fields,"All relations");
  if (data.nodes.length>=6) {
    const finder=html("select","find");
    finder.setAttribute("aria-label","Find a visible atom at 100% zoom");
    finder.add(new Option("Find atom…",""));
    finder.options[0].disabled=true;
    for (const {atom} of data.nodes) finder.add(new Option(atom,atom));
    finder.onchange=()=>{
      camera.zoom(canvas,1,finder.value);
      links?.find(finder.value,side);
      finder.selectedIndex=0;
      canvas.scrollIntoView({block:"nearest",inline:"nearest"});
      canvas.focus({preventScroll:true});
    };
    controls.append(finder);
  }
  if (changes) controls.append(changes.filters);
  for (const [key,text,title,ratio] of [
    ["zoom-out","−","Zoom out",.8],["actual","100%","Reset zoom to 100%",1],
    ["zoom-in","+","Zoom in",1.25],["fit","Fit","Fit the entire diagram",0]
  ]) {
    const b=html("button",key,text);
    b.type="button"; b.title=title; b.setAttribute("aria-label",title);
    b.onclick=()=>camera.zoom(canvas,ratio);
    tools.append(b);
  }
  const expand=html("button","expand","Expand ↗");
  expand.type="button";
  expand.setAttribute("aria-haspopup","dialog");
  function expanded(popup) {
    const close=html("button","close","Close");
    close.type="button";
    close.onclick=()=>popup.close();
    expand.replaceWith(close);
    popup.onclose=()=>{
      popup.replaceWith(figure);
      close.replaceWith(expand);
      camera.reflow();
      expand.focus({preventScroll:true});
    };
    return close;
  }
  expand.onclick=()=>{
    const popup=html("dialog","wide");
    popup.setAttribute("aria-label","Expanded instance diagram");
    figure.after(popup);
    popup.append(figure);
    const close=expanded(popup);
    popup.showModal();
    close.focus();
    camera.reflow();
  };
  tools.append(expand);
  if (wide) expanded(wide);
  const chart=picture(data,box,links || actions);
  if (scene.direction) chart.classList.add("ie-directional");
  canvas.append(chart);
  if (!data.nodes.length) {
    // Retain the common scroll area without inventing a node.
    canvas.append(html("span","empty",scene.direction ? scene.direction.atom+" is absent in this frame" : "No atoms in this frame"));
    if (!diff) for (const b of tools.children) if (!b.classList.contains("ie-close")) b.hidden=true;
    bind?.(chart,[]);
    return figure;
  }
  bind?.(chart,pairs);
  const empty=schema.sigs.filter(s=>!frame[s.name].length).map(s=>s.name);
  if (empty.length) figure.append(html("figcaption","note","Empty sets · "+empty.join(", ")));
  return figure;
}
