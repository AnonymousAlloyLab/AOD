// Real session cookies, model selection and account storage. Both servers
// use temporary configurations and the provider transport stays offline.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const http=require('node:http');
const {resolve}=require('node:path');
const {createInterface}=require('node:readline');

const fixture=`
import json, sys, threading
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from ai_config import load_config
from server import AODServer, Catalog

secret='sk-'+'aod-offline-provider'
def provider(host,path,headers,body):
    assert (host,path)==('api.openai.com','/v1/responses')
    assert headers['Authorization']=='Bearer '+secret
    assert body['model']=='gpt-6.2-sol'
    reply={'scene':'One file is outside the trash.', 'details':'The trash is empty.',
           'check':'Which file could you move?', 'links':[]}
    return {'status':'completed','output':[{'type':'message','content':[
        {'type':'output_text','text':json.dumps(reply)}]}]}

def start(root,mode,**settings):
    path=Path(root)/(mode+'.json')
    providers={'openai':{'token':secret,'models':[
        'gpt-6.1-terra',{'id':'disabled-model','enabled':False},'gpt-6.2-sol']}}
    path.write_text(json.dumps(dict(deployment=mode,providers=providers,**settings)))
    path.chmod(0o600)
    server=AODServer(('127.0.0.1',0),config=load_config(path))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    return server.server_port

with TemporaryDirectory() as root, patch('explanations._post',provider), patch('server.Catalog',return_value=Catalog()):
    local=start(root,'local')
    public=start(root,'public',public_origin='https://aod.test',account_db=root+'/test.db',
                 verification={'question':'How many corners does a square have?','answers':['four','4']})
    print(local,public,flush=True)
    sys.stdin.read()
`;

// Emulate the HTTPS reverse proxy without certificates, DNS or a public listener.
async function proxy(route,port){
  const request=route.request(),url=new URL(request.url());
  const headers={...await request.allHeaders(),host:url.host,'x-real-ip':'127.0.0.1'};
  const upstream=http.request({host:'127.0.0.1',port,headers,method:request.method(),path:url.pathname+url.search});
  const response=once(upstream,'response');
  upstream.end(request.postDataBuffer());
  const [res]=await response,chunks=[];
  for await(const chunk of res)chunks.push(chunk);
  if(res.headers['set-cookie'])res.headers['set-cookie']=res.headers['set-cookie'][0];
  const body=Buffer.concat(chunks);
  assert(!body.includes('aod-offline-provider'));
  await route.fulfill({status:res.statusCode,headers:res.headers,body});
}

async function exercise(browser,local,publicPort){
  const page=await browser.newPage({viewport:{width:390,height:780},isMobile:true,hasTouch:true});
  const errors=[],sends=[];
  page.on('pageerror',error=>errors.push(error.message));
  const base='http://127.0.0.1:'+local;
  await page.route('**/*',async route=>{
    const req=route.request(),url=new URL(req.url());
    assert(!req.headers()['x-aod-key']);
    if(url.pathname==='/api/explain')sends.push(req.postDataJSON().model);
    if(url.origin==='https://aod.test')return proxy(route,publicPort);
    assert.equal(url.origin,base);
    return route.continue();
  });
  const open=async origin=>{
    await page.goto(origin+'/#59861');
    await page.click('#explainPair');
    await page.waitForSelector('#explainModel');
    const models=await page.locator('#explainModel option').evaluateAll(items=>items.map(m=>m.value));
    assert.deepEqual(models.sort(),['gpt-6.1-terra','gpt-6.2-sol']);
    assert.equal(await page.inputValue('#explainModel'),'gpt-6.2-sol');
    assert(await page.isHidden('#explainKey'));
  };
  const send=async()=>{
    await page.click('#explainSend');
    await page.locator('#explainResult').getByText('One file is outside the trash.').waitFor();
  };
  const credentials=async()=>{
    await page.fill('#aiUsername','reader');
    await page.fill('#aiPassword','quiet classroom example');
  };
  await open(base);
  assert(await page.isHidden('#aiAccount'));
  assert.deepEqual(sends,[]);
  await send();

  await open('https://aod.test');
  assert(await page.isDisabled('#explainSend'));
  await page.click('#aiToggle');
  await page.getByText('How many corners does a square have?').waitFor();
  await page.locator('#aiAccount').evaluate(form=>form.scrollIntoView({block:'center'}));
  assert(await page.locator('#explainDialog').evaluate(d=>d.scrollWidth<=d.clientWidth+1));
  await page.screenshot({path:resolve(__dirname,'../.cache/visual-review/390x780-59861-register.png')});
  await credentials();
  await page.fill('#aiAnswer','three');
  await page.click('#aiSubmit');
  await page.waitForSelector('#aiError');
  assert(await page.isDisabled('#explainSend'));
  await credentials();
  await page.fill('#aiAnswer','four');
  await page.click('#aiSubmit');
  await page.waitForSelector('#aiLogout');
  assert.match(await page.textContent('#aiUser'),/reader/);
  const [session]=await page.context().cookies('https://aod.test');
  assert(session.secure && session.httpOnly && session.sameSite==='Strict');
  await page.reload();
  await page.click('#explainPair');
  await page.waitForSelector('#aiLogout');
  assert.deepEqual(sends,['gpt-6.2-sol']);
  await send();
  await page.click('#aiLogout');
  await page.waitForSelector('#aiAccount');
  assert(await page.isDisabled('#explainSend'));
  assert.deepEqual(await page.context().cookies('https://aod.test'),[]);
  await credentials();
  await page.click('#aiSubmit');
  await page.waitForSelector('#aiLogout');
  assert(await page.isEnabled('#explainSend'));
  assert.deepEqual(sends,['gpt-6.2-sol','gpt-6.2-sol']);

  // An open dialog may outlive its session. The server must gate the send.
  await page.context().clearCookies();
  const [expired]=await Promise.all([
    page.waitForResponse('https://aod.test/api/explain'),page.click('#explainSend')
  ]);
  assert.equal(expired.status(),401);
  await page.waitForSelector('#aiAccount');
  assert(await page.isDisabled('#explainSend'));
  assert.equal(await page.inputValue('#aiPassword'),'');
  assert.deepEqual(errors,[]);
}

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM});
  const child=spawn('python3',['-B','-c',fixture],{cwd:resolve(__dirname,'..'),stdio:['pipe','pipe','inherit']});
  const exit=once(child,'exit');
  try {
    for await(const line of createInterface({input:child.stdout})){
      await exercise(browser,...line.split(' ').map(Number));
      console.log('Configured local AI, public verification, sign-in, sign-out and saved sessions passed.');
      return;
    }
    throw Error('Could not start the account test servers.');
  } finally {
    child.stdin.end();
    await browser.close();
    assert.equal((await exit)[0],0);
  }
})().catch(error=>{console.error(error);process.exitCode=1});
