// Exercise real visual navigation while preserving the saved arrangement.
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {mkdir,readFile,writeFile} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import * as THREE from '../node_modules/three/build/three.module.js';
import {createTourPath} from '../tour.js';
import {forestBounds,fitForestDistance,inwardTarget} from '../forest_camera.js';
import {applyViewport} from '../viewport.js';

const base=process.argv[2]||'http://127.0.0.1:8773';
const folder=new URL('../_processing/navigation-check/',import.meta.url);
await mkdir(folder,{recursive:true});
const stateURL=new URL('../arrangement/state.json',folder);
const before=JSON.parse(await readFile(stateURL,'utf8'));
const catalog=await(await fetch(base+'/api/catalog?edition=dark')).json();
const light=await(await fetch(base+'/api/catalog?edition=light')).json();
const ys=light.fragments.map(f=>f.position[1]),mid=(Math.min(...ys)+Math.max(...ys))/2;
catalog.fragments.forEach((f,i)=>assert(Math.abs(f.position[1]-(mid+(ys[i]-mid)*1.5))<1e-8));
const bounds=forestBounds(THREE,catalog.fragments);
for(const aspect of [.6,1.6,4])for(const fraction of [.28,.6,.9]) {
  const camera=new THREE.PerspectiveCamera(43,aspect,.1,2000);
  const view={width:aspect*1000,height:1000,fraction,shift:(1-fraction)/2};
  applyViewport(camera,view);
  const distance=fitForestDistance(THREE,camera,view,bounds);
  camera.position.copy(bounds.center).add(new THREE.Vector3(.2,.12,1).normalize().multiplyScalar(distance));
  camera.lookAt(bounds.center);camera.updateMatrixWorld();
  for(const item of catalog.fragments)for(const x of [item.visual_bounds[0][0],item.visual_bounds[1][0]]) {
    // Test every source corner in the conservative, camera-facing relief envelope.
    const [low,high]=item.visual_bounds;
    for(const y of [low[1],high[1]])for(const z of [low[2],high[2]]) {
      const point=new THREE.Vector3(x,y,z).add(new THREE.Vector3(...item.position)).project(camera);
      assert(Math.abs(point.x)<=1&&point.y<=1&&point.y>=1-2*fraction,'Overview was covered or clipped.');
    }
  }
}
const route=createTourPath(THREE,catalog.fragments,{inward:true});
assert(route.getPointAt(0).distanceTo(route.getPointAt(1))<1e-8);
assert(route.getTangentAt(0).dot(route.getTangentAt(.999999))>.999);
const samples=Array.from({length:720},(_,i)=>route.getPointAt(i/720));
const speeds=samples.map((p,i)=>p.distanceTo(samples[(i+1)%samples.length]));
assert(Math.max(...speeds)/Math.min(...speeds)<1.2,'Uneven tour speed.');
const radii=samples.map(p=>Math.hypot(p.x,p.z));
assert(Math.max(...radii)-Math.min(...radii)>5,'Tour stayed in a central ring.');
samples.forEach((p,i)=>{
  const look=inwardTarget(THREE,route,i/720,bounds.center).sub(p).normalize();
  assert(look.dot(bounds.center.clone().sub(p).normalize())>.9,'Tour did not face inward.');
  const next=samples[(i+1)%samples.length];
  assert(Math.atan2(Math.sin(Math.atan2(next.x,next.z)-Math.atan2(p.x,p.z)),
    Math.cos(Math.atan2(next.x,next.z)-Math.atan2(p.x,p.z)))>0,'Tour reversed direction.');
});

