// Exercise touch arbitration on a paired diagram without an AI explanation.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');

async function exercise(browser){
  const page=await browser.newPage({viewport:{width:390,height:780},isMobile:true,hasTouch:true});
  const input=await page.context().newCDPSession(page);
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  page.setDefaultTimeout(4000);
  const touch=(type,...touchPoints)=>input.send('Input.dispatchTouchEvent',{type,touchPoints});
  const center=async scope=>{
    await page.locator(scope+' .ie-canvas').evaluate(n=>n.scrollIntoView({block:'center'}));
    await page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))));
  };
  const atom=async (scope,i)=>{
    const {x,y,width,height}=await page.locator(scope+' .ie-node[data-atom="Node$'+i+'"]').boundingBox();
    return {x:x+width/2,y:y+height/2,id:1};
  };
  const idle=async ()=>{
    assert.equal(await page.locator('.ie-linked-hover,.ie-linked-selected,.ie-preview').count(),0);
    assert(await page.isHidden('#after .ie-inspector'));
    assert(await page.isDisabled('#after .ie-undo-edit'));
  };
  await page.goto('http://127.0.0.1:'+Number(process.env.PORT || 8791)+'/#24167');
  await center('#before');
  // Press the curve itself, away from both the arrowhead and label.
  const path=await page.locator('#before .ie-hit').first().evaluate(n=>{
    const p=n.getPointAtLength(n.getTotalLength()*.3).matrixTransform(n.getScreenCTM());
    if(document.elementFromPoint(p.x,p.y)!==n)throw Error('Expected the arrow path');
    return {x:p.x,y:p.y,id:1};
  });
  await touch('touchStart',path);
  await page.waitForSelector('#before .ie-edge.ie-linked-hover');
  await touch('touchEnd');
  await idle();

  // Starting a swipe immediately on the read-only tree still scrolls.
  const top=await page.evaluate(()=>scrollY),source=await atom('#before',0);
  await touch('touchStart',source);
  await touch('touchMove',{...source,y:source.y-70});
  await touch('touchMove',{...source,y:source.y-130});
  await page.waitForTimeout(550);
  await touch('touchEnd');
  assert(await page.evaluate(()=>scrollY)>top);
  await idle();

  await center('#after');
  const a=await atom('#after',0),b=await atom('#after',1);
  const scroll=await page.evaluate(()=>scrollY);
  await touch('touchStart',a);
  await touch('touchCancel');
  await page.waitForTimeout(550);
  await idle();

  // Normal jitter before recognition and drift afterwards cannot add an edge.
  await touch('touchStart',a);
  await touch('touchMove',{...a,x:a.x+2,y:a.y-2});
  await page.waitForSelector('#after .ie-node.ie-linked-hover');
  assert.equal(await page.locator('.ie-node.ie-linked-hover').count(),2);
  await touch('touchMove',b);
  assert.equal(await page.locator('.ie-preview').count(),0);
  await touch('touchEnd');
  assert.equal(await page.evaluate(()=>scrollY),scroll);
  await idle();

  await touch('touchStart',a);
  await page.waitForSelector('#after .ie-node.ie-linked-hover');
  await touch('touchCancel');
  await idle();
  await touch('touchStart',a);
  await touch('touchStart',a,{...b,id:2});
  await page.waitForTimeout(550);
  await touch('touchMove',b,{...a,id:2});
  await touch('touchEnd');
  await idle();

  // Moving first must draw, even when the user pauses over the destination.
  await touch('touchStart',a);
  await touch('touchMove',b);
  await page.waitForSelector('#after .ie-preview');
  await page.waitForTimeout(550);
  assert.equal(await page.locator('.ie-linked-hover').count(),0);
  await touch('touchEnd');
  await page.waitForSelector('#after .ie-edge[data-from="Node$0"][data-to="Node$1"]');
  assert(await page.isEnabled('#after .ie-undo-edit'));
  assert.deepEqual(errors,[]);
}

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM});
  try {
    await exercise(browser);
    console.log('Touch holds, swipes, cancellation and edge drawing stayed independent.');
  } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1});
