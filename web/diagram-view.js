// One camera per comparison (or per standalone question). Store the center
// in SVG coordinates so the same point survives a resize or a wider dialog.
export function diagramView() {
  let panes = [], scale = 0, fit = false, center, pending;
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
      chart.style.minWidth = scale || fit ? "0" : width*.74+"px";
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

  function endLocate() {
    if (!panes[0]?.canvas.classList.contains("ie-locating")) return;
    unpad();
    reflow();
  }

  // Keep the desktop rows level even if just one timeline, filter bar or
  // list of changes wraps. Stacked cards have no shared vertical baseline.
  function alignPair(a,b,enabled) {
    const left = a.getBoundingClientRect(), right = b.getBoundingClientRect();
    const offset = enabled && left.right<=right.left ?
      (right.top-(parseFloat(b.style.marginTop)||0))-(left.top-(parseFloat(a.style.marginTop)||0)) : 0;
    a.style.marginTop = Math.max(0,offset)+"px";
    b.style.marginTop = Math.max(0,-offset)+"px";
  }

  function align() {
    if (panes.length !== 2) return;
    const [a,b]=panes, paired=!panes.some(wide);
    // Filters can take an extra line on one side. Align the open lists
    // before measuring the trees below them.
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
    observer.disconnect();
    cancelAnimationFrame(pending);
    panes = figures.map(f=>({
      canvas:f.querySelector(".ie-canvas"), chart:f.querySelector(".ie-graph"),
      details:f.querySelector(".ie-diff-details")
    }));
    for (const pane of panes) listen(pane);
    size();
    readout();
    align();
    if (!center || focus!==undefined) anchor(focus);
    restore();
  }

  return {mount, zoom, reflow, locate, endLocate};
}

