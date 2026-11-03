import {Instrument} from "/audio.js";
import {forest} from "/forest.js";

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
let world, selected, catalog, kind = "audio", ids, limit = 20, request = 0, transport = 0;
const engine = new Instrument(step => {
  for (const node of document.querySelectorAll(".steps button")) {
    node.classList.toggle("beat", Number(node.dataset.step) === step);
  }
}, (track, continuous) => world?.echo(track.fragment, continuous));

async function api(url, options) {
  const response = await fetch(url, options);
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || response.statusText);
  return result;
}
function report(error) { status(error.message || "Something went wrong."); }
function choose(fragment) {
  selected = fragment;
  $("selection").hidden = false;
  $("selected-name").textContent = fragment.name + " · " + fragment.relation;
  world?.highlight([fragment.id]);
  engine.preview(catalog.audio[fragment.sound], fragment.start, fragment.end).catch(report);
}
async function add(item, fragment = null) {
  try {
    if (tracks.length >= 64) throw new Error("The arrangement is full.");
    await engine.ready();
    const buffer = await engine.load(item.url);
    if (buffer.duration < .04) throw new Error("The sound is too short to arrange.");
    const end = Math.min(buffer.duration, fragment?.end ?? (item.group === "equipment" ? 2 : 10));
    const track = {sound: item.id, fragment: fragment?.id, name: fragment?.name ?? item.title,
      texture: fragment?.texture, start: Math.min(fragment?.start ?? 0, end - .04), end, buffer,
      mode: item.group === "equipment" ? "step" : "loop", volume: .65, mute: false,
      steps: Array.from({length: 16}, (_, i) => i % 4 === 0)};
    tracks.push(track);
    drawTracks();
    status("");
  } catch (error) { report(error); }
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
  const filtered = (ids || Object.keys(catalog[kind])).map(id => catalog[kind][id]).filter(item => item &&
    (!$("group").value || item.group === $("group").value) &&
    (!$("facility").value || item.facility?.includes($("facility").value)) &&
    (!$("action").value || item.action?.includes($("action").value)));
  $("result-count").textContent = filtered.length + " " + (kind === "audio" ? "sounds" : "images");
  $("more").hidden = filtered.length <= limit;
  if (kind === "images") {
    const visible = new Set(filtered.slice(0, limit).map(item => item.id));
    world?.highlight(ids || $("group").value ? catalog.fragments.filter(x => visible.has(x.image)).map(x => x.id) : []);
  }
  $("results").replaceChildren(...filtered.slice(0, limit).map(item => {
    const card = el("article", "", "result");
    if (kind === "images") {
      const img = el("img");
      img.src = item.url;
      img.loading = "lazy";
      img.alt = "";
      card.append(img);
    }
    card.append(el("strong", item.title || item.id), el("div", [item.group,
      ...(item.facility || []), ...(item.action || [])].join(" · "), "small"));
    if (kind === "audio") card.append(button("Listen", () => engine.preview(item).catch(report)),
      button("Add", () => add(item)));
    else {
      const fragment = catalog.fragments.find(x => x.image === item.id);
      if (fragment) card.append(button("Find in forest", () => choose(fragment)));
    }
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
    card.append(credits);
    return card;
  }));
}
function drawTracks() {
  $("empty").hidden = tracks.length > 0;
  $("tracks").replaceChildren(...tracks.map(track => {
    const panel = el("article", "", "track");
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
    for (const [value, label] of [["step", "Step"], ["loop", "Loop"]]) {
      const option = button(label, () => {
        track.mode = value;
        steps.hidden = value !== "step";
        for (const control of mode.children) {
          control.setAttribute("aria-pressed", control === option);
        }
      });
      option.setAttribute("aria-pressed", track.mode === value);
      mode.append(option);
    }
    const volume = el("input");
    Object.assign(volume, {type: "range", min: 0, max: 1, step: .01, value: track.volume});
    volume.oninput = () => { track.volume = Number(volume.value); };
    const level = el("label", "Volume ");
    level.append(volume);
    const mute = button("Mute", () => {
      track.mute = !track.mute;
      mute.setAttribute("aria-pressed", track.mute);
    });
    mute.setAttribute("aria-pressed", track.mute);
    head.append(el("strong", track.name), mode, level, mute, button("Remove", () => {
      tracks.splice(tracks.indexOf(track), 1);
      drawTracks();
    }));
    const waveEditor = el("div", "", "wave-editor");
    const canvas = el("canvas", "", "wave");
    canvas.width = 720;
    canvas.height = 48;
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
    function moveBoundary(key, value) {
      track[key] = key === "start"
        ? Math.max(0, Math.min(track.end - .04, value))
        : Math.min(track.buffer.duration, Math.max(track.start + .04, value));
      paint();
    }
    const fields = boundaries.map(key => {
      const label = el("label", key === "start" ? "Start (s) " : "End (s) ");
      const input = el("input");
      Object.assign(input, {type: "number", min: 0, max: track.buffer.duration, step: .01});
      input.onchange = () => {
        const value = input.valueAsNumber;
        if (Number.isFinite(value)) moveBoundary(key, value);
        else paint();
      };
      label.append(input);
      trim.append(label);
      return input;
    });
    const waveform = canvas.getContext("2d");
    const samples = track.buffer.getChannelData(0);
    const peaks = Array.from({length: canvas.width}, (_, x) => {
      const first = Math.floor(x * samples.length / canvas.width);
      const last = Math.floor((x + 1) * samples.length / canvas.width);
      let peak = 0;
      for (let i = first; i < last; i += Math.max(1, Math.floor((last - first) / 80))) {
        peak = Math.max(peak, Math.abs(samples[i]));
      }
      return peak;
    });
    function paint() {
      const [start, end] = [track.start, track.end].map(t => t * canvas.width / track.buffer.duration);
      waveform.clearRect(0, 0, canvas.width, canvas.height);
      waveform.fillStyle = "#405a44";
      waveform.fillRect(start, 0, end - start, canvas.height);
      for (let x = 0; x < peaks.length; x++) {
        waveform.fillStyle = x >= start && x <= end ? "#d4ef9b" : "#779083";
        const height = Math.max(1, peaks[x] * 43);
        waveform.fillRect(x, (48 - height) / 2, 1, height);
      }
      boundaries.forEach((key, index) => {
        fields[index].value = track[key].toFixed(2);
        handles[index].style.left = track[key] / track.buffer.duration * 100 + "%";
      });
    }
    handles.forEach((handle, index) => {
      const key = boundaries[index];
      handle.onpointerdown = event => {
        if (event.button !== 0) return;
        const {clientX, pointerId} = event;
        const time = track[key];
        const drag = new AbortController();
        const options = {signal: drag.signal};
        window.addEventListener("pointermove", move => {
          if (move.pointerId !== pointerId) return;
          const delta = (move.clientX - clientX) / waveEditor.clientWidth;
          moveBoundary(key, time + delta * track.buffer.duration);
        }, options);
        const finish = release => {
          if (release.pointerId === pointerId) drag.abort();
        };
        window.addEventListener("pointerup", finish, options);
        window.addEventListener("pointercancel", finish, options);
        window.addEventListener("blur", () => drag.abort(), options);
      };
      handle.onkeydown = event => {
        if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
        event.preventDefault();
        const step = event.shiftKey ? .1 : .01;
        moveBoundary(key, track[key] + (event.key === "ArrowLeft" ? -step : step));
      };
    });
    paint();
    const steps = el("div", "", "steps");
    steps.hidden = track.mode !== "step";
    track.steps.forEach((enabled, i) => {
      const pad = button(String(i + 1), () => {
        track.steps[i] = !track.steps[i];
        pad.setAttribute("aria-pressed", track.steps[i]);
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
  catalog = await api("/api/catalog");
  try { world = forest($("forest"), catalog.fragments, choose, addFragment, $("arrangement")); }
  catch (error) { $("forest").textContent = "3D view unavailable. Use the field library to play."; }
  const keyboard = el("select");
  keyboard.setAttribute("aria-label", "Forest fragments");
  options(keyboard, "Choose a fragment", []);
  keyboard.append(...catalog.fragments.map(fragment => new Option(fragment.name, fragment.id)));
  keyboard.onchange = () => { if (keyboard.value) choose(catalog.fragments.find(x => x.id === keyboard.value)); };
  $("forest").parentElement.append(keyboard);
  keyboard.className = "fragment-picker";
  $("add-selected").onclick = () => { if (selected) addFragment(selected); };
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
  $("play").onclick = async () => {
    const token = ++transport;
    if (!tracks.length) return status("Add a sound to start.");
    try {
      await engine.ready();
      if (token !== transport) return;
      engine.start(tracks, () => Math.min(220, Math.max(40, $("bpm").valueAsNumber || 100)));
      status("Playing");
    } catch (error) { report(error); }
  };
  $("stop").onclick = () => { ++transport; engine.stop(); status("Stopped"); };
  $("blender").onclick = async () => {
    $("blender").disabled = true;
    status("Sending arrangement…");
    try {
      const snapshot = tracks.map(({buffer, ...track}) => track);
      const result = await api("/api/blender", {method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify(snapshot)});
      status("Blender updated · " + result.tracks + " tracks");
    } catch (error) { report(error); }
    finally { $("blender").disabled = false; }
  };
  tab("audio");
} catch (error) { report(error); }

