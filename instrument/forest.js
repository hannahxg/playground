import * as THREE from "/three/three.module.js";
import {pointSlices} from "/slices.js";
import {createTourPath} from "/tour.js";

export function forest(host, fragments, onPick, onDrop, dropZone) {
  const renderer = new THREE.WebGLRenderer({antialias: true});
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  host.append(renderer.domElement);
  const canvas = renderer.domElement;
  const live = document.createElement("img");
  live.className = "td-forest-frame";
  live.alt = "";
  live.hidden = true;
  host.append(live);
  let framePending = false;
  let lastRequest = 0;
  let preview = null, edit = null, viewIntent = 'explore', epoch = 0;
  let display = {mode:'explore', performing:false, cards:{}};
  const byId = new Map(fragments.map(fragment => [fragment.id, fragment]));
  const audioFocus = document.createElement('div');
  audioFocus.className = 'audio-focus'; audioFocus.hidden = true; host.append(audioFocus);
  const scene = new THREE.Scene();
  const slices = pointSlices(scene, fragments);
  scene.background = new THREE.Color("#f6f5f1");
  const camera = new THREE.PerspectiveCamera(43, 1, .1, 80);
  const loader = new THREE.TextureLoader();
  const meshes = new Map();
  const ray = new THREE.Raycaster();
  ray.params.Points.threshold = .035;
  const geometry = new THREE.PlaneGeometry(2.55, 2.07);
  let azimuth = .18, elevation = .21, distance = 15, cameraDistance = 15, drag, highlight = new Set();
  let lastMotion = 0;
  let previousFrame = performance.now();
  const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
  const target = new THREE.Vector3(0, 2, 0);
  const tour = createTourPath(THREE, fragments);
  let tourPhase = 0, tourEnabled = !reducedMotion.matches, lookYaw = 0, lookPitch = 0, dolly = 0;
  const tourButton = document.createElement('button');
  tourButton.className = 'tour-control';
  function tourLabel() {
    tourButton.textContent = tourEnabled ? 'Pause tour' : 'Resume tour';
    tourButton.setAttribute('aria-pressed', String(!tourEnabled));
  }
  tourLabel(); host.append(tourButton);
  tourButton.addEventListener('click', () => { tourEnabled = !tourEnabled; lastMotion = performance.now(); tourLabel(); });
  reducedMotion.addEventListener('change', () => {
    if (reducedMotion.matches) { tourEnabled = false; tourLabel(); }
  });
  camera.position.copy(tour.getPointAt(0));
  target.copy(camera.position).addScaledVector(tour.getTangentAt(0), 3);
  camera.lookAt(target);
  // Pause for deliberate interaction anywhere in the instrument, not just the canvas.
  window.addEventListener('pointerdown', () => { lastMotion = performance.now(); });
  window.addEventListener('keydown', () => { lastMotion = performance.now(); });

  fragments.forEach(fragment => {
    const texture = loader.load(fragment.thumbnail || fragment.texture, loaded => {
      const mask = document.createElement("canvas");
      mask.width = 128;
      mask.height = 104;
      const pixels = mask.getContext("2d", {willReadFrequently: true});
      pixels.drawImage(loaded.image, 0, 0, mask.width, mask.height);
      mesh.userData.pickMask = pixels.getImageData(0, 0, mask.width, mask.height);
    });
    texture.colorSpace = THREE.SRGBColorSpace;
    const material = new THREE.MeshBasicMaterial({map: texture, transparent: true, alphaTest: .08,
      side: THREE.DoubleSide, depthWrite: false});
    const mesh = new THREE.Mesh(geometry, material);
    mesh.position.set(...fragment.position);
    mesh.rotation.set(...fragment.rotation);
    mesh.userData.fragment = fragment;
    meshes.set(fragment.id, mesh);
    scene.add(mesh);
  });

  function intersect(event) {
    if (display.mode !== 'explore') return;
    const rect = canvas.getBoundingClientRect();
    ray.setFromCamera(new THREE.Vector2((event.clientX - rect.left) * 2 / rect.width - 1,
      1 - (event.clientY - rect.top) * 2 / rect.height), camera);
    for (const hit of ray.intersectObjects([...meshes.values(), ...slices.objects.values()].filter(mesh => mesh.visible))) {
      const {fragment, pickMask} = hit.object.userData;
      if (hit.object.isPoints) return fragment;
      if (!pickMask) continue;
      const {width, height, data} = pickMask;
      const x = Math.floor(hit.uv.x * width);
      const y = Math.floor((1 - hit.uv.y) * height);
      for (let row = Math.max(0, y - 3); row <= Math.min(height - 1, y + 3); row++) {
        for (let col = Math.max(0, x - 3); col <= Math.min(width - 1, x + 3); col++) {
          if (data[(row * width + col) * 4 + 3] > 64) return fragment;
        }
      }
    }
  }
  canvas.addEventListener("pointerdown", event => {
    if (event.button !== 0) return;
    lastMotion = performance.now();
    drag = {id: event.pointerId, x: event.clientX, y: event.clientY, fragment: intersect(event), moved: false};
    event.preventDefault();
  });
  window.addEventListener("pointermove", event => {
    if (drag || event.target === canvas) lastMotion = performance.now();
    if (!drag) {
      if (event.target === canvas) canvas.style.cursor = intersect(event) ? "grab" : "move";
      return;
    }
    const dx = event.clientX - drag.x, dy = event.clientY - drag.y;
    if (Math.hypot(dx, dy) > 5) drag.moved = true;
    if (!drag.moved) return;
    if (drag.fragment) {
      if (!drag.label) {
        drag.label = document.createElement("span");
        drag.label.className = "drag-label";
        drag.label.textContent = drag.fragment.name;
        document.body.append(drag.label);
      }
      drag.label.style.left = event.clientX + 12 + "px";
      drag.label.style.top = event.clientY + 12 + "px";
      dropZone.classList.toggle("drop", overDrop(event));
    } else {
      if (display.mode === 'explore') {
        lookYaw -= dx * .004;
        lookPitch = THREE.MathUtils.clamp(lookPitch + dy * .004, -.65, .65);
      } else {
        azimuth -= dx * .006;
        elevation = THREE.MathUtils.clamp(elevation + dy * .006, -.14, 1);
      }
      drag.x = event.clientX;
      drag.y = event.clientY;
    }
  });
  function overDrop(event) {
    return dropZone.contains(document.elementFromPoint(event.clientX, event.clientY));
  }
  function release(event) {
    if (!drag || drag.id !== event.pointerId) return;
    if (event.type === "pointerup" && drag.fragment) {
      if (!drag.moved) onPick(drag.fragment);
      else if (overDrop(event)) onDrop(drag.fragment);
    }
    drag.label?.remove();
    lastMotion = performance.now();
    drag = null;
    dropZone.classList.remove("drop");
  }
  window.addEventListener("pointerup", release);
  window.addEventListener("pointercancel", release);
  window.addEventListener('blur', () => {
    drag?.label?.remove(); drag = null; dropZone.classList.remove('drop');
    lastMotion = performance.now();
  });
  canvas.addEventListener("wheel", event => {
    event.preventDefault();
    lastMotion = performance.now();
    if (display.mode === 'explore') dolly = THREE.MathUtils.clamp(dolly-event.deltaY*.003, -1.2, 1.2);
    else distance = THREE.MathUtils.clamp(distance + event.deltaY * .012, 2, 23);
  }, {passive: false});
  new ResizeObserver(() => {
    renderer.setSize(host.clientWidth, host.clientHeight, false);
    camera.aspect = THREE.MathUtils.clamp(host.clientWidth / host.clientHeight, .6, 4);
    camera.updateProjectionMatrix();
  }).observe(host);

  renderer.setAnimationLoop(() => {
    const now = performance.now();
    const elapsed = Math.min(100, now - previousFrame) / 1000;
    previousFrame = now;
    const settle = 1-Math.exp(-elapsed*3);
    if (display.mode === 'explore') {
      const moving = tourEnabled && !document.hidden && !drag && now-lastMotion > 5000 &&
        !(preview && now < preview.until+5000);
      if (moving) {
        tourPhase = (tourPhase+elapsed/80)%1;
        lookYaw *= 1-settle; lookPitch *= 1-settle; dolly *= 1-settle;
      }
      const heading = tour.getTangentAt(tourPhase);
      const position = tour.getPointAt(tourPhase).addScaledVector(heading,dolly);
      const direction = heading.clone().applyAxisAngle(new THREE.Vector3(0,1,0),lookYaw);
      direction.y = Math.sin(lookPitch); direction.normalize();
      const looking = position.clone().addScaledVector(direction,3);
      camera.position.lerp(position,settle); target.lerp(looking,settle);
      host.dataset.tour = moving ? 'moving' : tourEnabled ? 'waiting' : 'paused';
      host.dataset.tourPhase = tourPhase.toFixed(6);
    } else {
      if (display.mode === 'perform' && !drag && !reducedMotion.matches && now-lastMotion > 1600)
        azimuth += elapsed*.025;
      cameraDistance += (distance-cameraDistance)*(1-Math.exp(-elapsed*8));
      const center = new THREE.Vector3(0,2,0);
      const position = new THREE.Vector3(Math.sin(azimuth)*cameraDistance, Math.sin(elevation)*cameraDistance,
        Math.cos(azimuth)*cameraDistance).add(center);
      camera.position.lerp(position,settle); target.lerp(center,settle);
      host.dataset.tour = 'inactive';
    }
    camera.lookAt(target);
    if (!document.hidden && !framePending && now - lastRequest > 95) {
      lastRequest = now;
      updateFrame(now);
    }
    for (const [id, mesh] of meshes) {
      const fragment = mesh.userData.fragment;
      mesh.visible = display.mode === 'explore';
      const goal = {position:fragment.position, rotation:fragment.rotation, scale:1};
      mesh.position.lerp(new THREE.Vector3(...goal.position), .12);
      mesh.rotation.x += (goal.rotation[0] - mesh.rotation.x) * .12;
      mesh.rotation.y += (goal.rotation[1] - mesh.rotation.y) * .12;
      mesh.rotation.z += (goal.rotation[2] - mesh.rotation.z) * .12;
      const listening = preview?.fragment === id && now < preview.until;
      const pulse = listening ? .014 * Math.sin(now * .009) : 0;
      const scale = goal.scale * (1 + pulse);
      mesh.scale.lerp(new THREE.Vector3(scale, scale, scale), .12);
      mesh.material.color.set(highlight.size && !highlight.has(id) ? "#829589" : "#ffffff");
    }
    slices.animate(now);
    host.dataset.pointError = slices.error;
    host.dataset.slicePoints = String([...slices.objects.values()].filter(mesh=>!mesh.userData.reference)
      .reduce((n, mesh) => n + mesh.userData.pointCount, 0));
    if (live.hidden) renderer.render(scene, camera);
    else { scene.updateMatrixWorld(); camera.updateMatrixWorld(); }
  });

  function applyDisplay(value) {
    const previous = display.mode, next = value.mode;
    if (previous !== 'explore' && next === 'explore') lastMotion = performance.now();
    if (next !== 'explore' && (next !== previous || value.editing?.fragment !== display.editing?.fragment)) {
      distance = value.distance; azimuth = 0; elevation = .04;
    } else if (next === 'perform' && Object.keys(value.cards).join() !== Object.keys(display.cards).join()) {
      distance = value.distance;
    }
    display = value;
    tourButton.hidden = next !== 'explore';
    slices.update(display);
    host.dataset.mode = next;
    host.dataset.performing = String(next === 'perform');
    host.dataset.editingTrack = value.editing?.track || value.audio_only?.id || '';
    host.dataset.facilities = String(next === 'perform' ? Object.keys(value.cards).length :
      next === 'edit' ? (value.editing ? 1 : 0) : fragments.length);
    audioFocus.hidden = !value.audio_only;
    audioFocus.textContent = value.audio_only ? 'Audio-only sample · '+value.audio_only.title : '';
    host.parentElement.querySelector('.forest-caption p').textContent = next === 'perform'
      ? 'Your assembled playground · Drag empty space to orbit · Scroll to move closer'
      : next === 'edit' ? 'Editing · '+(value.editing?.name || value.audio_only?.title || 'Audio sample')+
        ' · Release the handle to return to the forest'
      : 'Drift through the forest · Click to listen · Drag empty space to look around';
  }

  async function updateFrame(now) {
    framePending = true;
    const requestEpoch = epoch;
    try {
      const response = await fetch("/api/td-frame", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({
          camera: camera.position.toArray(), target:target.toArray(), aspect: camera.aspect,
          preview: preview && now < preview.until ? {fragment:preview.fragment,
            age:(now-preview.at)/1000, duration:(preview.until-preview.at)/1000} : null,
          edit, view:viewIntent,
        }),
      });
      const next = response.headers.get("X-Playground-Scene");
      if (requestEpoch !== epoch) return;
      if (next) {
        const value = JSON.parse(next);
        applyDisplay(value);
      }
      if (response.status !== 200) throw new Error("TouchDesigner is offline");
      const previous = live.src;
      live.src = URL.createObjectURL(await response.blob());
      if (previous) URL.revokeObjectURL(previous);
      live.hidden = false;
      host.dataset.renderer = "touchdesigner";
    } catch {
      live.hidden = true;
      host.dataset.renderer = "browser";
    } finally {
      framePending = false;
    }
  }

  return {
    edit(track) {
      const entering = (track?.id || null) !== (edit?.id || null);
      if (entering) epoch++;
      edit = track ? {id:track.id, fragment:track.fragment, sound:track.sound,
        start:track.start, end:track.end} : null;
      viewIntent = track ? 'edit' : 'explore';
      if (!track) applyDisplay({mode:'explore',performing:false,cards:{},distance:15});
      else if (entering) {
        const fragment = byId.get(track.fragment);
        let piece = null;
        if (fragment) piece = {fragment:fragment.id, track:track.id, name:fragment.name,
          crop:[track.start/track.buffer.duration,track.end/track.buffer.duration],
          center:fragment.visual_center,position:[0,2,0],rotation:[0,0,0],
          matrix:[1,0,0,0,1,0,0,0,1],scale:fragment.visual_fit*1.3,point_count:fragment.point_count};
        applyDisplay({mode:'edit',performing:false,cards:{},editing:piece,
          audio_only:fragment ? null : {id:track.id,title:track.name},distance:4.5});
      }
    },
    perform() { edit = null; viewIntent = 'perform'; epoch++; },
    preview(id, duration) {
      if (edit) this.edit(null);
      lastMotion = performance.now();
      preview = duration > 0 ? {fragment:id, at:performance.now(), until:performance.now() + duration * 1000} : null;
    },
    highlight(ids) { highlight = new Set(ids); },
    echo(id, continuous, gain) {
      slices.echo(id, continuous, gain);
    }
  };
}

