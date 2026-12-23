import {bindTouchPreview} from "./touch-preview.js";

// One camera per comparison (or per standalone question). Store the center
// in SVG coordinates so the same point survives a resize or a wider dialog.
export function diagramView() {
  let panes = [], scale = 0, fit = false, center, pending;
  let referenceOrigin;
  const applied = new WeakMap();
  const wide = pane => pane.canvas.closest("dialog[open]");

  function size() {
    for (const {chart} of panes) {
      if (!chart) continue;
      const {width,height} = chart.viewBox.baseVal;
      // A fit is an overview. Limit both dimensions, also when moving
      // into or out of the expanded dialog, without measuring scrollbars.
      chart.style.width = scale ? width*scale+"px" :
        "min(100%, "+width+"px, calc(var(--ie-limit) * "+width/height+"))";
      // A tall filtered branch can use the full width of a narrow pane
      // without cutting off the last characters of its neighbors.
      const minimum=chart.classList.contains("ie-directional") ?
        "clamp("+width*.66+"px, 100%, "+width*.74+"px)" : width*.74+"px";
      chart.style.minWidth = scale || fit ? "0" : minimum;
      chart.closest(".ie-diagram").querySelector(".ie-fit").setAttribute("aria-pressed",String(fit));
    }
  }

  function readout() {
    for (const {chart,canvas} of panes) {
      if (!chart || !canvas.clientWidth) continue;
      const percent = Math.round(100*chart.getBoundingClientRect().width/chart.viewBox.baseVal.width);
      const button = canvas.closest(".ie-diagram").querySelector(".ie-actual");
      const label = percent ? percent+"%" : "<1%";
      if (button.textContent!==label) button.textContent=label;
      button.title = "Zoom "+label+" · Reset to 100%";
    }
  }

  function move(pane, left, top) {
    const c = pane.canvas;
    c.scrollTo(left,top);
    applied.set(c,[c.scrollLeft,c.scrollTop]);
  }

  function remember({canvas,chart}) {
    if (!chart || !canvas.clientWidth) return;
    const c = canvas.getBoundingClientRect(), g = chart.getBoundingClientRect();
    const box = chart.viewBox.baseVal;
    center = [box.x + (c.left+canvas.clientWidth/2-g.left)*box.width/g.width,
              box.y + (c.top+canvas.clientHeight/2-g.top)*box.height/g.height];
  }

  function restore(except) {
    if (!center) return;
    for (const pane of panes) {
      const {canvas,chart} = pane;
      if (pane===except || !chart || !canvas.clientWidth) continue;
      const c = canvas.getBoundingClientRect(), g = chart.getBoundingClientRect();
      const box = chart.viewBox.baseVal;
      move(pane,canvas.scrollLeft+g.left-c.left+(center[0]-box.x)*g.width/box.width-canvas.clientWidth/2,
                canvas.scrollTop+g.top-c.top+(center[1]-box.y)*g.height/box.height-canvas.clientHeight/2);
    }
  }

  function pan(pane) {
    remember(pane);
    restore(pane);
  }

  function midpoint(element) {
    const rect=element.querySelector(".ie-box,.ie-edge-label");
    return [rect.x.baseVal.value+rect.width.baseVal.value/2,
            rect.y.baseVal.value+rect.height.baseVal.value/2];
  }

  // Anchor in diagram coordinates even if a saved dialogue opens on a
  // different step and its editor has no screen rectangle yet.
  function anchor(focus, chart) {
    const graphs = panes.map(p=>p.chart).filter(Boolean);
    const selected = chart?.querySelector("g.ie-linked-selected");
    const nodes = graphs.flatMap(g=>[...g.querySelectorAll(".ie-node")]);
    const target = selected || nodes.find(n=>n.dataset.atom===focus);
    const root = target || chart?.querySelector('.ie-node[data-root="true"]') ||
      nodes.find(n=>n.dataset.root==="true") || nodes[0];
    if (!root) return;
    center=midpoint(root);
    if (!target) center[1]=0;
  }

  function zoom(canvas, ratio, atom) {
    const pane = panes.find(p=>p.canvas===canvas);
    if (!pane?.chart) return;
    if (atom!==undefined) anchor(atom);
    else if (ratio===1 || fit) anchor(undefined,pane.chart);
    else remember(pane);
    const current = pane.chart.getBoundingClientRect().width/pane.chart.viewBox.baseVal.width;
    unpad();
    fit = !ratio;
    if (ratio===1) scale=1;
    else scale=ratio ? Math.min(4,Math.max(.001,current*ratio)) : 0;
    size();
    readout();
    restore();
  }

  function unpad() {
    for (const {canvas} of panes) {
      canvas.classList.remove("ie-locating");
      canvas.style.removeProperty("--ie-focus-height");
    }
  }

  function locate(element) {
    clearReference();
    center=midpoint(element);
    const box=element.ownerSVGElement.viewBox.baseVal;
    const y=center[1]-box.y;
    // Leave enough scroll room to center even a root or an outside lane.
    // Small trees get only the height needed to keep their siblings visible.
    fit=false;
    scale=1;
    size();
    for (const {canvas} of panes) {
      canvas.style.setProperty("--ie-focus-height",2*Math.max(y,box.height-y)+"px");
      canvas.classList.add("ie-locating");
    }
    reflow();
  }

  function clearReference() {
    if (!referenceOrigin) return;
    referenceOrigin.removeAttribute("aria-current");
    referenceOrigin=null;
    for (const {canvas} of panes) canvas.parentElement?.querySelector(".ie-return-note")?.remove();
  }

  function showReference(target,origin,label) {
    locate(target);
    referenceOrigin=origin;
    origin.setAttribute("aria-current","true");
    for (const {canvas} of panes) {
      const back=document.createElement("button");
      back.className="ie-return-note";
      back.type="button";
      back.textContent="↑ Explanation";
      back.onclick=()=>{
        origin.focus({preventScroll:true});
        origin.scrollIntoView({block:"center",inline:"nearest"});
      };
      const footer=canvas.parentElement.querySelector(".ie-comparison");
      if (footer) footer.append(back);
      else {
        back.textContent+=" · "+label;
        canvas.after(back);
      }
    }
    const canvas=target.closest(".ie-canvas");
    canvas.focus({preventScroll:true});
    requestAnimationFrame(()=>{
      if (!canvas.isConnected || referenceOrigin!==origin) return;
      reflow();
      canvas.scrollIntoView({block:"center",inline:"nearest"});
    });
    return ()=>{ if (referenceOrigin===origin) clearReference(); };
  }

  function endLocate() {
    clearReference();
    if (!panes[0]?.canvas.classList.contains("ie-locating")) return;
    unpad();
    reflow();
  }

  // Keep the desktop rows level even if just one timeline, filter bar or
  // list of changes wraps. Stacked cards have no shared vertical baseline.
  function alignPair(a,b,enabled,edge="top") {
    const left = a.getBoundingClientRect(), right = b.getBoundingClientRect();
    const offset = enabled && left.right<=right.left ?
      (right[edge]-(parseFloat(b.style.marginTop)||0))-(left[edge]-(parseFloat(a.style.marginTop)||0)) : 0;
    a.style.marginTop = Math.max(0,offset)+"px";
    b.style.marginTop = Math.max(0,-offset)+"px";
  }

  function align() {
    if (panes.length !== 2) return;
    const [a,b]=panes, paired=!panes.some(wide);
    // Filters can take an extra line on one side. Align the filter bars
    // and open lists before measuring the trees below them.
    if (a.filters && b.filters) {
      alignPair(a.filters.parentElement,b.filters.parentElement,paired && !a.filters.hidden,"bottom");
    }
    if (a.details && b.details) alignPair(a.details,b.details,paired && a.details.open && b.details.open);
    alignPair(a.canvas,b.canvas,paired);
  }

  function reflow() {
    align();
    for (const pane of panes) {
      if (!wide(pane)) continue;
      const {canvas}=pane;
      // Wrapped filters and legends take more room on phones. Fit the
      // overview inside the dialog itself, including these controls.
      const space=canvas.closest(".ie-diagram").offsetHeight-canvas.offsetHeight;
      canvas.style.setProperty("--ie-toolbar-height",space+2+"px");
    }
    readout();
    restore();
  }

  const observer = new ResizeObserver(() => {
    if (!panes[0]?.canvas.isConnected) return observer.disconnect();
    cancelAnimationFrame(pending);
    pending = requestAnimationFrame(reflow);
  });

  function listen(pane) {
    const {canvas,chart} = pane;
    observer.observe(canvas.closest(".ie-instance"));
    observer.observe(canvas.closest(".ie-diagram"));
    observer.observe(canvas);
    canvas.onscroll = () => {
      if (!canvas.isConnected || !canvas.clientWidth) return;
      const last = applied.get(canvas);
      if (last && canvas.scrollLeft===last[0] && canvas.scrollTop===last[1]) return;
      pan(pane);
    };
    // Native scrolling covers the wheel, keyboard, trackpad and touch. Mouse
    // drags on empty space pan without intercepting node-to-node drawing.
    let dragged = false;
    canvas.addEventListener("click",event=>{
      // The click after pointerup would otherwise dismiss an open editor.
      if (dragged && event.detail) event.stopImmediatePropagation();
    },true);
    canvas.onpointerdown = event => {
      dragged = false;
      if (!event.isPrimary || event.button!==0 || event.pointerType==="touch" ||
          (event.target!==canvas && event.target!==chart)) return;
      if (canvas.scrollWidth<=canvas.clientWidth && canvas.scrollHeight<=canvas.clientHeight) return;
      const {pointerId,clientX,clientY} = event;
      const x = canvas.scrollLeft, y = canvas.scrollTop;
      canvas.setPointerCapture(pointerId);
      canvas.onpointermove = e => {
        if (e.pointerId!==pointerId) return;
        if (!dragged && Math.hypot(e.clientX-clientX,e.clientY-clientY)<3) return;
        dragged = true;
        canvas.classList.add("ie-panning");
        move(pane,x+clientX-e.clientX,y+clientY-e.clientY);
        pan(pane);
      };
      canvas.onlostpointercapture = () => {
        canvas.onpointermove = null;
        canvas.classList.remove("ie-panning");
      };
    };
  }

  function mount(figures, focus) {
    clearReference();
    observer.disconnect();
    cancelAnimationFrame(pending);
    panes = figures.map(f=>({
      canvas:f.querySelector(".ie-canvas"), chart:f.querySelector(".ie-graph"),
      details:f.querySelector(".ie-diff-details"), filters:f.querySelector(".ie-change-filters")
    }));
    for (const pane of panes) listen(pane);
    size();
    readout();
    align();
    if (!center || focus!==undefined) anchor(focus);
    restore();
  }

  return {mount, zoom, reflow, locate, endLocate, showReference};
}

