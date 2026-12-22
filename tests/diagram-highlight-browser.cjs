// Run with PORT and CHROMIUM as in tests/browser.cjs.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');

async function exercise(browser) {
  const base = 'http://127.0.0.1:'+Number(process.env.PORT || 8791)+'/';
  const page = await browser.newPage({viewport:{width:1440,height:950}, hasTouch:true});
  const errors = [];
  page.on('pageerror',error=>errors.push(error.message));
  const open = async id => {
    await page.goto(base+'#'+id);
    await page.waitForSelector('#crumb :text("#'+id+'")');
    await page.click('#jumpInstance');
  };
  const before = page.locator('#before .ie-diagram');
  const after = page.locator('#after .ie-diagram');
  const node = (side,id) => side.locator('.ie-node[data-atom="'+id+'"]');
  const edge = (side,a,b) => side.locator('.ie-edge[data-from="'+a+'"][data-to="'+b+'"]');
  const label = (side,a,b) => edge(side,a,b).locator('.ie-edge-label');
  const leave = () => page.mouse.move(10,10);
  const point = {position:{x:5,y:8}};
  async function linked(state, left, right=left) {
    for (const [side,expected] of [[before,left],[after,right]]) {
      const matches = await side.locator('g:is(.ie-node,.ie-edge).ie-linked-'+state).evaluateAll(
        groups=>groups.map(({dataset:d})=>d.atom || d.from+' → '+d.to)
      );
      assert.deepEqual(matches,expected ? [expected] : [],page.url()+' '+state+' '+side);
    }
  }
  const hover = (a,b) => linked('hover',a,b);
  const selected = (a,b) => linked('selected',a,b);
  const paint = el => el.evaluate(item=>{
    const s = getComputedStyle(item);
    return [s.stroke,s.strokeWidth,s.fill,s.filter];
  });

  // Pointer feedback is transient. Clicking pins the match across trees.
  await open(24167);
  const a='Node$0', b='Node$1', c='Node$2';
  const counterpart = node(after,a).locator('.ie-box');
  const normal = await paint(counterpart);
  await node(before,a).hover();
  await hover(a);
  assert.notDeepEqual(await paint(counterpart),normal);
  await leave();
  await hover();
  await node(after,b).hover();
  await hover(b);
  await node(before,a).click();
  await leave();
  await selected(a);
  assert.notDeepEqual(await paint(counterpart),normal);
  await node(after,b).hover();
  await selected(a);
  await leave();
  await selected(a);
  await page.keyboard.press('Escape');
  await selected();
  await node(before,c).hover();
  await hover(c,null);
  await node(before,c).click();
  await selected(c,null);
  await before.locator('.ie-canvas').click({position:{x:12,y:12}});
  await selected();
  assert.equal(await before.locator('.ie-add-atom,.ie-remove-atom,.ie-delete-edge').count(),0);
  assert(await after.locator('.ie-undo-edit').isDisabled());

  // Keyboard activation on the original and the expanded edit.
  await node(before,a).press('ArrowRight');
  await linked('focus',b);
  await page.keyboard.press('Enter');
  await selected(b);
  await page.keyboard.press('Escape');
  await after.locator('.ie-expand').click();
  await node(after,b).press('Space');
  await selected(b);
  assert(await after.locator('.ie-remove-atom').isVisible());
  await page.keyboard.press('Escape');
  await selected();
  await after.locator('.ie-close').click();

  // Exercise the curved line itself and its transparent click target,
  // independently of the text label and the editor's inspector.
  await page.click('#copy');
  for (const side of [before,after]) {
    const path = edge(side,a,b).locator('path').first();
    const {x,y} = await path.evaluate(p=>{
      const midpoint = p.getPointAtLength(p.getTotalLength()/2).matrixTransform(p.getScreenCTM());
      return {x:midpoint.x,y:midpoint.y};
    });
    await page.mouse.move(x,y);
    await hover(a+' → '+b);
    await page.mouse.click(x,y);
    await leave();
    await selected(a+' → '+b);
    await page.keyboard.press('Escape');
    await selected();
  }
  assert(await page.isDisabled('#start'));
  await edge(before,a,b).press('Space');
  await selected(a+' → '+b);
  await page.keyboard.press('Escape');
  await selected();

  // The same directed relation remains linked when middle atoms differ.
  await open(6);
  const from='Class$0', to='Group$2', pair=from+' → '+to;
  const route = edge(after,from,to).locator('path').first();
  const resting = await paint(route);
  await label(before,from,to).hover(point);
  await hover(pair);
  assert.notDeepEqual(await paint(route),resting);
  await label(before,from,to).click(point);
  await leave();
  await selected(pair);
  await page.keyboard.press('Escape');
  await selected();
  await label(after,from,to).hover(point);
  await hover(pair);
  await label(after,from,to).click(point);
  await selected(pair);
  await after.locator('.ie-delete-edge').click();
  assert.equal(await edge(after,from,to).count(),0);
  assert.equal(await edge(before,from,to).count(),1);
  await after.locator('.ie-undo-edit').click();
  await label(before,'Person$1','Person$0').hover(point);
  await hover('Person$1 → Person$0',null);

  // User.visible and User.profile share endpoints here. Hiding the
  // common field must not cause the other field to match on its own.
  await open(21796);
  const user='User$0', work='Work$1', bundle=user+' → '+work;
  assert.equal(await edge(after,user,work).getAttribute('data-count'),'2');
  await label(after,user,work).hover(point);
  await hover(bundle);
  await label(after,user,work).click(point);
  assert.match(await after.locator('.ie-selection').textContent(),/User\.profile/);
  assert.doesNotMatch(await before.locator('.ie-selection').textContent(),/User\.profile/);
  await page.keyboard.press('Escape');
  await after.locator('.ie-relation').selectOption('User.profile');
  await label(after,user,work).hover(point);
  await hover(null,bundle);
  await after.locator('.ie-relation').selectOption('User.visible');
  await label(after,user,work).hover(point);
  await hover(bundle);

  await label(before,user,work).click(point);
  await selected(bundle);
  await before.locator('.ie-relation').selectOption('Work.ids');
  assert.equal(await edge(after,user,work).count(),1);
  await selected();

  // Touch selection on a phone must not edit a membership or invalidate
  // the dialogue. Follow-up questions are independent of the comparison.
  await page.setViewportSize({width:360,height:760});
  await open(59861);
  await node(before,'File$0').tap();
  await selected('File$0');
  assert(await after.locator('.ie-undo-edit').isDisabled());
  await page.click('#start');
  const question = page.locator('#witness .ie-diagram');
  await question.waitFor();
  assert.equal(await question.locator('.ie-linked-hover,.ie-linked-selected').count(),0);
  await page.click('#yes');
  await page.click('#editStep');
  await node(after,'File$0').tap();
  await selected('File$0');
  assert(await page.isEnabled('#askStep'));
  assert(await after.locator('.ie-undo-edit').isDisabled());
  assert.deepEqual(errors,[]);
}

(async()=>{
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM});
  try {
    await exercise(browser);
    console.log('Paired atom and relation highlights, keyboard, selection, filters and touch passed.');
  } finally {
    await browser.close();
  }
})().catch(error=>{console.error(error);process.exitCode=1});
