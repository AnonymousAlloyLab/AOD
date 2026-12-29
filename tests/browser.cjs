// Optional integration check. Run against a local AOD server with Playwright installed.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');

async function exercise(browser) {
  const page = await browser.newPage({viewport: {width:1440, height:940}, acceptDownloads:true});
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  const click = id => page.click('#'+id);
  const wait = selector => page.waitForSelector(selector);
  const count = () => page.locator('#repairs .candidate').count();
  const download = async selector => {
    const [file] = await Promise.all([page.waitForEvent('download'), page.click(selector)]);
    return fs.readFile(await file.path(), 'utf8');
  };
  const base = 'http://127.0.0.1:' + Number(process.env.PORT || 8791) + '/';
  await page.goto(base);
  await wait('#case');
  await click('copy');
  assert(await page.isDisabled('#start'));
  await page.getByRole('button', {name:'Include File$0 in Trash'}).click();
  await click('start');
  await wait('#witness .ie-instance');
  assert.equal(await count(), 5);
  await click('yes');
  assert.equal(await count(), 3);
  await click('yes');
  assert.equal(await count(), 2);
  await click('resultCard .primary');
  await wait('#resultCard .notice.good');
  assert.match(await download('#repairs .candidate:first-of-type button:last-child'), /check aodAgreement/);
  const record = JSON.parse(await download('#save'));
  assert.deepEqual(record.answers.map(a=>a.accept), [true,true]);
  assert.deepEqual(record.rounds.map(r=>r.indices.length), [5,3,2]);
  assert.deepEqual(record.rounds.at(-1).recovery, {count:true,locations:true,exact:false});
  assert.equal(record.check.result, 'equivalent');
  assert.equal(record.acgnRelease, 'v3.8.3');
  assert.equal(record.v38.release, record.acgnRelease);
  assert.equal(await page.innerText('#release'), 'ACGN v3.8.3');
  assert.equal(record.v38.primary.id, 4183);
  assert.equal(record.v38.nearest.length, 11);
  assert.equal(record.v38.scores.length, record.rounds.length);
  assert.equal(record.v38.scores.at(-1).exact, false);
  await wait('#editRecovery .archived');
  await click('undo');
  await click('no');
  await click('resultCard .primary');
  await wait('#resultCard .notice.bad');

  await page.selectOption('#basis', 'LATER_SAT');
  await page.waitForFunction(()=>document.querySelector('#matches').textContent==='60 of 61,598');
  await page.fill('#query', '58227');
  await page.click('[data-id="58227"]');
  await wait('#after .ie-timeline');
  await click('copy');
  await page.getByRole('button',{name:'Insert a copy after this frame'}).click();
  assert(await page.isEnabled('#start'));
  await click('restore');
  await click('start');
  await wait('#witness .ie-instance');
  await click('no');
  await click('undo');
  await click('clear');
  await page.selectOption('#status','CORRECT');
  await page.waitForFunction(()=>document.querySelector('#matches').textContent==='18,778 of 61,598');
  await page.click('#list button');
  await page.waitForFunction(()=>document.querySelector('#beforeTitle').innerText==='Comparison instance');
  await click('start');
  await wait('#witness .ie-instance');
  await click('yes');
  await click('resultStep');
  assert(await page.isHidden('#editRecovery'));

  // #6 has a 24-way tie and no archived operator target.
  const openRepairs = async id => {
    await page.goto(base + '#' + id);
    await page.waitForFunction(i=>document.querySelector('#crumb').textContent.includes('#'+i),id);
    await click('start');
    await page.waitForSelector('#resultStep:enabled');
    await click('resultStep');
    await wait('#editRecovery');
  };
  await openRepairs(6);
  await page.locator('#editRecovery summary').click();
  await page.getByLabel('Predicate body',{exact:true}).fill('all p, q : Person, c : Class | (some g : Group | c->p->g in Groups) and q->c in Teaches implies q->p in Tutors');
  await click('compareDraft');
  await wait('#manualResult');
  assert.match(await page.innerText('#manualResult'), /Exact match/);
  assert.equal(await page.locator('#editRecovery .archived').count(),0);
  await click('exploreTargets');
  await wait('#detail .operations li');
  assert.equal(await page.locator('#targetChoice option').count(),24);
  await page.selectOption('#targetChoice','69');
  await page.waitForFunction(()=>document.querySelector('.targetDetail p')?.textContent.includes('inv14c'));
  assert.match(await download('#detail button'), /pred inv14c/);
  await click('close');
  const scored=JSON.parse(await download('#save'));
  assert.equal(scored.v38.manual.score.nearestId,70);
  assert.equal(scored.v38.manual.score.exact,true);
  assert.equal(scored.v38.scores.length,scored.rounds.length);
  await page.getByLabel('Predicate body',{exact:true}).fill('all c:Class,p:Person | p in (c.Groups).Group implies Teaches.c -> p in Tutors');
  await click('compareDraft');
  await page.waitForFunction(()=>document.querySelector('#manualResult')?.textContent.includes('#69'));
  assert.match(await page.innerText('#manualResult'),/equally near/);
  await openRepairs(25030);
  if (await page.isVisible('#compareEdits')) await click('compareEdits');
  await click('exploreTargets');
  await wait('.targetDetail .operations');
  assert.match(await page.innerText('#detail'),/Helpers gap/);
  assert.match(await download('#detail button'),/fun onlyStates/);
  await click('close');

  // Recover a primary CanDis repair on a temporal case outside the historical set.
  await page.goto(base + '#52568');
  await page.waitForFunction(()=>document.querySelector('#crumb').textContent.includes('#52568'));
  await click('start');
  await wait('#questionCard:visible .ie-instance');
  for(const answer of ['no','yes','no','yes']) await click(answer);
  await click('compareEdits');
  await wait('#exploreTargets');
  const temporal = JSON.parse(await download('#save'));
  assert.equal(temporal.archive,null);
  assert.equal(temporal.v38.primary.id,3732);
  assert.deepEqual(temporal.rounds.map(r=>r.indices.length),[34,16,9,7,1]);
  assert.deepEqual(temporal.v38.scores.map(r=>r.exact),[false,false,false,false,true]);
  assert.equal(temporal.v38.manual,undefined);

  // A wider-scope solver timeout must not mask source edit scoring.
  await openRepairs(28254);
  if (await page.isVisible('#compareEdits')) await click('compareEdits');
  await wait('#editRecovery .notice.bad');
  assert.match(await page.innerText('#editRecovery'), /timed out/);
  const pending = JSON.parse(await download('#save'));
  assert.equal(pending.v38.nearest[0].bounded, 'timeout');
  assert.equal(pending.v38.primary.id,2039);
  for (const id of [7470, 7390, 22608]) {
    await page.goto(base + '#' + id);
    await page.waitForFunction(i=>document.querySelector('#crumb').textContent.includes('#'+i),id);
    await click('start');
    if (id===7470) {
      await wait('#questionCard:visible .ie-instance');
      assert.match(await page.innerText('#round'), /alloy witness/i);
    } else {
      await wait('#resultCard .notice.' + (id===7390?'bad':'good'));
      await page.getByText('Practice on another instance',{exact:true}).click();
    }
    await click('yes');
    await page.getByText('Compare my labels with the reference',{exact:true}).click();
    await wait('#history .overline');
    assert.match(await page.innerText('#history'), /Q1 ·/);
    await click('undo');
  }
  await click('demo');
  await page.waitForFunction(()=>document.querySelector('#crumb').textContent.includes('#59861'));
  // Switching cases preserves the previous dialogue until reset or reload.
  await wait('#resultCard .notice.bad');
  await click('editStep');
  await wait('#editPane:visible');
  for (const width of [320,375,420,740,840,980,1100,1280]) {
    await page.setViewportSize({width,height:800});
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1),
                 false, 'Page overflows at width ' + width);
  }
  await page.goto(base+'recovery');
  await wait('#count .values small');
  assert.equal(await page.inputValue('#cohort'), 'current');
  assert.match(await page.textContent('#study'), /v3\.8\.3/);
  assert.deepEqual(await page.locator('#count .values small').allTextContents(),
                   ['534 cases','284 cases','706 cases']);
  assert.equal(await download('#csv'), await fs.readFile(
    require('node:path').resolve(__dirname,'../results/rescored-v383/comparison.csv'),'utf8'));
  assert.deepEqual(errors,[]);
}

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM});
  try {
    await exercise(browser);
    console.log('Editor, questions, solver, recovery, downloads and mobile layout passed.');
  } finally {
    await browser.close();
  }
})().catch(e=>{console.error(e); process.exitCode=1});
