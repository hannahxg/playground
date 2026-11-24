// Verify the full-width layout, library drawer and non-playing hover cards in Chrome.
import {spawn} from 'node:child_process';
import {mkdir,readFile,writeFile} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import assert from 'node:assert/strict';
import * as THREE from '../node_modules/three/build/three.module.js';
const base=process.argv[2]||'http://127.0.0.1:8773';
const folder=new URL('../_processing/layout-check/',import.meta.url);
await mkdir(folder,{recursive:true});
const before=await readFile(new URL('../arrangement/state.json',folder),'utf8');
const catalog=await(await fetch(base+'/api/catalog')).json();
await fetch(base+'/api/arrangement',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({operation:'stop'})});
const chrome=spawn('C:/Program Files/Google/Chrome/Application/chrome.exe',[
 '--headless=new','--remote-debugging-port=9235','--user-data-dir='+fileURLToPath(new URL('chrome',folder)),
 '--window-size=1600,1000','--enable-unsafe-swiftshader','--use-angle=swiftshader','about:blank'
],{windowsHide:true,stdio:'ignore'});
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
let ws,call,evaluate;const errors=[];
try {
 let tabs;for(let i=0;i<40&&!tabs;i++){try{tabs=await(await fetch('http://127.0.0.1:9235/json/list')).json();}catch{await sleep(150);}}
 ws=new WebSocket(tabs.find(t=>t.type==='page').webSocketDebuggerUrl);
 await new Promise((r,j)=>{ws.onopen=r;ws.onerror=j;});
 const pending=new Map();let serial=0;
 call=(method,params={})=>new Promise((r,j)=>{pending.set(++serial,[r,j]);ws.send(JSON.stringify({id:serial,method,params}));});
 ws.onmessage=({data})=>{const m=JSON.parse(data);if(m.id){const [r,j]=pending.get(m.id);pending.delete(m.id);m.error?j(m.error):r(m.result);}else if(m.method==='Runtime.exceptionThrown')errors.push(m.params.exceptionDetails.exception?.description||m.params.exceptionDetails.text);};
 evaluate=async expression=>{const r=await call('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true,userGesture:true});if(r.exceptionDetails)throw Error(JSON.stringify(r.exceptionDetails));return r.result.value;};
 const until=async(expression,seconds=18)=>{const end=Date.now()+seconds*1000;while(Date.now()<end){if(await evaluate(expression))return;await sleep(100);}throw Error('Timed out: '+expression+'; '+errors.join('\n'));};
 const screenshot=async name=>{const s=await call('Page.captureScreenshot',{format:'png'});await writeFile(new URL(name+'.png',folder),Buffer.from(s.data,'base64'));};
 await call('Runtime.enable');await call('Page.enable');await call('Network.enable');
 await call('Page.bringToFront');await call('Emulation.setFocusEmulationEnabled',{enabled:true});
 await call('Network.setCacheDisabled',{cacheDisabled:true});
 await call('Page.addScriptToEvaluateOnNewDocument',{source:`window.audioStarts=0;const start=AudioBufferSourceNode.prototype.start;AudioBufferSourceNode.prototype.start=function(...args){window.audioStarts++;return start.apply(this,args);};const fetchOriginal=window.fetch;window.fetch=async(...args)=>{if(args[0]==='/api/td-frame')window.cameraRequest=JSON.parse(args[1].body);return fetchOriginal(...args);};`});
 await call('Page.navigate',{url:base});
 await until(`document.querySelector('#forest')?.dataset.renderer==='touchdesigner'&&document.querySelectorAll('.track').length===${JSON.parse(before).tracks.length}`);
 const rect=()=>evaluate("(()=>{const r=document.querySelector('#forest').getBoundingClientRect();return {x:r.x,y:r.y,width:r.width,height:r.height,viewport:innerWidth,viewportHeight:innerHeight}})()");
 const closed=await rect();
 assert.equal(closed.x,0);assert.equal(closed.y,0);assert.equal(closed.width,closed.viewport);
 assert(closed.height/closed.viewportHeight>.65,'Forest was not enlarged.');
 assert(await evaluate("!document.querySelector('header')&&!document.querySelector('#arrangement h2')&&document.querySelector('#field-library').inert"));
 await screenshot('closed');
 await evaluate("document.querySelector('#library-toggle').click()");await sleep(400);
 const opened=await rect();assert(opened.width<closed.width-300,'Drawer did not resize the workspace.');
 assert(await evaluate("!document.querySelector('#field-library').inert&&document.querySelector('#library-toggle').getAttribute('aria-expanded')==='true'"));
 await screenshot('library');
 await call('Input.dispatchKeyEvent',{type:'keyDown',key:'Escape',code:'Escape'});
 await call('Input.dispatchKeyEvent',{type:'keyUp',key:'Escape',code:'Escape'});
 await sleep(400);assert.equal((await rect()).width,closed.width);
 await call('Input.dispatchMouseEvent',{type:'mouseMoved',x:10,y:closed.viewportHeight-5});
 await until("document.querySelector('#forest').dataset.tour==='moving'");
 async function findHit() {
 const view=await evaluate('window.cameraRequest');
 const camera=new THREE.PerspectiveCamera(43,view.aspect,.1,80);
 camera.setViewOffset(view.aspect*closed.height,closed.height,0,(view.view_shift||0)*closed.height,view.aspect*closed.height,closed.height);
 camera.position.set(...view.camera);camera.lookAt(new THREE.Vector3(...view.target));camera.updateMatrixWorld();
 const candidates=[];
 for(const f of catalog.fragments){
  const matrix=new THREE.Matrix4().compose(new THREE.Vector3(...f.position),new THREE.Quaternion().setFromEuler(new THREE.Euler(...(view.poses?.[f.id]||f.rotation))),new THREE.Vector3(1,1,1));
  for(const [dx,dy] of [[0,0],[.25,0],[-.25,0],[0,.3],[0,-.3]]){
   const p=new THREE.Vector3(...f.visual_center).add(new THREE.Vector3(dx,dy,0)).applyMatrix4(matrix).project(camera);
   const x=(p.x+1)*closed.width/2,y=(1-p.y)*closed.height/2;
   if(p.z>-1&&p.z<1&&x>70&&x<closed.width-70&&y>80&&y<closed.height-80)candidates.push({x,y});
  }
 }
 for(const p of candidates.slice(0,100)){
  await call('Input.dispatchMouseEvent',{type:'mouseMoved',x:p.x,y:p.y});await sleep(60);
  if(await evaluate(`document.querySelector('#forest').dataset.hovered&&document.elementFromPoint(${p.x},${p.y})?.tagName==='CANVAS'`))return p;
 }
 }
 let hit=await findHit();
 assert(hit,'Could not hover a visible facility.');
 await until("!document.querySelector('.facility-card').hidden");
 const phase=await evaluate("document.querySelector('#forest').dataset.tourPhase");
 await sleep(5500);
 assert.equal(await evaluate("document.querySelector('#forest').dataset.tourPhase"),phase,'Camera moved during hover.');
 assert.equal(await evaluate('window.audioStarts'),0,'Hover played audio.');
 assert(await evaluate("document.querySelector('.facility-card img').getAttribute('src').startsWith('/media/images/')&&!document.querySelector('.facility-card audio')&&!/\\.(jpg|png|mp3|wav)\\b/i.test(document.querySelector('.facility-card h3').textContent)"));
 await screenshot('hover');
 const scroll=await evaluate("document.querySelector('#arrangement').scrollTop");
 await call('Input.dispatchMouseEvent',{type:'mousePressed',x:hit.x,y:hit.y,button:'left',clickCount:1});
 await call('Input.dispatchMouseEvent',{type:'mouseReleased',x:hit.x,y:hit.y,button:'left',clickCount:1});
 await until("window.audioStarts>0&&!document.querySelector('.facility-card').hidden");
 assert(await evaluate("!document.querySelector('#selection')&&!document.querySelector('#add-selected')"),'Audition inserted an arrangement preview.');
 assert.equal(await evaluate("document.querySelector('#arrangement').scrollTop"),scroll,'Audition scrolled the arrangement.');
 assert.equal(await evaluate("document.querySelectorAll('.track').length"),JSON.parse(before).tracks.length,'Selecting a sound added an arrangement voice.');
 assert(await evaluate("Array.from(document.querySelectorAll('button,input,select')).every(n=>getComputedStyle(n).borderTopWidth==='0px')"),'A control still has a border.');
 await screenshot('selected');
 await until("document.querySelector('#forest').dataset.focusState==='settled'");
 const initial=await evaluate('window.cameraRequest');
 const far=catalog.fragments.toSorted((a,b)=>Math.hypot(...b.position.map((v,i)=>v-initial.camera[i]))-
   Math.hypot(...a.position.map((v,i)=>v-initial.camera[i])))[0];
 const farDistance=Math.hypot(...far.position.map((v,i)=>v-initial.camera[i]));
 assert(await evaluate("!document.querySelector('.fragment-picker')"),'The redundant facility dropdown is still present.');
 await evaluate("document.querySelector('#library-toggle').click();document.querySelector('#images-tab').click();while(!document.querySelector('#more').hidden)document.querySelector('#more').click();");
 await evaluate(`Array.from(document.querySelectorAll('.result')).find(r=>r.querySelector('img')?.getAttribute('src')===${JSON.stringify(catalog.images[far.image].url)}).querySelector('button').click();document.querySelector('#library-toggle').click();`);
 await until(`document.querySelector('#forest').dataset.focusedFragment===${JSON.stringify(far.id)}&&document.querySelector('#forest').dataset.focusState==='moving'`);
 await until("document.querySelector('#forest').dataset.focusState==='settled'");
 await sleep(200);
 const focused=await evaluate('window.cameraRequest');
 const camera=new THREE.PerspectiveCamera(43,focused.aspect,.1,80);
 camera.position.set(...focused.camera);camera.lookAt(new THREE.Vector3(...focused.target));camera.updateMatrixWorld();
 camera.setViewOffset(focused.aspect*closed.height,closed.height,0,(focused.view_shift||0)*closed.height,focused.aspect*closed.height,closed.height);
 const matrix=new THREE.Matrix4().compose(new THREE.Vector3(...far.position),
   new THREE.Quaternion().setFromEuler(new THREE.Euler(...focused.poses[far.id])),new THREE.Vector3(1,1,1));
 const centered=new THREE.Vector3(...far.visual_center).applyMatrix4(matrix).project(camera);
 assert(Math.abs(centered.x)<.06&&Math.abs(centered.y-2*(focused.view_shift||0))<.06,'Selected facility was not centered in the unobscured view.');
 assert(camera.position.distanceTo(new THREE.Vector3(...far.position))<farDistance*.65,'Distant facility was not approached.');
 assert(await evaluate("document.querySelector('#forest').dataset.mode==='explore'&&document.querySelector('#forest').dataset.facilities==='150'"),'Focus isolated or hid the forest.');
 assert.equal(await evaluate("document.querySelectorAll('.track').length"),JSON.parse(before).tracks.length);
 await screenshot('focused-audition');
 await evaluate("document.querySelector('.tour-control').click()");
 await until("document.querySelector('#forest').dataset.focusedFragment===''");
 await sleep(2500);
 hit=await findHit();assert(hit,'Could not drag a facility after returning from focus.');
 const dragTo=async(x,y)=>{
  await call('Input.dispatchMouseEvent',{type:'mouseMoved',x:hit.x,y:hit.y});
  await call('Input.dispatchMouseEvent',{type:'mousePressed',x:hit.x,y:hit.y,button:'left',clickCount:1});
  for(let step=1;step<=4;step++)await call('Input.dispatchMouseEvent',{type:'mouseMoved',x:hit.x+(x-hit.x)*step/4,y:hit.y+(y-hit.y)*step/4,button:'left',buttons:1});
  await call('Input.dispatchMouseEvent',{type:'mouseReleased',x,y,button:'left',clickCount:1});
 };
 const count=JSON.parse(before).tracks.length;
 await dragTo(100,100);await sleep(300);
 assert.equal(await evaluate("document.querySelectorAll('.track').length"),count,'A drop outside the arrangement added a voice.');
 const drop=await evaluate("(()=>{const r=document.querySelector('#arrangement').getBoundingClientRect();return {x:r.x+120,y:r.y+50}})()");
 await dragTo(drop.x,drop.y);
 await until(`document.querySelectorAll('.track').length===${count+1}`);
 await until(`fetch('/api/arrangement').then(r=>r.json()).then(s=>s.tracks.length===${count+1}&&!s.play)`);
 assert(await evaluate("document.querySelector('.track:last-child .wave')&&document.querySelector('.track:last-child .trim-start')"));
 await screenshot('dragged');
 await evaluate("document.querySelector('.track .trim input').focus()");
 await until("document.querySelector('#forest').dataset.mode==='edit'&&document.querySelector('.facility-card').hidden");
 await evaluate('document.activeElement.blur()');
 await sleep(300);
 assert(await evaluate("document.querySelector('#forest').dataset.mode==='edit'&&document.querySelector('.back-to-forest').textContent==='Back to Forest'"),'Edit disappeared on blur.');
 await evaluate("document.querySelector('.back-to-forest').click()");
 await until("document.querySelector('#forest').dataset.mode==='explore'");
 await evaluate("Array.from(document.querySelectorAll('.track:last-child button')).find(b=>b.textContent==='Remove').click()");
 await until(`fetch('/api/arrangement').then(r=>r.json()).then(s=>s.tracks.length===${count})`);
 await call('Emulation.setDeviceMetricsOverride',{width:430,height:850,deviceScaleFactor:1,mobile:false});await sleep(400);
 assert.equal((await rect()).width,430);await screenshot('narrow');
 const saved=JSON.parse(before), current=JSON.parse(await readFile(new URL('../arrangement/state.json',folder),'utf8'));
 assert.deepEqual(current.tracks,saved.tracks,'The draft tracks changed.');
 assert.equal(current.bpm,saved.bpm,'The draft tempo changed.');
 assert(!errors.length,JSON.stringify(errors));
 const report={checks:['full-width forest at top','collapsed library and resizing drawer','hover pauses camera without audio','anchored photo and sound card','click auditions and smoothly approaches a centered facility','focus preserves all 150 facilities without creating a voice','Return to forest restores browsing and picking','outside drop leaves draft unchanged','drag creates exactly one editable track without playback','borderless controls','card hidden while editing','narrow layout','draft preserved'],errors};
 await writeFile(new URL('report.json',folder),JSON.stringify(report,null,2));console.log(JSON.stringify(report,null,2));
}finally{
 if(call){await call('Page.navigate',{url:'about:blank'}).catch(()=>{});await sleep(300);}
 const saved=JSON.parse(before);
 await fetch(base+'/api/arrangement',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({operation:'sync',tracks:saved.tracks,bpm:saved.bpm})});
 await fetch(base+'/api/arrangement',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({operation:saved.play ? 'play' : 'stop'})});
 ws?.close();chrome.kill();
}
