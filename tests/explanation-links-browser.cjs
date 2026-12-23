// Run with PORT and CHROMIUM as in tests/browser.cjs. AOD builds the actual
// preview and question locally. Only the provider's response is simulated.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');

async function exercise(browser) {
  const {references}=await import('../web/explanation-links.js');
  const arrows=(sample,text)=>references(sample,'scene',text).spans.map(s=>s.ref).filter(r=>r.relation);
  const base='http://127.0.0.1:'+Number(process.env.PORT || 8791)+'/';
  const page=await browser.newPage({viewport:{width:1360,height:880},hasTouch:true});
  const errors=[], calls=[];
  const dialog=page.locator('#explainDialog');
  const pair=page.locator('#pairNote');
  const atom=(scope,name)=>scope.locator('button.explainAtom').filter({hasText:name}).first();
  const edge=(scope,text)=>scope.locator('button.explainEdge').filter({hasText:text});
  const link=(part,phrase,world,relation,row,frame=1)=>({part,phrase,world,relation,row,frame});
  let reply;
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/*',route=>{
    const req=route.request();
    if(req.url()===base+'api/explain'){
      const {model,id,kind}=req.postDataJSON();
      calls.push([id,kind]);
      return route.fulfill({json:{model,...reply}});
    }
    if(!req.url().startsWith(base) || req.headers()['x-aod-key']){
      errors.push('Unexpected request outside the local preview or generation route');
      return route.abort();
    }
    return route.continue();
  });
  async function open(id){
    await page.goto(base+'#'+id);
    await page.waitForSelector('#crumb :text("#'+id+'")');
  }
  async function explain(selector,explanation,links){
    const [response]=await Promise.all([page.waitForResponse(base+'api/explain/preview'),page.click(selector)]);
    assert(response.ok());
    const {evidence}=await response.json();
    // Ensure a test can never pass by clicking a fabricated relation.
    for(const {world,frame,relation,row} of links){
      const state=evidence[world].frames[frame-1];
      if(relation){
        const {tuples,sampleTuples}=state.fields[relation];
        assert((tuples || sampleTuples).some(t=>JSON.stringify(t)===JSON.stringify(row)));
      }
      else assert(Object.values(state.sets).some(s=>s.members.includes(row[0])));
    }
    reply={explanation,links};
    await page.fill('#explainKey','offline-test-placeholder');
    await page.click('#explainSend');
    await dialog.locator('#explainResult .explainNote').waitFor();
    return evidence;
  }
  async function centered(expected){
    await dialog.waitFor({state:'hidden'});
    await page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))));
    for(const [selector,name] of Object.entries(expected)){
      const selected=await page.locator(selector+' .ie-canvas.ie-locating')
        .locator('g.ie-linked-selected,.ie-missing').evaluateAll(groups=>groups.map(g=>{
          const c=g.closest('.ie-canvas'), frame=c.getBoundingClientRect();
          const missing=g.matches('.ie-missing');
          const box=(missing?g:g.querySelector('.ie-box,.ie-edge-label')).getBoundingClientRect();
          const {atom,from,to}=g.dataset;
          const dx=box.left+box.width/2-frame.left-c.clientWidth/2;
          const dy=box.top+box.height/2-frame.top-c.clientHeight/2;
          const visible=box.top>=document.querySelector('.bar').getBoundingClientRect().bottom-1 &&
            box.bottom<=innerHeight+1 && box.left>=-1 && box.right<=innerWidth+1;
          return {name:missing?null:atom||from+' → '+to,centered:Math.abs(dx)<=1&&Math.abs(dy)<=1,visible};
        }));
      assert.deepEqual(selected,[{name,centered:true,visible:true}],page.url()+' '+selector);
    }
  }

  // The selected direction and both relation filters hide the teaching
  // edge. A keyboard jump out of the dialog should reveal and center it.
  await open(6);
  for(const side of ['#before','#after'])await page.selectOption(side+' .ie-relation','Person.Tutors');
  await page.locator('#before .ie-node[data-atom="Person$0"]').press('Enter');
  await page.click('#before button[data-direction="incoming"]');
  const sample=await explain('#explainPair',{
    scene:'Person$0 teaches Class$2.',
    details:'In Class$0, Person$1 joins Group$2.',
    check:'In the edit, Person$0 tutors Person$1. What changed?'
  },[
    link('scene','teaches','original','Person.Teaches',['Person$0','Class$2']),
    link('details','joins','original','Class.Groups',['Class$0','Person$1','Group$2']),
    link('check','tutors','edited','Person.Tutors',['Person$0','Person$1'])
  ]);
  assert.deepEqual(arrows(sample,'In the original, Person$0 tutors Person$1.'),[]);
  assert.equal(arrows(sample,'In the edit, Person$0 tutors Person$1.')[0].world,'edited');
  assert.deepEqual(arrows(sample,'Class$0 → Person$1 → Group$2').map(r=>r.row),
    [['Class$0','Person$1','Group$2']]);
  assert.deepEqual(references(sample,'scene','Person$100 and Person$1').spans.map(s=>s.ref.row),[['Person$1']]);
  const shared=['Class$0','Class$1'].map(c=>link('check','teaches','edited','Person.Teaches',['Person$0',c]));
  const choices=references(sample,'check','Person$0 teaches Class$0 and Class$1.',shared);
  assert.deepEqual(choices.extra,shared);
  assert.equal(choices.spans.filter(s=>s.ref.relation).length,0);
  await edge(dialog,'teaches').press('Enter');
  await centered({'#before':'Person$0 → Class$2','#after':'Person$0 → Class$2'});
  await page.mouse.move(1,1);
  await page.screenshot({path:'.cache/visual-review/1360x880-6-explanation-links.png'});
  await page.click('#after .ie-return-note');
  assert(await edge(pair,'teaches').evaluate(el=>el===document.activeElement));
  await atom(pair,'Person$0').press('Space');
  await centered({'#before':'Person$0','#after':'Person$0'});
  await edge(pair,'joins').click();
  await centered({'#before':'Class$0 → Group$2','#after':'Class$0 → Group$2'});
  assert.match(await page.textContent('#before .ie-selection'),/Class\$0 → Person\$1 → Group\$2/);
  assert.match(await page.textContent('#after .ie-selection'),/Class\$0 → Person\$0 → Group\$2/);
  // The original contains the reverse arrow only.
  await page.click('#explainPair');
  await edge(dialog,'tutors').click();
  await centered({'#before':null,'#after':'Person$0 → Person$1'});
  await page.keyboard.press('Escape');
  assert.equal(await page.locator('.ie-return-note,.ie-missing,.ie-linked-selected').count(),0);
  assert(await page.isDisabled('#after .ie-undo-edit'));
  assert(await page.isHidden('#after .ie-inspector'));

  // Real first question. Its arrows are independent of the hidden pair.
  await page.click('#start');
  await page.waitForSelector('#witness .ie-instance');
  await page.setViewportSize({width:360,height:760});
  const hint={scene:'Person$0 teaches Class$1.',details:'Look at the other classes too.',
    check:'Who belongs to a group in the class?'};
  // A provider may include both names in a single phrase.
  const links=[link('scene','Person$0 teaches Class$1','instance','Person.Teaches',['Person$0','Class$1'])];
  await explain('#explainQuestion',hint,links);
  await atom(dialog,'Person$0').tap();
  await centered({'#witness':'Person$0'});
  await edge(page.locator('#questionNote'),'teaches').tap();
  await centered({'#witness':'Person$0 → Class$1'});
  await page.screenshot({path:'.cache/visual-review/360x760-6-question-link.png'});
  await page.keyboard.press('Escape');
  assert.equal(await page.locator('#witness .ie-linked-selected,#witness .ie-return-note').count(),0);
  assert(await page.isDisabled('#undo'));
  assert.equal(await page.locator('#history .answer').count(),0);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));

  // Once the user answers, the same explanation belongs to its history entry.
  await page.tap('#yes');
  await page.tap('#history .answer summary');
  await explain('#history .answer button.link',hint,links);
  await edge(dialog,'teaches').tap();
  await centered({'#history .answer':'Person$0 → Class$1'});
  assert.equal(await page.locator('#history .answer').count(),1);

  // The original starts empty at the observed frame. The self-loop
  // exists in frame 2 and the single edited frame.
  await page.setViewportSize({width:1360,height:880});
  await open(58227);
  const tab=page.locator('#before').getByRole('button',{name:'View frame 2'});
  assert.equal(await tab.getAttribute('aria-pressed'),'false');
  const trace=await explain('#explainPair',{
    scene:'In frame 2, File$1 links to itself.',
    details:'A second file is present too.',
    check:'What do you see when the trace returns to frame 1?'
  },[
    link('scene','File$1','original','',['File$1'],2),
    link('scene','links to itself','original','File.link',['File$1','File$1'],2)
  ]);
  assert.deepEqual(arrows(trace,'In frame 1, File$1 links to File$1.'),[]);
  assert.equal(arrows(trace,'In frame 2, File$1 links to File$1.')[0].frame,2);
  await edge(dialog,'links to itself').hover();
  await dialog.locator('.explainPreviewTip').waitFor({timeout:3000});
  assert.match(await dialog.locator('.explainPreviewTip').innerText(),/frame 2/i);
  assert.equal(await tab.getAttribute('aria-pressed'),'false');
  assert.equal(await page.locator('g.ie-linked-hover').count(),0);
  await atom(dialog,'File$1').click();
  await centered({'#before':'File$1','#after':'File$1'});
  assert.equal(await tab.getAttribute('aria-pressed'),'true');
  await page.locator('#before').getByRole('button',{name:'View frame 1'}).click();
  await edge(pair,'links to itself').press('Enter');
  await centered({'#before':'File$1 → File$1','#after':'File$1 → File$1'});
  const loop=page.locator('#after .ie-edge[data-from="File$1"][data-to="File$1"]');
  // The same self-loop stays in the edit, but the sentence refers to
  // the original's second frame. Its mention must follow the timeline.
  await loop.press('Enter');
  assert.equal(await pair.locator('.is-mentioned').innerText(),'links to itself');
  await page.locator('#before').getByRole('button',{name:'View frame 1'}).click();
  await loop.press('Enter');
  assert.equal(await pair.locator('.is-mentioned,.explainBack').count(),0);
  await edge(pair,'links to itself').click();
  await centered({'#before':'File$1 → File$1','#after':'File$1 → File$1'});
  // Replacing a note must release the return buttons bound to its old text.
  await explain('#explainPair',{
    scene:'Frame 1 is empty.',details:'Check the next frame too.',
    check:'In the edit, where is File$2?'
  },[]);
  await dialog.getByText('Frame 1 is empty.').waitFor();
  assert.equal(await page.locator('.ie-return-note').count(),0);
  await atom(dialog,'File$2').press('Enter');
  await centered({'#before':null,'#after':'File$2'});
  assert(await page.isDisabled('#after .ie-undo-edit'));

  // Use an object from the solver's actual witness, which may vary by run.
  await open(7390);
  await page.click('#start');
  const name=await page.locator('#resultCard .ie-node').first().getAttribute('data-atom');
  await explain('#resultCard button:text("Explain this counterexample")',{
    scene:'Look at '+name+'.',details:'Follow the arrows.',check:'What do they show?'
  },[]);
  await atom(dialog,name).hover();
  assert.equal(await page.locator('#resultCard .ie-node.ie-linked-hover').getAttribute('data-atom'),name);
  await atom(dialog,name).click();
  await centered({'#resultCard':name});
  await page.locator('#resultCard .ie-node.ie-linked-selected').press('Enter');
  assert.equal(await page.locator('#resultCard .is-mentioned').innerText(),name);

  // A sampled transition can be hidden by the default source. Show the
  // full caption even when the same arrow has other events in the edit.
  await page.setViewportSize({width:1320,height:810});
  await open(26435);
  assert.equal(await page.inputValue('#before .ie-source'),'State$0');
  const transition=['State$1','Event$10','State$0'];
  const dense=await explain('#explainPair',{
    scene:'State$1 moves to State$0 on Event$10.',details:'Several events can lead to the same state.',
    check:'What happens after this event?'
  },[link('scene','moves to','original','State.trans',transition)]);
  assert.equal(dense.original.frames[0].fields['State.trans'].complete,false);
  await edge(dialog,'moves to').hover();
  await dialog.locator('.explainPreviewTip').waitFor({timeout:3000});
  assert.match(await dialog.locator('.previewField').textContent(),/Event\$10/);
  assert.equal(await page.inputValue('#before .ie-source'),'State$0');
  assert.equal(await page.locator('g.ie-linked-hover').count(),0);
  await edge(dialog,'moves to').click();
  await centered({'#before':'State$1 → State$0','#after':'State$1 → State$0'});
  assert.equal(await page.inputValue('#before .ie-source'),'State$1');
  assert((await page.textContent('#before .ie-selection')).endsWith(transition.join(' → ')));
  assert.match(await page.textContent('#after .ie-selection'),/Different values/);
  assert(await page.locator('.ie-comparison .ie-selection').evaluateAll(nodes=>
    nodes.every(n=>n.scrollWidth<=n.clientWidth+1)));
  await page.mouse.move(1,1);
  await page.screenshot({path:'.cache/visual-review/1320x810-26435-explanation-link.png'});
  assert.deepEqual(calls,[[6,'pair'],[6,'question'],[6,'question'],[58227,'pair'],[58227,'pair'],
    [7390,'witness'],[26435,'pair']]);
  assert.deepEqual(errors,[]);
}

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM});
  try {
    await exercise(browser);
    console.log('Explanation links centered paired, temporal, follow-up, history and solver diagrams.');
  } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1});
