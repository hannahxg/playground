import {Instrument} from "/audio.js";
import {forest} from "/forest.js";
import {cameraTag} from '/tag.js';
import {resizeArrangement} from '/viewport.js';
import {lightEdition} from '/slices.js';

resizeArrangement();

const $ = id => document.getElementById(id);
const el = (tag, text, className) => {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
};
function button(label, action) {
  const node = el("button", label);
  node.type = "button";
  node.onclick = action;
  return node;
}
const status = message => { $("status").textContent = message; };
const tracks = [];
const waveformObserver = new ResizeObserver(entries => {
  for (const {target} of entries) target.paintWaveform?.();
});
const waveformLoader = new IntersectionObserver(entries => {
  for (const {target, isIntersecting} of entries) if (isIntersecting) {
    waveformLoader.unobserve(target);
    target.loadWaveform?.().catch(report);
  }
}, {rootMargin:'180px'});
let world, catalog, kind = "audio", ids, limit = 20, request = 0;
let adding = 0, syncTimer, syncBusy = false, dirty = false, latest;
let addQueue = Promise.resolve();
let pendingAction = null, actionSerial = 0, failureSince = null, pollFailure = "";
let editingTrack = null;
const engine = new Instrument();
const json = value => ({method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(value)});
const settings = () => tracks.map(({id, sound, fragment, start, end, mode, steps, volume, mute, variation}) =>
  ({id, sound, fragment, start, end, mode, steps, volume, mute, variation}));

function changed(delay = 180) {
  dirty = true;
  clearTimeout(syncTimer);
  syncTimer = setTimeout(() => flush().catch(report), delay);
}
async function flush() {
  if (syncBusy) return;
  syncBusy = true;
  try {
    while (dirty) {
      dirty = false;
      try {
        latest = await api("/api/arrangement", json({operation: "sync", tracks: settings(),
          bpm: Number($("bpm").value) || 100}));
      } catch (error) { dirty = true; throw error; }
    }
  } finally { syncBusy = false; }
}
function endEdit() {
  const wasEditing=editingTrack!==null;
  editingTrack = null;
  if(lightEdition || wasEditing)world?.edit(null);
  document.querySelectorAll('.track.editing').forEach(panel=>panel.classList.remove('editing'));
}
function beginEdit(track) {
  if (editingTrack === track.id) return;
  engine.stopPreview();
  editingTrack = track.id;
  document.querySelectorAll('.track').forEach(panel=>panel.classList.toggle('editing',panel.dataset.id===track.id));
  if (latest?.play || pendingAction === 'play') action('stop', true);
  world?.edit(track);
}
async function action(operation, keepFocus = false) {
  if (operation === 'stop') engine.stopPreview();
  if (!keepFocus && (lightEdition || operation==='play')) endEdit();
  if (operation === 'play') { engine.stopPreview(); world?.perform(); }
  const serial = ++actionSerial;
  pendingAction = operation;
  failureSince = null;
  pollFailure = "";
  showConnection();
  try {
    if (operation !== 'stop') {
      clearTimeout(syncTimer);
      while (syncBusy) await new Promise(resolve => setTimeout(resolve, 20));
      await flush();
    }
    if (serial !== actionSerial) return;
    const result = await api("/api/arrangement", json({operation}));
    if (serial !== actionSerial) return;
    latest = result;
    status("");
    showPlayback();
  } catch (error) {
    if (serial === actionSerial) { pendingAction = null; pollFailure = "The local service is unavailable."; showConnection(); }
    report(error);
  }
}
function showConnection() {
  const tracks = latest?.tracks || [];
  const preparing = syncBusy || dirty || tracks.some(t => t.status === "Preparing");
  const queued = tracks.some(t => t.status === "Next bar");
  const failure = Boolean(pollFailure || latest?.error || (latest && !latest.connected && !preparing));
  const now = performance.now();
  if (failure) failureSince ??= now;
  else failureSince = null;
  const confirmed = failureSince !== null && now - failureSince >= 2500;
  if (latest?.connected && !latest.error && !pollFailure) {
    if (pendingAction === "stop" && !latest.play && !latest.active?.length) pendingAction = null;
    else if (pendingAction === "play" && latest.play && latest.playing && !preparing && !queued) pendingAction = null;
    else if (pendingAction === "retry" && !preparing && !queued) pendingAction = null;
  }
  let message;
  if (confirmed) message = pollFailure || latest?.error || "Unable to connect to Ableton. Open Live, then retry.";
  else if (pendingAction === "stop") message = "Stopping…";
  else if (pendingAction === "play" || preparing) message = "Loading arrangement…";
  else if (failure || pendingAction === "retry" || !latest?.connected) message = "Connecting to Ableton…";
  else if (queued) message = "Joining at the next bar…";
  else if (latest.game_muted) message = "Music held · controlled by Musical Statues";
  else if (latest.playing && latest.play) message = `8-bar loop · ${latest.collage?.active_count ?? latest.active.length} sounding / ${latest.tracks.length} selected`;
  else message = "Ready · Choose sounds, then press Play";
  $("live-status").textContent = message;
  $("live-status").title = message;
  $("retry").dataset.visible = String(confirmed);
  $("retry").disabled = !confirmed;
  $("retry").setAttribute("aria-hidden", String(!confirmed));
  $("retry").tabIndex = confirmed ? 0 : -1;
}
function showPlayback() {
  if (!latest) return;
  showConnection();
  for (const panel of document.querySelectorAll(".track")) {
    const actual = latest.tracks.find(t => t.id === panel.dataset.id);
    panel.querySelector(".voice-status").textContent = actual?.status || "Preparing";
    panel.querySelector('.voice-status').title = actual?.error || actual?.status || 'Preparing';
    const applied = actual?.applied;
    const beat = actual?.position * (applied?.bpm || 100) / 60;
    const step = Math.floor(beat * 4) % 16;
    for (const pad of panel.querySelectorAll(".steps button")) {
      pad.classList.toggle("beat", actual?.audible && Number(pad.dataset.step) === step);
    }
    if (!actual?.audible || !applied?.fragment) continue;
    if (applied.mode === "loop") world?.echo(actual.id, true, applied.volume);
    else if (applied.steps[step] && panel.dataset.lastHit !== String(Math.floor(beat * 4))) {
      world?.echo(actual.id, false, applied.volume);
    }
    panel.dataset.lastHit = String(Math.floor(beat * 4));
  }
}

