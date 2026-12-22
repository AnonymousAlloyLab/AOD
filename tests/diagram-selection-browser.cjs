// Run with PORT and CHROMIUM as in tests/browser.cjs.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');

async function exercise(browser) {
  const page = await browser.newPage({viewport:{width:1360,height:880},hasTouch:true});
  const errors = [];
  page.on('pageerror',e=>errors.push(e.message));
  const before = page.locator('#before .ie-diagram');
  const after = page.locator('#after .ie-diagram');
  const node = (side,atom) => side.locator('.ie-node[data-atom="'+atom+'"]');
  const edge = (side,from,to) => side.locator('.ie-edge[data-from="'+from+'"][data-to="'+to+'"]');
  const clickLabel = arrow => arrow.locator('.ie-edge-label').click({position:{x:5,y:8}});
  async function open(id) {
    await page.goto('http://127.0.0.1:'+Number(process.env.PORT || 8791)+'/#'+id);
    await page.waitForSelector('#crumb :text("#'+id+'")');
    await page.click('#jumpInstance');
  }
  async function onScreen(target) {
    assert(await target.evaluate(el=>{
      const box = el.getBoundingClientRect(), header = document.querySelector('.bar').getBoundingClientRect();
      return box.top>=header.bottom-1 && box.bottom<=innerHeight+1 &&
        box.left>=-1 && box.right<=innerWidth+1;
    }),target+' was pushed off screen');
  }
  async function rows(...expected) {
    // Wait for lazy list population and alignment. Measure without giving
    // Playwright a chance to scroll the matching button into view for us.
    await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
    for (const side of [before,after]) {
      const result = await side.locator('.ie-diff-list').evaluate(list=>{
        const selected = [...list.querySelectorAll('.ie-visit-change[aria-pressed=true]')];
        const box = list.getBoundingClientRect(), first = selected[0]?.getBoundingClientRect();
        return {
          shown:list.parentElement.open && first?.height>0 && first.top>=box.top-1 && first.bottom<=box.bottom+1,
          labels:selected.map(b=>b.textContent.replace(/^([+−])\s*/,'$1'))
        };
      });
      assert.deepEqual(result.labels,expected,page.url()+' '+side);
      if (expected.length) assert(result.shown,'First match hidden in '+side+' on '+page.url());
    }
    assert(await after.locator('.ie-undo-edit').isDisabled());
  }

  // An atom has its own entry and membership changes. Incident links
  // involve the same name but must not be included in the selection.
  await open(58227);
  await node(after,'File$0').click();
  await rows('+Atom · File$0 (File)','+File$0 ∈ Trash');
  assert(await after.locator('.ie-inspector :focus').isVisible());
  await before.locator('.ie-visit-change').filter({hasText:'File$0 ∈ Trash'}).click();
  await rows('+File$0 ∈ Trash');
  await page.keyboard.press('Escape');
  await rows();

  // A shared arrow includes both changed middle values. Hover alone
  // should leave the disclosure closed, and keyboard focus stays put.
  await open(6);
  const shared = edge(before,'Class$0','Group$2');
  await shared.locator('.ie-edge-label').hover({position:{x:5,y:8}});
  assert.equal(await page.locator('.ie-diff-details[open]').count(),0);
  await shared.press('Enter');
  await rows('−Class.Groups · Class$0 → Person$1 → Group$2','+Class.Groups · Class$0 → Person$0 → Group$2');
  assert(await shared.evaluate(g=>g===document.activeElement));
  await node(before,'Person$0').click();
  await rows();

  // Same endpoints, different fields. User.visible is unchanged on
  // Work$1 even though the edited arrow also carries User.profile.
  await open(21796);
  const bundled = edge(after,'User$0','Work$0');
  await clickLabel(bundled);
  await rows('+User.profile · User$0 → Work$0','+User.visible · User$0 → Work$0');
  assert.equal(await after.locator('.ie-delete-edge').count(),2);
  assert(await after.locator('.ie-delete-edge:focus').isVisible());
  await after.locator('.ie-relation').selectOption('User.visible');
  await clickLabel(bundled);
  await rows('+User.visible · User$0 → Work$0');
  await clickLabel(edge(before,'User$0','Work$1'));
  await rows();

  // Nonconsecutive changes deep in the long list must scroll into view.
  await page.setViewportSize({width:1080,height:720});
  await open(26435);
  const dense = edge(before,'State$0','State$11');
  await clickLabel(dense);
  const changes = [0,2,4,6,7,8,9,10,11].map(i=>'−State.trans · State$0 → Event$'+i+' → State$11');
  await rows(...changes);
  await onScreen(dense.locator('.ie-edge-label'));
  for (const side of [before,after]) await onScreen(side.locator('.ie-visit-change[aria-pressed=true]').first());
  // Stepping on either side scrolls both lists and preserves the full group.
  for (const [source,direction,index] of [[before,'Next',1],[after,'Previous',0]]) {
    await source.getByRole('button',{name:direction+' matching change'}).click();
    for (const side of [before,after]) {
      const marked = side.locator('.ie-visit-change[aria-pressed=true]');
      assert.equal(await marked.count(),changes.length);
      const current = marked.nth(index);
      assert.equal(await current.getAttribute('tabindex'),'0');
      assert(await current.evaluate(button=>{
        const list = button.closest('.ie-diff-list').getBoundingClientRect();
        const box = button.getBoundingClientRect();
        return box.top>=list.top-1 && box.bottom<=list.bottom+1;
      }));
    }
  }
  await after.locator('.ie-visit-change').filter({hasText:changes[1].slice(1)}).click();
  await rows(changes[1]);
  // Only this direction, including the addition on the very last row.
  await edge(after,'State$1','State$0').press('Space');
  await rows(...[10,11,16].map(i=>'−State.trans · State$1 → Event$'+i+' → State$0'),
    '+State.trans · State$1 → Event$1 → State$0');
  await page.keyboard.press('Escape');
  await rows();

  await page.setViewportSize({width:360,height:760});
  await open(59861);
  await page.click('#start');
  await page.click('#yes');
  await page.click('#editStep');
  await node(before,'File$0').tap();
  await rows('+File$0 ∈ Trash');
  await onScreen(node(before,'File$0'));
  await onScreen(before.locator('.ie-visit-change[aria-pressed=true]'));
  assert(await page.isEnabled('#askStep'));
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  assert.deepEqual(errors,[]);
}

(async()=>{
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM});
  try {
    await exercise(browser);
    console.log('Tree selections, matching change rows, filters, scrolling, focus and touch passed.');
  } finally {
    await browser.close();
  }
})().catch(error=>{console.error(error);process.exitCode=1});
