// Run with PORT and CHROMIUM as in tests/browser.cjs.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');

async function exercise(browser) {
  const page=await browser.newPage({viewport:{width:1360,height:880},hasTouch:true});
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  const before=page.locator('#before .ie-diagram'), after=page.locator('#after .ie-diagram');
  const node=(side,name)=>side.locator('.ie-node[data-atom="'+name+'"]');
  const edge=(side,from,to)=>side.locator('.ie-edge[data-from="'+from+'"][data-to="'+to+'"]');
  const stroke=locator=>locator.evaluate(el=>getComputedStyle(el).stroke);
  async function open(id) {
    await page.goto('http://127.0.0.1:'+Number(process.env.PORT || 8791)+'/#'+id);
    await page.waitForSelector('#crumb :text("#'+id+'")');
    await page.click('#jumpInstance');
  }
  async function check(side,center,expected) {
    const state=await side.locator('.ie-graph').evaluate(svg=>{
      const items=[...svg.querySelectorAll('g.ie-node,g.ie-edge')];
      const key=({dataset:d})=>d.atom || d.from+' → '+d.to;
      const neighbors=items.filter(el=>el.hasAttribute('data-neighbor'));
      // Arrow labels are repainted over crossing paths by a second SVG layer.
      const overlays=[...svg.querySelectorAll('use[data-neighbor]')].map(use=>{
        const label=svg.querySelector(use.getAttribute('href'));
        return [key(label.closest('.ie-edge')),use.dataset.neighbor];
      });
      return {
        selected:items.filter(el=>el.matches('.ie-linked-selected')).map(key),
        pressed:items.filter(el=>el.matches('[aria-selected=true],[aria-pressed=true]')).map(key),
        neighbors:Object.fromEntries(neighbors.map(el=>[key(el),el.dataset.neighbor])),
        overlays:Object.fromEntries(overlays)
      };
    });
    const selected=center ? [center] : [];
    const overlays=Object.fromEntries(Object.entries(expected).filter(([name])=>name.includes(' → ')));
    assert.deepEqual(state,{selected,pressed:selected,neighbors:expected,overlays},page.url()+' '+side);
  }

  // The reversed Tutors arrow changes direction. A loop is one arrow,
  // and middle arguments of Class.Groups are not adjacent endpoints.
  await open(6);
  const person='Person$0';
  const original={'Person$1':'incoming','Person$1 → Person$0':'incoming',
    'Class$2':'outgoing','Person$0 → Class$2':'outgoing'};
  const tutors={'Person$1':'outgoing','Person$0 → Person$1':'outgoing','Person$0 → Person$0':'loop'};
  const removed=edge(before,'Person$1',person).locator('path');
  const removalColor=await stroke(removed);
  await node(before,person).click();
  await page.mouse.move(1,1);
  await check(before,person,original);
  await check(after,person,{...tutors,'Class$0':'outgoing','Class$1':'outgoing','Class$2':'outgoing',
    'Person$0 → Class$0':'outgoing','Person$0 → Class$1':'outgoing','Person$0 → Class$2':'outgoing'});
  // The halo and neighbor rim share the direction color. The line itself
  // keeps the removal color and dash pattern, even with the halo active.
  const incoming=await stroke(node(before,'Person$1').locator('.ie-box'));
  const outgoing=await stroke(node(before,'Class$2').locator('.ie-box'));
  assert.notEqual(incoming,outgoing);
  assert.equal(await stroke(before.locator('.ie-hit[data-neighbor=incoming]')),incoming);
  assert.equal(await stroke(before.locator('.ie-hit[data-neighbor=outgoing]')),outgoing);
  assert.equal(await stroke(removed),removalColor);
  assert.notEqual(await removed.evaluate(el=>getComputedStyle(el).strokeDasharray),'none');
  await after.locator('.ie-relation').selectOption('Person.Tutors');
  await check(before,person,original);
  await check(after,person,tutors);
  await edge(after,person,'Person$1').press('Enter');
  assert.equal(await page.locator('.ie-graph [data-neighbor]').count(),0);

  // A different middle argument changes a grouped arrow on both sides.
  await after.locator('.ie-relation').selectOption('');
  await node(after,'Class$0').press('Enter');
  await check(before,'Class$0',{'Group$2':'outgoing','Class$0 → Group$2':'outgoing'});
  await check(after,'Class$0',{'Person$0':'incoming','Person$0 → Class$0':'incoming',
    'Group$0':'outgoing','Group$1':'outgoing','Group$2':'outgoing',
    'Class$0 → Group$0':'outgoing','Class$0 → Group$1':'outgoing','Class$0 → Group$2':'outgoing'});
  assert.equal(await page.locator('.ie-edge[data-neighbor][data-diff=changed]').count(),2);

  // A reciprocal pair makes one neighbor. The other atom's loop is unrelated.
  await open(58227);
  await node(after,'File$0').press('Space');
  await check(before,null,{});
  await check(after,'File$0',{'File$2':'both','File$0 → File$2':'outgoing','File$2 → File$0':'incoming'});
  assert.match(await stroke(node(after,'File$2').locator('.ie-box')),/^url\(/);
  await node(after,'File$1').press('Enter');
  await check(after,'File$1',{'File$1 → File$1':'loop'});
  await page.keyboard.press('Escape');
  await check(after,null,{});

  // Selecting the isolated copy still reveals the removed arrows in the original.
  await page.setViewportSize({width:390,height:844});
  await open(24167);
  await node(after,'Node$0').tap();
  await check(after,'Node$0',{});
  await check(before,'Node$0',{'Node$1':'outgoing','Node$2':'outgoing',
    'Node$0 → Node$1':'outgoing','Node$0 → Node$2':'outgoing'});
  assert.equal(await before.locator('.ie-edge[data-neighbor][data-diff=removed]').count(),2);
  assert(await after.locator('.ie-undo-edit').isDisabled());

  // A newly drawn reverse link must use the new direction. Undo clears
  // the selection, and identical instances still have visible neighbors.
  await after.locator('.ie-draw-edge').tap();
  await node(after,'Node$1').tap();
  await node(after,'Node$0').tap();
  await node(before,'Node$0').tap();
  await check(after,'Node$0',{'Node$1':'incoming','Node$1 → Node$0':'incoming'});
  assert.equal(await after.locator('.ie-edge[data-neighbor][data-diff=added]').count(),1);
  await after.locator('.ie-undo-edit').tap();
  await check(before,null,{});
  await check(after,null,{});
  await page.tap('#copy');
  await node(after,'Node$1').tap();
  for (const side of [before,after]) {
    await check(side,'Node$1',{'Node$0':'incoming','Node$0 → Node$1':'incoming'});
  }
  assert(await page.isDisabled('#start'));
  assert.deepEqual(errors,[]);
}

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM});
  try {
    await exercise(browser);
    console.log('Paired neighbors, direction changes, loops, filtering and touch passed.');
  } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1;});