async function api(url, options) {
  const response = await fetch(url, options);
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || response.statusText);
  return result;
}
function report(error) { status(error.message || "Something went wrong."); }
function choose(fragment) {
  endEdit();
  world?.select(fragment.id);
  world?.highlight([fragment.id]);
  engine.preview(catalog.audio[fragment.sound], fragment.start, fragment.end,
    duration => world?.preview(fragment.id, duration)).catch(report);
}
async function add(item, fragment = null) {
  adding++;
  try {
    endEdit();
    if (latest?.play || pendingAction === 'play') await action('stop');
    await engine.ready();
    const overview = await api('/api/waveform?' + new URLSearchParams({id:item.id}));
    if (overview.duration < .04) throw new Error("The sound is too short to arrange.");
    // Plan additions one at a time so rapid clicks do not all request a foundation.
    const planned = addQueue.then(async () => {
      const suggestion = await api("/api/suggest", json({sound:item.id, fragment:fragment?.id,
        context:settings(), bpm:Number($("bpm").value) || 100}));
      const track = {id:crypto.randomUUID(), sound:item.id, fragment:fragment?.id,
        name:fragment?.name ?? item.title, texture:fragment?.texture, overview, ...suggestion,
        mute:false, variation:0};
      tracks.push(track);
      drawTracks();
      document.querySelector(`.track[data-id="${track.id}"]`)?.scrollIntoView({block:'nearest'});
      changed(0);
      status("");
    });
    addQueue = planned.catch(() => {});
    await planned;
  } catch (error) { report(error); }
  finally { adding = Math.max(0, adding - 1); }
}
const addFragment = fragment => add(catalog.audio[fragment.sound], fragment);