const arrowKey = row=>JSON.stringify([row[0],row.at(-1)]);

// A drawn arrow represents a directed pair, even when it bundles several
// tuples. Middle arguments label the arrow but are not its endpoints.
export function indexNeighbors(pairs) {
  const index=new Map();
  function connect(atom,other,i,direction) {
    if (!index.has(atom)) index.set(atom,{
      edges:new Map(), nodes:new Map(), incoming:0, outgoing:0, loop:0
    });
    const group=index.get(atom);
    group.edges.set(i,direction);
    group[direction]++;
    if (atom!==other) group.nodes.set(other,group.nodes.has(other) ? "both" : direction);
  }
  pairs.forEach(({from,to},i)=>{
    if (from===to) connect(from,to,i,"loop");
    else {
      connect(from,to,i,"outgoing");
      connect(to,from,i,"incoming");
    }
  });
  return index;
}

// Each tree has its own visible pairs. Never project a removed connection
// onto the edited tree, or infer connections hidden by a filter.
function neighborView(chart,pairs,{nodes,edges,hits,overlays}) {
  const index=indexNeighbors(pairs);
  const marked=[];
  function highlight(element,direction) {
    element.dataset.neighbor=direction;
    marked.push(element);
  }
  return atom=>{
    for (const element of marked) delete element.dataset.neighbor;
    marked.length=0;
    const group=index.get(atom);
    chart.classList.toggle("ie-has-neighbors",!!group);
    if (!group) return;
    for (const [other,direction] of group.nodes) highlight(nodes.get(other),direction);
    for (const [i,direction] of group.edges) {
      // Use the wide hit path as a highlight behind the signed line.
      for (const el of [hits[i],edges[i],overlays[i]]) highlight(el,direction);
    }
    return group;
  };
}

