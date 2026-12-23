// Use real pointer movement and real diagrams. Only generation is mocked.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');

async function exercise(browser){
  const base='http://127.0.0.1:'+Number(process.env.PORT || 8791)+'/';
  const page=await browser.newPage({viewport:{width:1520,height:1040}});
  const errors=[], calls=[];
  const link=(part,phrase,world,relation,...row)=>({part,phrase,world,frame:1,relation,row});
  const pair={
    explanation:{scene:'Person$0 teaches Class$2. Look at Class$2.',
      details:'In Class$0, Person$1 belongs to Group$2.',
      check:'In the edit, Person$0 joins Group$2 in Class$0 and tutors Person$1. What changed?'},
    links:[
      link('scene','teaches','original','Person.Teaches','Person$0','Class$2'),
      link('details','belongs to','original','Class.Groups','Class$0','Person$1','Group$2'),
      link('check','joins','edited','Class.Groups','Class$0','Person$0','Group$2'),
      link('check','tutors','edited','Person.Tutors','Person$0','Person$1')
    ]
  };
  const question={
    explanation:{scene:'Person$0 teaches Class$1.',details:'Look at the groups.',check:'Who is in this class?'},
    links:[link('scene','teaches','instance','Person.Teaches','Person$0','Class$1')]
  };
  page.on('pageerror',error=>errors.push(error.message));
  await page.route('**/*',route=>{
    const req=route.request();
    if(req.url()===base+'api/explain'){
      const {model,kind}=req.postDataJSON();
      calls.push(kind);
      return route.fulfill({json:{model,...(kind==='pair'?pair:question)}});
    }
    if(!req.url().startsWith(base) || req.headers()['x-aod-key']){
      errors.push('Unexpected destination for explanation data');
      return route.abort();
    }
    return route.continue();
  });
  async function explain(button){
    await page.click(button);
    await page.fill('#explainKey','offline-test-placeholder');
    await page.click('#explainSend');
    await page.waitForSelector('#explainResult .explainNote');
    await page.click('#explainForget');
  }
  const words=(scope,word)=>page.locator(scope+' .explainNote').getByText(word,{exact:true}).first();
  const node=(scope,name)=>page.locator(scope+' .ie-node[data-atom="'+name+'"]');
  const arrow=(scope,a,b)=>page.locator(scope+' .ie-edge[data-from="'+a+'"][data-to="'+b+'"] .ie-edge-label');
  const marks=scope=>page.locator(scope+' .explainNote button.is-preview').allTextContents();
  const drawings=scope=>page.locator(scope+' g.ie-linked-hover').evaluateAll(items=>
    items.map(({dataset:d})=>d.atom || d.from+' → '+d.to));
  const tip=page.locator('.explainPreviewTip');
  async function previewTip(){
    await tip.waitFor({timeout:3000});
    assert(await tip.evaluate(n=>{
      const r=n.getBoundingClientRect();
      return getComputedStyle(n).pointerEvents==='none' && r.left>=0 && r.top>=0 &&
        r.right<=innerWidth && r.bottom<=innerHeight;
    }));
  }
  const settled=()=>page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))));
  const state=()=>page.evaluate(()=>({
    scroll:[scrollX,scrollY,...[...document.querySelectorAll('.ie-canvas,.ie-diff-list,dialog[open]')]
      .map(n=>[n.scrollLeft,n.scrollTop])],
    filters:[...document.querySelectorAll('.ie-relation,.ie-source,.ie-actual')].map(n=>n.value||n.textContent),
    selection:[...document.querySelectorAll('g.ie-linked-selected,.explainNote .is-mentioned,.explainNote [aria-current]')]
      .map(n=>[n.textContent,n.getAttribute('aria-current')]),
    answers:document.querySelectorAll('#history .answer').length
  }));
  async function hover(target,check,anchor){
    // Position the page before measuring. Locator.hover() could scroll it
    // and hide a jump by the app, so move to the on-screen pixels directly.
    if(anchor)await anchor.evaluate(n=>window.scrollBy(0,n.getBoundingClientRect().top-84));
    else await target.evaluate(n=>n.scrollIntoView({block:'center',inline:'center'}));
    await settled();
    const {x,y,width,height}=await target.boundingBox();
    const focus=await page.evaluateHandle(()=>document.activeElement);
    const before=await state();
    await page.mouse.move(x+width/2,y+height/2);
    await settled();
    await check();
    assert.deepEqual(await state(),before,'Hover changed the view or selection');
    assert(await focus.evaluate(n=>n===document.activeElement));
    await page.mouse.move(1,1);
    await settled();
    assert.equal(await page.locator('.is-preview,.ie-linked-hover,.explainPreviewTip').count(),0,'Preview survived pointer exit');
    assert.deepEqual(await state(),before);
    assert(await focus.evaluate(n=>n===document.activeElement));
    await focus.dispose();
  }

  await page.goto(base+'#6');
  await explain('#explainPair');
  await hover(words('#explainDialog','teaches'),async()=>{
    for(const side of ['#before','#after'])assert.deepEqual(await drawings(side),['Person$0 → Class$2']);
    assert(await page.isVisible('#explainDialog'));
    await previewTip();
    assert.deepEqual(await tip.locator('code').allTextContents(),['Person$0','Class$2']);
  });
  await page.click('#explainClose');
  // The reopened dialog contains a copy of the note. Closing it with
  // the pointer still on the link must clean up that copy's preview.
  await page.click('#explainPair');
  await words('#explainDialog','Class$2').hover();
  await previewTip();
  assert.equal(await page.locator('g.ie-linked-hover').count(),2);
  await page.keyboard.press('Escape');
  await page.waitForSelector('#explainDialog',{state:'hidden'});
  assert.equal(await page.locator('.explainPreviewTip,.is-preview,.ie-linked-hover').count(),0);
  await hover(words('#pairNote','Person$0'),async()=>{
    for(const side of ['#before','#after'])assert.deepEqual(await drawings(side),['Person$0']);
  });
  // The bundle has the same endpoints in both trees but a different person.
  for(const [side,word] of [['#before','belongs to'],['#after','joins']]){
    await hover(words('#pairNote',word),async()=>{
      assert.deepEqual(await drawings(side),['Class$0 → Group$2']);
      assert.equal(await page.locator('g.ie-linked-hover').count(),1);
    });
    await hover(arrow(side,'Class$0','Group$2'),async()=>assert.deepEqual(await marks('#pairNote'),[word]));
  }
  await hover(arrow('#before','Person$1','Person$0'),async()=>assert.deepEqual(await marks('#pairNote'),[]));
  await hover(node('#before','Class$2'),async()=>assert.deepEqual(await marks('#pairNote'),['Class$2','Class$2']));
  await node('#after','Person$0').press('Enter');
  await page.waitForSelector('#pairNote .explainBack');
  await settled(); // Let the click finish scrolling to the mention.
  await page.setViewportSize({width:1360,height:620});
  await settled(); // Allow the two resized canvases to realign.
  await hover(arrow('#after','Person$0','Class$2'),async()=>{
    assert.deepEqual(await marks('#pairNote'),['teaches']);
    await previewTip();
    assert.equal(await tip.locator('mark').textContent(),'teaches');
  });
  assert(await page.isVisible('#after .ie-inspector'));
  assert(await page.isDisabled('#after .ie-undo-edit'));
  for(const side of ['#before','#after'])await page.selectOption(side+' .ie-relation','Person.Tutors');
  await hover(words('#pairNote','teaches'),async()=>assert.deepEqual(await drawings('#editPane'),[]));

  await page.setViewportSize({width:1520,height:1040});
  await page.click('#start');
  await page.waitForSelector('#witness .ie-instance');
  await explain('#explainQuestion');
  await page.click('#explainClose');
  await page.selectOption('#witness .ie-relation','Person.Teaches');
  await page.click('#witness .ie-expand');
  await hover(arrow('#witness','Person$0','Class$1'),async()=>{
    await previewTip();
    assert(await page.isVisible('#witness dialog[open] .explainPreviewTip'));
    assert.deepEqual(await marks('#questionNote'),['teaches']);
  });
  await page.click('#witness .ie-close');
  await page.waitForSelector('#witness .ie-wide',{state:'detached'});
  await hover(arrow('#witness','Person$0','Class$1'),async()=>{
    assert.deepEqual(await marks('#questionNote'),['teaches']);
    assert.equal(await page.locator('#witness use.ie-linked-hover').count(),1);
    await page.screenshot({path:'.cache/visual-review/1520x1040-6-question-hover.png'});
  },page.locator('#questionCard'));
  assert(await page.isDisabled('#undo'));
  await page.click('#yes');
  await page.waitForSelector('#history .answer');
  await explain('#explainQuestion');
  await page.click('#explainClose');
  await page.click('#history .answer summary');
  await explain('#history .answer button.link');
  await page.click('#explainClose');
  // Current and earlier examples contain the same teaching row.
  await hover(words('#questionNote','teaches'),async()=>{
    assert.deepEqual(await drawings('#witness'),['Person$0 → Class$1']);
    assert.deepEqual(await drawings('#history'),[]);
  });
  await hover(node('#history','Person$0'),async()=>{
    assert.deepEqual(await marks('#history'),['Person$0']);
    assert.deepEqual(await marks('#questionNote'),[]);
  });
  assert.equal(await page.locator('#history .answer').count(),1);
  assert.deepEqual(calls,['pair','question','question','question']);
  assert.deepEqual(errors,[]);
}

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM});
  try {
    await exercise(browser);
    console.log('Explanation hover previews preserved selection, scrolling, filters and answer history.');
  } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1});
