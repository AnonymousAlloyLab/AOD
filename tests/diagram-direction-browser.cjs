// Run with PORT and CHROMIUM as in tests/browser.cjs.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');

async function exercise(browser) {
  const page=await browser.newPage({viewport:{width:1360,height:880},hasTouch:true});
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  const left=page.locator('#before .ie-diagram'), right=page.locator('#after .ie-diagram');
  const atom=(side,id)=>side.locator('.ie-node[data-atom="'+id+'"]');
  const button=(side,key)=>side.locator('.ie-directions button[data-direction="'+key+'"]');
  const rows=side=>side.locator('.ie-visit-change');
  const paint=()=>page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))));
  async function open(id) {
    await page.goto('http://127.0.0.1:'+Number(process.env.PORT || 8791)+'/#'+id);
    await page.waitForSelector('#crumb :text("#'+id+'")');
    await page.click('#jumpInstance');
  }

  // Compare actual SVG endpoints and full tuple labels independently. A
  // bundled arrow may cover many changes, and an unchanged arrow has none.
  async function check(id,key,before,after,count) {
    await paint();
    const match=(from,to)=>key==='loop' ? from===id && to===id :
      from!==to && (key==='incoming' ? to===id : from===id);
    for (const [side,expected] of [[left,before],[right,after]]) {
      assert.equal(await button(side,key).getAttribute('aria-pressed'),'true');
      const pairs=await side.locator('.ie-edge').evaluateAll(edges=>edges.map(e=>[e.dataset.from,e.dataset.to]));
      assert.equal(pairs.length,expected,page.url()+' '+key+' '+side);
      assert(pairs.every(pair=>match(...pair)));
      const nodes=await side.locator('.ie-node').evaluateAll(items=>items.map(n=>n.dataset.atom));
      assert.deepEqual(new Set(nodes),new Set([id,...pairs.flat()]));
    }
    const actual=await rows(left).allTextContents();
    assert.equal(actual.length,count);
    assert.deepEqual(await rows(right).allTextContents(),actual);
    for (const row of actual) {
      const tuple=row.split(' · ').at(-1).split(' → ');
      assert(tuple.length>1 && match(tuple[0],tuple.at(-1)),row);
    }
  }

  // The Tutors edge reverses and the edit adds a loop. Seven Groups
  // changes use this atom only in the middle, so no direction includes them.
  await open(6);
  const person='Person$0';
  await atom(left,person).press('Enter');
  await button(left,'incoming').press('Space');
  await check(person,'incoming',1,0,1);
  await rows(left).first().press('Enter');
  await check(person,'incoming',1,0,1);
  assert(await left.locator('.ie-edge[data-from="Person$1"] .ie-edge-label').evaluate(label=>{
    const canvas=label.closest('.ie-canvas'), frame=canvas.getBoundingClientRect();
    const box=label.getBoundingClientRect();
    return Math.abs(box.left+box.width/2-frame.left-canvas.clientWidth/2)<=1 &&
      Math.abs(box.top+box.height/2-frame.top-canvas.clientHeight/2)<=1;
  }));
  await button(right,'outgoing').click();
  await check(person,'outgoing',1,4,3);
  await right.locator('.ie-relation').selectOption('Person.Tutors');
  await check(person,'outgoing',1,1,1);
  await right.locator('.ie-edge[data-to="Person$1"]').press('Enter');
  assert.equal(await right.locator('.ie-visit-change[aria-pressed=true]').count(),1);
  await check(person,'outgoing',1,1,1);
  await right.locator('.ie-relation').selectOption('');
  await button(right,'loop').click();
  await check(person,'loop',0,1,1);
  await left.locator('.ie-related-changes').click();
  assert.equal(await rows(left).count(),12);
  assert.equal(await left.locator('.ie-node').count(),8);
  await button(left,'incoming').click();
  await button(left,'incoming').click();
  assert.equal(await rows(right).count(),12);
  assert.equal(await right.locator('.ie-node').count(),8);
  await button(right,'outgoing').click();
  await atom(right,'Class$0').press('Enter');
  assert.equal(await right.locator('.ie-directions [aria-pressed=true]').count(),0);
  assert.equal(await atom(right,'Class$0').getAttribute('aria-pressed'),'true');
  assert.equal(await right.locator('.ie-related-changes').getAttribute('aria-pressed'),'true');
  // A relation filter may hide the anchor in one or both unfiltered
  // trees. Keep the related list attached to this atom in either case.
  await atom(left,'Class$0').press('Enter');
  await button(left,'outgoing').click();
  await left.locator('.ie-relation').selectOption('Person.Tutors');
  await right.locator('.ie-related-changes').click();
  assert.equal(await atom(left,'Class$0').count(),0);
  assert.equal(await atom(right,'Class$0').getAttribute('aria-pressed'),'true');
  assert.equal(await right.locator('.ie-related-changes').getAttribute('aria-pressed'),'true');
  const related=await rows(right).allTextContents();
  assert(related.length>0 && related.every(row=>row.includes('Class$0')));
  await button(right,'outgoing').click();
  await right.locator('.ie-relation').selectOption('Person.Tutors');
  await left.locator('.ie-related-changes').click();
  assert.deepEqual(await rows(right).allTextContents(),related);
  for (const side of [left,right]) assert.equal(await side.locator('.ie-relation').inputValue(),'Person.Tutors');

  // The selected atom exists only in the edited frame. The original
  // retains a zero-count toggle but never gains a synthetic atom.
  await open(58227);
  await atom(right,'File$0').press('Enter');
  await button(right,'incoming').click();
  assert.equal(await left.locator('.ie-node').count(),0);
  assert.equal(await button(left,'incoming').textContent(),'0 in');
  assert.deepEqual(await rows(left).allTextContents(),['+File.link · File$2 → File$0']);
  await rows(left).first().click();
  assert.equal(await left.locator('.ie-missing').count(),1);
  await button(right,'outgoing').click();
  assert.deepEqual(await rows(left).allTextContents(),['+File.link · File$0 → File$2']);
  await page.locator('#before').getByRole('button',{name:'View frame 2'}).click();
  assert.equal(await page.locator('.ie-directions').count(),0);

  // One arrow carries two fields. Removing one tuple and undoing it
  // updates the filtered rows without changing the number of arrows.
  await open(21796);
  async function checkBundle(count) {
    await atom(right,'Work$0').press('Enter');
    await button(right,'incoming').click();
    await check('Work$0','incoming',0,1,count);
    await right.locator('.ie-edge[data-to="Work$0"]').press('Enter');
    assert.equal(await right.locator('.ie-visit-change[aria-pressed=true]').count(),count);
  }
  await checkBundle(2);
  await right.locator('.ie-delete-edge').first().click();
  await checkBundle(1);
  await right.locator('.ie-undo-edit').click();
  await checkBundle(2);

  // State$0 is the default source on the original, hiding every incoming
  // arrow. The edit's count should reveal all sources temporarily.
  await open(26435);
  const state='State$0', source=left.locator('.ie-source');
  assert.equal(await source.inputValue(),state);
  await atom(right,state).click();
  await button(right,'incoming').click();
  await check(state,'incoming',16,1,135);
  assert(await source.isDisabled());
  await rows(left).last().click();
  await check(state,'incoming',16,1,135);
  assert.equal(await source.inputValue(),'');
  await button(left,'outgoing').click();
  await check(state,'outgoing',16,1,132);
  await button(left,'loop').click();
  await check(state,'loop',1,1,7);
  await right.locator('.ie-all-changes').click();
  assert.equal(await source.inputValue(),state);
  assert.equal(await rows(left).count(),2494);
  assert(await right.locator('.ie-undo-edit').isDisabled());

  // An isolated peer retains the selected atom. Filtering must work even
  // when copying the original removes the entire list of changes.
  await page.setViewportSize({width:320,height:640});
  await open(24167);
  await atom(left,'Node$0').tap();
  await button(left,'outgoing').tap();
  await check('Node$0','outgoing',2,0,2);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  await left.locator('.ie-expand').tap();
  await button(left,'outgoing').press('Escape');
  assert(await left.isVisible());
  assert.equal(await page.locator('dialog[open] .ie-directions [aria-pressed=true]').count(),0);
  await left.locator('.ie-close').tap();
  await page.tap('#copy');
  await atom(right,'Node$1').tap();
  await button(right,'incoming').tap();
  await check('Node$1','incoming',1,1,0);
  await button(right,'incoming').press('Escape');
  assert.equal(await right.locator('.ie-node').count(),3);
  assert(await page.isDisabled('#start'));
  assert.deepEqual(errors,[]);
}

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM});
  try {
    await exercise(browser);
    console.log('Direction filters, grouped changes, source restoration, keyboard and touch passed.');
  } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1});
