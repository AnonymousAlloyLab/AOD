import {dragDistance} from "./touch-preview.js";

// The SVG is a projection. Only the editor mutates the underlying snapshot.
function button(cls, text, action, label = text) {
  const b = document.createElement("button");
  b.type = "button";
  b.className = "ie-" + cls;
  b.textContent = text;
  if (label !== text) b.setAttribute("aria-label", label);
  b.onclick = action;
  return b;
}

function select(cls, label, values) {
  const s = document.createElement("select");
  s.className = "ie-" + cls;
  s.setAttribute("aria-label", label);
  for (const v of values) s.add(new Option(v, v));
  return s;
}

function interactive(group, label, action) {
  group.setAttribute("role", "button");
  group.setAttribute("aria-label", label);
  group.setAttribute("tabindex", "0");
  group.onclick = action;
  group.onkeydown = event => {
    if (event.key !== "Enter" && event.key !== " ") return;
    event.preventDefault();
    if (!event.repeat) action();
  };
}

export function diagramEditor({figure, canvas, schema, frame, state, actions, html, links}) {
  const {canEdit, roots, members, extensions, capacity, membership, changeTuple} = actions;
  const fields = schema.fields.filter(canEdit);
  const atoms = roots.flatMap(s => frame[s.name]);
  const bar = html("div","wrap ie-editbar");
  const note = html("div","note");
  note.setAttribute("role","status");
  const inspector = html("div","inspector");
  inspector.setAttribute("role","group");
  inspector.setAttribute("aria-label","Diagram selection");
  const add = button("add-atom", "+ Atom", () =>
    show(state.edit?.kind === "add" ? null : {kind:"add"}), "Add atom");
  const draw = button("draw-edge", "Draw edge", () =>
    show(state.edit?.kind === "draw" ? null : {kind:"draw"}));
  const undo = button("undo-edit", "↶ Undo", actions.undo, "Undo edit");
  undo.disabled = !actions.undo;
  draw.disabled = !fields.length || !atoms.length;
  bar.append(add, draw, undo);
  canvas.before(bar);
  canvas.after(note, inspector);
  let chart, cancelDrag;

  function addForm() {
    const type = select("new-type", "New atom type", []);
    const create = button("create-atom", "Create atom", () => {
      const {root, subtype} = choices.get(type.value);
      actions.addAtom(root, subtype, true);
    });
    const choices = new Map();
    for (const root of roots.filter(canEdit)) {
      const {cap, known, full} = capacity(root);
      const types = extensions(root).filter(canEdit);
      if (!root.abstract) types.unshift(root);
      for (const t of types) {
        const scope = known.length + "/" + cap + (root === t ? "" : " " + root.name);
        const option = new Option(t.name + " · " + scope, t.name);
        option.disabled = full;
        type.add(option);
        choices.set(t.name, {root, subtype:t.name});
      }
      if (root.variable) {
        for (const atom of known.filter(a => !frame[root.name].includes(a))) {
          inspector.append(button("reuse", "+ " + atom, () => membership(root,atom,true,true),
            "Restore " + atom + " in this frame"));
        }
      }
    }
    const first = [...type.options].find(o => !o.disabled);
    if (first) type.value = first.value;
    else type.selectedIndex = 0;
    type.disabled = create.disabled = !first;
    inspector.prepend(type, create);
    if (!first) note.textContent = "No space for a new atom within this scope.";
  }

  function atomForm(atom) {
    const root = roots.find(s => frame[s.name].includes(atom));
    const title = html("strong","name",atom + " · " + root.name);
    inspector.append(title);
    const sets = schema.sigs.filter(s => s.parents.length && members(frame,s).includes(atom));
    note.textContent = sets.length ? "Select a set to toggle membership." : "Removing an atom also removes its edges.";
    if (!canEdit(root)) note.textContent = "This atom must stay in the instance.";
    for (const s of sets) {
      const included = frame[s.name].includes(atom);
      const chip = button("membership", (included ? "✓ " : "+ ") + s.name,
        () => membership(s, atom, !included, true), "Membership in " + s.name);
      chip.dataset.set = s.name;
      chip.disabled = !canEdit(s);
      chip.setAttribute("aria-pressed", String(included));
      inspector.append(chip);
    }
    if (canEdit(root)) {
      const remove = button("remove-atom", "Remove atom", () => membership(root,atom,false));
      remove.title = "Also removes dependent memberships and tuples";
      inspector.append(remove);
    } else {
      inspector.append(html("span","note",root.ordered ? "Ordered atom" : "Fixed atom"));
    }
  }

  function edgeForm(rows) {
    for (const {field, row} of rows) {
      const item = schema.fields.find(f => f.name === field);
      const text = field + " · " + row.join(" → ");
      const del = button("delete-edge", text + " ×", () => changeTuple(item,row,false),
        "Delete edge " + text);
      del.disabled = !canEdit(item);
      inspector.append(del);
    }
  }

  // Direction, types and all intermediate domains must agree. An atom can
  // belong to several sets, so a pair need not identify a unique relation.
  const possible = (from, to) => fields.filter(f =>
    frame[f.types[0]].includes(from) && frame[f.types.at(-1)].includes(to) &&
    f.types.slice(1,-1).every(t => frame[t].length));
  const replacing = (field, from) => ["one","lone"].includes(field.mult) &&
    frame[field.name].find(row => row[0] === from);
  const present = (field, tuple) => frame[field.name].some(row => row.every((a,i) => a === tuple[i]));

  function connect(from, to) {
    const options = possible(from,to);
    if (!options.length) {
      show({kind:"draw", from}, "No matching relation. Choose a compatible target or add the missing atoms.");
      return;
    }
    const field = options[0];
    if (options.length === 1 && field.types.length === 2) {
      if (present(field,[from,to])) {
        show({kind:"edge",rows:[{field:field.name,row:[from,to]}]}, "That edge already exists.");
        return;
      }
      if (!replacing(field,from)) {
        changeTuple(field,[from,to],true,true);
        return;
      }
    }
    show({kind:"connect",from,to});
  }

  function connectForm(from, to) {
    const options = possible(from,to);
    const field = select("edge-field", "Relation", options.map(f => f.name));
    const values = html("div","wrap");
    const submit = button("connect", "Add edge", null);
    inspector.append(field, values, submit);
    field.onchange = () => {
      const item = options[field.selectedIndex];
      const middle = item.types.slice(1,-1).map((t,i) => select("middle","Column "+(i+2)+" · "+t,frame[t]));
      values.replaceChildren(from);
      for (const s of middle) values.append("→",s);
      values.append("→",to);
      const tuple = () => [from,...middle.map(s => s.value),to];
      const old = replacing(item,from);
      function update() {
        submit.disabled = present(item,tuple());
        submit.textContent = submit.disabled ? "Already present" : old ? "Replace edge" : "Add edge";
        note.textContent = old ? "Current edge · "+old.join(" → ") : "Choose the relation and any middle atoms.";
      }
      for (const s of middle) s.onchange = update;
      submit.onclick = () => changeTuple(item,tuple(),true,true);
      update();
    };
    field.onchange();
  }

  function pick(atom) {
    const sel = state.edit;
    if (sel?.kind !== "draw") show({kind:"atom", atom});
    else if (!sel.from) show({kind:"draw", from:atom});
    else connect(sel.from,atom);
  }

  function drawForm(from) {
    const choices = atoms.filter(a => from ? possible(from,a).length : atoms.some(b => possible(a,b).length));
    if (!choices.length) {
      note.textContent = from ? "No compatible target for "+from+"." : "Add compatible atoms or memberships first.";
      if (from) inspector.append(button("restart","Choose another source",() => show({kind:"draw"})));
      return;
    }
    // The picker also reaches atoms outside the current branch or viewport.
    const picker = select("endpoint",from ? "Edge target" : "Edge source",choices);
    picker.add(new Option(from ? "Choose target…" : "Choose source…",""),0);
    picker.value = "";
    picker.onchange = () => { if (picker.value) pick(picker.value); };
    if (from) inspector.append(from + " →");
    inspector.append(picker);
  }

  function highlight(from) {
    if (!chart) return;
    for (const node of chart.querySelectorAll(".ie-node")) {
      const atom = node.dataset.atom;
      node.classList.toggle("ie-selected", atom === (from || state.edit?.atom) || atom === state.edit?.to);
      node.classList.toggle("ie-target", !!from && !!possible(from,atom).length);
    }
    for (const edge of chart.querySelectorAll(".ie-edge")) {
      edge.classList.toggle("ie-selected", state.edit?.kind === "edge" && state.edit.rows.some(r =>
        r.row[0] === edge.dataset.from && r.row.at(-1) === edge.dataset.to));
    }
  }

  function show(sel, message, initial = false) {
    state.edit = sel;
    if (!initial && links?.edit(sel)) return; // Changing the anchor remounts the inspector.
    const drawing = sel?.kind === "draw";
    draw.setAttribute("aria-pressed", String(drawing));
    add.setAttribute("aria-pressed", String(sel?.kind === "add"));
    inspector.hidden = !sel;
    inspector.replaceChildren();
    note.textContent = atoms.length ? "Select an atom or arrow to edit. Drag between atoms to connect." : "Add an atom to start.";
    if (sel) {
      if (sel.kind === "add") {
        note.textContent = "Choose a type for the new atom.";
        addForm();
      } else if (sel.kind === "atom") {
        atomForm(sel.atom);
      } else if (sel.kind === "edge") {
        note.textContent = "Choose a tuple to delete.";
        edgeForm(sel.rows);
      } else if (drawing) {
        const loop = sel.from && possible(sel.from,sel.from).length;
        note.textContent = sel.from ? "Select a highlighted target." + (loop ? " Select the source again for a loop." : "") :
          "Select a source, then a target.";
        drawForm(sel.from);
      } else if (sel.kind === "connect") connectForm(sel.from,sel.to);
      const done = button("dismiss","×",() => show(null),"Clear diagram selection");
      inspector.append(done);
      if (!initial) {
        inspector.scrollIntoView({block:"nearest"});
        // Avoid tabbing past a whole branch to reach its editing controls.
        const first = inspector.querySelector("select:enabled, button:enabled");
        first.focus({preventScroll:true});
      }
    }
    if (message) note.textContent = message;
    highlight(sel?.from);
  }

  links?.onDismiss(()=>{
    // The shared selection controller is already changing the selection.
    if (state.edit?.kind==="atom" || state.edit?.kind==="edge") show(null,null,true);
  });

  canvas.addEventListener("click", event => {
    if (event.target === canvas || event.target === chart) show(null);
  });
  figure.addEventListener("keydown", event => {
    if (event.key === "Escape" && (state.edit || cancelDrag)) {
      event.preventDefault();
      cancelDrag?.();
      show(null);
      canvas.focus({preventScroll:true});
    }
  });

  // Pointer capture keeps the gesture alive outside its source box. Hit-test
  // in client coordinates, then convert only the preview to SVG coordinates.
  function startDrag(event, node) {
    if (event.button !== 0 || !event.isPrimary || !fields.length) return;
    const {pointerId, clientX, clientY} = event;
    const from = node.dataset.atom;
    let line;
    node.setPointerCapture(pointerId);
    // Some browsers still pan when the touch starts on text inside the
    // SVG group. Only claim movement once an edge is being drawn.
    const drawing = e => {
      if (line && e.touches.length===1 && e.cancelable) e.preventDefault();
    };
    if (event.pointerType==="touch") node.addEventListener("touchmove",drawing,{passive:false});
    node.onpointermove = e => {
      if (e.pointerId !== pointerId) return;
      if (!line) {
        if (Math.hypot(e.clientX-clientX,e.clientY-clientY) < dragDistance) return;
        line = document.createElementNS(chart.namespaceURI,"line");
        const box = node.getBBox();
        line.setAttribute("class","ie-preview");
        line.setAttribute("x1",box.x+box.width/2);
        line.setAttribute("y1",box.y+box.height/2);
        line.setAttribute("marker-end","url(#"+chart.querySelector("marker").id+")");
        chart.append(line);
        highlight(from);
      }
      const p = new DOMPoint(e.clientX,e.clientY).matrixTransform(chart.getScreenCTM().inverse());
      line.setAttribute("x2",p.x);
      line.setAttribute("y2",p.y);
    };
    cancelDrag = () => {
      node.removeEventListener("touchmove",drawing);
      window.removeEventListener("pointerdown",cancelDrag,true);
      node.onpointermove = node.onpointerup = node.onlostpointercapture = null;
      cancelDrag = null;
      if (line) {
        line.remove();
        highlight(state.edit?.from);
        // The synthetic click after pointerup must not reopen the source.
        const skip = e => e.stopImmediatePropagation();
        node.addEventListener("click",skip,{once:true,capture:true});
        setTimeout(() => node.removeEventListener("click",skip,true),0);
      }
    };
    // A second finger must never complete a pending one-finger edit.
    window.addEventListener("pointerdown",cancelDrag,true);
    node.onlostpointercapture = cancelDrag;
    node.onpointerup = e => {
      if (e.pointerId !== pointerId) return;
      const target = document.elementFromPoint(e.clientX,e.clientY)?.closest(".ie-node");
      cancelDrag();
      if (line && target && chart.contains(target)) connect(from,target.dataset.atom);
    };
  }

  return (svg, pairs) => {
    chart = svg;
    if (chart) {
      chart.setAttribute("role","group");
      chart.querySelectorAll(".ie-node").forEach(node => {
        interactive(node,"Edit atom "+node.dataset.atom,() => pick(node.dataset.atom));
        node.onpointerdown = e => startDrag(e,node);
      });
      chart.querySelectorAll(".ie-edge").forEach((edge,i) => {
        const {rows, from, to} = pairs[i];
        interactive(edge,"Edit connection "+from+" → "+to,() => show({kind:"edge",rows}));
      });
    }
    show(state.edit, actions.hint, true);
  };
}
