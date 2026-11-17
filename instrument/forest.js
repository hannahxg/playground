import * as THREE from "/three/three.module.js";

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
  const hits = new Map();
  const loops = new Map();
  let framePending = false;
  let lastRequest = 0;
  let preview = null, display = {performing:false, cards:{}}, browseView;
  const scene = new THREE.Scene();
  scene.background = new THREE.Color("#f6f5f1");
  const camera = new THREE.PerspectiveCamera(43, 1, .1, 80);
  const loader = new THREE.TextureLoader();
  const meshes = new Map();
  const ghosts = new Map();
  const ray = new THREE.Raycaster();
  const geometry = new THREE.PlaneGeometry(2.55, 2.07);
  let azimuth = .18, elevation = .21, distance = 13.5, cameraDistance = 13.5, drag, highlight = new Set();
  let lastMotion = 0;
  let previousFrame = performance.now();
  const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
  const target = new THREE.Vector3(0, 2, 0);

  fragments.forEach(fragment => {
    const texture = loader.load(fragment.texture, loaded => {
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
    const rect = canvas.getBoundingClientRect();
    ray.setFromCamera(new THREE.Vector2((event.clientX - rect.left) * 2 / rect.width - 1,
      1 - (event.clientY - rect.top) * 2 / rect.height), camera);
    for (const hit of ray.intersectObjects([...meshes.values()].filter(mesh => mesh.visible))) {
      const {fragment, pickMask} = hit.object.userData;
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
      azimuth -= dx * .006;
      elevation = THREE.MathUtils.clamp(elevation + dy * .006, -.14, 1);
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
    drag = null;
    dropZone.classList.remove("drop");
  }
  window.addEventListener("pointerup", release);
  window.addEventListener("pointercancel", release);
  canvas.addEventListener("wheel", event => {
    event.preventDefault();
    lastMotion = performance.now();
    distance = THREE.MathUtils.clamp(distance + event.deltaY * .012, 5, 23);
  }, {passive: false});
  new ResizeObserver(() => {
    renderer.setSize(host.clientWidth, host.clientHeight, false);
    camera.aspect = host.clientWidth / host.clientHeight;
    camera.updateProjectionMatrix();
  }).observe(host);

  renderer.setAnimationLoop(() => {
    const now = performance.now();
    if (!display.performing && !drag && !reducedMotion.matches && now - lastMotion > 1600) {
      azimuth += Math.min(50, now - previousFrame) * .000065;
    }
    previousFrame = now;
    cameraDistance += (distance - cameraDistance) * .08;
    camera.position.set(Math.sin(azimuth) * cameraDistance, Math.sin(elevation) * cameraDistance,
      Math.cos(azimuth) * cameraDistance).add(target);
    camera.lookAt(target);
    if (!framePending && now - lastRequest > 95) {
      lastRequest = now;
      updateFrame(now);
    }
    for (const [id, mesh] of meshes) {
      const fragment = mesh.userData.fragment;
      const stage = display.cards[id];
      mesh.visible = !display.performing || Boolean(stage);
      const goal = stage || {position:fragment.position, rotation:fragment.rotation, scale:1};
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
    for (const [id, ghost] of ghosts) {
      ghost.visible = meshes.get(id)?.visible;
      ghost.material.opacity *= .978;
      if (ghost.material.opacity < .006) {
        scene.remove(ghost);
        ghost.material.dispose();
        ghosts.delete(id);
      }
    }
    renderer.render(scene, camera);
  });

  async function updateFrame(now) {
    framePending = true;
    for (const [id, value] of hits) if (now - value.at > 900) hits.delete(id);
    for (const [id, value] of loops) if (now - value.at > 90) loops.delete(id);
    try {
      const response = await fetch("/api/td-frame", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({
          camera: camera.position.toArray(), aspect: camera.aspect,
          hits: Object.fromEntries([...hits].map(([id, value]) => [id, [(now - value.at) / 1000, value.gain]])),
          loops: Object.fromEntries([...loops].map(([id, value]) => [id, value.gain])),
          preview: preview && now < preview.until ? {fragment:preview.fragment,
            age:(now-preview.at)/1000, duration:(preview.until-preview.at)/1000} : null,
        }),
      });
      const next = response.headers.get("X-Playground-Scene");
      if (next) {
        const value = JSON.parse(next);
        if (value.performing !== display.performing) {
          if (value.performing) {
            browseView = {distance, azimuth, elevation};
            distance = value.distance; azimuth = 0; elevation = .08;
          } else if (browseView) ({distance, azimuth, elevation} = browseView);
        } else if (value.performing && Object.keys(value.cards).join() !== Object.keys(display.cards).join()) {
          distance = value.distance;
        }
        display = value;
        host.dataset.performing = String(display.performing);
        host.dataset.facilities = String(display.performing ? Object.keys(display.cards).length : fragments.length);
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
    preview(id, duration) {
      preview = id ? {fragment:id, at:performance.now(), until:performance.now() + duration * 1000} : null;
    },
    highlight(ids) { highlight = new Set(ids); },
    echo(id, continuous, gain) {
      const original = meshes.get(id);
      if (!original) return;
      (continuous ? loops : hits).set(id, {at: performance.now(), gain});
      let ghost = ghosts.get(id);
      if (!ghost) {
        ghost = original.clone();
        ghost.material = original.material.clone();
        ghost.material.alphaTest = .008;
        ghost.material.opacity = 0;
        ghost.position.x += continuous ? .6 : .28;
        ghost.position.y += .17;
        ghost.position.z -= continuous ? 1.15 : .14;
        scene.add(ghost);
        ghosts.set(id, ghost);
      }
      ghost.material.opacity = continuous ? Math.min(.38, ghost.material.opacity + .018) : .72;
    }
  };
}

