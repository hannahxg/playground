// Check camera travel and mode changes against the running local instrument.
import {spawn} from 'node:child_process';
import {mkdir,readFile,writeFile} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import assert from 'node:assert/strict';
import * as THREE from '../node_modules/three/build/three.module.js';
const base=process.argv[2]||'http://127.0.0.1:8773';
const folder=new URL('../_processing/tour-check/',import.meta.url);
await mkdir(folder,{recursive:true});
const code=await readFile(new URL('../tour.js',import.meta.url),'utf8');
const {createTourPath}=await import('data:text/javascript;base64,'+Buffer.from(code).toString('base64'));
const catalog=await(await fetch(base+'/api/catalog')).json();
const start=performance.now(), curve=createTourPath(THREE,catalog.fragments);
const preparationMs=performance.now()-start;
assert(curve.getPointAt(0).distanceTo(curve.getPointAt(1))<1e-6);
assert(curve.getTangentAt(0).dot(curve.getTangentAt(.999999))>.999);
const steps=Array.from({length:720},(_,i)=>curve.getPointAt(i/720).distanceTo(curve.getPointAt((i+1)/720)));
assert(Math.max(...steps)/Math.min(...steps)<1.1,'Travel is not approximately constant-speed.');
const before=await readFile(new URL('../arrangement/state.json',folder),'utf8');
const chrome=spawn('C:/Program Files/Google/Chrome/Application/chrome.exe',[
 '--headless=new','--remote-debugging-port=9234','--user-data-dir='+fileURLToPath(new URL('chrome',folder)),
 '--window-size=1600,1000','--enable-unsafe-swiftshader','--use-angle=swiftshader','about:blank'
],{windowsHide:true,stdio:'ignore'});
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
let ws,call,evaluate;const errors=[];
try {
 let tabs;for(let i=0;i<40&&!tabs;i++){try{tabs=await(await fetch('http://127.0.0.1:9234/json/list')).json();}catch{await sleep(150);}}
 ws=new WebSocket(tabs.find(t=>t.type==='page').webSocketDebuggerUrl);
 await new Promise((r,j)=>{ws.onopen=r;ws.onerror=j;});
 const pending=new Map();let serial=0;
 call=(method,params={})=>new Promise((r,j)=>{pending.set(++serial,[r,j]);ws.send(JSON.stringify({id:serial,method,params}));});
 ws.onmessage=({data})=>{const m=JSON.parse(data);if(m.id){const [r,j]=pending.get(m.id);pending.delete(m.id);m.error?j(m.error):r(m.result);}else if(m.method==='Runtime.exceptionThrown')errors.push(m.params.exceptionDetails.text);};
 evaluate=async expression=>{const r=await call('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true,userGesture:true});if(r.exceptionDetails)throw Error(JSON.stringify(r.exceptionDetails));return r.result.value;};
 const until=async(expression,seconds=15)=>{const end=Date.now()+seconds*1000;while(Date.now()<end){if(await evaluate(expression))return;await sleep(120);}throw Error('Timed out: '+expression);};
 await call('Runtime.enable');await call('Page.enable');await call('Network.enable');
 await call('Page.bringToFront');await call('Emulation.setFocusEmulationEnabled',{enabled:true});
 await call('Network.setCacheDisabled',{cacheDisabled:true});
 await call('Page.addScriptToEvaluateOnNewDocument',{source:`const originalFetch=window.fetch;window.fetch=async(...args)=>{if(args[0]==='/api/td-frame')window.lastCamera=JSON.parse(args[1].body);const r=await originalFetch(...args);if(args[0]==='/api/td-frame')window.lastScene=JSON.parse(r.headers.get('X-Playground-Scene'));return r;};`});
 await call('Page.navigate',{url:base});
 await until("document.querySelector('#forest')?.dataset.renderer==='touchdesigner'&&document.querySelector('#forest')?.dataset.tour==='moving'");
 const phase=()=>evaluate("Number(document.querySelector('#forest').dataset.tourPhase)");
 const first=await phase();await sleep(1300);assert(await phase()>first,'Camera did not advance.');
 const camera=await evaluate('window.lastCamera');
 assert(camera.camera[2]<12&&camera.camera[1]<3,'Camera stayed outside the forest.');
 assert(Math.hypot(...camera.target.map((x,i)=>x-camera.camera[i]))>2,'Look target did not travel with the camera.');
 await evaluate("document.querySelector('.tour-control').click()");
 await until("document.querySelector('#forest').dataset.tour==='paused'");
 const paused=await phase();await sleep(600);assert.equal(await phase(),paused);
 await evaluate("document.querySelector('.tour-control').click()");
 await until("document.querySelector('#forest').dataset.tour==='moving'");
 const resumed=await phase();assert(resumed>=paused&&resumed-paused<.01,'Resume jumped along the route.');
 // Moving over controls without interacting does not pause the route.
 const playRect=await evaluate("(()=>{const r=document.querySelector('#play').getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()");
 await call('Input.dispatchMouseEvent',{type:'mouseMoved',...playRect});
 const held=await phase();await sleep(300);assert(await phase()>held);
 await evaluate("Array.from(document.querySelectorAll('.track:first-child button')).find(b=>b.textContent==='Listen').click()");
 await until("window.lastCamera?.preview?.duration>0");
 assert(await evaluate("document.querySelector('.tour-control').textContent==='Resume tour'"));
 const listening=await phase();await sleep(600);assert.equal(await phase(),listening,'The tour moved during audition.');
 await evaluate("document.querySelector('.track .trim input').focus()");
 await until("window.lastScene?.mode==='edit'&&document.querySelector('#forest').dataset.tour==='inactive'");
 assert(await evaluate("!document.querySelector('.tour-control').hidden&&document.querySelector('.tour-control').textContent==='Back to Forest'"));
 const edited=await phase();await sleep(400);assert.equal(await phase(),edited);
 await evaluate('document.activeElement.blur()');
 await sleep(300);assert(await evaluate("window.lastScene?.mode==='edit'"),'Blur closed the edit view.');
 await evaluate("document.querySelector('.back-to-forest').click()");
 await until("window.lastScene?.mode==='explore'&&document.querySelector('#forest').dataset.tour==='waiting'");
 await until("document.querySelector('#forest').dataset.tour==='moving'");
 const shot=await call('Page.captureScreenshot',{format:'png'});
 await writeFile(new URL('tour.png',folder),Buffer.from(shot.data,'base64'));
 await call('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'reduce'}]});
 await until("document.querySelector('#forest').dataset.tour==='paused'");
 const state=JSON.parse(await readFile(new URL('../td/state.json',folder),'utf8'));
 assert(state.target?.length===3,'TD did not receive the moving look target.');
 assert(!errors.length,JSON.stringify(errors));
 assert.equal(await readFile(new URL('../arrangement/state.json',folder),'utf8'),before,'The draft changed.');
 const report={loopSeconds:80,routeLength:curve.getLength(),preparationMs,checks:['closed route and smooth seam','constant-speed sampling','TD camera position and target','pause/resume and pointer hold','audition holds the viewpoint','edit isolation and route continuation','reduced-motion pause','draft preserved'],errors};
 await writeFile(new URL('report.json',folder),JSON.stringify(report,null,2));console.log(JSON.stringify(report,null,2));
} finally {
 if(call)await call('Page.navigate',{url:'about:blank'}).catch(()=>{});
 ws?.close();chrome.kill();
}
