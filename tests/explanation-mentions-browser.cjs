// Use the real editor, question and explanation preview. Intercept generation
// locally so navigation cannot spend a key or trigger an unnoticed extra send.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');

async function exercise(browser){
  const page=await browser.newPage({viewport:{width:1360,height:880},hasTouch:true});
  const base='http://127.0.0.1:'+Number(process.env.PORT || 8791)+'/';
  const calls=[], errors=[];
  const node=(scope,name)=>page.locator(scope+' .ie-node[data-atom="'+name+'"]');
  const edge=(scope,from,to)=>page.locator(scope+' .ie-edge[data-from="'+from+'"][data-to="'+to+'"]');
  const label={position:{x:5,y:8}};
  const current=scope=>page.locator(scope+' .explainNote button[data-target][aria-current=true]');
  const back=scope=>page.locator(scope+' .explainNote .explainBack');
  const link=(part,phrase,world,relation,...row)=>({part,phrase,world,frame:1,relation,row});
  const hint={
    explanation:{scene:'Person$0 teaches Class$1.',details:'Look for groups in this class.',
      check:'Which people belong to those groups?'},
    links:[link('scene','teaches','instance','Person.Teaches','Person$0','Class$1')]
  };
  const pair={
    explanation:{
      scene:'Person$0 teaches Class$2. Look at the groups in Class$2.',
      details:'In Class$0, Person$1 belongs to Group$2.',
      check:'In the edit, Person$0 joins Group$2 in Class$0 and tutors Person$1. What changed?'
    },
    links:[
      link('scene','teaches','original','Person.Teaches','Person$0','Class$2'),
      link('details','belongs to','original','Class.Groups','Class$0','Person$1','Group$2'),
      link('check','joins','edited','Class.Groups','Class$0','Person$0','Group$2'),
      link('check','tutors','edited','Person.Tutors','Person$0','Person$1')
    ]
  };
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/*',route=>{
    const req=route.request();
    if(req.url()===base+'api/explain'){
      const {kind,model}=req.postDataJSON();
      calls.push(kind);
      return route.fulfill({json:{model,...(kind==='pair'?pair:hint)}});
    }
    if(!req.url().startsWith(base) || req.headers()['x-aod-key']){
      errors.push('Unexpected destination for explanation data');
      return route.abort();
    }
    return route.continue();
  });
  async function explain(selector){
    await page.click(selector);
    await page.fill('#explainKey','offline-test-placeholder');
    await page.click('#explainSend');
    await page.waitForSelector('#explainResult .explainNote');
    await page.click('#explainForget');
    await page.click('#explainClose');
  }
  const onScreen=locator=>locator.evaluate(el=>{
    const box=el.getBoundingClientRect();
    return box.height>0 && box.top>=document.querySelector('.bar').getBoundingClientRect().bottom-1 &&
      box.bottom<=innerHeight+1 && box.left>=-1 && box.right<=innerWidth+1;
  });
  async function matches(scope,words=[],preferred=0){
    // Read positions without asking Playwright to bring the target into view.
    await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
    const marked=page.locator(scope+' .explainNote button[data-target].is-mentioned');
    assert.deepEqual(await marked.allTextContents(),words);
    assert.equal(await current(scope).count(),words.length?1:0);
    if(!words.length){
      assert(await back(scope).isHidden());
      return;
    }
    assert.equal(await marked.nth(preferred).getAttribute('aria-current'),'true');
    assert(await onScreen(current(scope)),'The current mention must scroll into view');
    assert(await onScreen(back(scope)),'The return button must be visible');
    const button=await back(scope).boundingBox();
    assert(button.y+button.height<=(await current(scope).boundingBox()).y,'Controls cover the mention');
  }

  await page.goto(base+'#6');
  await explain('#explainPair');
  const original=node('#before','Class$2');
  await original.hover();
  await matches('#pairNote');
  assert(!await onScreen(page.locator('#pairNote .explainAtom').first()));
  await original.click();
  await matches('#pairNote',['Class$2','Class$2']);
  await page.mouse.move(1,1);
  await page.screenshot({path:'.cache/visual-review/1360x880-6-repeated-mentions.png'});
  await page.click('#pairNote .explainNext');
  await matches('#pairNote',['Class$2','Class$2'],1);
  await page.locator('#pairNote .explainPrevious').press('Space');
  await matches('#pairNote',['Class$2','Class$2']);
  await back('#pairNote').press('Enter');
  assert(await onScreen(original));
  await node('#after','Person$0').press('Enter');
  await matches('#pairNote',['Person$0','Person$0'],1);
  await page.keyboard.press('Escape');
  await matches('#pairNote');
  assert.equal(await page.locator('#editPane .ie-linked-selected').count(),0);
  assert(await page.isHidden('#after .ie-inspector'));

  // The arrow has the same endpoints in both trees but a different person.
  await edge('#before','Class$0','Group$2').press('Enter');
  await matches('#pairNote',['belongs to']);
  await edge('#after','Class$0','Group$2').locator('.ie-edge-label').click(label);
  await matches('#pairNote',['joins']);
  await back('#pairNote').press('Enter');
  assert(await onScreen(page.locator('#after .ie-delete-edge:focus')));
  assert(await page.isDisabled('#after .ie-undo-edit'));
  // The shared teaching row is mentioned only in the original. The reversed
  // tutoring arrow has no corresponding mention in either passage.
  await edge('#after','Person$0','Class$2').press('Space');
  await matches('#pairNote',['teaches']);
  await edge('#before','Person$1','Person$0').locator('.ie-edge-label').click(label);
  await matches('#pairNote');
  assert(!await onScreen(page.locator('#pairNote .explainAtom').first()));

  await page.click('#start');
  await page.waitForSelector('#witness .ie-instance');
  await page.setViewportSize({width:360,height:760});
  await explain('#explainQuestion');
  // The dialog makes the page behind it inert. A jump must close it and
  // Back must reopen the same read-only view on the selected connection.
  const teaching=edge('#witness','Person$0','Class$1');
  await page.tap('#witness .ie-expand');
  await teaching.locator('.ie-edge-label').tap(label);
  await page.waitForSelector('#witness .ie-wide',{state:'detached'});
  await matches('#questionNote',['teaches']);
  assert(await teaching.evaluate(g=>g.classList.contains('ie-linked-selected')));
  await page.screenshot({path:'.cache/visual-review/360x760-6-question-mention.png'});
  await back('#questionNote').tap();
  await page.waitForSelector('#witness .ie-wide[open]');
  assert(await onScreen(teaching.locator('.ie-edge-label')));
  await page.tap('#witness .ie-close');
  await node('#witness','Person$0').tap();
  await matches('#questionNote',['Person$0']);
  // Following the highlighted link must return to the standalone diagram
  // without immediately jumping back to the prose.
  await current('#questionNote').tap();
  await page.waitForSelector('#witness .ie-return-note');
  // The return button is added before showReference scrolls on the next frame.
  await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(resolve)));
  assert.equal(await page.locator('#questionNote .is-mentioned,#questionNote .explainBack').count(),0);
  assert(await onScreen(node('#witness','Person$0')));
  assert(await page.isDisabled('#undo'));
  assert.equal(await page.locator('#history .answer').count(),0);

  // Two visible questions use exactly the same names. Keep the lookup local.
  await page.tap('#yes');
  await page.waitForSelector('#history .answer summary');
  await explain('#explainQuestion');
  await page.tap('#history .answer summary');
  await explain('#history .answer button.link');
  assert.equal(await page.locator('#workPane .explainNote').count(),2);
  await edge('#history .answer','Person$0','Class$1').press('Enter');
  await matches('#history .answer',['teaches']);
  await matches('#questionNote');
  assert.equal(await page.locator('#history .answer').count(),1);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  assert.deepEqual(calls,['pair','question','question','question']);
  assert.deepEqual(errors,[]);
}

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM});
  try {
    await exercise(browser);
    console.log('Diagram selections revealed matching mentions across paired, follow-up and history views.');
  } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1});
