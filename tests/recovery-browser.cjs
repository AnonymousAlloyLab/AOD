// Compare every displayed chart total against the CSVs from the Python run.
const assert = require('node:assert/strict');
const {chromium} = require('playwright');
const {readFileSync} = require('node:fs');
const {resolve} = require('node:path');

function rows(name) {
  const [header,...lines]=readFileSync(resolve(__dirname,'../results',name),'utf8').trim().split('\n');
  const keys=header.split(',');
  return lines.map(s=>Object.fromEntries(s.split(',').map((v,i)=>[keys[i],v])));
}
async function verify(browser) {
  const page=await browser.newPage({viewport:{width:1366,height:868},acceptDownloads:true});
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  const url='http://127.0.0.1:'+Number(process.env.PORT||8791);
  await page.goto(url+'/#24167');
  await page.waitForSelector('#before .ie-graph');
  await page.locator('#jumpInstance').click();
  assert(await page.locator('#before .ie-graph').evaluate(e=>e.getBoundingClientRect().top<innerHeight));
  assert.equal(await page.locator('.toReport').getAttribute('href'),'/recovery');
  await page.goto(url+'/recovery');
  const old=rows('matched-2236/rates.csv').filter(r=>r.scoring==='archive');
  const archived=rows('studio-v38/archive-comparison.csv');
  const published=['oracle-v38','mutations-v38','studio-v38'].map(name=>rows(name+'/rates.csv'));
  const metrics=['exact','locations','count','semantic'];
  for (const cohort of ['full','archive']){
    await page.selectOption('#cohort',cohort);
    assert.equal(await page.locator('#charts .chart polyline').count(),12);
    assert.equal(await page.locator('#transitions tr').count(),4);
    for (let q=0;q<=8;q++){
      await page.getByRole('button',{name:'Q'+q,exact:true}).click();
      const values=await page.locator('.values small').allTextContents();
      const expected=metrics.flatMap(k=>cohort==='full'?published.map(data=>data[q][k]):
        [old.find(r=>r.menu==='aod'&&r.round==='Q'+q)[k],old.find(r=>r.menu==='mutations'&&r.round==='Q'+q)[k],
         archived.find(r=>r.metric===k&&r.round==='Q'+q).studio]);
      assert.deepEqual(values,expected.map(n=>Number(n).toLocaleString('en-US')+' cases'));
    }
    const [download]=await Promise.all([page.waitForEvent('download'),page.locator('#csv').click()]);
    assert.equal(readFileSync(await download.path(),'utf8'),readFileSync(resolve(__dirname,'../results/studio-v38',
      cohort==='full'?'comparison.csv':'archive-comparison.csv'),'utf8'));
    await page.setViewportSize({width:360,height:770});
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await page.locator('#exact .chart').click();
    assert.equal(await page.locator('#rounds [aria-pressed=true]').textContent(),'Q4');
  }
  assert.deepEqual(errors,[]);
  await page.close();
}
(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM,headless:true});
  try{await verify(browser);console.log('Recovery charts, both cohorts, 216 displayed counts and CSV downloads passed.');}
  finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