// A pair links visible projections only. An arrow can represent several
// fields and several middle atoms, even when its endpoints do not change.
export function diagramHighlights(camera) {
  const groups = new Map();
  const lists = [], changes = new Map();
  let pinned, dismiss, captions, missing, selectedRows=[], position=0;
  const marks = {hover:[], selected:[], focus:[]};
  const arrowKey = row=>JSON.stringify([row[0],row.at(-1)]);

  function identity(item) {
    if (item?.kind==="atom") return {key:item.atom};
    if (item?.kind!=="edge") return null;
    const row = item.rows[0].row;
    return {key:arrowKey(row),fields:new Set(item.rows.map(r=>r.field))};
  }

  function matches(item) {
    return groups.get(item?.key)?.filter(g=>
      !item.fields || [...g.fields].some(f=>item.fields.has(f))) || [];
  }

  function showRows(item,expand) {
    // A list click singles out a tuple. A tree click represents all changes
    // to the selected atom or to the visible fields on the directed arrow.
    selectedRows=item?.entry ? [item.changeIndex] : (changes.get(item?.key) || [])
      .filter(row=>!item.fields || item.fields.has(row.field)).map(row=>row.index);
    position=0;
    for (const view of lists) view?.select(selectedRows,position,expand);
  }

  function step(direction) {
    position=(position+direction+selectedRows.length)%selectedRows.length;
    for (const view of lists) view.select(selectedRows,position,false);
  }

  // Expanding the lists adds height above the trees. Once the editor has
  // opened, keep the chosen item and the current match on screen together.
  function revealSelection(side) {
    const {list}=lists[side];
    const group=marks.selected.find(g=>g.side===side);
    if (!group) return;
    requestAnimationFrame(()=>{
      if (!list.isConnected || !marks.selected.includes(group) || !selectedRows.length) return;
      camera.reflow();
      const target=group.element.querySelector(".ie-box,.ie-edge-label");
      target.scrollIntoView({block:"nearest",inline:"nearest"});
      list.scrollIntoView({block:"nearest",inline:"nearest"});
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
      if (!item?.entry) camera.endLocate();
      missing?.remove();
      missing=null;
      showRows(item,expand);
      if (expand && selectedRows.length) revealSelection(item.side ?? 1);
      for (const [side,caption] of captions.entries()) {
        const local=active.find(group=>group.side===side);
        caption.textContent = !active.length ? "" : (local || active[0]).name+
          (active.length===1 ? " · No visible match" : "");
        if (item?.entry) {
          const {kind,text}=item.entry;
          caption.textContent=local ? (kind==="added" ? "+ " : "− ")+text :
            (side ? "Absent in your edit" : "Absent in original")+" · "+text;
          // Leave an empty locator in an unused slot without inventing
          // an atom, an edge, or a second interactive editing target.
          if (!local && !groups.get(item.key).some(g=>g.side===side)) {
            missing=active[0].element.querySelector(".ie-box,.ie-edge-label").cloneNode(false);
            missing.setAttribute("class","ie-missing");
            missing.setAttribute("aria-hidden","true");
            caption.closest(".ie-diagram").querySelector(".ie-graph").append(missing);
          }
        }
        caption.title=caption.textContent;
      }
    }
  }

  function edit(item) {
    pinned = null;
    mark("selected",identity(item),true);
  }

  function pin(id, side) {
    dismiss?.();
    pinned={...id,side};
    mark("selected",pinned,!id.entry);
  }

  function change(entry,changeIndex,side) {
    const id=entry.row ? identity({kind:"edge",rows:[entry]}) : {key:entry.atom};
    pin({...id,entry,changeIndex},entry.kind==="added" ? 1 : 0);
    camera.locate(marks.selected[0].element);
    // A filter change can replace the list. Keep keyboard navigation on
    // the chosen row while bringing the diagram into view on small screens.
    const {list}=lists[side];
    const button=list.children[changeIndex].firstElementChild;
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
    groups.clear();
    changes.clear();
    entries.forEach(({atom,row,field},index)=>{
      const key=atom ?? arrowKey(row);
      if (!changes.has(key)) changes.set(key,[]);
      changes.get(key).push({index,field});
    });
    for (const mode in marks) marks[mode]=[];
    if (reset || editState || pinned?.entry) pinned=null;
    captions=figures.map(figure=>figure.querySelector(".ie-selection"));
    figures.forEach((figure,side)=>{
      const canvas = figure.querySelector(".ie-canvas");
      const chart = canvas.querySelector(".ie-graph");
      figure.querySelector(".ie-peer").onclick=()=>{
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
        chart.setAttribute("aria-label","Original atoms and connections. Select to highlight in both trees.");
      }

      function watch(element, item, name, hit, overlay) {
        const id = identity(item);
        if (!groups.has(id.key)) groups.set(id.key,[]);
        groups.get(id.key).push({element,overlay,fields:id.fields,side,name});
        for (const target of hit ? [element,hit] : [element]) {
          target.onpointerenter = e=>{
            if (e.pointerType!=="touch" && !e.buttons) mark("hover",id);
          };
          target.onpointerleave = ()=>mark("hover",null);
        }
        element.addEventListener("focus",()=>{
          if (element.matches(":focus-visible")) mark("focus",id);
        });
        element.addEventListener("blur",()=>mark("focus",null));
        if (side) {
          element.setAttribute("aria-pressed","false");
          return;
        }

        // The original offers selection and keyboard navigation only. It
        // has no editor callback and never changes the instance or answers.
        element.setAttribute("role","option");
        element.setAttribute("aria-label","Compare "+name);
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

      chart.querySelectorAll(".ie-node").forEach(node=>{
        const {atom}=node.dataset;
        watch(node,{kind:"atom",atom},atom);
      });
      chart.querySelectorAll(".ie-edge").forEach((edge,i)=>{
        const {from,to,rows}=scenes[side].pairs[i];
        const fields=[...new Set(rows.map(r=>r.field))].join(", ");
        watch(edge,{kind:"edge",rows},from+" → "+to+" · "+fields,hits[i],overlays[i]);
      });
      if (!side) canvas.addEventListener("click",e=>{
        if (e.target===canvas || e.target===chart) clear();
      });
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
    const source = matches(item).find(g=>g.side===(pinned?.side ?? 1));
    const visible = source ? {key:item.key,fields:source.fields,side:source.side} : null;
    if (pinned) pinned=visible;
    mark("selected",visible);
  }

  return {
    mount,edit,change,step,
    setList(side,view) { lists[side]=view; },
    find(atom,side) { pin({key:atom},side); },
    onDismiss(callback) { dismiss=callback; }
  };
}
