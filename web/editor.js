import {diagram,compareFrames,planDiagrams,revealChange,directionChanges} from "./diagram.js";
import {diagramView,diagramHighlights} from "./diagram-view.js";

// A snapshot has one set of tuples per relation per frame. Atom names are
// persistent identities across the trace, including when a file disappears.
const clone = value => JSON.parse(JSON.stringify(value));
const unique = values => [...new Set(values)];
const natural = new Intl.Collator("en", { numeric: true }).compare;
const equal = (a, b) => a.length === b.length && a.every((x, i) => x === b[i]);

function el(tag, cls, ...children) {
  const node = document.createElement(tag);
  node.className = "ie-" + cls;
  node.append(...children);
  return node;
}

function button(text, title, action, cls = "btn") {
  const b = el("button", cls, text);
  b.type = "button";
  b.title = title;
  b.setAttribute("aria-label", title);
  b.addEventListener("click", action);
  return b;
}

function select(title, options, value) {
  const s = el("select", "select");
  s.setAttribute("aria-label", title);
  for (const option of options) s.add(new Option(option, option));
  if (options.includes(value)) s.value = value;
  return s;
}

/**
 * Display an Alloy instance. Only a callback enables editing. Every control
 * updates the same frame data and emits an independent snapshot.
 */
export function renderInstance(container, schema, instance, onChange = null) {
  return renderViews(schema, [[container,instance,onChange]]);
}

export function renderPair(before, after, schema, original, edited, onChange) {
  return renderViews(schema, [[before,original,null],[after,edited,onChange]]);
}

// A pair shares a layout and a camera. Standalone questions and history
// entries each own a separate camera. Return a locator bound to this
// rendering, so an explanation cannot select a similarly named object
// in an unrelated question or the hidden comparison.
function renderViews(schema, bindings) {
  const camera = diagramView();
  const links = bindings.length===2 ? diagramHighlights(camera,refocus) : null;
  const views = bindings.map(([container,data,change]) => instanceView(container,schema,data,change,refresh));
  function refocus(atom,direction,reveal=false) {
    // A newly selected neighbor may be outside the saved source branch.
    if (reveal) for (const view of views) revealChange(schema,view,{atom});
    refresh(null,atom,direction,!direction && !reveal ? atom : null);
  }
  function refresh(index,focus,direction=null,retainAtom=null,reference=null) {
    if (index != null) for (const view of views) view.align(index);
    const [left,right] = views;
    const diff = right && compareFrames(schema, left.frame, right.frame);
    if (diff && schema.temporal) {
      diff.context = left.active === right.active ? "Comparing frame "+(left.active+1) :
        "Original frame "+(left.active+1)+" → edited frame "+(right.active+1);
    }
    if (direction) direction={...direction,indices:directionChanges(diff.entries,views,direction)};
    let scenes = planDiagrams(schema,views,diff,direction,retainAtom);
    if (reference) {
      // Frame changes may have just initialized a dense graph's source.
      // Reveal the reference independently in both projections.
      const changed=views.map(view=>revealChange(schema,view,reference));
      if (changed.some(Boolean)) scenes=planDiagrams(schema,views,diff);
    }
    function visit(row,side) {
      const entry=diff.entries[row];
      // Navigation never commits an edit or restarts a dialogue.
      let redraw=!!right.view.edit;
      right.view.edit=null;
      if (!direction) for (const view of views) if (revealChange(schema,view,entry)) redraw=true;
      links.change(entry,row,side,redraw ? ()=>refresh(null,undefined,direction) : null);
    }
    const figures = views.map((v,i)=>v.draw({
      scene:scenes[i],diff,camera,refresh,links,visit:row=>visit(row,i)
    }));
    links?.mount(figures,scenes,right.view.edit,index!=null,diff.entries);
    camera.mount(figures,focus);
    return figures;
  }
  refresh();
  return ({world,frame,relation,row},origin)=>{
    const side=world==="edited" ? 1 : 0;
    const index=frame-1;
    if (!views[side]?.contains(index,relation,row)) return false;
    const entry=relation ? {field:relation,row} : {atom:row[0]};
    const figures=refresh(index,undefined,null,null,entry);
    const label=relation ? relation+" · "+row.join(" → ") : row[0];
    const target=links ? links.reference(entry,side,label) :
      locateInQuestion(figures[0],entry,camera);
    if (!target) return false;
    return camera.showReference(target,origin,label);
  };
}

