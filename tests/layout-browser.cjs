// Run against a loopback AOD server with Playwright, like tests/browser.cjs.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');

// Check the rendered geometry in CSS pixels. A wide figure may scroll inside
// its canvas. Atom and edge labels should never overlap or leave the SVG.
function inspect(figure) {
  const svg = figure.querySelector('svg.ie-graph');
  if (!svg) return {nodes:[],edges:[],issues:[]};
  const bounds = svg.getBoundingClientRect();
  const box = element => {
    const {left,right,top,bottom,width,height} = element.getBoundingClientRect();
    return {left,right,top,bottom,width,height};
  };
  const nodes = Array.from(svg.querySelectorAll('g.ie-node'), g => ({
    atom:g.dataset.atom, label:g.textContent, rect:box(g.querySelector('.ie-box'))
  }));
  const byName = new Map(nodes.map(node=>[node.atom,node.rect]));
  const issues = [];
  for(const group of svg.querySelectorAll('.ie-node,.ie-edge')) {
    const bounds=box(group.querySelector('rect'));
    for(const label of group.querySelectorAll('text')) {
      const r=box(label);
      if(!r.width || r.left<bounds.left-1 || r.right>bounds.right+1 ||
         r.top<bounds.top-1 || r.bottom>bounds.bottom+1) issues.push('Label overflow '+label.textContent);
    }
  }
  const edges = Array.from(svg.querySelectorAll('g.ie-edge'), g => {
    const {from,to,count} = g.dataset;
    const name = from+' → '+to;
    const path = g.querySelector('path');
    const length = path.getTotalLength();
    if(!length || getComputedStyle(path).markerEnd==='none') issues.push('Undirected '+name);
    const matrix = path.getScreenCTM();
    const point = distance => path.getPointAtLength(distance).matrixTransform(matrix);
    const inside = (p,r,pad) => p.x >= r.left+pad && p.x <= r.right-pad &&
                                p.y >= r.top+pad && p.y <= r.bottom-pad;
    if(!inside(point(0),byName.get(from),-2) || !inside(point(length),byName.get(to),-2))
      issues.push('Detached endpoint '+name);
    for(let k=1;k<24;k++) {
      const p=point(length*k/24);
      const crossed=nodes.find(n=>inside(p,n.rect,2));
      if(crossed) {
        issues.push(name+' crosses '+crossed.atom);
        break;
      }
    }
    const rect = box(g.querySelector('.ie-edge-label'));
    return {from,to,count:Number(count),title:g.querySelector('title').textContent,rect};
  });
  const boxes = [...nodes.map(n=>[n.atom,n.rect]), ...edges.map(e=>[e.from+' → '+e.to,e.rect])];
  for (const [i,[name,r]] of boxes.entries()) {
    if (!r.width || !r.height || r.left < bounds.left-1 || r.right > bounds.right+1 ||
        r.top < bounds.top-1 || r.bottom > bounds.bottom+1) issues.push('Missing or clipped '+name);
    for(const [other,s] of boxes.slice(0,i)) {
      if(Math.min(r.right,s.right)-Math.max(r.left,s.left)>1 &&
         Math.min(r.bottom,s.bottom)-Math.max(r.top,s.top)>1) issues.push(name+' overlaps '+other);
    }
  }
  return {nodes,edges,issues};
}

