// Focused live check. Restore the existing draft and playback intent afterwards.
import {spawn} from "node:child_process";
import {mkdir, writeFile} from "node:fs/promises";
import {fileURLToPath} from "node:url";

const base = process.argv[2] || "http://127.0.0.1:8773";
const folder = new URL("../_processing/slice-check/", import.meta.url);
await mkdir(folder, {recursive:true});
const sleep = ms => new Promise(r => setTimeout(r, ms));
const api = async (path, data) => {
  const response = await fetch(base+path, data ? {method:"POST", headers:{"Content-Type":"application/json"},
    body:JSON.stringify(data)} : {});
  if (!response.ok) throw Error(await response.text());
  return response.json();
};
const before = await api("/api/arrangement"), catalog = await api("/api/catalog");
if (!before.connected || !before.tracks.some(t => t.fragment)) throw Error("Open the saved Playground ensemble in Live first.");
const chrome = spawn("C:/Program Files/Google/Chrome/Application/chrome.exe", ["--headless=new",
  "--remote-debugging-port=9231", "--user-data-dir="+fileURLToPath(new URL("chrome", folder)),
  "--window-size=1440,1000", "--enable-unsafe-swiftshader", "--use-angle=swiftshader", "about:blank"
], {windowsHide:true, stdio:"ignore"});
let ws, call, evaluate;
const checks = [], errors = [];
function assert(condition, message) { if (!condition) throw Error(message); }
async function until(expression) {
  for (let i=0; i<200; i++) { if (await evaluate(expression)) return; await sleep(150); }
  throw Error("Timed out: "+expression);
}
try {
  await api("/api/arrangement", {operation:"stop"});
  let tabs;
  for (let i=0; i<40&&!tabs; i++) {
    try { tabs=await(await fetch("http://127.0.0.1:9231/json/list")).json(); } catch { await sleep(150); }
  }
  ws = new WebSocket(tabs.find(t=>t.type==="page").webSocketDebuggerUrl);
  await new Promise((r,j)=>{ws.onopen=r; ws.onerror=j;});
  let serial=0; const pending=new Map();
  call=(method, params={})=>new Promise((r,j)=>{pending.set(++serial,[r,j]);ws.send(JSON.stringify({id:serial,method,params}));});
  ws.onmessage=({data})=>{const m=JSON.parse(data);if(m.id){const [r,j]=pending.get(m.id);pending.delete(m.id);m.error?j(m.error):r(m.result);}
    else if(m.method==="Runtime.exceptionThrown")errors.push(m.params.exceptionDetails.text);};
  evaluate=async expression=>{const r=await call("Runtime.evaluate",{expression,awaitPromise:true,returnByValue:true,userGesture:true});
    if(r.exceptionDetails)throw Error(JSON.stringify(r.exceptionDetails)); return r.result.value;};
  await call("Runtime.enable"); await call("Page.enable");
  await call("Page.addScriptToEvaluateOnNewDocument", {source:`const originalFetch=window.fetch;
    window.fetch=async (...args)=>{const response=await originalFetch(...args);
      if(args[0]==='/api/td-frame') {
        window.lastScene=JSON.parse(response.headers.get('X-Playground-Scene'));
        if(window.forceBrowser)return new Response(null,{status:204,headers:response.headers});
      }
      return response;};`});
  await call("Page.navigate", {url:base});
  await until(`document.querySelectorAll('.track').length===${before.tracks.length}`);
  await until("document.querySelector('#forest').dataset.renderer==='touchdesigner'");
  const index=before.tracks.findIndex(t=>t.fragment), track=before.tracks[index];
  const duration=catalog.audio[track.sound].duration;
  await evaluate(`(()=>{const fields=document.querySelectorAll('.track')[${index}].querySelectorAll('.trim input');
    fields[1].value=${duration*.75};fields[1].dispatchEvent(new Event('change'));
    fields[0].value=${duration*.25};fields[0].dispatchEvent(new Event('change'));})()`);
  await until("Math.abs(window.lastScene?.editing?.crop[0]-.25)<1e-8 && Math.abs(window.lastScene?.editing?.crop[1]-.75)<1e-8");
  await until("Number(document.querySelector('#forest').dataset.slicePoints)>0");
  const edit=await evaluate("window.lastScene.editing");
  const fragment=catalog.fragments.find(f=>f.id===track.fragment);
  const sourcePoints=(await (await fetch(base+fragment.cloud)).arrayBuffer()).byteLength/24;
  assert(edit.point_count>0 && edit.point_count<sourcePoints, "Edit did not retain a true subset.");
  checks.push("Waveform controls immediately keep the exact middle 25–75% facility slice.");
  await evaluate("document.querySelector('#play').click()");
  await until("window.lastScene?.performing && Object.keys(window.lastScene.cards).length>0");
  await until(`window.lastScene?.cards[${JSON.stringify(track.id)}]?.crop[0]===.25`);
  await sleep(650);
  const display=await evaluate("window.lastScene"), state=await api("/api/arrangement");
  const applied=state.active.filter(t=>t.fragment);
  assert(Object.keys(display.cards).length===applied.length, "Not all applied voices are represented independently.");
  for(const voice of applied) {
    const p=display.cards[voice.id], d=catalog.audio[voice.sound].duration;
    assert(Math.abs(p.crop[0]-voice.start/d)<1e-9 && Math.abs(p.crop[1]-voice.end/d)<1e-9,
      "Geometry does not match the applied source-relative trim.");
  }
  assert(new Set(Object.values(display.cards).map(p=>p.position[2])).size>1, "Assembly has no spatial depth.");
  assert(new Set(Object.values(display.cards).map(p=>p.matrix.join())).size>1, "Assembly is coplanar.");
  assert(!(await evaluate("document.querySelector('#forest').dataset.pointError")), "Point-cloud fallback failed.");
  checks.push("Actual Live playback assembles all audible cuts with independent spatial transforms.");
  const shot=await call("Page.captureScreenshot", {format:"png"});
  await writeFile(new URL("assembly.png", folder), Buffer.from(shot.data,"base64"));
  await call("Input.dispatchMouseEvent",{type:"mouseMoved",x:900,y:320});
  await call("Input.dispatchMouseEvent",{type:"mousePressed",x:900,y:320,button:"left",clickCount:1});
  await call("Input.dispatchMouseEvent",{type:"mouseMoved",x:1060,y:350,button:"left",buttons:1});
  await call("Input.dispatchMouseEvent",{type:"mouseReleased",x:1060,y:350,button:"left",clickCount:1});
  await sleep(450);
  const side=await call("Page.captureScreenshot", {format:"png"});
  await writeFile(new URL("assembly-orbit.png", folder), Buffer.from(side.data,"base64"));
  await evaluate("window.forceBrowser=true");
  await until("document.querySelector('#forest').dataset.renderer==='browser'");
  await until(`Number(document.querySelector('#forest').dataset.slicePoints)===${Object.values(display.cards).reduce((n,p)=>n+p.point_count,0)}`);
  const fallback=await call("Page.captureScreenshot", {format:"png"});
  await writeFile(new URL("browser-fallback.png", folder), Buffer.from(fallback.data,"base64"));
  checks.push("Browser fallback renders the same cropped point counts and independent 3D poses.");
  await evaluate("window.forceBrowser=false");
  await evaluate("document.querySelector('#stop').click()");
  await until("!window.lastScene?.performing && document.querySelector('#forest').dataset.facilities==='50'");
  await until("document.querySelector('#forest').dataset.slicePoints==='0'");
  checks.push("Stop removes the assembly and restores the complete 50-facility forest.");
  assert(!errors.length, errors.join("; "));
  await writeFile(new URL("report.json",folder), JSON.stringify({checks,errors,edit,display},null,2));
  console.log(JSON.stringify({checks,errors},null,2));
} finally {
  await api("/api/arrangement", {operation:"stop"});
  await api("/api/arrangement", {operation:"sync",tracks:before.tracks,bpm:before.bpm});
  if(before.play)await api("/api/arrangement", {operation:"play"});
  ws?.close(); chrome.kill();
}