// Read-only questions have no edit or comparison controller. The visible
// arrow and its overlay label need the same highlight as the paired trees.
function locateInQuestion(figure,{atom,row},camera) {
  const canvas=figure.querySelector(".ie-canvas");
  const edges=[...canvas.querySelectorAll(".ie-edge")];
  const index=row && edges.findIndex(e=>e.dataset.from===row[0] && e.dataset.to===row.at(-1));
  const target=row ? edges[index] : [...canvas.querySelectorAll(".ie-node")].find(n=>n.dataset.atom===atom);
  if (!target) return;
  const overlay=row && canvas.querySelectorAll("use")[index];
  function clear() {
    target.classList.remove("ie-linked-selected");
    overlay?.classList.remove("ie-linked-selected");
    camera.endLocate();
    canvas.removeEventListener("click",clear);
    figure.removeEventListener("keydown",escape);
  }
  function escape(event) {
    if (event.key!=="Escape") return;
    event.preventDefault();
    clear();
    canvas.focus({preventScroll:true});
  }
  target.classList.add("ie-linked-selected");
  overlay?.classList.add("ie-linked-selected");
  figure.addEventListener("keydown",escape);
  canvas.addEventListener("click",clear);
  return target;
}

function instanceView(container, schema, instance, onChange, refresh) {
  const data = clone(instance);
  const { frames } = data;
  const { sigs, fields, temporal } = schema;
  const editable = typeof onChange === "function";
  const roots = sigs.filter(s => !s.parents.length);
  const children = parent => sigs.filter(s => s.parents.includes(parent.name));
  const extensions = parent => children(parent).filter(s => s.kind === "extends");
  const allAtoms = name => unique(frames.flatMap(f => f[name]));
  const members = (frame, s) => unique(s.parents.flatMap(name => frame[name]));
  const staticOrCurrent = item => item.variable ? [frames[active]] : frames;
  const canEdit = item => editable && !item.fixed && !item.ordered;
  const selections = new Map();
  const matrixOpen = new Map();
  const sortBy = new Map();
  const expanded = new Set();
  const view = {};
  const panel = el("div", editable ? "instance" : "instance ie-readonly");
  const viewer = el("div", "viewer");
  panel.append(viewer);
  container.replaceChildren(panel);
  const time = schema.observation;
  const hasObservation = temporal && Number.isInteger(time) && time >= 0;
  // The solver evaluates absolute time. Frame numbers in the editor start at 1.
  function observedFrame() {
    return time < frames.length ? time : data.loop + (time - data.loop) % (frames.length - data.loop);
  }
  let active = hasObservation ? observedFrame() : 0;
  let frame;
  let hint = "";
  for (const state of frames) {
    for (const { name } of [...sigs, ...fields]) state[name] ??= [];
  }

  for (const s of sigs.filter(s => s.ordered)) {
    for (const state of frames) state[s.name].sort(natural);
  }

  // Deleting an atom or changing its subtype also drops derived memberships
  // and edges that no longer have well-typed endpoints. A static relation
  // must be legal and have the same value throughout the trace.
  function prune() {
    let count = 0;
    function retain(item, legal) {
      const targets = item.variable ? frames.map(f => [f]) : [frames];
      for (const states of targets) {
        const old = states[0][item.name];
        const kept = old.filter(row => states.every(f => legal(f, row)));
        if (kept.length === old.length) continue;
        count += old.length - kept.length;
        for (const f of states) f[item.name] = kept.slice();
      }
    }
    let prev;
    do {
      prev = count;
      for (const s of sigs) if (s.parents.length) {
        retain(s, (f, atom) => members(f, s).includes(atom));
      }
    } while (count > prev);
    for (const field of fields) {
      retain(field, (f, row) => field.types.every((t, i) => !f[t] || f[t].includes(row[i])));
    }
    hint = count ? `Also removed ${count} dependent ${count === 1 ? "entry" : "entries"}.` : "";
  }

  // A single undo restores the entire trace, including anything pruned as
  // a consequence of an edit. Selection, filters and zoom are view state.
  const history = [];
  let checkpoint = editable && clone(data);
  function redraw(syncFrame = false) {
    refresh(syncFrame ? active : null,view.edit?.atom);
  }

  function commit(selection = null, previousFrame = active) {
    prune();
    history.push({data:checkpoint, active:previousFrame});
    if (history.length > 20) history.shift();
    checkpoint = clone(data);
    view.edit = selection;
    redraw(active !== previousFrame);
    onChange(clone(data));
  }

  function undo() {
    const old = history.pop();
    if (!old) return;
    checkpoint = old.data;
    frames.splice(0, frames.length, ...clone(checkpoint.frames));
    data.loop = checkpoint.loop;
    active = old.active;
    view.edit = null;
    hint = "Undid the last edit.";
    redraw(true);
    onChange(clone(data));
  }

  function assign(s, atom, value) {
    for (const f of staticOrCurrent(s)) {
      if (!value) {
        f[s.name] = f[s.name].filter(a => a !== atom);
        continue;
      }
      if (s.kind === "extends") {
        for (const sibling of sigs) {
          if (sibling.kind === "extends" && sibling.parents.some(p => s.parents.includes(p))) {
            f[sibling.name] = f[sibling.name].filter(a => a !== atom);
          }
        }
      }
      if (["one","lone"].includes(s.mult)) f[s.name] = [];
      if (!f[s.name].includes(atom)) f[s.name].push(atom);
    }
  }

  function traceBar() {
    const nav = el("div", "timeline");
    const tabs = el("div", "wrap", el("span", "caption", "Frame"));
    frames.forEach((_, i) => {
      const tab = button(String(i + 1), `View frame ${i + 1}`, () => { active = i; view.edit = null; hint = ""; redraw(true); }, "tab");
      tab.setAttribute("aria-pressed", String(i === active));
      if (hasObservation && observedFrame() === i) {
        tab.classList.add("ie-observed");
        tab.title += " · evaluated at t = " + time;
      }
      tabs.append(tab);
    });
    nav.append(tabs);
    if (hasObservation) {
      nav.append(el("span", "observation", `Evaluated at t = ${time} · frame ${observedFrame()+1}`));
    }
    const loop = el("div", "wrap");
    if (editable) {
      const add = button("+ Frame", "Insert a copy after this frame", () => {
        frames.splice(active + 1, 0, clone(frame));
        if (data.loop > active) data.loop++;
        active++;
        commit(null, active - 1);
      });
      const remove = button("− Frame", "Delete the current frame", () => {
        const previous = active;
        frames.splice(active, 1);
        if (data.loop > active) data.loop--;
        data.loop = Math.min(data.loop, frames.length - 1);
        active = Math.min(active, frames.length - 1);
        commit(null, previous);
      });
      add.disabled = frames.length >= schema.maxSteps;
      remove.disabled = frames.length <= (schema.minSteps || 1);
      const options = frames.map((_, i) => String(i + 1));
      const dest = select("Last frame loops to", options, String(data.loop + 1));
      dest.onchange = () => { data.loop = Number(dest.value) - 1; commit(); };
      loop.append(add, remove, el("label", "loop", "Loop to", dest));
      nav.append(loop);
      if ([...sigs,...fields].some(item => !item.variable)) {
        nav.append(el("span", "note", "Static sets and relations change in every frame."));
      }
    } else {
      tabs.append(el("span", "note", `Last frame loops to ${data.loop + 1}`));
    }
    return nav;
  }

  function nameTag(item) {
    const tag = el("div", "name", item.name);
    if (temporal) tag.append(el("span", "type", item.variable ? "var" : "static"));
    if (item.mult && item.mult !== "set") tag.append(el("span", "type", item.mult));
    return tag;
  }

  function capacity(s) {
    const bound = s.scope ?? schema.scope;
    const cap = ["one","lone"].includes(s.mult) ? 1 : bound;
    const known = allAtoms(s.name);
    return {cap, known, full:known.length >= bound || frame[s.name].length >= cap};
  }

  function addAtom(root, type, inspect = false) {
    if (!canEdit(root) || capacity(root).full) return;
    const used = new Set(sigs.flatMap(s => allAtoms(s.name)));
    let suffix = 0;
    while (used.has(root.name + "$" + suffix)) suffix++;
    const atom = root.name + "$" + suffix;
    assign(root, atom, true);
    // Concrete subtypes cover an abstract signature, including nested ones.
    let parent = root;
    while (extensions(parent).length) {
      const child = extensions(parent).find(c => c.name === type) ||
        (parent.abstract && extensions(parent)[0]);
      if (!child) break;
      assign(child, atom, true);
      parent = child;
    }
    commit(inspect ? {kind:"atom", atom} : null);
  }

  function membership(s, atom, value, inspect = false) {
    if (!canEdit(s) || frame[s.name].includes(atom) === value) return;
    assign(s, atom, value);
    commit(inspect ? {kind:"atom", atom} : null);
  }

  function changeTuple(field, tuple, add, reveal = false) {
    if (!canEdit(field) || frame[field.name].some(t => equal(t,tuple)) === add) return;
    const exclusive = ["one","lone"].includes(field.mult);
    for (const f of staticOrCurrent(field)) {
      const rows = f[field.name];
      if (add) {
        if (exclusive) f[field.name] = rows.filter(row => row[0] !== tuple[0]);
        f[field.name].push(tuple);
      } else {
        f[field.name] = rows.filter(row => !equal(row,tuple));
      }
    }
    if (reveal) {
      if (view.source) view.source = tuple[0];
      if (view.relation) view.relation = field.name;
    }
    commit();
  }

  function rootGroup(s) {
    const group = el("div", "group");
    const head = el("div", "head", nameTag(s));
    const values = frame[s.name];
    const {cap, known, full} = capacity(s);
    const chips = el("div", "wrap");
    if (canEdit(s)) {
      const choices = s.abstract ? extensions(s) : [];
      const controls = el("div", "wrap");
      const types = choices.map(c => c.name);
      const type = select(`Subtype for a new ${s.name}`, types, selections.get(s.name));
      type.onchange = () => selections.set(s.name, type.value);
      if (choices.length) controls.append(type);
      const add = button("+ Add", `Add ${s.name} atom`, () => addAtom(s, type.value));
      add.disabled = full;
      controls.append(el("span", "note", values.length + "/" + cap), add);
      head.append(controls);
      for (const atom of values) {
        chips.append(button(atom + " ×", `Remove ${atom} from ${s.name} and its dependent tuples`, () => {
          membership(s, atom, false);
        }, "chip"));
      }
      if (s.variable) {
        for (const atom of known.filter(a => !values.includes(a))) {
          chips.append(button("+ " + atom, `Include ${atom} in this frame`, () => {
            membership(s, atom, true);
          }, "reuse"));
        }
      }
    } else {
      if (s.ordered) head.append(el("span", "note", "Least → greatest"));
      else if (editable) head.append(el("span", "note", "Fixed"));
      for (const atom of values) chips.append(el("span", "chip", atom));
    }
    if (!chips.childElementCount) chips.append(el("span", "empty", "Empty set"));
    group.append(head, chips);
    function subsets(parent) {
      for (const child of children(parent)) {
        if (child.parents[0] !== parent.name) continue;
        const row = el("div", "child", nameTag(child));
        const choices = canEdit(child) ? members(frame, child) : frame[child.name];
        const selectAtoms = el("div", "wrap");
        for (const atom of choices) {
          if (!canEdit(child)) {
            selectAtoms.append(el("span", "included", atom));
            continue;
          }
          const selected = frame[child.name].includes(atom);
          const toggle = button((selected ? "✓ " : "+ ") + atom,
            `${selected ? "Remove" : "Include"} ${atom} ${selected ? "from" : "in"} ${child.name}`,
            () => membership(child, atom, !selected), "toggle");
          toggle.setAttribute("aria-pressed", String(selected));
          toggle.dataset.focus = child.name + "-" + atom;
          selectAtoms.append(toggle);
        }
        if (!choices.length) selectAtoms.append(el("span", "empty",
          canEdit(child) ? "Add a " + parent.name + " atom first" : "Empty set"));
        row.append(selectAtoms);
        group.append(row);
        subsets(child);
      }
    }
    subsets(s);
    return group;
  }

  // For a self-relation, every cell edits one directed edge. The list and
  // the matrix always change the same tuples through the same operation.
  function adjacency(field, atoms, toggle) {
    const details = el("details", "matrix", el("summary", "note", "Adjacency matrix"));
    details.open = matrixOpen.get(field.name) ?? (field.name === "Node.adj");
    details.ontoggle = () => matrixOpen.set(field.name, details.open);
    const table = el("div", "grid", el("span", "note", "From ↓  To →"));
    table.style.gridTemplateColumns = "max-content repeat(" + atoms.length + ",minmax(35px,1fr))";
    for (const to of atoms) table.append(el("span", "axis", to));
    for (const from of atoms) {
      table.append(el("span", "axis", from));
      for (const to of atoms) {
        const edge = [from, to];
        const present = frame[field.name].some(pair => equal(pair, edge));
        const cell = button(present ? "✓" : "+", field.name + " " + edge.join(" → "),
          () => toggle(edge), "cell");
        cell.setAttribute("aria-pressed", String(present));
        table.append(cell);
      }
    }
    details.append(table);
    return details;
  }

  function fieldGroup(field) {
    const rows = frame[field.name];
    const group = el("div", "group");
    const heading = el("div", "head", nameTag(field));
    if (canEdit(field)) heading.append(el("span", "note", field.types.join(" → ")));
    group.append(heading);
    const toggle = tuple => changeTuple(field, tuple, !rows.some(t => equal(t,tuple)));
    const column = sortBy.get(field.name) || 0;
    if (rows.length > 1) {
      const options = field.types.map((_, i) => "Column " + (i+1));
      const order = select("Sort " + field.name + " by column", options, options[column]);
      order.onchange = () => { sortBy.set(field.name, order.selectedIndex); redraw(); };
      heading.append(el("label", "order", "Sort by", order));
    }
    const sorted = [...rows].sort((a,b) => {
      for (let j=0; j<a.length; j++) {
        const i = (column+j)%a.length;
        const diff = natural(a[i], b[i]);
        if (diff) return diff;
      }
      return 0;
    });
    const open = expanded.has(field.name);
    const list = el("div", "wrap");
    for (const tuple of open ? sorted : sorted.slice(0, 8)) {
      const text = tuple.join(" → ");
      if (!canEdit(field)) list.append(el("span", "tuple", text));
      else list.append(button(text + " ×", `Remove ${text} from ${field.name}`, () => toggle(tuple), "tuple"));
    }
    if (rows.length > 8) {
      const label = open ? "Show fewer" : "Show all " + rows.length;
      list.append(button(label, label + " tuples in " + field.name, () => {
        if (open) expanded.delete(field.name);
        else expanded.add(field.name);
        redraw();
      }));
    }
    if (!rows.length) list.append(el("span", "empty", "No tuples"));
    group.append(list);
    if (!canEdit(field)) return group;

    const domains = field.types.map(t => frame[t] || []);
    const missing = unique(field.types.filter((_, i) => !domains[i].length));
    if (missing.length) {
      group.append(el("div", "note", "Add atoms to " + missing.join(" and ") + " first."));
      return group;
    }
    const form = el("div", "wrap");
    const choices = domains.map((items,i) => {
      const title = `${field.name}, column ${i + 1} (${field.types[i]})`;
      const s = select(title, items, selections.get(field.name)?.[i]);
      if (i) form.append(el("span", "note", "→"));
      form.append(s);
      return s;
    });
    const tuple = () => choices.map(s => s.value);
    const add = button("+ Tuple", "Add tuple to " + field.name, () => toggle(tuple()));
    const update = () => {
      const value = tuple();
      selections.set(field.name, value);
      add.disabled = rows.some(t => equal(t, value));
      const replacing = ["one","lone"].includes(field.mult) && rows.some(t => t[0] === value[0]);
      add.textContent = add.disabled ? "Already present" : replacing ? "Replace tuple" : "+ Tuple";
    };
    for (const s of choices) s.onchange = update;
    update();
    form.append(add);
    group.append(form);
    if (domains.length === 2 && field.types[0] === field.types[1] &&
        domains[0].length > 1 && domains[0].length <= 6) {
      group.append(adjacency(field, domains[0], toggle));
    }
    return group;
  }

  function draw(context) {
    frame = frames[active];
    const key = e => e.dataset.focus || e.getAttribute("aria-label");
    const editingGraph = viewer.contains(document.activeElement);
    const focused = container.contains(document.activeElement) && key(document.activeElement);
    // Keep a native modal mounted while the contents are redrawn.
    for (const child of [...panel.children]) if (child !== viewer) child.remove();
    if (temporal) panel.prepend(traceBar());
    const wide = viewer.querySelector("dialog[open]");
    // A quick filter change can redraw the pair before the browser
    // dispatches the previous details element's asynchronous toggle event.
    const changes=viewer.querySelector(".ie-diff-details");
    if (changes) view.showChanges=changes.open;
    const actions = editable ? {
      canEdit, capacity, roots, extensions, members, addAtom, membership, changeTuple,
      undo:history.length ? undo : null, hint
    } : null;
    const figure = diagram(schema, frame, view, actions, wide, context);
    (wide || viewer).replaceChildren(figure);
    const sets = el("section", "section", el("div", "caption", "Sets"));
    for (const s of roots) sets.append(rootGroup(s));
    if (editable) {
      const issues = [];
      for (const s of sigs) {
        const n = frame[s.name].length;
        if ((s.mult === "one" && n !== 1) || (s.mult === "some" && !n)) {
          issues.push(`${s.name} needs ${s.mult === "one" ? "exactly" : "at least"} one member.`);
        }
        const types = extensions(s);
        if (s.abstract && types.length && frame[s.name].some(a => !types.some(t => frame[t.name].includes(a)))) {
          issues.push("Assign every " + s.name + " atom to a subtype.");
        }
      }
      for (const field of fields) {
        if (!["one","some"].includes(field.mult)) continue;
        const owners = new Set(frame[field.name].map(row => row[0]));
        const missing = frame[field.types[0]].filter(atom => !owners.has(atom));
        if (missing.length) issues.push("Add a " + field.name + " edge from " + missing.join(", ") + ".");
      }
      if (issues.length) viewer.querySelector(".ie-diagram").append(el("div", "warn", issues.join(" ")));
    }
    panel.append(sets);
    if (fields.length) {
      const relations = el("section", "section", el("div", "caption", "Relations"));
      for (const field of fields) relations.append(fieldGroup(field));
      panel.append(relations);
    }
    const target = focused && Array.from((wide || panel).querySelectorAll("[aria-label]"))
      .find(e => key(e) === focused && !e.disabled);
    if (target) target.focus({preventScroll:true});
    else if (editingGraph) viewer.querySelector(".ie-canvas").focus({preventScroll:true});
    return figure;
  }
  return {
    draw, view,
    contains(index,relation,row) {
      const f=frames[index];
      if (!f || !panel.isConnected || !Array.isArray(row)) return false;
      if (!relation) return row.length===1 && sigs.some(s=>f[s.name].includes(row[0]));
      return fields.some(field=>field.name===relation) && f[relation].some(t=>equal(t,row));
    },
    get active() { return active; },
    get frame() { return frames[active]; },
    align(index) {
      // A new comparison invalidates the old selection even when this
      // trace has no corresponding frame and stays at its current index.
      view.edit = null;
      if (index === active || !frames[index]) return;
      active = index;
      hint = "";
    }
  };
}
