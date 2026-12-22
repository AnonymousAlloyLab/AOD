// Run with PORT and CHROMIUM as in tests/browser.cjs.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');

async function exercise(browser) {
  const base = 'http://127.0.0.1:' + Number(process.env.PORT || 8791) + '/';
  const page = await browser.newPage({viewport:{width:1440,height:950}});
  const errors = [];
  page.on('pageerror',e=>errors.push(e.message));
  const open = async id => {
    await page.goto(base+'#'+id);
    await page.waitForSelector('#crumb :text("#'+id+'")');
  };
  const before = page.locator('#before .ie-diagram');
  const after = page.locator('#after .ie-diagram');
  const tool = name => after.locator('.ie-'+name);
  const node = atom => after.locator('.ie-node[data-atom="'+atom+'"]');
  const edge = (figure,a,b) => figure.locator('.ie-edge[data-from="'+a+'"][data-to="'+b+'"]');
  const changes = figure => figure.locator('.ie-node[data-diff],.ie-edge[data-diff]').evaluateAll(
    groups=>Object.fromEntries(groups.map(g=>{
      const {atom,from,to,diff} = g.dataset;
      const sign = {added:'+', removed:'−', changed:'Δ'}[diff];
      const label = Array.from(g.querySelectorAll('text'),t=>t.textContent).join(' ');
      if (!label.includes(sign)) throw Error('Missing visual cue '+sign+' in '+label);
      return [atom || from+' → '+to,diff];
    }))
  );
  async function compare(original={}, edited={}) {
    assert.deepEqual(await changes(before),original,page.url()+' original highlights');
    assert.deepEqual(await changes(after),edited,page.url()+' edited highlights');
  }

  async function oneChange(figure, pattern) {
    const details = figure.locator('.ie-diff-details');
    await details.locator('summary').click();
    const item = details.locator('.ie-diff-list li');
    await item.waitFor();
    assert.match(await item.innerText(),pattern);
    await details.locator('summary').click();
  }

  // One child and two arrows are missing. A reversed edge is a different
  // tuple, without any change to the memberships of its endpoints.
  await open(24167);
  const arrows = {'Node$0 → Node$1':'removed','Node$0 → Node$2':'removed'};
  const removed = {'Node$2':'removed',...arrows};
  await compare(removed);
  await page.click('#copy');
  await compare();
  await node('Node$1').dragTo(node('Node$0'));
  const reverse = {'Node$1 → Node$0':'added'};
  await compare({},reverse);
  await node('Node$0').click();
  await tool('remove-atom').click();
  await compare({'Node$0':'removed',...arrows});
  await tool('undo-edit').click();
  await compare({},reverse);
  await page.getByRole('button',{name:'Node.adj Node$1 → Node$0',exact:true}).click();
  await compare();
  await page.click('#restore');
  await compare(removed);

  // Empty contrasts, a self-loop and direct addition in the expanded graph.
  await open(22879);
  await compare({'Node$0':'removed','Node$0 → Node$0':'removed'});
  await page.click('#copy');
  await tool('expand').click();
  await tool('add-atom').click();
  await tool('create-atom').click();
  await compare({},{'Node$1':'added'});
  await tool('draw-edge').click();
  await node('Node$0').click();
  await node('Node$1').click();
  await tool('close').click();
  await compare({},{'Node$1':'added','Node$0 → Node$1':'added'});

  // Full tuple identity matters, including when only the middle atom
  // changed, and when one of two rows on the same arrow disappeared.
  await open(6);
  for (const figure of [before,after]) {
    assert.equal(await edge(figure,'Class$0','Group$2').getAttribute('data-diff'),'changed');
    assert.equal(await edge(figure,'Class$2','Group$1').getAttribute('data-diff'),'changed');
    assert.equal(await edge(figure,'Class$1','Group$1').getAttribute('data-diff'),null);
  }
  await page.click('#copy');
  await before.locator('.ie-relation').selectOption('Class.Groups');
  await compare();
  await edge(after,'Class$2','Group$1').locator('.ie-edge-label').click();
  await tool('delete-edge').filter({hasText:'Person$1'}).click();
  const grouped = {'Class$2 → Group$1':'changed'};
  await compare(grouped,grouped);
  await oneChange(after,/−\s*Class\.Groups · Class\$2 → Person\$1 → Group\$1/);
  await tool('undo-edit').click();
  await compare();

  // An added field shares a pair with an existing one. A relation filter
  // must not flag the unchanged field or hide the change from the full list.
  await open(21796);
  await page.click('#copy');
  const u = 'User$0', w = 'Work$1';
  await tool('draw-edge').click();
  await node(u).click();
  await node(w).click();
  await tool('edge-field').selectOption('User.profile');
  await tool('connect').click();
  const bundle = {'User$0 → Work$1':'changed'};
  await compare(bundle,bundle);
  await tool('relation').selectOption('User.visible');
  await compare(bundle);
  await oneChange(after,/\+\s*User\.profile · User\$0 → Work\$1/);
  await tool('relation').selectOption('User.profile');
  await compare(bundle,{'User$0 → Work$1':'added'});

  // A variable membership change must stay on the affected frame.
  await open(58227);
  await page.click('#copy');
  const frame = async (id,n) => {
    const tab = root => page.locator(root).getByRole('button',{name:'View frame '+n,exact:true});
    await tab(id).click();
    for (const side of ['#before','#after']) assert.equal(await tab(side).getAttribute('aria-pressed'),'true');
  };
  await frame('#before',2);
  await compare();
  await node('File$0').click();
  await tool('membership[data-set="Trash"]').click();
  const membership = {'File$0':'changed'};
  await compare(membership,membership);
  assert.match(await before.locator('.ie-node[data-atom="File$0"]').textContent(),/−\s*Trash/);
  assert.doesNotMatch(await node('File$0').textContent(),/Trash/);
  await frame('#after',1);
  await compare();
  await frame('#after',2);
  await compare(membership,membership);

  // Membership toggles from either representation feed both trees.
  await page.setViewportSize({width:360,height:760});
  await open(59861);
  await compare(membership,membership);
  assert.match(await node('File$0').textContent(),/\+\s*Trash/);
  assert.doesNotMatch(await before.locator('.ie-node[data-atom="File$0"]').textContent(),/Trash/);
  for (const figure of [before,after]) await oneChange(figure,/\+\s*File\$0 ∈ Trash/);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  await node('File$0').click();
  await tool('membership[data-set="Trash"]').click();
  await compare();
  await page.getByRole('button',{name:'Include File$0 in Trash',exact:true}).click();
  await compare(membership,membership);
  await page.click('#start');
  const standalone = async selector => {
    const figure = page.locator(selector+' .ie-diagram');
    await figure.waitFor();
    assert.equal(await figure.locator('.ie-diff-details').count(),0);
    assert.deepEqual(await changes(figure),{});
  };
  await standalone('#witness');
  await page.click('#yes');
  await page.click('#history .answer summary');
  await standalone('#history .answer');
  assert.deepEqual(errors,[]);
}

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM});
  try {
    await exercise(browser);
    console.log('Paired diagram highlighting, grouped tuples, live edits, frame changes and standalone views passed.');
  } finally {
    await browser.close();
  }
})().catch(error=>{console.error(error);process.exitCode=1});
