// A finger that moves first can draw from an editable atom or pan a view.
// Use the editor's drag threshold so a gesture never does both.
export const dragDistance=6;

export function holdPreview(down,target,show,hide){
  if(down.pointerType!=='touch' || !down.isPrimary || down.button!==0)return;
  const {pointerId,clientX,clientY}=down;
  const controller=new AbortController();
  const capture={signal:controller.signal,capture:true};
  let held=false,released=false;
  const timer=setTimeout(()=>{
    if(!target.isConnected || !target.getClientRects().length)return controller.abort();
    held=true;
    show(down);
  },450);

  // A resize or another finger can dismiss the hint before this finger
  // lifts. A recognized hold still owns the gesture until release.
  function dismiss(){
    clearTimeout(timer);
    if(!held)return controller.abort();
    hide?.();
    hide=null;
  }
  window.addEventListener('pointerdown',()=>released ? controller.abort() : dismiss(),capture);
  window.addEventListener('pointermove',event=>{
    if(released || event.pointerId!==pointerId)return;
    if(held){
      // The editor may already have pointer capture. Keep its pending
      // drag from starting if the finger drifts after a successful hold.
      event.stopPropagation();
    }else if(Math.hypot(event.clientX-clientX,event.clientY-clientY)>=dragDistance){
      dismiss();
    }
  },capture);
  for(const type of ['pointerup','pointercancel']){
    window.addEventListener(type,event=>{
      if(event.pointerId!==pointerId)return;
      released=true;
      dismiss();
      if(type==='pointercancel')controller.abort();
      // touchend and compatibility mouse events may follow pointerup.
      else if(held)setTimeout(()=>controller.abort(),600);
    },capture);
  }
  window.addEventListener('lostpointercapture',event=>{
    if(event.pointerId===pointerId && event.target===target)dismiss();
  },capture);
  for(const type of ['blur','resize','keydown']){
    window.addEventListener(type,dismiss,{signal:controller.signal});
  }
  window.addEventListener('pagehide',()=>{
    dismiss();
    controller.abort();
  },{signal:controller.signal});

  target.addEventListener('contextmenu',event=>event.preventDefault(),capture);
  // Suppress native focus and the release click only after recognition.
  // A short tap and a swipe keep their normal browser behavior.
  for(const type of ['touchmove','touchend']){
    target.addEventListener(type,event=>{
      if(held && event.touches.length<2 && event.cancelable)event.preventDefault();
    },{...capture,passive:false});
  }
  for(const type of ['mousedown','click']){
    target.addEventListener(type,event=>{
      if(!held || !event.detail)return;
      event.preventDefault();
      event.stopImmediatePropagation();
    },capture);
  }
}