function describeNeighbors(caption,atom,visible,available,active,choose) {
  if (!available && !active) {
    caption.append(" · No visible edges");
    return;
  }
  const counts=document.createElement("span");
  counts.className="ie-directions";
  counts.setAttribute("role","group");
  counts.setAttribute("aria-label","Filter both diagrams and changes for "+atom);
  for (const [key,label,name] of [["incoming","in","Incoming"],["outgoing","out","Outgoing"],["loop","loop","Self-loop"]]) {
    const total=available?.[key] || 0, pressed=key===active;
    if (!total && !pressed) continue;
    const shown=active ? total : visible?.[key] || 0;
    const tag=document.createElement("button");
    tag.type="button";
    tag.dataset.direction=key;
    tag.textContent=(shown===total ? total : shown+"/"+total)+" "+label;
    const title=name+" arrows for "+atom+" ("+(shown===total ? total : shown+" of "+total+" visible")+")";
    tag.setAttribute("aria-label",title);
    tag.setAttribute("aria-pressed",String(pressed));
    tag.title=title+" · "+(pressed ? "Clear direction filter" : "Filter both trees and changes across all sources");
    tag.onclick=()=>choose(key);
    if (counts.childElementCount) counts.append(" ");
    counts.append(tag);
  }
  caption.after(counts);
}

