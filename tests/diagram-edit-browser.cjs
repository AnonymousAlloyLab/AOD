// Run with PORT and CHROMIUM as in tests/browser.cjs.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');

async function exercise(browser) {
  const base = 'http://127.0.0.1:' + Number(process.env.PORT || 8791) + '/';
  const page = await browser.newPage({viewport:{width:360,height:760}, hasTouch:true, acceptDownloads:true});
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  const open = async id => {
    await page.goto(base+'#'+id);
    await page.waitForSelector('#crumb :text("#'+id+'")');
  };
  const save = async () => {
    const [file] = await Promise.all([page.waitForEvent('download'),page.click('#save')]);
    return JSON.parse(await fs.readFile(await file.path(),'utf8'));
  };
  const frames = async () => (await save()).edited.instance.frames;
  const diagram = page.locator('#after .ie-diagram');
  const tool = cls => diagram.locator('.ie-'+cls);
  const node = atom => tool('node[data-atom="'+atom+'"]');
  const edge = (a,b) => tool('edge[data-from="'+a+'"][data-to="'+b+'"]');
  const membership = name => tool('membership[data-set="'+name+'"]');
  const inspectEdge = (a,b) => edge(a,b).locator('.ie-edge-label').click({position:{x:5,y:8}});
  const draw = async (a,b) => {
    await tool('draw-edge').click();
    await node(a).click();
    await node(b).click();
  };
  const readOnly = async selector => {
    const figure = page.locator(selector+' .ie-diagram');
    await figure.waitFor();
    assert.equal(await figure.locator('.ie-add-atom,.ie-draw-edge,.ie-node[role=button],.ie-edge[role=button]').count(),0);
  };

  // Start from an empty frame on a phone. A single atom can carry a self-loop.
  await open(22879);
  await readOnly('#before');
  await tool('add-atom').tap();
  assert.equal(await tool('new-type').inputValue(),'Node');
  await tool('create-atom').tap();
  const a = 'Node$0', b = 'Node$1';
  await tool('draw-edge').tap();
  await node(a).tap();
  await node(a).tap();
  assert.deepEqual(await frames(),[{Node:[a],'Node.adj':[[a,a]]}]);
  await inspectEdge(a,a);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  await tool('delete-edge').click();
  assert.equal(await edge(a,a).count(),0);
  assert.deepEqual((await frames())[0]['Node.adj'],[]);
  await node(a).press('Enter');
  await tool('remove-atom').press('Space');
  assert.equal(await tool('node').count(),0);
  await tool('undo-edit').press('Enter');
  assert(await node(a).isVisible());

  // Drag in a zoomed dialog, then edit the same graph through its matrix and labels.
  await page.setViewportSize({width:1440,height:940});
  await open(24167);
  await tool('expand').click();
  await tool('zoom-in').click();
  await node(a).dragTo(node(b));
  assert(await page.locator('#after dialog[open]').isVisible());
  assert(await edge(a,b).isVisible());
  await node(b).press('Space');
  assert(await tool('inspector').isVisible());
  await page.keyboard.press('Escape');
  assert(await tool('inspector').isHidden());
  await tool('close').click();
  const cell = page.locator('#after .ie-cell[aria-label="Node.adj Node$0 → Node$1"]');
  assert.equal(await cell.getAttribute('aria-pressed'),'true');
  await cell.click();
  assert.equal(await edge(a,b).count(),0);
  await draw(a,b);
  await draw(b,a);
  assert.equal(await cell.getAttribute('aria-pressed'),'true');
  const linked = await frames();
  assert.deepEqual(linked[0]['Node.adj'],[[a,b],[b,a]]);
  await node(a).click();
  await tool('remove-atom').click();
  assert.deepEqual(await frames(),[{Node:[b],'Node.adj':[]}]);
  await tool('undo-edit').click();
  assert.deepEqual(await frames(),linked);

  // Add a concrete subtype up to scope, then choose between two User → Work fields.
  await open(21796);
  await tool('add-atom').click();
  await tool('new-type').selectOption('User');
  await tool('create-atom').click();
  const [expanded] = await frames();
  const user = expanded.User.find(atom=>atom!=='User$0');
  assert(expanded.Source.includes(user));
  await tool('add-atom').click();
  assert(await tool('create-atom').isDisabled());
  await page.keyboard.press('Escape');
  await draw(user,'Work$0');
  await tool('edge-field').selectOption('User.visible');
  await tool('connect').click();
  const [connected] = await frames();
  assert.deepEqual(connected['User.profile'],expanded['User.profile']);
  assert.deepEqual(connected['User.visible'],[...expanded['User.visible'],[user,'Work$0']]);
  await node(user).click();
  await membership('Institution').click();
  const [changed] = await frames();
  assert(changed.Institution.includes(user) && !changed.User.includes(user));
  assert.deepEqual(changed['User.visible'],expanded['User.visible']);

  // Three distinct transitions share the same drawn endpoints.
  await open(26435);
  const from = 'State$0', to = 'State$1';
  const initial = await frames();
  assert.equal(await edge(from,to).getAttribute('data-count'),'2');
  await draw(from,to);
  await tool('middle').selectOption('Event$1');
  await tool('connect').click();
  assert.equal(await edge(from,to).getAttribute('data-count'),'3');
  const transitions = (await frames())[0]['State.trans'];
  assert.deepEqual(transitions.at(-1),[from,'Event$1',to]);
  await inspectEdge(from,to);
  assert.equal(await tool('delete-edge').count(),3);
  await tool('inspector').getByRole('button',{name:/Event\$1/}).click();
  assert.deepEqual(await frames(),initial);

  // A line crosses the visible loop label. The label must win the click.
  await open(26547);
  await edge('Component$1','Component$1').locator('.ie-edge-label').click();
  assert.match(await tool('delete-edge').textContent(), /Product\.parts/);
  await tool('delete-edge').click();
  assert.equal(await edge('Component$1','Component$1').count(),0);
  assert(await edge('Component$1','Workstation$1').isVisible());

  // A filtered branch hides a legal source and target. Ordered atoms
  // cannot be removed but remain valid endpoints for ternary relations.
  await open(7387);
  await tool('source').selectOption('Course$0');
  await node('Grade$0').click();
  assert.equal(await tool('remove-atom').count(),0);
  assert.equal(await node('Course$2').count(),0);
  await tool('draw-edge').click();
  await tool('endpoint').selectOption('Course$2');
  await tool('endpoint').selectOption('Grade$2');
  await tool('connect').click();
  assert.equal(await tool('source').inputValue(),'Course$2');
  assert(await edge('Course$2','Grade$2').isVisible());
  assert.deepEqual((await frames())[0]['Course.grades'].at(-1),['Course$2','Person$0','Grade$2']);
  await tool('add-atom').click();
  await tool('new-type').selectOption('Person');
  await tool('create-atom').click();
  assert(await node('Person$1').isVisible());

  // Temporal memberships vary by frame, while a static edge changes in both.
  await open(52568);
  await page.getByRole('button',{name:'Insert a copy after this frame'}).click();
  await node('Signal$0').click();
  await membership('Green').click();
  await inspectEdge('Track$0','Signal$0');
  await tool('delete-edge').click();
  const trace = await frames();
  assert.deepEqual(trace.map(f=>f.Green),[[],['Signal$0']]);
  assert.deepEqual(trace.map(f=>f['Track.signal']),[[],[]]);

  // Replacing a lone target requires confirmation and affects only the chosen frame.
  await open(58227);
  const [before] = await frames();
  await page.getByRole('button',{name:'Insert a copy after this frame'}).click();
  await draw('File$0','File$1');
  assert(await edge('File$0','File$2').isVisible());
  await diagram.getByRole('button',{name:'Replace edge'}).click();
  const [first,second] = await frames();
  assert.deepEqual(first,before);
  assert.deepEqual(second['File.link'].filter(([a])=>a==='File$0'),[['File$0','File$1']]);
  await node('File$0').click();
  await tool('remove-atom').click();
  const [untouched,pruned] = await frames();
  assert.deepEqual(untouched,before);
  assert.deepEqual(pruned.Trash,[]);
  assert.deepEqual(pruned['File.link'],[['File$1','File$1']]);

  await tool('add-atom').click();
  assert(await tool('create-atom').isDisabled());
  await tool('reuse').click();
  assert((await frames())[1].File.includes('File$0'));

  // Rebuild the demo edit in the graph and verify that Alloy sees it.
  await open(59861);
  const demo = await frames();
  await page.click('#copy');
  assert(await page.isDisabled('#start'));
  const file = node('File$0');
  await file.click();
  assert.equal(await membership('Protected').getAttribute('aria-pressed'),'true');
  assert.equal(await membership('Trash').getAttribute('aria-pressed'),'false');
  await membership('Trash').click();
  assert.match(await file.textContent(),/Trash/);
  assert.equal(await page.locator('#after .ie-toggle[data-focus="Trash-File$0"]').getAttribute('aria-pressed'),'true');
  await membership('Protected').click();
  assert.doesNotMatch(await file.textContent(),/Protected/);
  await tool('undo-edit').click();
  assert.deepEqual(await frames(),demo);
  await page.click('#start');
  await readOnly('#witness');
  await page.click('#yes');
  await page.click('#history .answer summary');
  await readOnly('#history .answer');
  assert.equal((await save()).answers.length,1);
  await page.click('#editStep');
  await file.click();
  await membership('Trash').click();
  assert(await page.isDisabled('#askStep'));
  assert.deepEqual((await save()).answers,[]);
  assert.deepEqual(errors,[]);
}

(async()=>{
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM});
  try {
    await exercise(browser);
    console.log('Direct diagram editing, synchronization, temporal frames and read-only questions passed.');
  } finally {
    await browser.close();
  }
})().catch(error=>{console.error(error);process.exitCode=1});