function options(select, first, values) {
  select.replaceChildren(new Option(first, ""), ...values.map(value => new Option(value, value)));
}
function tab(next) {
  ++request;
  kind = next;
  ids = null;
  limit = 20;
  $("query").value = "";
  $("audio-tab").setAttribute("aria-pressed", kind === "audio");
  $("images-tab").setAttribute("aria-pressed", kind === "images");
  options($("group"), "All groups", [...new Set(Object.values(catalog[kind]).map(x => x.group))].sort());
  for (const [id, label] of [["facility", "All equipment"], ["action", "All gestures"]]) {
    options($(id), label, [...new Set(Object.values(catalog[kind]).flatMap(x => x[id] || []))].sort());
    $(id).hidden = kind !== "audio";
  }
  world?.highlight([]);
  results();
}
function results() {
  const forestItems = new Map(catalog.fragments.map(fragment =>
    [kind === "images" ? fragment.image : fragment.sound, fragment]));
  const filtered = (ids || Object.keys(catalog[kind])).map(id => catalog[kind][id]).filter(item => item &&
    (!$("group").value || item.group === $("group").value) &&
    (!$("facility").value || item.facility?.includes($("facility").value)) &&
    (!$("action").value || item.action?.includes($("action").value)));
  // Browsing puts playable forest entries first; searches retain model ranking.
  if (!ids) filtered.sort((a, b) => Number(forestItems.has(b.id)) - Number(forestItems.has(a.id)));
  $("result-count").textContent = filtered.length + " " + (kind === "audio" ? "sounds" : "images");
  $("more").hidden = filtered.length <= limit;
  if (kind === "images") {
    const visible = new Set(filtered.slice(0, limit).map(item => item.id));
    world?.highlight(ids || $("group").value ? catalog.fragments.filter(x => visible.has(x.image)).map(x => x.id) : []);
  }
  $("results").replaceChildren(...filtered.slice(0, limit).map(item => {
    const card = el("article", "", "result result-" + kind);
    card.dataset.id = item.id;
    const fragment = forestItems.get(item.id);
    card.dataset.inForest = String(Boolean(fragment));
    if (kind === "images") {
      const img = el("img");
      img.src = item.url;
      img.loading = "lazy";
      img.alt = "";
      card.append(img);
    }
    const body = el("div", "", "result-body");
    const title = el("strong", item.title || item.id, "result-title");
    title.title = item.title || item.id;
    body.append(title, el("div", [item.group,
      ...(item.facility || []), ...(item.action || [])].join(" · "), "small"));
    const actions = el("div", "", "result-actions");
    if (kind === "audio") actions.append(button("Listen", () => engine.preview(item, 0, 8, duration => {
      world?.preview(fragment?.id, duration);
    }).catch(report)),
      button("Add", () => add(item)));
    if (fragment) actions.append(button("Find in forest", () => choose(fragment)));
    body.append(actions);
    const credits = el("details");
    credits.append(el("summary", "Credits"), el("span", item.creator + " · "));
    for (const [label, url] of [[item.license, item.license_url || item.source_url], ["Source", item.source_url]]) {
      if (!/^https?:\/\//i.test(url)) continue;
      const link = el("a", label);
      link.href = url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      credits.append(link, " ");
    }
    body.append(credits);
    card.append(body);
    return card;
  }));
}
function drawTracks() {
  waveformObserver.disconnect();
  waveformLoader.disconnect();
  $("empty").hidden = tracks.length > 0;
  $("tracks").replaceChildren(...tracks.map(track => {
    const panel = el("article", "", "track");
    panel.dataset.id = track.id;
    panel.classList.toggle('editing',editingTrack===track.id);
    const head = el("div", "", "track-head");
    if (track.texture) {
      const thumb = el("img");
      thumb.src = track.texture;
      thumb.alt = "";
      head.append(thumb);
    }
    const mode = el("div", "", "playback-mode");
    mode.setAttribute("role", "group");
    mode.setAttribute("aria-label", "Playback mode");
    for (const [value, label] of [["loop", "Loop"], ["step", "Step"]]) {
      const option = button(label, () => {
        track.mode = value;
        vary.disabled = value !== "step";
        vary.hidden = value !== "step";
        changed();
        steps.hidden = value !== "step";
        for (const control of mode.children) {
          control.setAttribute("aria-pressed", control === option);
        }
        paint();
      });
      option.setAttribute("aria-pressed", track.mode === value);
      mode.append(option);
    }
    const volume = el("input");
    Object.assign(volume, {type: "range", min: 0, max: 1, step: .01, value: track.volume});
    volume.oninput = () => { track.volume = Number(volume.value); changed(); };
    const level = el("label", "Volume ");
    level.append(volume);
    const mute = button("Mute", () => {
      track.mute = !track.mute;
      mute.setAttribute("aria-pressed", track.mute);
      changed(0);
    });
    mute.setAttribute("aria-pressed", track.mute);
    const vary = button("Variation", async () => {
      const original = JSON.stringify(track.steps);
      const variation = track.variation + 1;
      vary.disabled = true;
      try {
        const result = await api("/api/groove", json({context:settings(), exclude:track.id,
          current_steps:track.steps, variation}));
        if (!tracks.includes(track) || track.mode !== "step" || JSON.stringify(track.steps) !== original) return;
        track.steps = result.steps;
        track.variation = variation;
        drawTracks();
        changed(0);
      } catch (error) { report(error); }
      finally { vary.disabled = track.mode !== "step"; }
    });
    vary.title = "Change the Step rhythm. Press Play to hear it; Listen previews the original sample.";
    vary.disabled = track.mode !== "step";
    vary.hidden = track.mode !== "step";
    head.append(el("strong", track.name), el("span", "Preparing", "voice-status small"), mode, level, mute,
      button('Listen', () => { engine.preview(catalog.audio[track.sound],track.start,track.end,
        duration=>world?.preview(track.fragment,duration)).catch(report); }),
      vary, button("Remove", () => {
      tracks.splice(tracks.indexOf(track), 1);
      if(editingTrack===track.id) endEdit();
      drawTracks();
      changed(0);
    }));
    const waveEditor = el("div", "", "wave-editor");
    const canvas = el("canvas", "", "wave");
    canvas.setAttribute("aria-label", "Sample waveform");
    const boundaries = ["start", "end"];
    const handles = boundaries.map(key => {
      const handle = el("button", "", "trim-handle trim-" + key);
      handle.type = "button";
      handle.title = key === "start" ? "Drag sample start" : "Drag sample end";
      handle.setAttribute("aria-label", handle.title);
      return handle;
    });
    waveEditor.append(canvas, ...handles);
    const trim = el("div", "", "trim");
    const loopNotice = el("span", "", "small");
    const sliceLabel = el("span", "", "small slice-label");
    sliceLabel.title = "The facility silhouette supplies an automatic visual region. Shorter samples retain a smaller coherent patch.";
    function moveBoundary(key, value) {
      beginEdit(track);
      track[key] = key === "start"
        ? Math.max(0, Math.min(track.end - .04, value))
        : Math.min(track.overview.duration, Math.max(track.start + .04, value));
      paint();
      world?.edit(track);
      changed(250);
    }
    const fields = boundaries.map(key => {
      const label = el("label", key === "start" ? "Start (s) " : "End (s) ");
      const input = el("input");
      Object.assign(input, {type: "number", min: 0, max: track.overview.duration, step: .01});
      input.onchange = () => {
        const value = input.valueAsNumber;
        if (Number.isFinite(value)) moveBoundary(key, value);
        else paint();
      };
      input.onfocus = () => beginEdit(track);
      label.append(input);
      trim.append(label);
      return input;
    });
    const waveform = canvas.getContext("2d");
    if (track.fragment) trim.append(sliceLabel);
    trim.append(loopNotice);
    const palette = getComputedStyle(document.documentElement);
    const waveColors = ["--wave-selection", "--accent", "--wave"].map(name => palette.getPropertyValue(name).trim());
    let peaks = [], sourcePeaks = null;
    function paint() {
      const samples = track.overview.peaks;
      const width=Math.max(1,canvas.clientWidth || 720), height=56;
      const ratio=Math.min(devicePixelRatio || 1,2);
      const columns=Math.max(1,Math.floor(width/3));
      if (peaks.length!==columns || sourcePeaks!==samples) {
        sourcePeaks=samples;
        peaks=Array.from({length:columns},(_,x)=>{
          const first=Math.floor(x*samples.length/columns);
          const last=Math.floor((x+1)*samples.length/columns);
          let peak=0;
          for(let i=first;i<last;i+=Math.max(1,Math.floor((last-first)/80))) {
            peak=Math.max(peak,Math.abs(samples[i]));
          }
          return peak;
        });
      }
      const pixelWidth=Math.round(width*ratio), pixelHeight=Math.round(height*ratio);
      if(canvas.width!==pixelWidth || canvas.height!==pixelHeight) {
        canvas.width=pixelWidth; canvas.height=pixelHeight;
      }
      waveform.setTransform(ratio,0,0,ratio,0,0);
      const shape=catalog.fragments.find(f=>f.id===track.fragment)?.selection?.label || 'Visual fragment';
      sliceLabel.textContent = `${shape} · ${(track.end-track.start).toFixed(2)} s sample`;
      const cycle = 32 * 60 / (Number($("bpm").value) || 100);
      loopNotice.textContent = track.mode === 'loop' && track.end-track.start > cycle
        ? `8-bar loop uses the first ${cycle.toFixed(2)} s of this selection` : '';
      const [start, end] = [track.start, track.end].map(t => t * width / track.overview.duration);
      waveform.clearRect(0,0,width,height);
      waveform.fillStyle = waveColors[0];
      waveform.fillRect(start,0,end-start,height);
      waveform.lineWidth=.75;
      // Separate vertical strokes stay crisp instead of merging into a filled silhouette.
      for (const selected of [false,true]) {
        waveform.strokeStyle=waveColors[selected ? 1 : 2];
        waveform.beginPath();
        peaks.forEach((peak,i)=>{
          const x=(i+.5)*width/columns;
          if((x>=start && x<=end)!==selected) return;
          const span=Math.max(1,peak*48);
          waveform.moveTo(x,(height-span)/2);
          waveform.lineTo(x,(height+span)/2);
        });
        waveform.stroke();
      }
      boundaries.forEach((key, index) => {
        fields[index].value = track[key].toFixed(2);
        handles[index].style.left = track[key] / track.overview.duration * 100 + "%";
      });
    }
    handles.forEach((handle, index) => {
      const key = boundaries[index];
      handle.onpointerdown = event => {
        if (event.button !== 0) return;
        beginEdit(track);
        const {clientX, pointerId} = event;
        const time = track[key];
        const drag = new AbortController();
        const options = {signal: drag.signal};
        window.addEventListener("pointermove", move => {
          if (move.pointerId !== pointerId) return;
          const delta = (move.clientX - clientX) / waveEditor.clientWidth;
          moveBoundary(key, time + delta * track.overview.duration);
        }, options);
        const finish = release => {
          if (release.pointerId === pointerId) { drag.abort(); changed(0); }
        };
        window.addEventListener("pointerup", finish, options);
        window.addEventListener("pointercancel", finish, options);
        window.addEventListener("blur", () => { drag.abort(); changed(0); }, options);
      };
      handle.onfocus = () => beginEdit(track);
      handle.onkeydown = event => {
        if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
        event.preventDefault();
        const step = event.shiftKey ? .1 : .01;
        moveBoundary(key, track[key] + (event.key === "ArrowLeft" ? -step : step));
      };
    });
    for (const control of [...handles,...fields]) control.addEventListener('keydown',event=>{
      if (event.key === 'Enter' || event.key === 'Escape') {
        control.blur();
        if(event.key==='Escape') {event.preventDefault();endEdit();}
        changed(0);
      }
    });
    for (const control of [...handles,...fields]) control.addEventListener('blur',()=>setTimeout(()=>{
      if (editingTrack===track.id && !document.activeElement.matches('.trim input, .trim-handle')) {
        changed(0);
      }
    },0));
    canvas.paintWaveform=paint;
    canvas.loadWaveform=async()=>{
      if (!track.overview.loaded) {
        Object.assign(track.overview, await api('/api/waveform?' + new URLSearchParams({id:track.sound})), {loaded:true});
        paint();
      }
    };
    waveformLoader.observe(canvas);
    waveformObserver.observe(canvas);
    paint();
    const steps = el("div", "", "steps");
    steps.hidden = track.mode !== "step";
    track.steps.forEach((enabled, i) => {
      const pad = button(String(i + 1), () => {
        track.steps[i] = !track.steps[i];
        pad.setAttribute("aria-pressed", track.steps[i]);
        changed();
      });
      pad.dataset.step = i;
      pad.setAttribute("aria-pressed", enabled);
      steps.append(pad);
    });
    panel.append(head, waveEditor, trim, steps);
    return panel;
  }));
}

try {
  catalog = await api('/api/catalog?edition='+(lightEdition ? 'light' : 'dark'));
  engine.leveling = catalog.audio_leveling;
  try { world = forest($("forest"), catalog.fragments, choose, addFragment, $("arrangement"), catalog,
    ()=>{if(!lightEdition)engine.stopPreview();endEdit();if(!lightEdition)world?.returnToForest();else changed(0);},
    {hasCollage:()=>tracks.some(track=>track.fragment),onCollage:()=>{
      engine.stopPreview();endEdit();world?.perform();
    }}); }
  catch (error) { $("forest").textContent = "3D view unavailable. Use the field library to play."; }
  $("audio-tab").onclick = () => tab("audio");
  $("images-tab").onclick = () => tab("images");
  $("more").onclick = () => { limit += 20; results(); };
  for (const id of ["group", "facility", "action"]) $(id).onchange = () => { limit = 20; results(); };
  $("search").onsubmit = async event => {
    event.preventDefault();
    const serial = ++request;
    const q = $("query").value.trim();
    if (!q) { ids = null; limit = 20; results(); return; }
    $("result-count").textContent = "Searching local model…";
    try {
      const found = await api("/api/search?" + new URLSearchParams({kind, q}));
      if (serial === request) { ids = found.ids; limit = 20; results(); }
    } catch (error) { if (serial === request) $("result-count").textContent = error.message; }
  };
  $("play").onclick = () => tracks.length ? action("play") : status("Add a sound to start.");
  $("stop").onclick = () => action("stop");
  $("retry").onclick = () => action("retry");
  function setLibrary(open) {
    document.body.classList.toggle('library-open',open);
    $('library-toggle').setAttribute('aria-expanded',String(open));
    $('library-toggle').setAttribute('aria-label',open ? 'Close library' : 'Open library');
    $('library-toggle').title=open ? 'Close library' : 'Open library';
    $('field-library').inert=!open;
    $('field-library').setAttribute('aria-hidden',String(!open));
  }
  $('library-toggle').onclick = () => setLibrary(!document.body.classList.contains('library-open'));
  window.addEventListener('keydown',event=>{
    if(event.key==='Escape' && document.body.classList.contains('library-open')) {
      setLibrary(false); $('library-toggle').focus();
    }
  });
  $("bpm").onchange = () => {
    $("bpm").value = Math.max(40, Math.min(220, $("bpm").valueAsNumber || 100));
    drawTracks();
    changed();
  };
  latest = await api("/api/arrangement");
  if (latest.play) world?.perform();
  $("bpm").value = latest.bpm;
  await engine.ready(false);
  for (const saved of latest.tracks) {
    const item = catalog.audio[saved.sound];
    const fragment = catalog.fragments.find(f => f.id === saved.fragment);
    tracks.push({...saved, name: fragment?.name ?? item.title, texture: fragment?.texture,
      overview: {duration:item.duration, peaks:[], loaded:false}});
  }
  drawTracks();
  if (world) cameraTag(document.querySelector('.clearing'), world, catalog.fragments, async()=>{
    endEdit(); clearTimeout(syncTimer);
    while (syncBusy) await new Promise(resolve=>setTimeout(resolve,20));
    await flush();
  });
  async function poll() {
    try { latest = await api("/api/arrangement"); pollFailure = ""; showPlayback(); }
    catch (error) { pollFailure = "Local service unavailable. Your visible draft is retained."; showConnection(); }
    finally { setTimeout(poll, 200); }
  }
  poll();
  tab("audio");
} catch (error) { report(error); }

