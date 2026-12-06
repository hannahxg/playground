// Real game rendering, retry and collage growth; always restore the saved draft.
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {readFile,writeFile,mkdir} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import {randomUUID} from 'node:crypto';
const base=process.argv[2]||'http://127.0.0.1:8773';
const folder=new URL('../_processing/game-space-check/',import.meta.url);
await mkdir(folder,{recursive:true});
const stateURL=new URL('../arrangement/state.json',folder);
const original=JSON.parse(await readFile(stateURL,'utf8'));
const api=async(path,body)=>{const r=await fetch(base+path,body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{});
  const value=await r.json();if(!r.ok)throw Error(value.error||String(r.status));return value;};
assert.equal((await api('/api/game')).status,'idle','Close the existing game before running this check.');
const catalog=await api('/api/catalog');
await writeFile(new URL('draft-before.json',folder),JSON.stringify(original,null,2));
const chrome=spawn('C:/Program Files/Google/Chrome/Application/chrome.exe',[
  '--headless=new','--remote-debugging-port=9237','--user-data-dir='+fileURLToPath(new URL('chrome',folder)),
  '--window-size=1600,1000','--enable-unsafe-swiftshader','--use-angle=swiftshader','about:blank'
],{windowsHide:true,stdio:'ignore'});
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
let ws,call,evaluate,changed=false;const checks=[],errors=[];
try {
  let tabs;for(let i=0;i<50&&!tabs;i++){try{tabs=await(await fetch('http://127.0.0.1:9237/json/list')).json();}catch{await sleep(150);}}
  ws=new WebSocket(tabs.find(t=>t.type==='page').webSocketDebuggerUrl);
  await new Promise((r,j)=>{ws.onopen=r;ws.onerror=j;});
  const pending=new Map();let serial=0;
  call=(method,params={})=>new Promise((r,j)=>{pending.set(++serial,[r,j]);ws.send(JSON.stringify({id:serial,method,params}));});
  ws.onmessage=({data})=>{const m=JSON.parse(data);if(m.id){const [r,j]=pending.get(m.id);pending.delete(m.id);m.error?j(m.error):r(m.result);}
    else if(m.method==='Runtime.exceptionThrown')errors.push(m.params.exceptionDetails.exception?.description||m.params.exceptionDetails.text);};
  evaluate=async expression=>{const r=await call('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true,userGesture:true});
    if(r.exceptionDetails)throw Error(JSON.stringify(r.exceptionDetails));return r.result.value;};
  const until=async(expression,seconds=25)=>{const end=Date.now()+seconds*1000;while(Date.now()<end){if(await evaluate(expression))return;await sleep(150);}throw Error('Timed out: '+expression);};
  await call('Runtime.enable');await call('Page.enable');await call('Network.enable');
  await call('Emulation.setFocusEmulationEnabled',{enabled:true});
  await call('Page.addScriptToEvaluateOnNewDocument',{source:`
    window.observations=[];window.observationResults=[];window.failSpace=false;window.offlineTD=false;window.failCloud='';
    const realFetch=window.fetch;window.fetch=async(...args)=>{
      if(window.failSpace&&String(args[0])===window.failCloud)return new Response('',{status:503});
      if(window.offlineTD&&args[0]==='/api/td-frame')return new Response(null,{status:204});
      if(args[0]==='/api/game/observe') {
        window.observations.push(JSON.parse(args[1].body));
        const response=await realFetch(...args);window.observationResults.push(await response.clone().json());return response;
      }
      return realFetch(...args);
    };
    window.visibleObservation=async()=>{
      for(const entry of window.observations){
        const picture=new Image();picture.src='data:image/jpeg;base64,'+entry.image;
        await picture.decode();const canvas=document.createElement('canvas');canvas.width=picture.width;canvas.height=picture.height;
        const ctx=canvas.getContext('2d');ctx.drawImage(picture,0,0);const pixels=ctx.getImageData(0,0,canvas.width,canvas.height).data;
        let colored=0;for(let i=0;i<pixels.length;i+=4)if(Math.max(pixels[i],pixels[i+1],pixels[i+2])>70&&
          Math.max(pixels[i],pixels[i+1],pixels[i+2])-Math.min(pixels[i],pixels[i+1],pixels[i+2])>35)colored++;
        if(colored>500)return {...entry,coloredPixels:colored};
      }
      return null;
    };`});
  await call('Page.navigate',{url:base});
  await until("document.querySelector('.tag-start')&&document.querySelectorAll('.track').length>0");
  const first=catalog.fragments.find(f=>f.id===original.tracks.find(t=>t.fragment).fragment);
  await evaluate(`window.failSpace=true;window.failCloud=${JSON.stringify(first.cloud)};document.querySelector('.tag-start').click()`);
  await until("!document.querySelector('.tag-retry').hidden");
  assert.equal((await api('/api/game')).status,'paused');
  assert.equal(await evaluate('window.observations.length'),0,'A camera submitted an empty space.');
  assert.equal(await evaluate("document.querySelector('.tag-stage').dataset.spaceReady"),'false');
  checks.push('missing facility pauses the game before observations and exposes Retry');
  await evaluate("window.failSpace=false;document.querySelector('.tag-retry').click()");
  await until("document.querySelector('.tag-stage').dataset.spaceReady==='true'");
  let game=await api('/api/game');
  const loaded=await evaluate("({...document.querySelector('.tag-stage').dataset})");
  assert.equal(Number(loaded.loadedMembers),Object.keys(game.scene.cards).length);
  assert(Number(loaded.pointCount)>0);
  await until("window.observationResults.some(r=>r.accepted)&&Array.from(document.querySelectorAll('.tag-player img')).filter(i=>i.src.startsWith('data:image')).length===6");
  await until('window.visibleObservation()');
  const observation=await evaluate('window.visibleObservation()');
  assert.equal(observation.facility_count,Number(loaded.loadedMembers));
  await writeFile(new URL('agent-observation.jpg',folder),Buffer.from(observation.image,'base64'));
  await api('/api/game/control',{operation:'pause',session:game.session});
  await until("document.querySelector('.tag-stage').dataset.renderer==='touchdesigner'&&!document.querySelector('.tag-td').hidden");
  const ready=JSON.parse(await readFile(new URL('../td/frame-ready.json',folder),'utf8'));
  assert.equal(ready.facility_count,Object.keys(game.scene.cards).length);
  assert(ready.point_count>0);assert.equal(ready.marker_count,6);
  await writeFile(new URL('overview.png',folder),Buffer.from((await call('Page.captureScreenshot',{format:'png'})).data,'base64'));
  checks.push(`original collage: ${ready.facility_count} TD/browser facilities, six first-person views and a real observation image`);
  // A TD outage keeps the validated browser geometry rather than a marker-only frame.
  await evaluate('window.offlineTD=true');await sleep(1800);
  assert(await evaluate("document.querySelector('.tag-td').hidden"));
  assert.equal(await evaluate("document.querySelector('.tag-stage').dataset.spaceReady"),'true');
  checks.push('TD outage retains the complete browser space');
  const inject=await call('Page.addScriptToEvaluateOnNewDocument',{source:`window.failSpace=true;window.failCloud=${JSON.stringify(first.cloud)};`});
  await call('Page.reload',{ignoreCache:true});
  await until("document.querySelector('.tag-retry')&&!document.querySelector('.tag-retry').hidden");
  await call('Page.removeScriptToEvaluateOnNewDocument',{identifier:inject.identifier});
  await evaluate("window.failSpace=false;document.querySelector('.tag-retry').click()");
  await until("document.querySelector('.tag-stage').dataset.spaceReady==='true'");
  assert.equal((await api('/api/game')).status,'paused');
  assert.equal(await evaluate("document.querySelector('.tag-start').disabled"),false);
  checks.push('retrying a paused session restores geometry without disabling Resume or starting music');
  await api('/api/game/control',{operation:'close',session:game.session});
  const used=new Set(original.tracks.map(t=>t.fragment));
  const additions=catalog.fragments.filter(f=>!used.has(f.id)).slice(0,Math.max(4,30-original.tracks.length)).map(f=>({
    id:randomUUID(),fragment:f.id,sound:f.sound,start:0,end:catalog.audio[f.sound].duration,
    volume:.5,mode:'loop',steps:Array(16).fill(false),mute:false,variation:0}));
  const larger=[...original.tracks,...additions];changed=true;
  await api('/api/arrangement',{operation:'sync',tracks:larger,bpm:original.bpm});
  await call('Page.reload',{ignoreCache:true});
  await until(`document.querySelectorAll('.track').length===${larger.length}`);
  for(const mode of ['tag','hide_and_seek','musical_statues']) {
    await evaluate(`document.querySelector('.tag-mode').value=${JSON.stringify(mode)};document.querySelector('.tag-start').click()`);
    await until("document.querySelector('.tag-stage').dataset.spaceReady==='true'");
    game=await api('/api/game');
    assert.equal(game.game_mode,mode);assert.equal(game.players.length,6);
    assert.equal(Object.keys(game.scene.cards).length,larger.length);
    assert.equal(await evaluate("Number(document.querySelector('.tag-stage').dataset.loadedMembers)"),larger.length);
    await api('/api/game/control',{operation:'pause',session:game.session});
    await until("document.querySelector('.tag-stage').dataset.renderer==='touchdesigner'&&!document.querySelector('.tag-td').hidden");
    const meta=JSON.parse(await readFile(new URL('../td/frame-ready.json',folder),'utf8'));
    assert.equal(meta.facility_count,larger.length);
    if(mode==='tag') {
      await evaluate("document.querySelector('.tag-reset').click()");
      await until(`document.querySelector('.tag-stage').dataset.spaceReady==='true'&&!document.querySelector('.tag-stage').dataset.sceneId.startsWith(${JSON.stringify(game.session)})`);
      game=await api('/api/game');assert.equal(Object.keys(game.scene.cards).length,larger.length);
    }
    checks.push(`${mode}: re-entered with ${larger.length} complete facilities`);
    await evaluate("document.querySelector('.tag-close').click()");
    await until("document.querySelector('.tag-stage').hidden");
  }
  assert.deepEqual(errors,[]);
  await writeFile(new URL('report.json',folder),JSON.stringify({checks,errors},null,2));
  console.log(JSON.stringify({checks,errors}));
} catch(error) {
  if(evaluate)console.error(JSON.stringify({page:await evaluate("({space:{...document.querySelector('.tag-stage')?.dataset},message:document.querySelector('.tag-message')?.textContent})").catch(()=>null),errors}));
  if(call){const shot=await call('Page.captureScreenshot',{format:'png'}).catch(()=>null);
    if(shot)await writeFile(new URL('failure.png',folder),Buffer.from(shot.data,'base64'));}
  throw error;
} finally {
  const current=await api('/api/game').catch(()=>null);
  if(current?.session)await api('/api/game/control',{operation:'close',session:current.session}).catch(()=>{});
  if(changed)await api('/api/arrangement',{operation:'sync',tracks:original.tracks,bpm:original.bpm});
  if(!original.play)await api('/api/arrangement',{operation:'stop'});
  assert.deepEqual(JSON.parse(await readFile(stateURL,'utf8')).tracks,original.tracks,'Saved tracks changed.');
  if(call)await call('Page.navigate',{url:'about:blank'}).catch(()=>{});
  ws?.close();chrome.kill();
}
