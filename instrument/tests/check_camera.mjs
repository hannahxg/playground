// Exercise camera controls without changing the running arrangement or TD scene.
import {spawn} from 'node:child_process';
import {mkdir,readFile,writeFile} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import assert from 'node:assert/strict';
import * as THREE from '../node_modules/three/build/three.module.js';
const base=process.argv[2]||'http://127.0.0.1:8773';
const folder=new URL('../_processing/camera-check/',import.meta.url);
await mkdir(folder,{recursive:true});
const draft=new URL('../arrangement/state.json',folder);
const before=await readFile(draft,'utf8');
const catalog=await(await fetch(base+'/api/catalog')).json();
const viewportCode=await readFile(new URL('../viewport.js',import.meta.url),'utf8');
const {applyViewport}=await import('data:text/javascript;base64,'+Buffer.from(viewportCode).toString('base64'));
for(const fraction of [.25,.6,.9]) {
 const camera=new THREE.PerspectiveCamera(43,1,.1,80);
 applyViewport(camera,{width:1600,height:1000,shift:(1-fraction)/2});
 const projected=new THREE.Vector3(0,0,-3).project(camera);
 assert(Math.abs((1-projected.y)*500-fraction*500)<1e-6,'The orbit pivot does not project to the unobscured centre.');
}
const chrome=spawn('C:/Program Files/Google/Chrome/Application/chrome.exe',[
 '--headless=new','--remote-debugging-port=9236','--user-data-dir='+fileURLToPath(new URL('chrome',folder)),
 '--window-size=1600,1000','--enable-unsafe-swiftshader','--use-angle=swiftshader','about:blank'
],{windowsHide:true,stdio:'ignore'});
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const errors=[], measurements={};let ws,call;
try {
 let tabs;for(let i=0;i<40&&!tabs;i++){try{tabs=await(await fetch('http://127.0.0.1:9236/json/list')).json();}catch{await sleep(150);}}
 ws=new WebSocket(tabs.find(t=>t.type==='page').webSocketDebuggerUrl);
 await new Promise((r,j)=>{ws.onopen=r;ws.onerror=j;});
 const pending=new Map();let serial=0;
 call=(method,params={})=>new Promise((r,j)=>{pending.set(++serial,[r,j]);ws.send(JSON.stringify({id:serial,method,params}));});
 ws.onmessage=({data})=>{const m=JSON.parse(data);if(m.id){const [r,j]=pending.get(m.id);pending.delete(m.id);m.error?j(m.error):r(m.result);}else if(m.method==='Runtime.exceptionThrown')errors.push(m.params.exceptionDetails.exception?.description||m.params.exceptionDetails.text);};
 const evaluate=async expression=>{const r=await call('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true,userGesture:true});if(r.exceptionDetails)throw Error(JSON.stringify(r.exceptionDetails));return r.result.value;};
 const until=async(expression,ms=6000)=>{const end=performance.now()+ms;while(performance.now()<end){if(await evaluate(expression))return;await sleep(20);}throw Error('Timed out: '+expression);};
 await call('Runtime.enable');await call('Page.enable');await call('Network.enable');
 await call('Page.bringToFront');await call('Emulation.setFocusEmulationEnabled',{enabled:true});
 await call('Network.setBlockedURLs',{urls:[base+'/app.js']});
 await call('Network.setCacheDisabled',{cacheDisabled:true});
 await call('Page.navigate',{url:base});
 await until("!!document.querySelector('#forest')");
 // Instantiate the production forest in isolation. Only the TD response is simulated.
 await evaluate(`(async()=>{
   const nativeFetch=window.fetch;
   const pixel=await nativeFetch('data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=').then(r=>r.blob());
   window.fetch=async(...args)=>{
     if(args[0]!=='/api/td-frame')return nativeFetch(...args);
     window.cameraRequest=JSON.parse(args[1].body);
     const view=window.cameraRequest.view;
     return new Response(pixel,{status:200,headers:{'X-Playground-Scene':JSON.stringify({
       mode:view,performing:view==='perform',cards:{},distance:4.5,editing:null
     })}});
   };
   const {forest}=await import('/forest.js');
   localStorage.removeItem('playground.arrangement-height');
   const {resizeArrangement}=await import('/viewport.js');resizeArrangement();
   window.testCatalog=${JSON.stringify({...catalog,fragments:catalog.fragments.slice(0,3)})};
   window.picks=0;window.drops=0;
   window.world=forest(document.querySelector('#forest'),testCatalog.fragments,
     ()=>window.picks++,()=>window.drops++,document.querySelector('#arrangement'),testCatalog,
     ()=>world.edit(null));
 })()`);
 await until("document.querySelector('#forest').dataset.tour==='moving'&&!!window.cameraRequest");
 const safeView=()=>evaluate(`(()=>{
   const f=document.querySelector('#forest').getBoundingClientRect(),a=document.querySelector('#arrangement').getBoundingClientRect();
   return {height:a.height,viewportHeight:f.height,expectedCenter:(a.top-f.top-12)/2,
     center:Number(document.querySelector('#forest').dataset.viewCenterY),shift:window.cameraRequest.view_shift};
 })()`);
 let safe=await safeView();
 assert(Math.abs(safe.expectedCenter-safe.center)<2,'Camera centre is behind the arrangement.');
 const edge=await evaluate("(()=>{const r=document.querySelector('#arrangement-edge').getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()");
 await call('Input.dispatchMouseEvent',{type:'mousePressed',x:edge.x,y:edge.y,button:'left',clickCount:1});
 await call('Input.dispatchMouseEvent',{type:'mouseMoved',x:edge.x,y:edge.y+100,button:'left',buttons:1});
 await call('Input.dispatchMouseEvent',{type:'mouseReleased',x:edge.x,y:edge.y+100,button:'left',clickCount:1});
 await sleep(250);const smaller=await safeView();
 assert(smaller.height<safe.height-80,'Dragging down did not shrink the arrangement.');
 assert(smaller.center>safe.center+35,'Camera centre did not follow the unobscured area.');
 assert(Math.abs(smaller.expectedCenter-smaller.center)<2);
 assert(Math.abs(smaller.shift-(.5-smaller.center/smaller.viewportHeight))<.002,'TD did not receive the projection shift.');
 await evaluate("document.querySelector('#arrangement-edge').focus()");
 await call('Input.dispatchKeyEvent',{type:'keyDown',key:'End',code:'End'});
 await call('Input.dispatchKeyEvent',{type:'keyUp',key:'End',code:'End'});
 await sleep(180);safe=await safeView();assert(safe.height>smaller.height+200,'Keyboard resize did not expand the panel.');
 await call('Input.dispatchKeyEvent',{type:'keyDown',key:'Home',code:'Home'});
 await call('Input.dispatchKeyEvent',{type:'keyUp',key:'Home',code:'Home'});
 await sleep(180);assert((await safeView()).height<150);
 await evaluate('document.activeElement.blur()');
 const phase=()=>evaluate("Number(document.querySelector('#forest').dataset.tourPhase)");
 const snapshot=()=>evaluate('window.cameraRequest');
 const distance=(a,b)=>Math.hypot(...a.map((x,i)=>x-b[i]));
 const viewDistance=v=>distance(v.camera,v.target);
 const rect=await evaluate("(()=>{const r=document.querySelector('#forest canvas').getBoundingClientRect();return {x:r.x+40,y:r.y+40}})()");
 const mouse=(type,x,y,extra={})=>call('Input.dispatchMouseEvent',{type,x,y,...extra});
 const wheel=(deltaY,deltaMode=0)=>evaluate(`document.querySelector('#forest canvas').dispatchEvent(new WheelEvent('wheel',{deltaY:${deltaY},deltaMode:${deltaMode},cancelable:true,bubbles:true}))`);
 async function resume() {
   await evaluate('new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))');
   if(await evaluate("document.querySelector('#forest').dataset.tour==='moving'")){
     await evaluate("document.querySelector('.tour-control').click()");
     await until("document.querySelector('#forest').dataset.tour==='paused'");
   }
   assert(await evaluate("document.querySelector('.tour-control').textContent==='Resume tour'"));
   const at=performance.now();
   await evaluate("document.querySelector('.tour-control').click()");
   await until("document.querySelector('#forest').dataset.tour==='moving'",350);
   return performance.now()-at;
 }
 await evaluate("world.preview(testCatalog.fragments[0].id,60)");
 measurements.resumeDuringAuditionMs=await resume();
 const initialPhase=await phase();await sleep(150);assert(await phase()>initialPhase);
 await evaluate('world.preview(null,0)');await sleep(80);
 assert(await evaluate("document.querySelector('#forest').dataset.tour==='moving'"),'An earlier audition ending paused the resumed tour again.');
 await mouse('mouseMoved',rect.x,rect.y);
 const emptyPhase=await phase();await sleep(400);
 assert(await phase()>emptyPhase,'Moving the pointer over empty space paused the tour.');
 assert(await evaluate("document.querySelector('.tour-control').textContent==='Pause tour'"));
 // Find an actual alpha-mask hit in the three real facilities.
 const view=await snapshot(),height=await evaluate('innerHeight');
 const camera=new THREE.PerspectiveCamera(43,view.aspect,.1,80);
 camera.setViewOffset(view.aspect*height,height,0,view.view_shift*height,view.aspect*height,height);
 camera.position.set(...view.camera);camera.lookAt(new THREE.Vector3(...view.target));camera.updateMatrixWorld();
 let hovered=false;
 search: for(const f of catalog.fragments.slice(0,3)) {
   const matrix=new THREE.Matrix4().compose(new THREE.Vector3(...f.position),
     new THREE.Quaternion().setFromEuler(new THREE.Euler(...view.poses[f.id])),new THREE.Vector3(1,1,1));
   for(const dx of [0,-.4,.4,-.8,.8])for(const dy of [0,-.4,.4]){
     const p=new THREE.Vector3(...f.visual_center).add(new THREE.Vector3(dx,dy,0)).applyMatrix4(matrix).project(camera);
     const x=(p.x+1)*view.aspect*height/2,y=(1-p.y)*height/2;
     if(p.z<-1||p.z>1||x<20||x>view.aspect*height-20||y<20||y>height*.45)continue;
     await mouse('mouseMoved',x,y);await sleep(25);
     if(await evaluate("!!document.querySelector('#forest').dataset.hovered")){hovered=true;break search;}
   }
   if(hovered)break;
 }
 assert(hovered,'No real facility could be hovered.');
 await until("document.querySelector('#forest').dataset.tourPauseReason==='hover'&&document.querySelector('.tour-control').textContent==='Resume tour'");
 const heldPhase=await phase();await sleep(200);assert.equal(await phase(),heldPhase);
 measurements.resumeAfterHoverMs=await resume();
 await sleep(150);assert(await phase()>heldPhase,'Resume from hover did not start travel.');
 measurements.resumeAfterPointerMs=await resume();
 // Zoom works even when an old hover had frozen the camera; successive ticks accumulate.
 await evaluate("document.querySelector('.tour-control').click()");
 await sleep(450);const zoomBefore=await snapshot();
 await wheel(-100);await sleep(180);const zoomAfter=await snapshot();
 measurements.exploreZoomMovement=distance(zoomAfter.camera,zoomBefore.camera);
 assert(measurements.exploreZoomMovement>.75,'Explore wheel movement is too small or still blocked.');
 for(let i=0;i<5;i++){await wheel(-100);await sleep(35);}
 await sleep(180);const zoomMany=await snapshot();
 assert(distance(zoomMany.camera,zoomBefore.camera)>4,'Repeated zoom still saturates at the old short range.');
 await evaluate("world.select(testCatalog.fragments[0].id)");
 await until("document.querySelector('#forest').dataset.focusState==='settled'");
 await sleep(180);const focused=await snapshot();
 for(let i=0;i<6;i++){await wheel(-35);await sleep(25);}
 await sleep(160);const focusedZoom=await snapshot();
 measurements.focusedZoomRatio=viewDistance(focusedZoom)/viewDistance(focused);
 assert(measurements.focusedZoomRatio<.75,'Continuous focused zoom keeps restarting its animation.');
 // Right-drag pans in screen coordinates even when it starts over a facility.
 const drag=async(button,dx,dy,modifiers=0)=>{
   await mouse('mousePressed',rect.x,rect.y,{button,clickCount:1,modifiers});
   for(let i=1;i<=6;i++){
     await mouse('mouseMoved',rect.x+dx*i/6,rect.y+dy*i/6,{button,buttons:button==='right'?2:1,modifiers});
     await sleep(25);
   }
   await mouse('mouseReleased',rect.x+dx,rect.y+dy,{button,clickCount:1,modifiers});
   await sleep(150);
 };
 const panBefore=await snapshot();await drag('right',120,40);const panAfter=await snapshot();
 measurements.panMovement=distance(panAfter.target,panBefore.target);
 assert(measurements.panMovement>.15,'Pan did not move the view target.');
 assert(Math.abs(viewDistance(panAfter)-viewDistance(panBefore))<.12,'Pan changed the zoom distance.');
 // An empty-space left drag must still orbit, not add a voice.
 await evaluate("world.edit({...testCatalog.fragments[0],id:'camera-test',fragment:testCatalog.fragments[0].id,start:0,end:1})");
 await until("document.querySelector('#forest').dataset.mode==='edit'");
 await sleep(1000);const editBefore=await snapshot();
 await wheel(-100);await sleep(200);const editAfter=await snapshot();
 measurements.editZoomRatio=viewDistance(editAfter)/viewDistance(editBefore);
 assert(measurements.editZoomRatio<.85,'Edit zoom is still heavily damped.');
 const orbitBefore=await snapshot();await drag('left',35,15);const orbitAfter=await snapshot();
 assert(distance(orbitAfter.camera,orbitBefore.camera)>.2,'Empty-space orbit did not respond.');
 await drag('left',70,20,8);const shiftPan=await snapshot();
 assert(distance(shiftPan.target,orbitAfter.target)>.1,'Shift-drag did not pan.');
 assert.equal(await evaluate('window.picks+window.drops'),0,'Camera input triggered a facility selection or drop.');
 await call('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'reduce'}]});
 await evaluate('world.edit(null)');
 await until("document.querySelector('#forest').dataset.tour==='paused'");
 assert.equal(await readFile(draft,'utf8'),before,'The saved arrangement changed.');
 assert(!errors.length,JSON.stringify(errors));
 const report={measurements,checks:['immediate resume overrides earlier audition and pointer holds',
   'empty pointer movement does not pause travel','hover pause shows Resume and one click restarts travel',
   'invisible edge drag and keyboard resize','camera centre follows the unobscured area','TD projection shift forwarded',
   'sustained explore and focused zoom','right-drag and shift-drag pan','edit zoom and orbit',
   'no accidental facility selection','reduced-motion pause','draft preserved; no TD requests'],errors};
 await writeFile(new URL('report.json',folder),JSON.stringify(report,null,2));
 console.log(JSON.stringify(report,null,2));
} finally {
 if(call)await call('Page.navigate',{url:'about:blank'}).catch(()=>{});
 ws?.close();chrome.kill();
}
