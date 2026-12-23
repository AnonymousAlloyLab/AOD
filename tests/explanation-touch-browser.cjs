// Chromium dispatches the touch sequence, including any native click on release.
// Preview data comes from AOD. Generation is intercepted before it leaves the page.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');

async function exercise(browser){
  const base='http://127.0.0.1:'+Number(process.env.PORT || 8791)+'/';
  const page=await browser.newPage({viewport:{width:390,height:780},isMobile:true,hasTouch:true});
  const input=await page.context().newCDPSession(page);
  const calls=[],errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/*',route=>{
    const req=route.request();
    if(req.url()===base+'api/explain'){
      const {model,kind}=req.postDataJSON();
      calls.push(kind);
      const pair=kind==='pair', course=pair?'Class$2':'Class$1';
      return route.fulfill({json:{model,explanation:{
        scene:'Person$0 teaches '+course+'.',details:'Look at the groups.',check:'Who is in the class?'
      },links:[{part:'scene',phrase:'teaches',world:pair?'original':'instance',frame:1,
        relation:'Person.Teaches',row:['Person$0',course]}]}});
    }
    if(!req.url().startsWith(base) || req.headers()['x-aod-key']){
      errors.push('Unexpected destination for explanation data');
      return route.abort();
    }
    return route.continue();
  });
  async function explain(selector){
    await page.tap(selector);
    await page.fill('#explainKey','offline-test-placeholder');
    await page.tap('#explainSend');
    await page.waitForSelector('#explainResult .explainNote');
    await page.tap('#explainForget');
  }
  const settled=()=>page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))));
  const state=()=>page.evaluate(()=>({
    scroll:[scrollX,scrollY,...[...document.querySelectorAll('.ie-canvas,.ie-diff-list,dialog[open]')]
      .map(n=>[n.scrollLeft,n.scrollTop])],
    filters:[...document.querySelectorAll('.ie-relation,.ie-source,.ie-actual')].map(n=>n.value||n.textContent),
    selection:[...document.querySelectorAll('g.ie-linked-selected,.explainNote .is-mentioned,.explainNote [aria-current]')]
      .map(n=>[n.dataset.atom,n.dataset.from,n.dataset.to,n.dataset.target,n.getAttribute('aria-current')]),
    editor:document.querySelector('.ie-inspector:not([hidden])')?.textContent,
    drawing:!!document.querySelector('.ie-preview'),
    answers:document.querySelectorAll('#history .answer').length,
    text:getSelection().toString()
  }));
  const atom=scope=>scope+' .ie-node[data-atom="Person$0"] .ie-box';
  const arrow=scope=>scope+' .ie-edge[data-from="Person$0"][data-to="Class$'+(scope==='#witness'?1:2)+'"] .ie-edge-label';
  async function center(selector){
    const {x,y,width,height}=await page.locator(selector).boundingBox();
    return {x:Math.round(x+width/2),y:Math.round(y+height/2)};
  }
  async function hold(selector,word,question=false,slides=[]){
    // Establish the desired viewport before recording it. Nothing in the
    // hold itself should bring the linked item on screen or activate it.
    await page.locator(selector).evaluate(n=>{
      if(n.closest('#questionNote')){
        n.scrollIntoView({block:'start'});
        scrollBy(0,-90); // Keep the phrase and question diagram on screen together.
      }else n.scrollIntoView({block:'center',inline:'center'});
    });
    await settled();
    const point=await center(selector);
    const before=await state(),focus=await page.evaluateHandle(()=>document.activeElement);
    await input.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[point]});
    await page.waitForTimeout(750);
    async function check(match){
      assert.deepEqual(await page.locator('.explainNote .is-preview').allTextContents(),match?[match]:[],selector);
      const marks=await page.locator('g.ie-linked-hover').evaluateAll(ns=>
        ns.map(n=>n.dataset.atom || n.dataset.from+' → '+n.dataset.to));
      const name=match==='teaches'?'Person$0 → Class$'+(question?1:2):match;
      assert.deepEqual(marks,match?Array(question?1:2).fill(name):[],selector);
      assert.deepEqual(await state(),before,selector+' changed the view during the hold');
      assert(await focus.evaluate(n=>n===document.activeElement));
      const tip=page.locator('.explainPreviewTip');
      if(!match)assert.equal(await tip.count(),0);
      else if(selector.startsWith('#witness'))assert.deepEqual(await tip.locator('mark').allTextContents(),[match]);
      else if(selector.startsWith('#explainResult'))assert.deepEqual(await tip.locator('code').allTextContents(),
        match==='teaches'?['Person$0','Class$2']:[match]);
    }
    await check(word);
    if(selector.startsWith('#explainResult') || selector.startsWith('#witness')){
      const tip=page.locator('.explainPreviewTip');
      const box=await tip.boundingBox();
      assert(box.x>=0 && box.x+box.width<=390 && box.y>=0 && box.y+box.height<=780);
      assert(point.y<box.y || point.y>box.y+box.height || point.x<box.x || point.x>box.x+box.width);
      if(question)await page.screenshot({path:'.cache/visual-review/390x780-6-touch-preview.png'});
      else if(!slides.length){
        // Dismissing a preview with a key must not re-enable a tap if
        // the finger stays down for another second before release.
        await page.keyboard.press('Shift');
        await page.waitForTimeout(1000);
        assert.equal(await page.locator('.is-preview,.ie-linked-hover,.explainPreviewTip').count(),0);
      }
    }
    for(const [next,match] of slides){
      // Null visits the empty left margin of the question's canvas.
      const at=next?await center(next):{x:50,y:point.y};
      await input.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[at]});
      await settled(); // The destination must light up without another long press.
      await check(match);
    }
    if(selector==='#questionNote .explainEdge')await page.screenshot({path:'.cache/visual-review/390x780-6-slide-preview.png'});
    await input.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
    await settled();
    assert.equal(await page.locator('.is-preview,.ie-linked-hover,.explainPreviewTip').count(),0,selector);
    assert.deepEqual(await state(),before,selector+' activated on release');
    assert(await focus.evaluate(n=>n===document.activeElement));
    await focus.dispose();
    return point;
  }

  await page.goto(base+'#6');
  for(const scope of ['#before','#after'])await page.selectOption(scope+' .ie-relation','Person.Teaches');
  await explain('#explainPair');
  await hold('#explainResult .explainEdge','teaches');
  await hold('#explainResult .explainAtom:first-of-type','Person$0',false,[
    ['#explainResult .explainEdge','teaches'],['#explainResult .explainAtom:last-of-type','Class$2']
  ]);
  await page.tap('#explainClose');
  await hold('#pairNote .explainAtom:first-of-type','Person$0');
  await hold(arrow('#before'),'teaches');
  const point=await hold(atom('#before'),'Person$0');
  // Releasing a hold suppresses that gesture's click only. The next tap
  // on the very same node must work and stay pinned during further holds.
  await page.touchscreen.tap(point.x,point.y);
  await page.waitForSelector('#pairNote .explainBack');
  await settled();
  await hold(atom('#after'),'Person$0',false,[[arrow('#after'),'teaches']]);
  await hold(arrow('#after'),'teaches');
  assert(await page.isDisabled('#after .ie-undo-edit'));
  assert(await page.isHidden('#after .ie-inspector'));

  await page.tap('#start');
  await page.waitForSelector('#witness .ie-instance');
  await page.selectOption('#witness .ie-relation','Person.Teaches');
  await explain('#explainQuestion');
  await page.tap('#explainClose');
  await hold('#questionNote .explainEdge','teaches',true,[
    [atom('#witness'),'Person$0'],[arrow('#witness'),'teaches'],['#questionNote .explainAtom:last-of-type','Class$1']
  ]);
  // Passing over or lifting on an answer button cannot submit that answer.
  await hold('#questionNote .explainAtom:first-of-type','Person$0',true,[['#yes',null]]);
  await hold(arrow('#witness'),'teaches',true,[
    [atom('#witness'),'Person$0'],[null,null],[arrow('#witness'),'teaches']
  ]);
  assert(await page.isDisabled('#undo'));
  assert.deepEqual(calls,['pair','question']);
  assert.deepEqual(errors,[]);
}

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM});
  try {
    await exercise(browser);
    console.log('Holding and sliding previewed mentions and diagrams without selecting, editing, scrolling or answering.');
  } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1});