// Keep the original change indices in display order. An atom can also be
// a middle argument, or occur more than once in a single changed tuple.
export function indexChanges(entries) {
  const byAtom=new Map(), byArrow=new Map();
  function add(map,key,index) {
    if (!map.has(key)) map.set(key,[]);
    map.get(key).push(index);
  }
  entries.forEach(({atom,row},index)=>{
    if (!row) return add(byAtom,atom,index);
    add(byArrow,arrowKey(row),index);
    for (const member of new Set(row)) add(byAtom,member,index);
  });
  return ({key,fields})=>{
    if (fields) {
      const direct=(byArrow.get(key) || []).filter(i=>fields.has(entries[i].field));
      return {label:JSON.parse(key).join(" → "),direct,related:direct};
    }
    const related=byAtom.get(key) || [];
    return {label:key,direct:related.filter(i=>entries[i].atom===key),related};
  };
}

// A pair links visible projections only. An arrow can represent several
// fields and several middle atoms, even when its endpoints do not change.
export function diagramHighlights(camera,refocus,selection,hover) {
  const groups = new Map();
  const lists = [], neighbors = [], available = [];
  let lookup, scope, direction, filtered=false;
  let pinned, dismiss, captions, missing, selectedRows=[], position=0;
  const marks = {hover:[], selected:[], focus:[]};

  function identity(item) {
    if (item?.kind==="atom") return {key:item.atom};
    if (item?.kind!=="edge") return null;
    const row = item.rows[0].row;
    return {key:arrowKey(row),fields:new Set(item.rows.map(r=>r.field))};
  }

  function matches(item) {
    return groups.get(item?.key)?.filter(g=>{
      // A prose reference names one complete tuple. An arrow between
      // the same endpoints may show a different middle value on its peer.
      if (item?.exact) {
        const {relation,row}=item.exact;
        return g.rows.some(r=>r.field===relation && r.row.length===row.length &&
          r.row.every((value,i)=>value===row[i]));
      }
      return !item.fields || [...g.fields].some(f=>item.fields.has(f));
    }) || [];
  }

  function renderRows(expand) {
    for (const view of lists) view?.select({selectedRows,position,expand,scope,filtered,direction});
  }

  function showRows(item,expand) {
    // Inspecting a row within a filtered list should leave its siblings
    // available. Only another tree selection changes the filter target.
    if (direction) {
      scope=lookup({key:direction.atom});
      selectedRows=item?.entry ? [item.changeIndex] : item?.fields ?
        lookup(item).direct.filter(i=>direction.indices.includes(i)) : [];
    } else {
      if (!item?.entry || !filtered) scope=item && lookup(item);
      if (!scope) filtered=false;
      selectedRows=item?.entry ? [item.changeIndex] : scope?.direct || [];
    }
    position=0;
    renderRows(expand && (!!direction || filtered || selectedRows.length>0));
  }

  // Direction applies to the pair. Keep the original atom as the anchor
  // even while inspecting one of the filtered arrows or change rows.
  function chooseDirection(atom,kind,side,focusSelector) {
    const source=direction?.side ?? groups.get(atom)[0].side;
    const next=direction?.kind===kind ? null : {atom,kind,side:source};
    if (marks.selected.some(g=>g.fields)) dismiss?.();
    pinned={key:atom,side:source,allowPeer:true};
    refocus(atom,next);
    renderRows(true);
    camera.reflow();
    const figure=captions[side].closest(".ie-diagram");
    const control=figure.querySelector(focusSelector || '.ie-directions [data-direction="'+kind+'"]') ||
      figure.querySelector(".ie-canvas");
    control.focus({preventScroll:true});
    requestAnimationFrame(()=>{
      if (!control.isConnected) return;
      camera.reflow();
      const region=figure.querySelector(".ie-change-filters") || figure.querySelector(".ie-canvas");
      region.scrollIntoView({block:"nearest",inline:"nearest"});
      control.scrollIntoView({block:"nearest",inline:"nearest"});
    });
  }

  function filter(relatedOnly,side) {
    filtered=relatedOnly;
    if (direction) return chooseDirection(direction.atom,direction.kind,side,
      relatedOnly ? ".ie-related-changes" : ".ie-all-changes");
    renderRows(true);
    camera.reflow();
    revealSelection(side);
  }

  function step(direction) {
    position=(position+direction+selectedRows.length)%selectedRows.length;
    renderRows(false);
  }

  // Expanding the lists adds height above the trees. Once the editor has
  // opened, keep the chosen item and the current match on screen together.
  function revealSelection(side) {
    const {list,filters}=lists[side];
    const group=marks.selected.find(g=>g.side===side);
    if (!group) return;
    requestAnimationFrame(()=>{
      if (!list.isConnected || !marks.selected.includes(group)) return;
      camera.reflow();
      const target=group.element.querySelector(".ie-box,.ie-edge-label");
      target.scrollIntoView({block:"nearest",inline:"nearest"});
      if (list.parentElement.open) list.scrollIntoView({block:"nearest",inline:"nearest"});
      // A short phone can fit the selected item and the filter, but not
      // necessarily the entire inspector. Keep keyboard focus visible.
      const focus=group.element.closest(".ie-diagram").querySelector(".ie-inspector :focus-visible");
      const bottom=(focus || target).getBoundingClientRect().bottom;
      const header=parseFloat(getComputedStyle(filters).scrollMarginTop);
      if (bottom-filters.getBoundingClientRect().top <= innerHeight-header) {
        filters.scrollIntoView({block:"nearest",inline:"nearest"});
      }
      const counts=captions[side].parentElement.querySelector(".ie-directions");
      if (counts && !focus && counts.getBoundingClientRect().bottom-target.getBoundingClientRect().top < innerHeight-header) {
        counts.scrollIntoView({block:"nearest",inline:"nearest"});
      }
    });
  }

  function mark(mode, item, expand=false) {
    const active = matches(item);
    for (const group of new Set([...marks[mode],...active])) {
      const {element,overlay} = group;
      const enabled = active.includes(group);
      const cls = "ie-linked-"+mode;
      element.classList.toggle(cls,enabled);
      // Labels are repainted in a <use> layer above crossing paths.
      overlay?.classList.toggle(cls,enabled);
      if (mode==="selected") {
        const attr = element.getAttribute("role")==="option" ? "aria-selected" : "aria-pressed";
        element.setAttribute(attr,String(enabled));
      }
    }
    marks[mode] = active;
    if (mode==="selected") {
      selection(null);
      if (!item?.entry) camera.endLocate();
      missing?.remove();
      missing=null;
      if (!captions.length) return; // Read-only question, no comparison or changes.
      showRows(item,expand);
      if (expand && item && !item.reference && lists[item.side ?? 1]) revealSelection(item.side ?? 1);
      for (const [side,caption] of captions.entries()) {
        caption.parentElement.querySelector(".ie-directions")?.remove();
        const local=active.find(group=>group.side===side);
        const atom=local && !item.fields ? item.key : undefined;
        const anchor=direction?.atom || atom;
        const group=neighbors[side](anchor);
        caption.textContent = !active.length ? "" : (local || active[0]).name+
          (active.length===1 && !atom ? " · No visible match" : "");
        if (item?.entry || item?.reference) {
          const {kind,text}=item.entry || item.reference;
          const sign=kind ? (kind==="added" ? "+ " : "− ") : "";
          caption.textContent=local ? sign+text :
            (side ? "Absent in your edit" : "Absent in original")+" · "+text;
          // The same directed relation can survive an edit with different
          // middle arguments. Only name a tuple that exists on this side.
          if (local && item.reference?.row) {
            const {field,row}=item.reference;
            const rows=local.rows.filter(r=>r.field===field);
            if (!rows.some(r=>r.row.every((a,i)=>a===row[i]))) {
              caption.textContent="Different values · "+field+" · "+rows[0].row.join(" → ")+
                (rows.length>1 ? " (+"+(rows.length-1)+")" : "");
            }
          }
          // Leave an empty locator in an unused slot without inventing
          // an atom, an edge, or a second interactive editing target.
          if (!local && active.length && !groups.get(item.key).some(g=>g.side===side)) {
            missing=active[0].element.querySelector(".ie-box,.ie-edge-label").cloneNode(false);
            missing.setAttribute("class","ie-missing");
            missing.setAttribute("aria-hidden","true");
            caption.closest(".ie-diagram").querySelector(".ie-graph").append(missing);
          }
        }
        if (anchor) describeNeighbors(caption,anchor,group,available[side]?.get(anchor) || group,
          direction?.kind,key=>chooseDirection(anchor,key,side));
        caption.title=caption.textContent;
      }
    }
  }

  // Only explicit diagram selections can send the reader to the prose.
  // A forwarded explanation link, redraw, hover or focus must never bounce.
  function selected(side) {
    const group=marks.selected.find(g=>g.side===side);
    if (!group) return;
    const {element,rows}=group;
    const figure=element.closest(".ie-diagram");
    const expanded=figure.closest("dialog[open]");
    // Returning to an edit should preserve its inspector, zoom and source
    // side. Following the prose link would redraw and dismiss the edit.
    function back(reset=false) {
      if (!element.isConnected) return;
      if (expanded) figure.querySelector(".ie-expand")?.click();
      if (reset) clear();
      const editor=figure.querySelector(".ie-inspector:not([hidden])");
      const focus=editor?.querySelector("select:enabled, button:enabled") || element;
      focus.focus({preventScroll:true});
      element.querySelector(".ie-box,.ie-edge-label").scrollIntoView({block:"nearest",inline:"nearest"});
      figure.querySelector(".ie-canvas").scrollIntoView({block:"center",inline:"nearest"});
      if (editor) focus.scrollIntoView({block:"nearest",inline:"nearest"});
    }
    selection({side,atom:element.dataset.atom,rows,expanded,back});
  }

  function edit(item) {
    pinned = null;
    const id=identity(item);
    if (direction && !id?.fields && id?.key!==direction.atom) {
      refocus(id?.key,null,!!id);
      if (item) {
        const inspector=captions[1].closest(".ie-diagram").querySelector(".ie-inspector");
        inspector.scrollIntoView({block:"nearest"});
        inspector.querySelector("select:enabled, button:enabled")?.focus({preventScroll:true});
        selected(1);
      }
      return true;
    }
    mark("selected",id,true);
    if (id) selected(1);
  }

  function pin(id, side) {
    dismiss?.();
    pinned={...id,side};
    if (direction && !id.fields && id.key!==direction.atom) {
      refocus(id.key,null,true);
      const node=marks.selected.find(g=>g.side===side)?.element;
      node?.focus({preventScroll:true});
      if (lists[side]) revealSelection(side);
      selected(side);
      return;
    }
    mark("selected",pinned,!id.entry);
    if (!id.entry && !id.reference) selected(side);
  }

  function change(entry,changeIndex,side,redraw) {
    // Revealing a row can redraw both trees to change the visible source
    // or close an inspector. The displayed frames and indices stay intact.
    const anchor=filtered && scope;
    redraw?.();
    if (anchor) { scope=anchor; filtered=true; }
    const id=entry.row ? identity({kind:"edge",rows:[entry]}) : {key:entry.atom};
    pin({...id,entry,changeIndex},entry.kind==="added" ? 1 : 0);
    camera.locate(marks.selected[0].element);
    // A filter change can replace the list. Keep keyboard navigation on
    // the chosen row while bringing the diagram into view on small screens.
    const {list,buttons}=lists[side];
    const button=buttons.get(changeIndex);
    button.focus({preventScroll:true});
    button.scrollIntoView({block:"nearest",inline:"nearest"});
    list.closest(".ie-diagram").querySelector(".ie-canvas").scrollIntoView({block:"nearest",inline:"nearest"});
  }

  function clear() {
    dismiss?.();
    edit(null);
    mark("focus",null);
  }

  function mount(figures, scenes, editState, reset, entries) {
    hover(null);
    groups.clear();
    direction=scenes[0].direction;
    lookup=indexChanges(entries);
    if (reset || !entries.length) filtered=false;
    for (const mode in marks) marks[mode]=[];
    if (reset || editState || pinned?.entry) pinned=null;
    if (direction && !editState) pinned={key:direction.atom,side:direction.side};
    const paired=figures.length===2;
    captions=paired ? figures.map(figure=>figure.querySelector(".ie-selection")) : [];
    figures.forEach((figure,side)=>{
      const canvas = figure.querySelector(".ie-canvas");
      const chart = canvas.querySelector(".ie-graph");
      if (paired) figure.querySelector(".ie-peer").onclick=()=>{
        const peer = figures[1-side].querySelector(".ie-canvas");
        const selection = peer.querySelector("g.ie-linked-selected");
        const target = selection?.querySelector(".ie-edge-label") || selection || peer;
        target.scrollIntoView({block:"nearest",inline:"nearest"});
        peer.scrollIntoView({block:"center",inline:"nearest"});
        peer.focus({preventScroll:true});
      };
      const options = [];
      const hits = chart.querySelectorAll(".ie-hit");
      const overlays = chart.querySelectorAll("use");
      if (!side) {
        chart.setAttribute("role","listbox");
        chart.setAttribute("aria-label",paired ? "Original atoms and connections. Select to highlight in both trees." :
          "Example atoms and connections. Select to find mentions in the explanation.");
      }

      function watch(element, item, name, hit, overlay) {
        const id = identity(item);
        if (!groups.has(id.key)) groups.set(id.key,[]);
        groups.get(id.key).push({element,overlay,fields:id.fields,side,name,rows:item.rows});
        function enter(event) {
          hover({side,atom:item.atom,rows:item.rows,element,event});
          mark("hover",id);
        }
        function leave() {
          hover(null);
          mark("hover",null);
        }
        for (const target of hit ? [element,hit] : [element]) {
          target.onpointerenter = e=>{
            if (e.pointerType!=="touch" && !e.buttons) enter(e);
          };
          target.onpointerleave=target.onpointercancel=e=>{
            if (e.pointerType!=="touch") leave();
          };
          target.addEventListener("pointerdown",leave);
          bindTouchPreview(target,enter,leave);
        }
        element.addEventListener("focus",()=>{
          if (element.matches(":focus-visible")) mark("focus",id);
        });
        element.addEventListener("blur",()=>mark("focus",null));
        if (side) {
          element.setAttribute("aria-pressed","false");
          return;
        }

        // Originals and standalone examples have no editor callback.
        element.setAttribute("role","option");
        element.setAttribute("aria-label",(paired ? "Compare " : "Select ")+name);
        element.setAttribute("aria-selected","false");
        element.setAttribute("tabindex",options.length ? "-1" : "0");
        const index = options.push(element)-1;
        element.addEventListener("focus",()=>{
          for (const option of options) option.setAttribute("tabindex",option===element?"0":"-1");
        });
        element.onclick = ()=>{
          element.focus({preventScroll:true});
          pin(id,side);
        };
        element.onkeydown = event=>{
          const next = {ArrowLeft:index-1,ArrowUp:index-1,ArrowDown:index+1,ArrowRight:index+1,
                        Home:0,End:options.length-1}[event.key];
          if (next!==undefined) {
            event.preventDefault();
            options[next]?.focus();
          } else if (event.key==="Enter" || event.key===" ") {
            event.preventDefault();
            if (!event.repeat) element.onclick();
          }
        };
      }

      const nodes=new Map();
      chart.querySelectorAll(".ie-node").forEach(node=>{
        const {atom}=node.dataset;
        nodes.set(atom,node);
        watch(node,{kind:"atom",atom},atom);
      });
      const edges=chart.querySelectorAll(".ie-edge");
      if (paired) {
        neighbors[side]=neighborView(chart,scenes[side].pairs,{nodes,edges,hits,overlays});
        available[side]=scenes[side].pairs===scenes[side].available ? null : indexNeighbors(scenes[side].available);
      }
      edges.forEach((edge,i)=>{
        const {from,to,rows}=scenes[side].pairs[i];
        const fields=[...new Set(rows.map(r=>r.field))].join(", ");
        watch(edge,{kind:"edge",rows},from+" → "+to+" · "+fields,hits[i],overlays[i]);
      });
      if (!side) canvas.addEventListener("click",e=>{
        if (e.target===canvas || e.target===chart) clear();
      });
      if (direction) figure.addEventListener("keydown",e=>{
        if (e.key!=="Escape") return;
        e.preventDefault();
        e.stopPropagation();
        chooseDirection(direction.atom,direction.kind,side);
      },true);
      figure.addEventListener("keydown",e=>{
        if (e.key!=="Escape" || e.defaultPrevented || !marks.selected.length) return;
        e.preventDefault();
        clear();
        canvas.focus({preventScroll:true});
      });
    });
    // A filter may hide the selection in its source pane, or narrow a
    // bundled edge to a subset of the previously selected fields.
    const item = pinned || identity(editState);
    const candidates=matches(item);
    const source = candidates.find(g=>g.side===(pinned?.side ?? 1)) ||
      ((direction || pinned?.allowPeer) && candidates[0]);
    const visible = source ? {key:item.key,fields:source.fields,side:source.side} : null;
    if (pinned) pinned=visible;
    mark("selected",visible);
  }

  return {
    mount,edit,change,step,filter,
    preview(ref) {
      const id=ref && (ref.relation ? {key:arrowKey(ref.row),exact:ref} : {key:ref.row[0]});
      mark("hover",id);
      return marks.hover.map(g=>g.element);
    },
    reference(entry,side,text) {
      const id=entry.row ? identity({kind:"edge",rows:[entry]}) : {key:entry.atom};
      pin({...id,reference:{...entry,text}},side);
      return marks.selected.find(g=>g.side===side)?.element;
    },
    // A diagram filter closes the edit inspector. Retain the selection
    // as a comparison if it is still visible in the new projection.
    beforeFilter(editState) {
      const id=identity(editState);
      if (filtered && id) pinned={...id,side:1};
    },
    setList(side,view) { lists[side]=view; },
    find(atom,side) { pin({key:atom},side); },
    onDismiss(callback) { dismiss=callback; }
  };
}
