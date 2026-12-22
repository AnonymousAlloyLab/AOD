// Run with PORT and CHROMIUM as in tests/browser.cjs.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');

async function exercise(browser) {
  const base = 'http://127.0.0.1:' + Number(process.env.PORT || 8791) + '/';
  const page = await browser.newPage({acceptDownloads:true});
  const errors = [];
  page.on('pageerror', e=>errors.push(e.message));
  const click = id=>page.click('#'+id);
  const menu = page.getByRole('combobox',{name:'Repair menu'});
  const download = async button=>{
    const [file] = await Promise.all([page.waitForEvent('download'),button.click()]);
    return fs.readFile(await file.path(),'utf8');
  };
  const save = async ()=>JSON.parse(await download(page.locator('#save')));
  const start = async mode=>{
    const [res] = await Promise.all([page.waitForResponse(base+'api/analyze'),click('start')]);
    assert.equal(res.request().postDataJSON().mode,mode);
    const analysis = await res.json();
    assert(res.ok(),analysis.error);
    assert.equal(analysis.mode,mode);
    await page.waitForSelector('#workPane:visible');
    return analysis;
  };

  await page.goto(base+'#52568');
  assert.equal(await menu.inputValue(),'aod');
  const original = await start('aod');
  assert(original.options.some(x=>x.kind==='peer'));
  await click('no');
  await menu.selectOption('mutations');
  assert(await page.isVisible('#editPane'));
  const local = await start('mutations');
  assert(local.options.length && local.options.every(x=>x.kind==='mutation'));
  const baseline = await save();
  assert.equal(baseline.mode,'mutations');
  assert.equal(baseline.answers.length,0);
  await menu.selectOption('aod');
  assert.deepEqual((await save()).answers.map(a=>a.accept),[false]);

  // Copy only the user's chosen instance and label into a new menu.
  await click('demo');
  await page.waitForSelector('#crumb :text("#59861")');
  await click('copy');
  await click('reject');
  await menu.selectOption('studio');
  assert(await page.isDisabled('#start'));
  assert.equal(await page.getAttribute('#reject','aria-pressed'),'true');
  await click('restore');
  const expanded = await start('studio');
  assert.equal(expanded.grammar.name,'AlloyStudio');
  assert.match(expanded.grammar.snapshot,/^[a-f0-9]{40}$/);
  assert(expanded.options.every(x=>['mutation','studio'].includes(x.kind)));
  const record = await save();
  assert.equal(record.mode,'studio');
  assert.deepEqual(record.grammar,expanded.grammar);
  assert.deepEqual(record.candidates,expanded.options);
  assert.equal(record.v38.scores.length,record.rounds.length);
  const candidate = record.candidates.find(x=>x.kind==='studio' && record.rounds[0].indices.includes(x.index));
  assert(candidate?.edits.length);
  const card = page.locator('#repairs .candidate').nth(record.rounds[0].indices.indexOf(candidate.index));
  await card.locator('summary').click();
  const body = Array.from(record.body);
  for (const [j,edit] of candidate.edits.entries()) {
    const item = card.locator('li').nth(j);
    assert.equal(body.slice(edit.start,edit.end).join(''),edit.before);
    assert.equal(await item.locator('span').textContent(),edit.action+' · '+edit.subject);
    assert.equal(await item.locator('code').textContent(),'['+edit.start+', '+edit.end+')');
    if(edit.before) assert.equal(await item.locator('del').textContent(),edit.before);
    if(edit.after) assert.equal(await item.locator('ins').textContent(),edit.after);
  }
  for(const e of [...candidate.edits].reverse())body.splice(e.start,e.end-e.start,e.after);
  assert.equal(body.join('').trim(),candidate.body);
  assert.match(await download(card.getByText('↓ .als',{exact:true})),/studio candidate .*\(studio\)/);
  await page.setViewportSize({width:320,height:760});
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));

  // Follow this expanded candidate's predictions until the sample cannot split.
  let answered = 0;
  while(await page.isVisible('#questionCard')){
    const answer = await page.locator('#repairs .candidate').evaluateAll((cards,body)=>
      cards.find(e=>e.querySelector('pre').textContent===body)?.querySelector('.label').textContent,
      candidate.body);
    assert(['Accept','Reject'].includes(answer));
    await click(answer==='Accept'?'yes':'no');
    assert(++answered<=expanded.questions.length);
  }
  const [response] = await Promise.all([page.waitForResponse(base+'api/check'),click('resultCard .primary')]);
  const check = response.request().postDataJSON();
  assert.equal(check.mode,'studio');
  assert(check.indices.includes(candidate.index));
  assert(response.ok());
  await page.waitForFunction(()=>!document.querySelector('#start').disabled);
  const checked = await save();
  assert.equal(checked.v38.scores.length,answered+1);
  // An expanded index cannot be interpreted in the demo's 15-entry default menu.
  for(const mode of ['aod','unknown']){
    const res = await page.request.post(base+'api/check',{data:{...check,mode}});
    assert.equal(res.status(),400);
  }
  await menu.selectOption('aod');
  assert(await page.isDisabled('#start'));
  await click('reset');
  assert(await page.isEnabled('#start'));
  await menu.selectOption('studio');
  assert.deepEqual((await save()).rounds,checked.rounds);

  // Empty predicates have no local operators. The grammar can introduce terms.
  await page.goto(base+'#22385');
  await page.waitForSelector('#crumb :text("#22385")');
  await menu.selectOption('mutations');
  assert.equal((await start('mutations')).proposed,0);
  assert.match(await page.innerText('#resultCard'),/generated no changes/);
  assert.equal((await save()).v38.scores[0].forms,0);
  await menu.selectOption('studio');
  const created = await start('studio');
  assert(created.options.some(x=>x.edits.some(e=>e.action==='CREATE')));
  assert.deepEqual(errors,[]);
}

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM});
  try {
    await exercise(browser);
    console.log('Repair menus, separate sessions, edit provenance and mode-specific checks passed.');
  } finally {
    await browser.close();
  }
})().catch(e=>{console.error(e);process.exitCode=1});
