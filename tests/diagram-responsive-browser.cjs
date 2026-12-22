// Run with PORT and CHROMIUM as in tests/browser.cjs. Screenshots stay local.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const {mkdir} = require('node:fs/promises');
const {resolve} = require('node:path');

const base = 'http://127.0.0.1:'+Number(process.env.PORT || 8791)+'/#';
const output = resolve(__dirname,'../.cache/visual-review');
const sizes = [[320,640],[390,844],[768,1024],[1360,880],[1920,1080]];

async function exercise(browser,width,height) {
  const touch = width<=768;
  const page = await browser.newPage({viewport:{width,height},isMobile:touch,hasTouch:touch,
    deviceScaleFactor:touch ? 2 : 1});
  const errors = [];
  page.on('pageerror',e=>errors.push(e.message));
  const before = page.locator('#before');
  for (const id of [24167,6,26435,11281]) {
    const name = width+'x'+height+'-'+id;
    const snap = async state => {
      await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
      await page.screenshot({path:resolve(output,name+'-'+state+'.png'),scale:'css'});
      const pageWidth = await page.evaluate(()=>document.documentElement.scrollWidth);
      assert(pageWidth<=width,name+' '+state+' overflow: '+pageWidth+'px');
    };
    await page.goto(base+id);
    await page.waitForSelector('#crumb :text("#'+id+'")');
    await page.click('#jumpInstance');
    await snap('pair');
    const [bar,card] = await before.evaluate(el=>[
      document.querySelector('.bar').getBoundingClientRect().bottom,
      el.closest('.card').getBoundingClientRect().top
    ]);
    assert(card>=bar-1 && card<height,name+' expected card top '+card+' between '+bar+' and '+height);

    if (width===1920 && id===6) {
      assert(await before.locator('.ie-canvas').evaluate(c=>
        c.scrollWidth<=c.clientWidth+1 && c.scrollHeight<=c.clientHeight+1),
        name+' full desktop should show the entire classroom');
      await before.locator('.ie-node[data-atom="Person$0"]').click();
      await page.mouse.move(10,10);
      assert.deepEqual(await page.locator('.ie-directions').allTextContents(),['1 in 1 out','4 out 1 loop']);
      await snap('neighbors');
      await page.keyboard.press('Escape');
      for (const side of ['before','after']) {
        await page.locator('#'+side+' .ie-relation').selectOption('Class.Groups');
        await page.click('#'+side+' .ie-diff-summary');
      }
      await before.locator('.ie-visit-change').filter({hasText:'Class$0 → Person$1 → Group$2'}).click();
      assert.equal(await page.locator('.ie-visit-change[aria-pressed=true]').count(),2);
      await page.mouse.move(10,10);
      await snap('change');
      await before.locator('.ie-edge[data-from="Class$0"][data-to="Group$2"] .ie-edge-label')
        .click({position:{x:5,y:8}});
      await page.mouse.move(10,10);
      assert.equal(await page.locator('.ie-visit-change[aria-pressed=true]').count(),4);
      const [left,right]=await page.locator('.ie-visit-change[aria-current=true]').evaluateAll(
        buttons=>buttons.map(b=>b.getBoundingClientRect().top));
      assert(Math.abs(left-right)<=1,'Matching rows should line up across both trees');
      await snap('selection');
    }
    if (width===1360 && id===6) {
      await before.locator('.ie-node[data-atom="Person$0"]').click();
      await before.locator('.ie-directions button[data-direction="outgoing"]').click();
      await page.mouse.move(10,10);
      await snap('outgoing');
      // Start the independent hover comparison with both cards in view.
      await page.reload();
      await page.waitForSelector('#crumb :text("#6")');
      await page.click('#jumpInstance');
      for (const side of ['before','after']) {
        await page.locator('#'+side+' .ie-relation').selectOption('Person.Teaches');
      }
      await before.locator('.ie-edge[data-from="Person$0"][data-to="Class$2"] .ie-edge-label')
        .click({position:{x:5,y:8}});
      await page.locator('#after .ie-node[data-atom="Person$0"]').hover();
      assert.equal(await page.locator('g.ie-edge.ie-linked-selected').count(),2);
      assert.equal(await page.locator('g.ie-node.ie-linked-hover').count(),2);
      await snap('compare');
    }
    if (width===768 && id===26435) {
      await before.locator('.ie-node[data-atom="State$0"]').tap();
      await snap('source');
      const [left,right]=await page.locator('.ie-visit-change[aria-pressed=true]').evaluateAll(
        buttons=>buttons.map(b=>b.getBoundingClientRect().top));
      assert(Math.abs(left-right)<=1,'Wrapped filters should leave the matching membership rows level');
      const [a,b]=await page.locator('.ie-change-filters').evaluateAll(
        bars=>bars.map(bar=>bar.getBoundingClientRect().bottom));
      assert(Math.abs(a-b)<=1,'Related controls should line up when only one side has a source filter');
      assert.deepEqual(await page.locator('.ie-directions').allTextContents(),['0/16 in 16 out 1 loop','1 in 1 out 1 loop']);
      const incoming=before.locator('.ie-directions button[data-direction="incoming"]');
      await incoming.tap();
      await snap('incoming');
      const control=await incoming.boundingBox();
      assert(control.y>=bar && control.y+control.height<=height,name+' filter obscured');
      assert(await before.locator('.ie-canvas').evaluate(c=>c.scrollWidth<=c.clientWidth+1),
        name+' incoming branch should fit the pane width');
    }
    if (width<=705 && (id===24167 || id===6)) {
      const atom = id===24167 ? 'Node$0' : 'Person$0';
      const selector = '.ie-node[data-atom="'+atom+'"]';
      await before.locator(selector).tap();
      for (const [from,to] of [['before','after'],['after','before']]) {
        await page.locator('#'+from+' .ie-peer').tap();
        await snap(to);
        // Reading geometry must not scroll the selected atom into view for us.
        const visible = await page.locator('#'+to+' '+selector+'.ie-linked-selected').evaluate(el=>{
          const box = el.getBoundingClientRect();
          const canvas = el.closest('.ie-canvas').getBoundingClientRect();
          const bar = document.querySelector('.bar').getBoundingClientRect();
          return box.top>=Math.max(canvas.top,bar.bottom)-1 && box.bottom<=Math.min(canvas.bottom,innerHeight)+1 &&
            box.left>=Math.max(canvas.left,0)-1 && box.right<=Math.min(canvas.right,innerWidth)+1;
        });
        assert(visible,name+' selection hidden in '+to);
      }
      if (id===24167) {
        await before.locator('.ie-peer').tap();
        await page.locator('#after '+selector).tap();
        await snap('edit');
      } else {
        const finder=page.locator('#after .ie-find');
        await finder.evaluate(el=>el.scrollIntoView({block:'end'}));
        await finder.selectOption('Person$1');
        await snap('locate');
        const pin=await page.locator('#after .ie-node.ie-linked-selected').boundingBox();
        assert(pin.y>=bar && pin.y+pin.height<=height,name+' Find left atom outside screen');
      }
    }

    if ((id===26435 && width<=705) || (id===11281 && width>=1360)) {
      await before.locator('.ie-expand').click();
      const wide = before.locator('dialog[open]');
      await wide.locator('.ie-source').selectOption({label:'All sources'});
      await wide.locator('.ie-fit').click();
      await snap('fit');
      const dimensions = await wide.locator('.ie-canvas').evaluate(c=>
        [c.scrollWidth-c.clientWidth,c.scrollHeight-c.clientHeight]);
      assert(dimensions.every(n=>n<=1),name+' Fit overflow in x,y: '+dimensions);
      assert(await wide.evaluate(dialog=>dialog.scrollHeight<=dialog.clientHeight+1),
        name+' overview clipped by dialog');
      await wide.locator('.ie-actual').click();
      await snap('actual');
      const scale = await wide.locator('svg.ie-graph').evaluate(svg=>svg.getScreenCTM().a);
      assert(Math.abs(scale-1)<.001,name+' expected 100%, got '+scale);
      const inView = el => {
        const box=el.getBoundingClientRect(), frame=el.closest('.ie-canvas').getBoundingClientRect();
        return box.top>=frame.top-1 && box.bottom<=frame.bottom+1 &&
          box.left>=frame.left-1 && box.right<=frame.right+1;
      };
      assert(await wide.locator('.ie-node[data-root=true]').first().evaluate(inView),name+' missed root after reset');
      await wide.locator('.ie-fit').click();
      const atom = await wide.locator('.ie-find option').last().getAttribute('value');
      await wide.locator('.ie-find').selectOption(atom);
      const found=wide.locator('.ie-node.ie-linked-selected');
      assert.equal(await found.getAttribute('data-atom'),atom);
      assert(await found.evaluate(inView),name+' did not reach '+atom);
      await snap('find');
      assert(await wide.evaluate(dialog=>dialog.scrollHeight<=dialog.clientHeight+1),
        name+' selected atom and change filters overflow the expanded view');
      await wide.locator('.ie-close').click();
    }
  }
  assert.deepEqual(errors,[]);
  await page.close();
}

(async()=>{
  await mkdir(output,{recursive:true});
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM});
  try {
    for (const size of sizes) await exercise(browser,...size);
    console.log('Responsive diagram checks passed. Screenshots in '+output);
  } finally {
    await browser.close();
  }
})().catch(error=>{console.error(error);process.exitCode=1});
