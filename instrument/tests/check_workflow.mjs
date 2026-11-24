// Exercise the real Explore/Edit/Perform workflow; preserve existing IDs and slots.
import {spawn} from 'node:child_process';
import {mkdir,writeFile,readFile,stat} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
const base=process.argv[2]||'http://127.0.0.1:8773';
const folder=new URL('../_processing/workflow-check/',import.meta.url);
await mkdir(folder,{recursive:true});
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const api=async(path,data)=>{
 const r=await fetch(base+path,data?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}:{});
 if(!r.ok)throw Error(await r.text());return r.json();
};
const before=await api('/api/arrangement'),catalog=await api('/api/catalog');
if(!before.connected)throw Error('Open Live with PlaygroundLive enabled first.');
const chrome=spawn('C:/Program Files/Google/Chrome/Application/chrome.exe',[
 '--headless=new','--remote-debugging-port=9233','--user-data-dir='+fileURLToPath(new URL('chrome',folder)),
 '--window-size=1600,1000','--enable-unsafe-swiftshader','--use-angle=swiftshader','about:blank'
],{windowsHide:true,stdio:'ignore'});
let ws,call,evaluate;const errors=[],checks=[];
const assert=(value,message)=>{if(!value)throw Error(message);};
async function until(expression,seconds=35){
 const end=Date.now()+seconds*1000;
 while(Date.now()<end){if(await evaluate(expression))return;await sleep(120);}
 throw Error('Timed out: '+expression+'; state: '+JSON.stringify(await api('/api/arrangement')));
}
async function screenshot(name){
 const shot=await call('Page.captureScreenshot',{format:'png'});
 await writeFile(new URL(name+'.png',folder),Buffer.from(shot.data,'base64'));
}
try{
 assert(catalog.fragments.length===150,'Expected 150 facilities.');
 assert(new Set(catalog.fragments.map(f=>f.image)).size===150,'Repeated photographs.');
 assert(Object.keys(catalog.images).length===500&&Object.keys(catalog.audio).length===300,'Incomplete catalogue.');
 assert(catalog.max_voices===10,'Incorrect voice limit.');
 await api('/api/arrangement',{operation:'stop'});
 let tabs;for(let i=0;i<40&&!tabs;i++){try{tabs=await(await fetch('http://127.0.0.1:9233/json/list')).json();}catch{await sleep(150);}}
 ws=new WebSocket(tabs.find(t=>t.type==='page').webSocketDebuggerUrl);
 await new Promise((r,j)=>{ws.onopen=r;ws.onerror=j;});
 const pending=new Map();let serial=0;
 call=(method,params={})=>new Promise((r,j)=>{pending.set(++serial,[r,j]);ws.send(JSON.stringify({id:serial,method,params}));});
 ws.onmessage=({data})=>{const m=JSON.parse(data);if(m.id){const [r,j]=pending.get(m.id);pending.delete(m.id);m.error?j(m.error):r(m.result);}else if(m.method==='Runtime.exceptionThrown')errors.push(m.params.exceptionDetails.text);};
 evaluate=async expression=>{const r=await call('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true,userGesture:true});if(r.exceptionDetails)throw Error(JSON.stringify(r.exceptionDetails));return r.result.value;};
 await call('Runtime.enable');await call('Page.enable');await call('Network.enable');
 await call('Page.bringToFront');await call('Emulation.setFocusEmulationEnabled',{enabled:true});
 await call('Network.setCacheDisabled',{cacheDisabled:true});
 await call('Page.addScriptToEvaluateOnNewDocument',{source:`const originalFetch=window.fetch;window.fetch=async(...args)=>{const r=await originalFetch(...args);if(args[0]==='/api/td-frame'){window.lastScene=JSON.parse(r.headers.get('X-Playground-Scene'));}return r;};`});
 await call('Page.navigate',{url:base});
 await until(`document.querySelectorAll('.track').length===${before.tracks.length}`);
 await until("document.querySelector('#forest')?.dataset.renderer==='touchdesigner'");
 await until("window.lastScene?.mode==='explore'");
 // Use catalogue sounds here; check_layout exercises real facility dragging.
 await evaluate("document.querySelector('#library-toggle').click();document.querySelector('#group').value='equipment';document.querySelector('#group').dispatchEvent(new Event('change'))");
 const addSound="Array.from(document.querySelectorAll('.result button')).find(b=>b.textContent==='Add').click()";
 for(let count=before.tracks.length+1;count<=10;count++){
  await evaluate(addSound);
  await until(`document.querySelectorAll('.track').length===${count}`);
 }
 await sleep(400);
 assert(!(await api('/api/arrangement')).play,'Adding voices started playback.');
 await evaluate(addSound);await sleep(150);
 assert(await evaluate("document.querySelectorAll('.track').length===10"),'Eleventh voice was accepted.');
 await evaluate("document.querySelector('#library-toggle').click()");
 checks.push('150 unique photo facilities; all 500 images and 300 sounds remain accessible; ten voices can be selected without autoplay.');
 const state=await api('/api/arrangement');
 const targetIndex=state.tracks.findIndex(t=>t.fragment),track=state.tracks[targetIndex],duration=catalog.audio[track.sound].duration;
 await evaluate(`(()=>{const p=document.querySelectorAll('.track')[${targetIndex}];p.scrollIntoView({block:'center'});const f=p.querySelectorAll('.trim input');f[1].focus();f[1].value=${duration*.75};f[1].dispatchEvent(new Event('change'));f[0].focus();f[0].value=${duration*.25};f[0].dispatchEvent(new Event('change'));})()`);
 await until(`window.lastScene?.mode==='edit'&&window.lastScene.editing?.track===${JSON.stringify(track.id)}`);
 await until("Math.abs(window.lastScene?.editing?.crop[0]-.25)<1e-8 && Math.abs(window.lastScene?.editing?.crop[1]-.75)<1e-8");
 assert(await evaluate("window.lastScene.reference.opacity===.12 && document.querySelector('#forest').dataset.facilities==='1'"),'Edit did not isolate a single facility with its reference.');
 const scene=await evaluate('window.lastScene');
 let metrics;
 for(let i=0;i<30;i++) {
  metrics=JSON.parse(await readFile(new URL('../td/metrics.json',folder)));
  if(metrics.mode==='edit'&&Date.now()/1000-metrics.updated<2)break;
  await sleep(120);
 }
 assert(metrics.mode==='edit','TD did not enter Edit mode.');
 assert(metrics.visible_objects<=2,'Other facilities leaked into the focused TD view.');
 await sleep(400);await screenshot('focused-edit');
 await evaluate('document.activeElement.blur()');
 await sleep(300);assert(await evaluate("window.lastScene?.mode==='edit'"),'Blur closed the editor.');
 await evaluate("document.querySelector('.back-to-forest').click()");
 await until("window.lastScene?.mode==='explore'&&document.querySelector('#forest').dataset.facilities==='150'");
 // Drag the last track while its own scroll area is at the bottom.
 await evaluate("const p=document.querySelector('.track:last-child');p.scrollIntoView({block:'center'});p.querySelector('.trim-start').focus()");
 const rect=await evaluate("(()=>{const r=document.querySelector('.track:last-child .trim-start').getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()");
 await call('Input.dispatchMouseEvent',{type:'mousePressed',x:rect.x,y:rect.y,button:'left',clickCount:1});
 await call('Input.dispatchMouseEvent',{type:'mouseMoved',x:rect.x+12,y:rect.y,button:'left',buttons:1});
 await until("window.lastScene?.mode==='edit'");
 const visible=await evaluate("(()=>{const r=document.querySelector('#forest').getBoundingClientRect();return r.top>=0&&r.bottom<innerHeight})()");
 assert(visible,'The upper scene scrolled out of view while editing a later track.');
 await call('Input.dispatchMouseEvent',{type:'mouseReleased',x:rect.x+12,y:rect.y,button:'left',clickCount:1});
 await sleep(300);assert(await evaluate("window.lastScene?.mode==='edit'"),'Releasing a handle closed the editor.');
 await evaluate("document.querySelector('.back-to-forest').click()");
 await until("window.lastScene?.mode==='explore'");
 checks.push('Numeric and pointer edits isolate one facility; release and blur retain the view; Back to Forest restores browsing while the tenth track is visible.');
 await evaluate("document.querySelector('#play').focus();document.querySelector('#play').click()");
 await until("window.lastScene?.mode==='perform' && Object.keys(window.lastScene.cards).length>0",50);
 await until("fetch('/api/arrangement').then(r=>r.json()).then(s=>s.tracks.length===10&&s.tracks.every(t=>t.applied&&['Playing','Muted'].includes(t.status)))",50);
 await sleep(500);await screenshot('ten-voice-performance');
 const played=await api('/api/arrangement'),display=await evaluate('window.lastScene');
 assert(played.tracks.every(t=>t.live_loop_beats===16),'Live clips are not four-bar loops.');
 assert(Object.keys(display.cards).length===played.active.filter(t=>t.fragment).length,'Visual voices do not match the audible ensemble.');
 assert(!display.reference,'The editing reference leaked into the performance.');
 const last=played.tracks.at(-1);
 await evaluate("document.querySelector('.track:last-child').scrollIntoView({block:'center'});document.querySelector('.track:last-child .trim input').focus()");
 await until("window.lastScene?.mode==='edit'");
 await until("fetch('/api/arrangement').then(r=>r.json()).then(s=>!s.play&&!s.active.length)");
 await evaluate('document.activeElement.blur()');
 await sleep(300);assert(await evaluate("window.lastScene?.mode==='edit'"),'Blur closed the editor during stopped performance.');
 await evaluate("document.querySelector('.back-to-forest').click()");
 await until("window.lastScene?.mode==='explore'");
 assert(!(await api('/api/arrangement')).play,'Music restarted on leaving Edit.');
 checks.push('All ten Live voices can play; their cropped pieces assemble in depth; editing during performance stops the ensemble and requires an explicit Play to resume.');
 await call('Page.reload',{ignoreCache:true});
 await until("window.lastScene?.mode==='explore'&&document.querySelectorAll('.track').length===10");
 let changed=0,previous=0;const started=Date.now();
 while(Date.now()-started<30000){const file=await stat(new URL('../td/frame.jpg',folder));if(file.mtimeMs!==previous){changed++;previous=file.mtimeMs;}await sleep(80);}
 const performance=JSON.parse(await readFile(new URL('../td/metrics.json',folder)));
 assert(performance.mode==='explore'&&performance.visible_objects===150,'The complete forest was not restored.');
 assert(performance.point_count<=2_000_000,'Browsing exceeded the point budget.');
 assert(changed/30>=8,'TD frame stream is slower than the browsing target: '+changed/30);
 checks.push(`150-facility browsing: ${(changed/30).toFixed(1)} updated frames/s over 30 seconds; ${performance.point_count} visible points within the 2M budget.`);
 assert(!errors.length,'Browser exceptions: '+errors.join(';'));
 await screenshot('expanded-forest');
 await writeFile(new URL('report.json',folder),JSON.stringify({checks,errors,performance,scene},null,2));
 console.log(JSON.stringify({checks,errors},null,2));
}finally{
 if(call){await call('Page.navigate',{url:'about:blank'}).catch(()=>{});await sleep(300);}
 await api('/api/arrangement',{operation:'stop'});
 await api('/api/arrangement',{operation:'sync',tracks:before.tracks,bpm:before.bpm});
 if(before.play)await api('/api/arrangement',{operation:'play'});
 ws?.close();chrome.kill();
}
