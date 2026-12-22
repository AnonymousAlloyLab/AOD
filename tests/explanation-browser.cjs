// Run with PORT and CHROMIUM as in tests/browser.cjs. The local preview is
// real. All generation requests are intercepted before reaching the server.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const {resolve} = require('node:path');

async function exercise(browser) {
  const base='http://127.0.0.1:'+Number(process.env.PORT || 8791)+'/';
  const page=await browser.newPage({viewport:{width:1360,height:880},acceptDownloads:true,hasTouch:true});
  const errors=[], calls=[];
  const openai='fixture-only-openai', gemini='fixture-only-gemini';
  const fixture=/fixture-only-(openai|gemini)/;
  const scene='Read the drawing. <img alt="untrusted">';
  const model=page.locator('#explainModel'), key=page.locator('#explainKey');
  const dialog=page.locator('#explainDialog'), result=page.locator('#explainResult');
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/*',route=>{
    const request=route.request(), url=request.url(), headers=request.headers();
    if (!url.startsWith(base) || fixture.test(url) || fixture.test(request.postData() || '')) {
      errors.push('Unexpected destination or key outside header');
      return route.abort();
    }
    if (url===base+'api/explain') {
      const data=request.postDataJSON();
      calls.push({method:request.method(),data,key:headers['x-aod-key']});
      return route.fulfill({json:{model:data.model,explanation:{
        scene,details:'Look at the Trash set.',check:'Which files does it contain?'
      }}});
    }
    if (headers['x-aod-key'] || fixture.test(JSON.stringify(headers))) {
      errors.push('Key sent outside explanation request');
      return route.abort();
    }
    return route.continue();
  });
  async function open(button,kind,id=59861) {
    const [res]=await Promise.all([page.waitForResponse(base+'api/explain/preview'),page.click(button)]);
    const input=res.request().postDataJSON();
    assert(res.ok());
    assert.deepEqual(input,{id,kind,instance:input.instance});
    assert(input.instance.frames.length);
    const {evidence}=await res.json();
    assert(evidence && evidence.prompt);
    if(kind!=='pair')assert(!('submittedBody' in evidence || 'original' in evidence || 'reference' in evidence));
    await dialog.waitFor();
    assert.equal(await key.getAttribute('type'),'password');
    return {input,evidence};
  }
  async function send(input,name,expectedKey) {
    const count=calls.length;
    await page.click('#explainSend');
    await result.getByText(scene,{exact:false}).first().waitFor();
    assert.equal(await result.locator('img').count(),0);
    assert.equal(calls.length,count+1);
    assert.deepEqual(calls.at(-1),{method:'POST',data:{...input,model:name},key:expectedKey});
    assert.doesNotMatch(await page.evaluate(()=>JSON.stringify([localStorage,sessionStorage,document.cookie])),fixture);
  }
  async function save() {
    const [file]=await Promise.all([page.waitForEvent('download'),page.click('#save')]);
    const text=await fs.readFile(await file.path(),'utf8');
    assert.doesNotMatch(text,fixture);
    assert(!text.includes('Read the drawing.'));
    return JSON.parse(text);
  }

  // The first preview must reflect the user's current edit. Changing models
  // and typing a key cannot trigger a generation or send it to the other provider.
  await page.goto(base+'#59861');
  await page.click('#copy');
  const copied=await open('#explainPair','pair');
  const folder=resolve(__dirname,'../.cache/visual-review');
  await fs.mkdir(folder,{recursive:true});
  await page.locator('#explainModel').waitFor();
  await page.mouse.move(1,1);
  await page.screenshot({path:resolve(folder,'1360x880-59861-preview.png')});
  assert.deepEqual(copied.input.instance.frames[0].Trash,[]);
  assert.equal(copied.evidence.edited.frames[0].sets.Trash.count,0);
  await model.selectOption('gpt-6.1-terra');
  await key.fill(openai);
  assert.equal(calls.length,0);
  await send(copied.input,'gpt-6.1-terra',openai);
  await page.click('#explainClose');
  await page.click('#restore');
  const restored=await open('#explainPair','pair');
  assert.deepEqual(restored.input.instance.frames[0].Trash,['File$0']);
  assert.deepEqual(restored.evidence.edited.frames[0].sets.Trash.members,['File$0']);
  await model.selectOption('gemini-3.5-flash-lite');
  assert.equal(await key.inputValue(),'');
  await key.fill(gemini);
  assert.equal(calls.length,1);
  await send(restored.input,'gemini-3.5-flash-lite',gemini);
  await page.click('#explainClose');

  // Keep the follow-up neutral. No prediction bits, hidden source or
  // labels should travel with the instance. Only the user can answer it.
  await page.click('#start');
  await page.waitForSelector('#witness .ie-instance');
  await page.setViewportSize({width:320,height:640});
  const question=await open('#explainQuestion','question');
  assert.deepEqual(question.evidence.instance.frames[0].sets.Trash.members,question.input.instance.frames[0].Trash);
  assert.doesNotMatch(JSON.stringify(question.evidence),
    /"(?:answers?|accept|reference|oracle|bits|body|submittedBody|studentAccepts|referenceAccepts|candidates|source|verdict)"\s*:|lone File - Trash|some Trash/i);
  assert.equal(calls.length,2);
  await send(question.input,'gemini-3.5-flash-lite',gemini);
  assert(await dialog.evaluate(d=>d.scrollWidth<=d.clientWidth+1 && d.getBoundingClientRect().width<=innerWidth+1));
  await page.tap('#explainForget');
  assert.equal(await key.inputValue(),'');
  await page.tap('#explainClose');
  assert.deepEqual((await save()).answers,[]);
  await page.tap('#yes');
  assert.deepEqual((await save()).answers,[{instance:question.input.instance,accept:true,by:'user'}]);
  await page.click('#history .answer summary');
  const earlier=await open('#history .answer button.link','question');
  assert.deepEqual(earlier.input,question.input);
  assert.equal(await key.inputValue(),'');
  await page.click('#explainClose');

  await page.reload();
  await open('#explainPair','pair');
  await model.selectOption('gpt-6.1-terra');
  assert.equal(await key.inputValue(),'');
  assert(await page.isDisabled('#explainSend'));
  assert(await dialog.evaluate(d=>d.scrollHeight<=d.clientHeight+1));
  await page.screenshot({path:resolve(folder,'320x640-59861-preview.png')});
  await page.click('#explainClose');
  for(const id of [7470,7390]){
    await page.goto(base+'#'+id);
    await page.waitForSelector('#crumb :text("#'+id+'")');
    await page.click('#start');
    if(id===7470){
      await page.waitForSelector('#questionCard:visible .ie-instance');
      await open('#explainQuestion','question',id);
    }else{
      await page.waitForSelector('#resultCard .notice.bad');
      await open('#resultCard button:text("Explain this counterexample")','witness',id);
    }
    await page.click('#explainClose');
  }
  assert.equal(calls.length,3);
  assert.deepEqual(errors,[]);
}

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM});
  try {
    await exercise(browser);
    console.log('Explanation previews, explicit sends, key isolation, mobile navigation and dialogue integrity passed.');
  } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1});
