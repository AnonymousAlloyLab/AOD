// Run with PORT and CHROMIUM as in tests/browser.cjs.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const {resolve} = require('node:path');

async function exercise(browser) {
  const page = await browser.newPage({viewport:{width:1360,height:880},hasTouch:true});
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  const left=page.locator('#before .ie-diagram'), right=page.locator('#after .ie-diagram');
  const rows=side=>side.locator('.ie-visit-change');
  const related=side=>side.locator('.ie-related-changes');
  const atom=(side,name)=>side.locator('.ie-node[data-atom="'+name+'"]');
  const arrow=(side,from,to)=>side.locator('.ie-edge[data-from="'+from+'"][data-to="'+to+'"]');
  const paint=()=>page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))));
  async function open(id) {
    await page.goto('http://127.0.0.1:'+Number(process.env.PORT || 8791)+'/#'+id);
    await page.waitForSelector('#crumb :text("#'+id+'")');
    await page.click('#jumpInstance');
    assert(await related(left).isHidden());
  }
  async function check(label,count) {
    await paint();
    for (const side of [left,right]) {
      assert.equal(await related(side).getAttribute('aria-pressed'),'true');
      assert.equal(await side.locator('.ie-diff-title').textContent(),
        count+(count===1?' change':' changes')+' · '+label);
      assert.equal(await rows(side).count(),count);
      assert.equal(await side.locator('.ie-visit-change[tabindex="0"]').count(),Math.min(1,count));
    }
    const actual=await rows(left).allTextContents();
    assert.deepEqual(await rows(right).allTextContents(),actual);
    return actual;
  }

  // Person$0 has no direct change. Even with both trees filtered, include
  // changes involving it anywhere in a tuple, without duplicating loops.
  await open(6);
  for (const side of [left,right]) await side.locator('.ie-relation').selectOption('Person.Teaches');
  await atom(left,'Person$0').press('Enter');
  assert.equal(await page.locator('.ie-diff-details[open]').count(),0);
  await related(right).press('Space');
  const matches=await check('Person$0',12);
  assert(matches.every(text=>text.includes('Person$0')));
  assert.equal(matches.filter(text=>text.includes('→ Person$0 →')).length,7);
  assert.equal(matches.filter(text=>text.includes('Person$0 → Person$0')).length,1);
  assert(matches.includes('−Person.Tutors · Person$1 → Person$0'));
  assert(matches.includes('+Person.Tutors · Person$0 → Person$1'));
  // Keyboard navigation stays inside the subset. Locating a middle argument
  // changes the diagram filters but preserves the original list scope.
  await rows(left).first().press('End');
  assert(await rows(left).last().evaluate(el=>el===document.activeElement));
  await page.keyboard.press('Home');
  await page.keyboard.press('ArrowDown');
  assert(await rows(left).nth(1).evaluate(el=>el===document.activeElement));
  const tuple=rows(left).filter({hasText:'Class$0 → Person$0 → Group$2'});
  await tuple.press('Enter');
  assert.deepEqual(await check('Person$0',12),matches);
  assert(await tuple.evaluate(el=>el===document.activeElement));
  assert.equal(await left.locator('.ie-relation').inputValue(),'Class.Groups');
  assert.equal(await page.locator('g.ie-edge.ie-linked-selected').count(),2);
  await arrow(left,'Class$0','Group$2').press('Enter');
  assert.deepEqual(await check('Class$0 → Group$2',2),[
    '−Class.Groups · Class$0 → Person$1 → Group$2','+Class.Groups · Class$0 → Person$0 → Group$2'
  ]);
  await right.getByRole('button',{name:'Next matching change'}).click();
  for (const side of [left,right]) assert.equal(await rows(side).last().getAttribute('aria-current'),'true');
  await left.locator('.ie-all-changes').click();
  for (const side of [left,right]) assert.equal(await rows(side).count(),17);
  await page.keyboard.press('Escape');
  assert(await related(left).isHidden());

  // The selected arrow is a directed group of visible fields. Narrowing
  // the diagram recomputes the list and hiding the arrow clears the filter.
  await open(21796);
  await arrow(right,'User$0','Work$0').press('Enter');
  await related(right).click();
  await check('User$0 → Work$0',2);
  await right.locator('.ie-relation').selectOption('User.visible');
  assert.deepEqual(await check('User$0 → Work$0',1),['+User.visible · User$0 → Work$0']);
  await arrow(left,'User$0','Work$1').press('Enter');
  await check('User$0 → Work$1',0);
  assert(await left.getByText('No changes for this selection.').isVisible());
  await left.locator('.ie-relation').selectOption('Work.ids');
  assert(await related(left).isHidden());
  assert.equal(await rows(left).count(),12);

  // Both directions are visible alongside the membership and atom rows.
  await page.setViewportSize({width:1360,height:1080});
  await open(58227);
  await atom(right,'File$0').click();
  await related(right).click();
  assert.deepEqual(await check('File$0',4),[
    '+Atom · File$0 (File)','+File$0 ∈ Trash','+File.link · File$0 → File$2','+File.link · File$2 → File$0'
  ]);
  await page.click('#jumpInstance');
  await page.mouse.move(1,1);
  await paint();
  await page.screenshot({path:resolve(__dirname,'../.cache/visual-review/1360x1080-58227-related.png')});
  await rows(right).last().click();
  await check('File$0',4);
  assert.equal(await arrow(right,'File$2','File$0').getAttribute('aria-pressed'),'true');
  assert(await right.locator('.ie-undo-edit').isDisabled());
  await atom(right,'File$1').click();
  await check('File$1',3);
  await right.locator('.ie-membership[data-set="Protected"]').click();
  await check('File$1',2);
  await page.locator('#before').getByRole('button',{name:'View frame 2'}).click();
  assert(await related(left).isHidden());

  // Long lists must preserve original row IDs, including links outside
  // the selected source. Escape restores the complete list in both views.
  await page.setViewportSize({width:320,height:640});
  await open(26435);
  await atom(left,'State$0').tap();
  await paint();
  const box=await related(left).boundingBox();
  assert(box.y>=await page.locator('.bar').evaluate(el=>el.getBoundingClientRect().bottom));
  await related(left).tap();
  await check('State$0',275);
  await rows(left).filter({hasText:'State$1 → Event$1 → State$0'}).tap();
  await check('State$0',275);
  assert.equal(await left.locator('.ie-source').inputValue(),'State$1');
  await page.keyboard.press('Escape');
  for (const side of [left,right]) assert.equal(await rows(side).count(),2494);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  assert.deepEqual(errors,[]);
}

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM});
  try {
    await exercise(browser);
    console.log('Related changes, both directions, filters, keyboard, trace and touch passed.');
  } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1});
