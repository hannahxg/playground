// Keep the camera's optical centre in the area above the floating arrangement.
export function watchViewport(host, change) {
  const panel=document.getElementById('arrangement');
  let frame;
  const measure=()=>{
    frame=null;
    const rect=host.getBoundingClientRect();
    if(!rect.width || !rect.height) return;
    const overlay=panel.getBoundingClientRect();
    const overlaps=overlay.right>rect.left && overlay.left<rect.right;
    const visibleHeight=overlaps ? Math.max(1,Math.min(rect.height,overlay.top-rect.top-12)) : rect.height;
    change({width:rect.width,height:rect.height,fraction:visibleHeight/rect.height,
      shift:(rect.height-visibleHeight)/(2*rect.height)});
  };
  const observer=new ResizeObserver(()=>{if(!frame)frame=requestAnimationFrame(measure);});
  observer.observe(host);observer.observe(panel);
  measure();
  return ()=>{observer.disconnect();cancelAnimationFrame(frame);};
}

export function applyViewport(camera, view) {
  const aspect=Math.max(.6,Math.min(4,view.width/view.height));
  // A shifted projection preserves the orbit pivot and the full-screen image.
  camera.setViewOffset(aspect*view.height,view.height,0,view.shift*view.height,
    aspect*view.height,view.height);
}

export function resizeArrangement() {
  const edge=document.getElementById('arrangement-edge');
  const panel=document.getElementById('arrangement');
  const root=document.documentElement;
  const storageKey='playground.arrangement-height'+(document.documentElement.dataset.theme==='light' ? '.light' : '');
  let ratio=null, drag=null;
  try { const saved=Number(localStorage.getItem(storageKey));if(saved>.05 && saved<.9)ratio=saved; } catch {}
  const bounds=()=>{
    const height=document.querySelector('main').clientHeight;
    const min=Math.min(height*.55,Math.max(90,panel.querySelector('.transport').offsetHeight+20));
    return {height,min,max:Math.max(min,Math.min(height*.72,height-160))};
  };
  function setHeight(value,save=false) {
    const {height,min,max}=bounds();
    const size=Math.max(min,Math.min(max,value));
    root.style.setProperty('--arrangement-height',size+'px');
    ratio=size/height;
    if(save)try{localStorage.setItem(storageKey,String(ratio));}catch{}
    syncAria();
  }
  function syncAria() {
    const {min,max}=bounds();
    const size=Math.round(panel.getBoundingClientRect().height);
    edge.setAttribute('aria-valuemin',Math.round(min));
    edge.setAttribute('aria-valuemax',Math.round(max));
    edge.setAttribute('aria-valuenow',size);
    edge.setAttribute('aria-valuetext',size+' pixels tall');
  }
  edge.addEventListener('pointerdown',event=>{
    if(event.button!==0)return;
    event.preventDefault();
    drag={id:event.pointerId,y:event.clientY,height:panel.getBoundingClientRect().height};
    edge.setPointerCapture(event.pointerId);
    document.body.classList.add('resizing-arrangement');
  });
  edge.addEventListener('pointermove',event=>{
    if(drag?.id===event.pointerId)setHeight(drag.height+drag.y-event.clientY);
  });
  function finish() {
    if(!drag)return;
    drag=null;document.body.classList.remove('resizing-arrangement');
    setHeight(panel.getBoundingClientRect().height,true);
  }
  for(const type of ['pointerup','pointercancel','lostpointercapture'])edge.addEventListener(type,finish);
  window.addEventListener('blur',finish);
  edge.addEventListener('keydown',event=>{
    if(!['ArrowUp','ArrowDown','Home','End'].includes(event.key))return;
    event.preventDefault();
    const {min,max}=bounds(),size=panel.getBoundingClientRect().height;
    setHeight(event.key==='Home' ? min : event.key==='End' ? max :
      size+(event.key==='ArrowUp'?1:-1)*(event.shiftKey?50:20),true);
  });
  const observer=new ResizeObserver(()=>{
    if(ratio!==null && !drag)setHeight(ratio*bounds().height);
    else syncAria();
  });
  observer.observe(document.querySelector('main'));observer.observe(panel.querySelector('.transport'));
  if(ratio!==null)setHeight(ratio*bounds().height);else syncAria();
}
