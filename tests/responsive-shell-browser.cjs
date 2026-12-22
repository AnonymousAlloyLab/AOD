// Exercise the submission drawer and recovery table with a touch viewport.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const {resolve} = require('node:path');

async function exercise(browser) {
  const base='http://127.0.0.1:'+Number(process.env.PORT || 8791);
  const page=await browser.newPage({viewport:{width:390,height:844},isMobile:true,hasTouch:true});
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  const snap=name=>page.screenshot({path:resolve(__dirname,'../.cache/visual-review/'+name+'.png')});
  // A bad initial link should leave a working path into the catalog.
  await page.goto(base+'/#9999999');
  await page.getByRole('button',{name:'Open the worked example'}).tap();
  await page.locator('#before .ie-graph').waitFor();
  assert(await page.locator('#error').isHidden());
  const browse=page.locator('#browse');
  await browse.tap();
  assert.equal(await browse.getAttribute('aria-expanded'),'true');
  assert(await page.locator('#hide:focus').count());
  await page.keyboard.press('Shift+Tab');
  assert.equal(await page.locator('.bar :focus, main :focus').count(),0);
  await page.fill('#query','no-such-submission-abcdefg');
  await page.locator('#list .empty button').tap();
  await page.locator('#list [data-id]').first().waitFor();
  assert.equal(await page.inputValue('#query'),'');
  await page.keyboard.press('Escape');
  assert(await page.locator('#browse:focus').count());

  for (const [width,height] of [[640,320],[667,375],[844,390]]) {
    await page.setViewportSize({width,height});
    await browse.tap();
    await page.locator('#aside').evaluate(el=>Promise.all(el.getAnimations().map(a=>a.finished)));
    const bounds=await page.locator('#list').boundingBox();
    assert(bounds.height>=160 && bounds.y+bounds.height<=height,width+'px drawer hides results');
    if (width===667) await snap('667x375-browse');
    await page.locator('#list button').first().tap();
    assert.equal(await browse.getAttribute('aria-expanded'),'false');
  }
  await browse.tap();
  await page.setViewportSize({width:1150,height:800});
  await page.waitForSelector('#browse[aria-expanded=false]',{state:'attached'});
  assert.equal(await page.locator('main[inert],.bar[inert]').count(),0);
  await page.setViewportSize({width:320,height:640});
  assert(await page.locator('#aside').isHidden());

  await page.goto(base+'/recovery');
  await page.locator('#transitions tr').first().waitFor();
  const table=page.locator('.scrollTable');
  await table.evaluate(el=>el.scrollIntoView({block:'center'}));
  assert(await table.evaluate(el=>el.scrollWidth<=el.clientWidth+1),'Clipped recovery table');
  await snap('320x640-recovery');
  assert.deepEqual(errors,[]);
}

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM});
  try {
    await exercise(browser);
    console.log('Drawer focus, landscape navigation and narrow recovery table passed.');
  } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1;});
