// Run with PORT and CHROMIUM as in tests/browser.cjs.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');

async function exercise(browser) {
  const page = await browser.newPage({viewport:{width:1360,height:880},hasTouch:true});
  const errors = [];
  page.on('pageerror',e=>errors.push(e.message));
  const before = page.locator('#before .ie-diagram');
  const after = page.locator('#after .ie-diagram');
  async function open(id) {
    await page.goto('http://127.0.0.1:'+Number(process.env.PORT || 8791)+'/#'+id);
    await page.waitForSelector('#crumb :text("#'+id+'")');
    await page.click('#jumpInstance');
  }
  async function choose(side,text,action='click') {
    if (await side.locator('.ie-diff-details:not([open])').count()) {
      await side.locator('.ie-diff-summary').click();
    }
    const button = side.locator('.ie-diff-list li button').filter({hasText:text});
    if (action==='Enter') await button.press('Enter');
    else if (action==='tap') await button.tap();
    else await button.click();
    await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
    assert.equal(await button.getAttribute('aria-pressed'),'true',text);
    assert.equal(await side.locator('.ie-diff-list [aria-pressed=true]').count(),1);
    assert(await after.locator('.ie-undo-edit').isDisabled());
    assert(await after.locator('.ie-inspector').isHidden());
  }

  // Check the actual position, including roots and outermost lanes. A null
  // target is a dashed empty slot, not another clickable atom or arrow.
  async function selected(left,right=left) {
    for (const [side,wanted] of [[before,left],[after,right]]) {
      const actual = await side.locator('g.ie-linked-selected,.ie-missing').evaluateAll(groups=>groups.map(g=>{
        const {atom,from,to} = g.dataset;
        const c = g.closest('.ie-canvas'), frame = c.getBoundingClientRect();
        const missing = g.matches('.ie-missing');
        const box = (missing ? g : g.querySelector('.ie-box,.ie-edge-label')).getBoundingClientRect();
        const dx = box.left+box.width/2-frame.left-c.clientWidth/2;
        const dy = box.top+box.height/2-frame.top-c.clientHeight/2;
        return {name:missing ? null : atom || from+' → '+to,centered:Math.abs(dx)<=1 && Math.abs(dy)<=1};
      }));
      assert.deepEqual(actual,wanted===undefined ? [] : [{name:wanted,centered:true}],page.url()+' '+side);
    }
  }

  await open(24167);
  await choose(after,'Atom · Node$2');
  await selected('Node$2',null);
  await before.locator('.ie-diff-summary').click();
  await before.locator('.ie-diff-list button').first().press('ArrowDown');
  assert.match(await page.locator(':focus').textContent(),/Node\$0 → Node\$1/);
  await choose(before,'Node$0 → Node$1','Enter');
  await selected('Node$0 → Node$1',null);
  await page.keyboard.press('Escape');
  await selected();
  assert.equal(await page.locator('.ie-diff-list [aria-pressed=true]').count(),0);
  assert.equal(await page.locator('.ie-locating').count(),0);

  // A changed middle column still maps to the shared directed arrow.
  await open(6);
  await before.locator('.ie-relation').selectOption('Person.Teaches');
  await after.locator('.ie-relation').selectOption('Person.Tutors');
  await before.locator('.ie-expand').click();
  await choose(before,'Class$0 → Person$1 → Group$2');
  await selected('Class$0 → Group$2');
  await before.locator('.ie-close').click();
  await choose(after,'Class$0 → Person$0 → Group$2');
  await selected('Class$0 → Group$2');

  // The original has only User.visible between these endpoints.
  await open(21796);
  await choose(before,'Atom · Id$2');
  await selected(null,'Id$2');
  await choose(after,'User.profile · User$0 → Work$1');
  await selected(undefined,'User$0 → Work$1');

  await open(26435);
  assert.equal(await before.locator('.ie-source').inputValue(),'State$0');
  // This bundled arrow starts far below the visible area. The empty
  // counterpart should follow it, without creating a second arrow.
  await choose(before,'State$0 → Event$0 → State$11');
  await selected('State$0 → State$11',null);
  const [y1,y2] = await page.locator('#before .ie-canvas,#after .ie-canvas')
    .evaluateAll(canvases=>canvases.map(c=>c.scrollTop));
  assert(y1>0 && Math.abs(y1-y2)<=1,'Both canvases should pan to the offscreen arrow');
  await choose(after,'State$1 → Event$1 → State$0');
  await selected('State$1 → State$0');

  await open(58227);
  await choose(before,'File$1 → File$1');
  await selected(null,'File$1 → File$1');
  await page.locator('#before').getByRole('button',{name:'View frame 2'}).click();
  await selected();
  assert.equal(await page.locator('.ie-diff-list [aria-pressed=true]').count(),0);

  await page.setViewportSize({width:360,height:760});
  await open(59861);
  await page.click('#start');
  await page.click('#yes');
  await page.click('#editStep');
  await choose(after,'File$0 ∈ Trash','tap');
  await selected('File$0');
  assert(await page.isEnabled('#askStep'));
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  assert.deepEqual(errors,[]);
}

(async()=>{
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM});
  try {
    await exercise(browser);
    console.log('Change list navigation, linked centering, filters, keyboard and touch passed.');
  } finally {
    await browser.close();
  }
})().catch(error=>{console.error(error);process.exitCode=1});