const chrome=spawn('C:/Program Files/Google/Chrome/Application/chrome.exe',[
  '--headless=new','--remote-debugging-port=9236','--user-data-dir='+fileURLToPath(new URL('chrome',folder)),
  '--window-size=1600,1000','--autoplay-policy=no-user-gesture-required',
  '--enable-unsafe-swiftshader','--use-angle=swiftshader','about:blank'
],{windowsHide:true,stdio:'ignore'});
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
let ws,call,evaluate,transportChanged=false;const errors=[],checks=[];
try {
  let tabs;
  for(let i=0;i<50&&!tabs;i++){try{tabs=await(await fetch('http://127.0.0.1:9236/json/list')).json();}catch{await sleep(150);}}
  ws=new WebSocket(tabs.find(t=>t.type==='page').webSocketDebuggerUrl);
  await new Promise((r,j)=>{ws.onopen=r;ws.onerror=j;});
  const pending=new Map();let serial=0;
  call=(method,params={})=>new Promise((r,j)=>{pending.set(++serial,[r,j]);ws.send(JSON.stringify({id:serial,method,params}));});
  ws.onmessage=({data})=>{const m=JSON.parse(data);if(m.id){const [r,j]=pending.get(m.id);pending.delete(m.id);m.error?j(m.error):r(m.result);}
    else if(m.method==='Runtime.exceptionThrown')errors.push(m.params.exceptionDetails.exception?.description||m.params.exceptionDetails.text);};
  evaluate=async expression=>{const r=await call('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true,userGesture:true});
    if(r.exceptionDetails)throw Error(JSON.stringify(r.exceptionDetails));return r.result.value;};
  const until=async(expression,seconds=18)=>{const end=Date.now()+seconds*1000;while(Date.now()<end){if(await evaluate(expression))return;await sleep(150);}throw Error('Timed out: '+expression);};
  await call('Runtime.enable');await call('Page.enable');await call('Network.enable');
  await call('Emulation.setFocusEmulationEnabled',{enabled:true});
  await call('Page.addScriptToEvaluateOnNewDocument',{source:`
    window.transportCalls=[];const realFetch=window.fetch;
    window.fetch=async(...args)=>{
      if(args[0]==='/api/arrangement'&&args[1]?.body)window.transportCalls.push(JSON.parse(args[1].body).operation);
      if(args[0]==='/api/td-frame')window.lastCamera=JSON.parse(args[1].body);
      const result=await realFetch(...args);
      if(args[0]==='/api/td-frame'&&result.headers.get('X-Playground-Scene'))window.lastScene=JSON.parse(result.headers.get('X-Playground-Scene'));
      return result;
    };`});
  await call('Page.navigate',{url:base});
  await until("document.querySelector('#forest')?.dataset.tour==='moving'");
  assert.equal(await evaluate("document.querySelector('.tour-control').textContent"),'Pause Tour');
  const phase=()=>evaluate("Number(document.querySelector('#forest').dataset.tourPhase)");
  const a=await phase();await sleep(650);assert(await phase()>a);
  checks.push('tour advances, closes smoothly, faces inward and crosses multiple radii');
  await evaluate("document.querySelector('.tour-control').click()");
  const paused=await phase();await sleep(400);assert.equal(await phase(),paused);
  assert.equal(await evaluate("document.querySelector('.tour-control').textContent"),'Resume Tour');
  await evaluate(`(()=>{const c=document.querySelector('#forest canvas');for(let i=0;i<18;i++)c.dispatchEvent(new WheelEvent('wheel',{deltaY:240,bubbles:true,cancelable:true}));})()`);
  await until("Number(document.querySelector('#forest').dataset.cameraDistance)>Number(document.querySelector('#forest').dataset.overviewDistance)*1.45",10);
  const zoom=await evaluate("({...document.querySelector('#forest').dataset})");
  assert(Number(zoom.cameraDistance)>Number(zoom.overviewDistance)*1.45,'Zoom could not reach a full overview.');
  await sleep(1100);assert.equal(await phase(),paused,'Manual zoom resumed itself.');
  checks.push('manual zoom fits the whole forest and remains paused');
  await evaluate("document.querySelector('.collage-control').click()");
  await until("document.querySelector('#forest').dataset.mode==='perform'");
  assert.equal(await evaluate("document.querySelector('.tour-control').textContent"),'Return to Forest');
  assert.equal((await(await fetch(base+'/api/arrangement')).json()).play,false);
  assert.equal(await evaluate('window.transportCalls.length'),0,'Visual navigation changed transport.');
  checks.push('Go to Collage displays a stopped arrangement without starting music');
  await evaluate("document.querySelector('.track .trim input').focus()");
  await until("document.querySelector('#forest').dataset.mode==='edit'");
  await evaluate('document.activeElement.blur()');await sleep(350);
  assert.equal(await evaluate("document.querySelector('#forest').dataset.mode"),'edit');
  assert.equal(await evaluate("document.querySelector('.tour-control').textContent"),'Return to Forest');
  checks.push('editing remains focused after release and offers Return to Forest');
  await evaluate("document.querySelector('.tour-control').click()");
  await until("document.querySelector('#forest').dataset.mode==='explore'&&document.querySelector('#forest').dataset.tour==='moving'");
  await evaluate("document.querySelector('#images-tab').click()");
  await until("Array.from(document.querySelectorAll('#results button')).some(b=>b.textContent==='Find in forest')");
  await evaluate("Array.from(document.querySelectorAll('#results button')).find(b=>b.textContent==='Find in forest').click()");
  await until("document.querySelector('#forest').dataset.focusState==='settled'");
  assert.equal(await evaluate("document.querySelector('.tour-control').textContent"),'Resume Tour');
  await evaluate("document.querySelector('.tour-control').click()");
  await until("document.querySelector('#forest').dataset.tour==='moving'");
  checks.push('facility focus resumes smoothly and Return to Forest starts a tour');
  // One real playback round trip checks that visual navigation never stops Live.
  transportChanged=true;
  await evaluate("document.querySelector('#play').click()");
  await until("document.querySelector('#forest').dataset.mode==='perform'");
  let audible=false;
  for(let i=0;i<50;i++){const s=await(await fetch(base+'/api/arrangement')).json();if(s.play&&s.playing){audible=true;break;}await sleep(200);}
  assert(audible,'Ableton did not start.');
  await evaluate("document.querySelector('.tour-control').click()");
  await until("document.querySelector('#forest').dataset.tour==='moving'");
  assert((await(await fetch(base+'/api/arrangement')).json()).play,'Returning stopped music.');
  await evaluate("document.querySelector('.collage-control').click()");
  await until("document.querySelector('#forest').dataset.mode==='perform'");
  await evaluate("document.querySelector('#stop').click()");
  await sleep(1800);
  assert.equal(await evaluate("document.querySelector('#forest').dataset.mode"),'perform');
  assert.equal((await(await fetch(base+'/api/arrangement')).json()).play,false);
  checks.push('Play enters collage, Return preserves music, Stop preserves collage');
  const shot=await call('Page.captureScreenshot',{format:'png'});
  await writeFile(new URL('collage.png',folder),Buffer.from(shot.data,'base64'));
  await evaluate("document.querySelector('.tour-control').click()");
  await until("document.querySelector('#forest').dataset.tour==='moving'");
  const forestShot=await call('Page.captureScreenshot',{format:'png'});
  await writeFile(new URL('forest.png',folder),Buffer.from(forestShot.data,'base64'));
  assert.deepEqual(errors,[]);
  const after=JSON.parse(await readFile(stateURL,'utf8'));
  assert.deepEqual(after.tracks,before.tracks,'The saved arrangement changed.');
  const report={facilities:catalog.fragments.length,loopSeconds:120,routeLength:route.getLength(),radii:[Math.min(...radii),Math.max(...radii)],checks,errors};
  await writeFile(new URL('report.json',folder),JSON.stringify(report,null,2));console.log(JSON.stringify(report));
} catch(error) {
  if(evaluate)console.error(JSON.stringify({page:await evaluate("({forest:{...document.querySelector('#forest')?.dataset},status:document.querySelector('#status')?.textContent})").catch(()=>null),errors}));
  if(call) {const shot=await call('Page.captureScreenshot',{format:'png'}).catch(()=>null);
    if(shot)await writeFile(new URL('failure.png',folder),Buffer.from(shot.data,'base64'));}
  throw error;
} finally {
  if(transportChanged&&!before.play)await fetch(base+'/api/arrangement',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({operation:'stop'})}).then(r=>r.arrayBuffer()).catch(()=>{});
  if(call)await call('Page.navigate',{url:'about:blank'}).catch(()=>{});
  ws?.close();chrome.kill();
}
