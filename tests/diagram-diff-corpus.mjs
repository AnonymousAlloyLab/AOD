// Compare the two initially displayed frames of every submission with the
// existing dialogue export. This checks data, independently of SVG rendering.
import assert from 'node:assert/strict';
import {createReadStream,readFileSync} from 'node:fs';
import {createInterface} from 'node:readline';
import {createGunzip} from 'node:zlib';
import {changes} from '../web/dialogue.js';
import {compareFrames,planDiagrams,revealChange} from '../web/diagram.js';
import {indexChanges,indexNeighbors} from '../web/diagram-view.js';

const data = new URL('../data/',import.meta.url);
const schemas = JSON.parse(readFileSync(new URL('schemas.json',data)));
const input = createReadStream(new URL('examples.jsonl.gz',data)).pipe(createGunzip());
const at = ({frames,loop}, t) => frames[t] ?? frames[loop+(t-loop)%(frames.length-loop)];
const pair = row => row[0]+'→'+row.at(-1);
let cases = 0, sharedAtoms = 0, sharedEdges = 0, changesChecked = 0;
let atomSelections = 0, arrowSelections = 0;
let neighborhoods = 0;
for await (const line of createInterface({input})) {
  const row = JSON.parse(line);
  const schema = schemas[row.schema];
  const a = at(row.original,row.time), b = at(row.edited,row.time);
  const diff = compareFrames(schema,a,b);
  const delta = changes({frames:[a]}, {frames:[b]});
  const atoms = new Set(), pairs = new Set();
  let count = 0;
  for (const {add,remove} of delta) {
    for (const item of [...add,...remove]) {
      if (Array.isArray(item)) pairs.add(pair(item));
      else atoms.add(item);
      count++;
    }
  }
  const context = 'Case '+row.id;
  assert.equal(diff.entries.length,count,context);
  assert.deepEqual(new Set(diff.nodes.keys()),atoms,context);
  function index(frame) {
    const nodes = new Set(schema.sigs.flatMap(s=>frame[s.name]));
    const links = new Set(schema.fields.flatMap(f=>frame[f.name].map(pair)));
    return {nodes,links};
  }
  const old = index(a), next = index(b);
  // Scan the displayed changes independently of the lookup tables. A loop
  // or repeated argument contributes one row, even for an unchanged atom.
  const lookup = indexChanges(diff.entries);
  const indices = diff.entries.map((_,i)=>i);
  for (const key of new Set([...old.nodes,...next.nodes])) {
    const direct = indices.filter(i=>diff.entries[i].atom===key);
    const related = indices.filter(i=>diff.entries[i].atom===key || diff.entries[i].row?.includes(key));
    assert.deepEqual(lookup({key}),{label:key,direct,related},context+' '+key);
    atomSelections++;
  }
  const kind = (left,right,id) => !left.has(id) ? 'added' : !right.has(id) ? 'removed' : 'changed';
  for (const atom of atoms) {
    assert.equal(diff.nodes.get(atom).kind,kind(old.nodes,next.nodes,atom),context+' '+atom);
  }
  for (const id of new Set([...old.links,...next.links])) {
    const expected = pairs.has(id) ? kind(old.links,next.links,id) : undefined;
    assert.equal(diff.edge(...id.split('→'))?.kind,expected,context+' '+id);
  }
  const views=[{frame:a,view:{}},{frame:b,view:{}}];
  const [left,right] = planDiagrams(schema,views,diff);
  // Start each jump from a valid source and relation filter. Check each
  // real match independently, including a different middle tuple value.
  for (const [side,{frame,view:initial}] of views.entries()) {
    const scene=side ? right : left;
    const relation=scene.fields[0];
    const nodes=side ? next.nodes : old.nodes;
    const fields=new Map(schema.fields.map(f=>[f.name,new Set(frame[f.name].map(pair))]));
    for (const entry of diff.entries) {
      const view={...initial,relation};
      const here=entry.row ? fields.get(entry.field).has(pair(entry.row)) : nodes.has(entry.atom);
      if (side===Number(entry.kind==='added')) assert(here,context+' '+entry.text);
      const updated=revealChange(schema,{frame,view},entry);
      if (!here) {
        assert.equal(updated,false,context);
      } else if (entry.row) {
        assert(!view.source || view.source===entry.row[0],context);
        assert(!view.relation || view.relation===entry.field,context);
      } else if ((view.source || view.relation) && view.source!==entry.atom) {
        assert(schema.fields.some(f=>(!view.relation || view.relation===f.name) &&
          frame[f.name].some(t=>(!view.source || view.source===t[0]) && t.includes(entry.atom))),context);
      }
    }
  }
  changesChecked+=diff.entries.length;
  assert.deepEqual(left.box,right.box,context);
  const positions = new Map(), routes = new Map();
  for (const scene of [left,right]) {
    // Cross-check each visible atom against the actual arrow endpoints,
    // independently of which tuples are in the list of changes.
    const neighbors=indexNeighbors(scene.pairs);
    for (const {atom} of scene.data.nodes) {
      const incoming=new Set(), outgoing=new Set();
      let loop=false;
      const group=neighbors.get(atom);
      scene.pairs.forEach(({from,to},i)=>{
        if (from!==atom && to!==atom) return;
        if (from===to) loop=true;
        else if (from===atom) outgoing.add(to);
        else incoming.add(from);
        assert.equal(group.edges.get(i),from===to ? 'loop' : from===atom ? 'outgoing' : 'incoming',context);
      });
      const count=incoming.size+outgoing.size+Number(loop);
      assert.equal(group?.edges.size || 0,count,context);
      if (count) {
        const peers=new Set([...incoming,...outgoing]);
        assert.equal(group.nodes.size,peers.size,context);
        for (const peer of peers) {
          const expected=incoming.has(peer) ? (outgoing.has(peer) ? 'both' : 'incoming') : 'outgoing';
          assert.equal(group.nodes.get(peer),expected,context);
        }
        assert.equal(group.incoming,incoming.size,context);
        assert.equal(group.outgoing,outgoing.size,context);
        assert.equal(group.loop,Number(loop),context);
      }
      neighborhoods++;
    }
    // Test the directed bundle and each available single-relation filter.
    for (const {from,to,rows} of scene.pairs) {
      const key = JSON.stringify([from,to]), label = from+' → '+to;
      const visible = new Set(rows.map(r=>r.field));
      const matches = indices.filter(i=>diff.entries[i].row?.[0]===from && diff.entries[i].row.at(-1)===to);
      const filters = [visible];
      if (visible.size>1) for (const name of visible) filters.push(new Set([name]));
      for (const fields of filters) {
        const direct = matches.filter(i=>fields.has(diff.entries[i].field));
        assert.deepEqual(lookup({key,fields}),{label,direct,related:direct},context+' '+label);
        arrowSelections++;
      }
    }
    for (const {atom,x,y,w,h} of scene.data.nodes) {
      const rect = [x,y,w,h];
      assert(rect.every(Number.isFinite),context+' '+atom);
      if (positions.has(atom)) {
        assert.deepEqual(rect,positions.get(atom),context+' '+atom);
        sharedAtoms++;
      }
      positions.set(atom,rect);
    }
    for (const {a,b,cx,cy,d} of scene.data.edges) {
      const id = a.atom+'→'+b.atom;
      assert(Number.isFinite(cx) && Number.isFinite(cy) && d.startsWith('M'),context+' '+id);
      if (routes.has(id)) {
        assert.deepEqual([cx,cy,d],routes.get(id),context+' '+id);
        sharedEdges++;
      }
      routes.set(id,[cx,cy,d]);
    }
  }
  cases++;
}
assert.equal(cases,61598);
console.log('Initial tree differences agree with dialogue changes for all '+cases+' paired submissions.');
console.log('Aligned '+sharedAtoms+' shared atom boxes and '+sharedEdges+' shared arrow routes in initial views.');
console.log('Checked filtered navigation targets for '+changesChecked+' changes in both initial frames.');
console.log('Checked related rows for '+atomSelections+' atom selections and '+arrowSelections+' directed arrow selections.');
console.log('Checked visible connections for '+neighborhoods+' atoms across both initial trees.');
