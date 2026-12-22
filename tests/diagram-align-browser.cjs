// Run with PORT and CHROMIUM as in tests/browser.cjs.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');

async function exercise(browser) {
  const base = 'http://127.0.0.1:'+Number(process.env.PORT || 8791)+'/';
  const desktop = {width:1440,height:950};
  const page = await browser.newPage({viewport:desktop});
  const errors = [];
  page.on('pageerror',error=>errors.push(error.message));
  const before = page.locator('#before .ie-diagram');
  const after = page.locator('#after .ie-diagram');
  const canvas = side => side.locator('.ie-canvas');
  const click = (side,tool) => side.locator('.ie-'+tool).click();
  async function open(id) {
    await page.goto(base+'#'+id);
    await page.waitForSelector('#crumb :text("#'+id+'")');
    await page.click('#jumpInstance');
  }

  // Compare rendered centers relative to the scrolling windows. Equal SVG
  // coordinates alone would miss drift from scaling, centering or scrolling.
  async function aligned(minShared) {
    const [left,right] = await page.evaluate(async()=>{
      for (let i=0;i<3;i++) await new Promise(requestAnimationFrame);
      return ['#before','#after'].map(side=>{
        const frame = document.querySelector(side+' .ie-canvas');
        const bounds = frame.getBoundingClientRect();
        const scale = frame.querySelector('svg.ie-graph').getScreenCTM().a;
        const positions = {};
        for (const box of frame.querySelectorAll('.ie-node rect.ie-box')) {
          const {x,y,width,height} = box.getBoundingClientRect();
          positions[box.parentNode.dataset.atom] = [x+width/2-bounds.x,y+height/2-bounds.y];
        }
        return {scale,positions,top:bounds.top,x:frame.scrollLeft,y:frame.scrollTop};
      });
    });
    const close = (a,b,what,tolerance=1) => assert(Math.abs(a-b)<=tolerance,
      page.url()+' '+what+' differs ('+a+' vs '+b+')');
    if (page.viewportSize().width===desktop.width) close(left.top,right.top,'desktop canvas top');
    close(left.scale,right.scale,'scale',0.001);
    const shared = Object.keys(left.positions).filter(atom=>atom in right.positions);
    assert(shared.length>=minShared,'Too few shared atoms on '+page.url());
    for (const atom of shared) {
      close(left.positions[atom][0],right.positions[atom][0],atom+' x');
      close(left.positions[atom][1],right.positions[atom][1],atom+' y');
    }
    return left;
  }

  // A missing child and missing arrows must not collapse the edited branch.
  await open(24167);
  const initial = await aligned(2);
  assert.equal(await after.locator('.ie-node[data-atom="Node$2"]').count(),0);
  await click(before,'zoom-in');
  assert((await aligned(2)).scale>initial.scale);
  await click(after,'zoom-out');
  assert(Math.abs((await aligned(2)).scale-initial.scale)<0.001);
  await page.click('#copy');
  await aligned(3);
  await after.locator('.ie-node[data-atom="Node$1"]').click();
  await click(after,'remove-atom');
  await aligned(2);
  await click(after,'undo-edit');
  await aligned(3);

  await open(22879);
  await aligned(0);
  await click(after,'zoom-in');
  assert.equal(Object.keys((await aligned(0)).positions).length,1);
  assert.equal(await after.locator('.ie-node').count(),0);

  // Membership labels and the temporal controls can have different heights.
  await open(59861);
  await aligned(1);
  await before.locator('.ie-diff-summary').click();
  await before.locator('.ie-diff-list li').waitFor();
  await aligned(1);
  await before.locator('.ie-diff-summary').click();
  await open(52568);
  await aligned(2);
  await open(6);
  await aligned(8);
  await before.locator('.ie-relation').selectOption('Class.Groups');
  await aligned(2);

  // Exercise real scroll events in both directions, then a pointer drag
  // that starts on blank background, not on a draggable atom.
  await open(26435);
  const dense = await aligned(5);
  const bounds = await canvas(after).boundingBox();
  for (const atom of ['State$0','State$1','Event$0','Event$1','Event$2']) {
    const [x,y] = dense.positions[atom];
    assert(x>0 && x<bounds.width && y>0 && y<bounds.height,atom+' is offscreen at first');
  }
  for (let i=0;i<6;i++) {
    await click(after,'zoom-in');
    if (await canvas(after).evaluate(c=>c.scrollWidth-c.clientWidth>160 && c.scrollHeight-c.clientHeight>160)) break;
  }
  await aligned(2);
  await canvas(before).evaluate(c=>c.scrollTo(0,40));
  const down = await aligned(2);
  assert.equal(down.y,40,'Dense diagram did not scroll vertically');
  // Stay clear of the scroll limits so the next gesture can move both axes.
  const target = await canvas(after).evaluate(c=>{
    const x = Math.floor((c.scrollWidth-c.clientWidth)/2);
    const y = Math.floor((c.scrollHeight-c.clientHeight)/2);
    c.scrollTo(x,y);
    return {x,y};
  });
  const start = await aligned(2);
  assert(target.x>50 && target.y>60,'Dense graph needs scrollable space on both axes');
  assert(Math.abs(start.x-target.x)<=1 && Math.abs(start.y-target.y)<=1,'Edited scroll did not reach original');
  await click(after,'draw-edge');
  const point = await canvas(after).evaluate(c=>{
    const r = c.getBoundingClientRect();
    for (let y=r.top+90;y<r.bottom-20;y+=10) {
      for (let x=r.left+90;x<r.right-20;x+=10) {
        if (document.elementFromPoint(x,y)?.matches('.ie-canvas,svg.ie-graph')) return {x,y};
      }
    }
  });
  assert(point,'No blank canvas area for a pan gesture');
  await page.mouse.move(point.x,point.y);
  await page.mouse.down();
  await page.mouse.move(point.x-40,point.y-50,{steps:8});
  await page.mouse.up();
  const moved = await aligned(2);
  assert(moved.x>start.x+25 && moved.y>start.y+35,'Dragging the background did not pan both trees');
  assert(await after.locator('.ie-undo-edit').isDisabled(),'Panning mutated the instance');

  assert.equal(await after.locator('.ie-draw-edge').getAttribute('aria-pressed'),'true');
  await page.keyboard.press('Escape');
  await click(before,'expand');
  await click(before,'zoom-out');
  await click(before,'close');
  await page.locator('#before dialog').waitFor({state:'detached'});
  await aligned(2);
  await page.setViewportSize({width:360,height:760});
  await click(after,'fit');
  await aligned(2);
  for (const side of [before,after]) assert(await canvas(side).evaluate(c=>c.scrollWidth<=c.clientWidth+1));
  await page.setViewportSize(desktop);
  await aligned(2);
  assert.deepEqual(errors,[]);
}

(async()=>{
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM});
  try {
    await exercise(browser);
    console.log('Paired atom alignment, zoom, scrolling, drag panning and responsive resizing passed.');
  } finally {
    await browser.close();
  }
})().catch(error=>{console.error(error);process.exitCode=1});