async function exercise(browser) {
  const page = await browser.newPage({viewport:{width:1440,height:950},acceptDownloads:true});
  const base = 'http://127.0.0.1:' + Number(process.env.PORT || 8791) + '/';
  const errors = [];
  page.on('pageerror',error=>errors.push(error.message));
  const click = sel => page.locator(sel).click();
  const open = async id => {
    await page.goto(base+'#'+id);
    await page.waitForSelector('#crumb :text("#'+id+'")');
    const response = await page.request.get(base+'api/case?id='+id);
    assert(response.ok());
    return response.json();
  };
  const save = async () => {
    const [file] = await Promise.all([page.waitForEvent('download'),click('#save')]);
    return JSON.parse(await fs.readFile(await file.path(),'utf8'));
  };
  const fits = async () => {
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),
           'Horizontal page overflow at '+page.viewportSize().width);
  };
  const diagram = sel => page.locator(sel+' .ie-diagram');
  async function verify(sel,frame,source='',relation='') {
    const figure = diagram(sel);
    await figure.waitFor({state:'visible'});
    const {nodes,edges,issues} = await figure.evaluate(inspect);
    const context = page.url()+' '+sel;
    const atoms = new Set(), pairs = new Map();
    if(source)atoms.add(source);
    for(const [name,values] of Object.entries(frame)) {
      if (!name.includes('.')) {
        if (!source && !relation) values.forEach(atom=>atoms.add(atom));
      } else if (!relation || name===relation) {
        for(const tuple of values) {
          if(source && tuple[0]!==source)continue;
          tuple.forEach(atom=>atoms.add(atom));
          const key = tuple[0]+' → '+tuple.at(-1);
          if(!pairs.has(key))pairs.set(key,[]);
          pairs.get(key).push(name+' · '+tuple.join(' → '));
        }
      }
    }
    assert.deepEqual(issues,[],context);
    const names = nodes.map(n=>n.atom);
    assert.equal(names.length,new Set(names).size,'Repeated atom in '+context);
    for(const node of nodes)assert(atoms.has(node.atom) && node.label.includes(node.atom),context);
    assert.deepEqual(new Set(names),atoms,'Missing atoms in '+context);
    if (!atoms.size)assert.match(await figure.innerText(),/no atoms/i);
    for(const edge of edges) {
      const key=edge.from+' → '+edge.to, tuples=pairs.get(key);
      assert(names.includes(edge.from)&&names.includes(edge.to),'Unknown endpoint '+key);
      assert(tuples,'Unexpected or duplicate edge '+key);
      assert.equal(edge.count,tuples.length,'Incorrect tuple count '+key);
      assert.deepEqual(edge.title.split('\n').sort(),tuples.sort(),'Tuple details for '+key);
      pairs.delete(key);
    }
    assert.equal(pairs.size,0,'Missing directed pairs in '+context);
    await fits();
    return nodes;
  }

  const tree=await open(24167);
  const root=tree.original.frames[0];
  const nodes=await verify('#before',root);
  const [parent,left,right]=root.Node.map(name=>nodes.find(n=>n.atom===name).rect);
  assert(left.top>parent.bottom && right.top>parent.bottom ||
         left.left>parent.right && right.left>parent.right,'Children must branch away from their parent');
  const graphWidth=()=>diagram('#before').locator('.ie-graph').evaluate(g=>g.getBoundingClientRect().width);
  const initialWidth=await graphWidth();
  await click('#before .ie-zoom-in');
  assert(await graphWidth()>initialWidth);
  await click('#before .ie-zoom-out');
  assert(Math.abs(await graphWidth()-initialWidth)<1);
  await page.setViewportSize({width:320,height:760});
  await click('#before .ie-fit');
  await verify('#before',root);
  assert(await diagram('#before').locator('.ie-canvas').evaluate(e=>e.scrollWidth<=e.clientWidth+1));
  await click('#copy');
  await verify('#after',root);
  assert(await page.isDisabled('#start'));
  await page.getByRole('button',{name:'Node.adj Node$1 → Node$0',exact:true}).click();
  const changed=structuredClone(root);
  changed['Node.adj'].push(['Node$1','Node$0']);
  await verify('#after',changed);
  await verify('#before',root);
  assert(await page.isEnabled('#start'));
  await page.getByRole('button',{name:'Remove Node$0 from Node and its dependent tuples'}).click();
  await verify('#after',{Node:['Node$1','Node$2'],'Node.adj':[]});
  await click('#restore');
  await verify('#after',tree.edited.frames[0]);
  await page.setViewportSize({width:1440,height:950});

  // Multiple parents, a directed cycle, a self-loop, an empty graph and ternary tuples.
  for(const id of [24069,22896,22879,6,52568]) {
    const row=await open(id);
    await verify('#before',row.original.frames[0]);
    await verify('#after',row.edited.frames[0]);
    if(id===6){
      const relation=diagram('#before').locator('.ie-relation');
      await relation.selectOption('Class.Groups');
      await verify('#before',row.original.frames[0],'','Class.Groups');
      await relation.selectOption({index:0});
      await verify('#before',row.original.frames[0]);
    }
  }

  const temporal=await open(58227);
  // t=2 wraps to frame one on the original two-frame loop.
  await verify('#before',temporal.original.frames[0]);
  await page.locator('#before').getByRole('button',{name:'View frame 2'}).click();
  await verify('#before',temporal.original.frames[1]);
  await click('#copy');
  await verify('#after',temporal.original.frames[0]);
  await page.locator('#after').getByRole('button',{name:'View frame 2'}).click();
  await verify('#after',temporal.original.frames[1]);
  await page.getByRole('button',{name:'Insert a copy after this frame'}).click();
  await verify('#after',temporal.original.frames[1]);
  await page.locator('#after').getByRole('button',{name:'View frame 1'}).click();
  await verify('#after',temporal.original.frames[0]);

  const dense=await open(26435);
  await page.setViewportSize({width:320,height:760});
  const frame=dense.original.frames[0];
  assert.equal(frame['State.trans'].length,2448);
  const focus=diagram('#before').locator('.ie-source');
  const from=await focus.inputValue();
  assert(frame.State.includes(from));
  await verify('#before',frame,from);
  const sourceInView = () => diagram('#before').evaluate(figure=>{
    const bounds=figure.querySelector('.ie-canvas').getBoundingClientRect();
    const selected=figure.querySelector('.ie-source').value;
    const node=[...figure.querySelectorAll('.ie-node')].find(g=>g.dataset.atom===selected);
    const rect=node.getBoundingClientRect();
    return rect.left>=bounds.left-1 && rect.right<=bounds.right+1 &&
           rect.top>=bounds.top-1 && rect.bottom<=bounds.bottom+1;
  });
  assert(await sourceInView(),'Selected source is offscreen');
  const popup=page.getByRole('dialog',{name:'Expanded instance diagram'});
  await click('#before .ie-expand');
  await popup.waitFor();
  await fits();
  await focus.selectOption(frame.State.find(s=>s!==from));
  const next=await focus.inputValue();
  await verify('#before',frame,next);
  assert(await sourceInView(),'Newly selected source is offscreen');
  await page.keyboard.press('Escape');
  await popup.waitFor({state:'detached'});
  assert.equal(await focus.inputValue(),next);
  assert(await page.locator('#before .ie-expand').evaluate(e=>e===document.activeElement));
  await focus.selectOption({index:0});
  await verify('#before',frame);
  await click('#before .ie-zoom-in');
  await fits();
  await page.setViewportSize({width:980,height:800});
  await fits();

  const largest=await open(11281);
  await click('#before .ie-expand');
  await popup.waitFor();
  await focus.selectOption({index:0});
  assert.equal((await verify('#before',largest.original.frames[0])).length,67);
  await popup.getByRole('button',{name:'Close'}).click();
  await popup.waitFor({state:'detached'});
  await fits();

  const demo=await open(59861);
  const original=await verify('#before',demo.original.frames[0]);
  const edited=await verify('#after',demo.edited.frames[0]);
  assert.match(original[0].label,/Protected/);
  assert.doesNotMatch(original[0].label,/Trash/);
  assert.match(edited[0].label,/Trash/);
  await click('#copy');
  await page.getByRole('button',{name:'Include File$0 in Trash'}).click();
  assert.match((await verify('#after',demo.edited.frames[0]))[0].label,/Trash/);
  await click('#start');
  await diagram('#witness').waitFor();
  await click('#yes');
  const question=(await save()).answers[0].instance.frames[0];
  await click('#history .answer summary');
  await verify('#history .answer',question);
  await click('#undo');
  await verify('#witness',question);
  assert.equal((await save()).answers.length,0);
  assert.deepEqual(errors,[]);
}

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM});
  try {
    await exercise(browser);
    console.log('Instance diagram geometry, tuples, editing and question history passed.');
  } finally {
    await browser.close();
  }
})().catch(error=>{console.error(error);process.exitCode=1});
