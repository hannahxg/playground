// Integration check: a real Chrome page, local service and running PlaygroundLive.
import {spawn} from "node:child_process";
import {writeFile, mkdir, readFile} from "node:fs/promises";
import {fileURLToPath} from "node:url";

const base = process.argv[2] || "http://127.0.0.1:8773";
const folder = new URL("../_processing/live-check/", import.meta.url);
await mkdir(folder, {recursive:true});
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const api = async (path, data) => {
  const response = await fetch(base + path, data === undefined ? {} : {
    method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(data)});
  const result = await response.json();
  if (!response.ok) throw Error(JSON.stringify(result));
  return result;
};
const before = await api("/api/arrangement");
if (!before.connected) throw Error("Enable PlaygroundLive before running the live check.");
const catalog = await api("/api/catalog");
const chrome = spawn("C:/Program Files/Google/Chrome/Application/chrome.exe", [
  "--headless=new", "--remote-debugging-port=9229", "--user-data-dir=" + fileURLToPath(new URL("chrome", folder)),
  "--window-size=1440,1000", "--enable-unsafe-swiftshader", "--use-angle=swiftshader", "about:blank"
], {windowsHide:true, stdio:"ignore"});
let ws, call, evaluate;
const errors = [], checks = [];
function assert(condition, message) { if (!condition) throw Error(message); }
async function until(expression, seconds = 25) {
  const end = Date.now() + seconds * 1000;
  while (Date.now() < end) {
    if (await evaluate(expression)) return;
    await sleep(150);
  }
  throw Error("Timed out: " + expression + "\n" + JSON.stringify(await api("/api/arrangement")));
}
try {
  await api("/api/arrangement", {operation:"sync", tracks:[], bpm:100});
  let tabs;
  for (let i=0; i<40 && !tabs; i++) {
    try { tabs = await (await fetch("http://127.0.0.1:9229/json/list")).json(); }
    catch { await sleep(250); }
  }
  ws = new WebSocket(tabs.find(t => t.type === "page").webSocketDebuggerUrl);
  await new Promise((resolve,reject) => { ws.onopen=resolve; ws.onerror=reject; });
  const pending = new Map();
  let serial = 0;
  call = (method,params={}) => new Promise((resolve,reject) => {
    pending.set(++serial,[resolve,reject]); ws.send(JSON.stringify({id:serial,method,params}));
  });
  ws.onmessage = ({data}) => {
    const msg=JSON.parse(data);
    if (msg.id) {
      const pair=pending.get(msg.id); pending.delete(msg.id);
      if (msg.error) pair[1](msg.error); else pair[0](msg.result);
    } else if (msg.method === "Runtime.exceptionThrown") errors.push(msg.params.exceptionDetails.text);
  };
  evaluate = async expression => {
    const result=await call("Runtime.evaluate", {expression,returnByValue:true,awaitPromise:true,userGesture:true});
    if (result.exceptionDetails) throw Error(JSON.stringify(result.exceptionDetails));
    return result.result.value;
  };
  await call("Runtime.enable"); await call("Page.enable");
  await call("Page.navigate",{url:base});
  await until("document.querySelector('#result-count')?.textContent.includes('300')");
  await until("document.querySelector('#forest canvas') !== null");
  assert(catalog.fragments.length === 50 && Object.keys(catalog.images).length === 500, "Incomplete catalog");
  checks.push("300 sounds, 500 images and 50 forest fragments");

  const fragment=catalog.fragments.find(f => catalog.audio[f.sound].group === "equipment");
  await evaluate(`document.querySelector('.fragment-picker').value=${JSON.stringify(fragment.id)};
    document.querySelector('.fragment-picker').dispatchEvent(new Event('change'))`);
  await sleep(500);
  assert((await api("/api/arrangement")).active.length === 0, "Preview changed the ensemble");
  await evaluate("document.querySelector('#add-selected').click()");
  await until("document.querySelectorAll('.track').length===1 && document.querySelector('.voice-status').textContent==='Playing'");
  checks.push("First addition starts actual Live playback automatically");
  await evaluate("document.querySelector('#add-selected').click()");
  await until("document.querySelectorAll('.track').length===2 && [...document.querySelectorAll('.voice-status')].every(n=>n.textContent==='Playing')");
  let state=await api("/api/arrangement");
  assert(state.tracks.every(t => t.live_loop_beats === 16), "Live loops are not four bars");
  assert(state.tracks[0].id !== state.tracks[1].id && state.tracks[0].slot !== state.tracks[1].slot,
    "Repeated source did not receive independent voices");
  assert(JSON.stringify(state.tracks[0].steps) !== JSON.stringify(state.tracks[1].steps), "No complementary rhythm");
  checks.push("Repeated sources receive independent trims and complementary patterns");

  await evaluate("document.querySelector('.track .playback-mode button:last-child').click()");
  await until("fetch('/api/arrangement').then(r=>r.json()).then(s=>s.tracks[0].applied?.mode==='loop')");
  await until("document.querySelector('#forest[data-renderer=touchdesigner] img')?.naturalWidth===1280");
  await sleep(250);
  const liveVisual=JSON.parse(await readFile(new URL("../td/state.json",folder)));
  assert(liveVisual.loops[state.tracks[0].id] > 0, "Actual Loop was not sent to TD");
  checks.push("Live Loop drives the matching fragment in the rendered TD forest");
  await evaluate("document.querySelector('.track .playback-mode button:first-child').click()");
  await evaluate("[...document.querySelector('.track').querySelectorAll('button')].find(b=>b.textContent==='Variation').click()");
  await until("fetch('/api/arrangement').then(r=>r.json()).then(s=>s.tracks[0].applied?.variation===1 && s.tracks[0].applied?.mode==='step')");
  const endBefore=(await api("/api/arrangement")).tracks[0].end;
  await evaluate(`document.querySelector('.track .trim label:last-child input').value=${endBefore-.05};
    document.querySelector('.track .trim label:last-child input').dispatchEvent(new Event('change'))`);
  await until(`fetch('/api/arrangement').then(r=>r.json()).then(s=>Math.abs(s.tracks[0].applied?.end-${endBefore-.05})<.001)`);
  await evaluate("[...document.querySelector('.track').querySelectorAll('button')].find(b=>b.textContent==='Mute').click()");
  await until("document.querySelector('.voice-status').textContent==='Muted'");
  await evaluate("[...document.querySelector('.track').querySelectorAll('button')].find(b=>b.textContent==='Mute').click()");
  await until("document.querySelector('.voice-status').textContent==='Playing'");
  checks.push("Step/Loop, Variation, trim and mute apply in Live");

  await evaluate("document.querySelector('#group').value='environment'; document.querySelector('#group').dispatchEvent(new Event('change')); [...document.querySelector('.result').querySelectorAll('button')].find(b=>b.textContent==='Add').click()");
  await until("document.querySelectorAll('.track').length===3 && [...document.querySelectorAll('.voice-status')].every(n=>n.textContent==='Playing')");
  assert((await api("/api/arrangement")).tracks[2].applied.mode === "loop", "Ambient default not Loop");
  await evaluate("document.querySelector('#bpm').value=120; document.querySelector('#bpm').dispatchEvent(new Event('change'))");
  await until("fetch('/api/arrangement').then(r=>r.json()).then(s=>s.actual_bpm===120 && s.tracks.every(t=>t.applied?.bpm===120))");
  checks.push("Environment joins as Loop; tempo update regenerates all voices");

  for (let count=4; count<=8; count++) {
    await evaluate("document.querySelector('#add-selected').click()");
    await until(`document.querySelectorAll('.track').length===${count}`);
  }
  await until("[...document.querySelectorAll('.voice-status')].every(n=>n.textContent==='Playing')", 45);
  await evaluate("document.querySelector('#add-selected').click()");
  await sleep(400);
  assert(await evaluate("document.querySelectorAll('.track').length===8"), "Eight-voice cap failed");
  state=await api("/api/arrangement");
  const ids=state.tracks.map(t=>t.id).join();
  await call("Page.reload",{ignoreCache:true});
  await until("document.querySelectorAll('.track').length===8");
  assert((await api("/api/arrangement")).tracks.map(t=>t.id).join() === ids, "Refresh changed voice IDs");
  checks.push("Eight-voice limit and page refresh recovery");

  await evaluate("document.querySelector('#stop').click()");
  await until("fetch('/api/arrangement').then(r=>r.json()).then(s=>!s.playing && !s.active.length)");
  await until("[...document.querySelectorAll('.voice-status')].every(n=>n.textContent==='Stopped')");
  await sleep(350);
  const td=JSON.parse(await readFile(new URL("../td/state.json",folder)));
  assert(!Object.keys(td.hits).length && !Object.keys(td.loops).length, "Stopped visuals still active");
  checks.push("Stop clears actual audio and TD triggers");
  const shot=await call("Page.captureScreenshot",{format:"png"});
  await writeFile(new URL("interface.png",folder),Buffer.from(shot.data,"base64"));
  assert(!errors.length, "Browser exceptions: " + errors.join(", "));
  await writeFile(new URL("report.json",folder),JSON.stringify({checks,state,errors},null,2));
  console.log(JSON.stringify({checks,errors},null,2));
} finally {
  await api("/api/arrangement",{operation:"stop"});
  await api("/api/arrangement",{operation:"sync",tracks:before.tracks,bpm:before.bpm});
  if (!before.play) await api("/api/arrangement",{operation:"stop"});
  ws?.close(); chrome.kill();
}
