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
  const scene = new THREE.Scene();
  scene.background = new THREE.Color("#e7efe6");
  scene.fog = new THREE.FogExp2("#e7efe6", .033);
  const camera = new THREE.PerspectiveCamera(43, 1, .1, 80);
  const loader = new THREE.TextureLoader();
  const meshes = new Map();
  const ghosts = new Map();
  const ray = new THREE.Raycaster();
  const geometry = new THREE.PlaneGeometry(2.55, 2.07);
  let azimuth = .18, elevation = .21, distance = 16, drag, highlight = new Set();
  const target = new THREE.Vector3(0, 2, 0);

  fragments.forEach((fragment, i) => {
    const texture = loader.load(fragment.texture);
    texture.colorSpace = THREE.SRGBColorSpace;
    const material = new THREE.MeshBasicMaterial({map: texture, transparent: true, alphaTest: .08,
      side: THREE.DoubleSide, depthWrite: false});
    const mesh = new THREE.Mesh(geometry, material);
    const ring = i % 2;
    const angle = Math.floor(i / 2) * 2 * Math.PI / 5 + ring * .34;
    const radius = ring ? 5.7 : 3.2;
    const height = .65 + (i * 5 % 9) * .43 + ring * .42;
    mesh.position.set(Math.sin(angle) * radius, height, Math.cos(angle) * radius);
    mesh.rotation.y = angle + Math.sin(i * 2.4) * .82;
    mesh.rotation.x = Math.cos(i * 2) * .16;
    mesh.rotation.z = Math.sin(i * 5) * .12;
    mesh.userData.fragment = fragment;
    meshes.set(fragment.id, mesh);
    scene.add(mesh);
  });

  function intersect(event) {
    const rect = canvas.getBoundingClientRect();
    ray.setFromCamera(new THREE.Vector2((event.clientX - rect.left) * 2 / rect.width - 1,
      1 - (event.clientY - rect.top) * 2 / rect.height), camera);
    return ray.intersectObjects([...meshes.values()])[0]?.object.userData.fragment;
  }
  canvas.addEventListener("pointerdown", event => {
    if (event.button !== 0) return;
    drag = {id: event.pointerId, x: event.clientX, y: event.clientY, fragment: intersect(event), moved: false};
    event.preventDefault();
  });
  window.addEventListener("pointermove", event => {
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
    distance = THREE.MathUtils.clamp(distance + event.deltaY * .012, 5, 23);
  }, {passive: false});
  new ResizeObserver(() => {
    renderer.setSize(host.clientWidth, host.clientHeight, false);
    camera.aspect = host.clientWidth / host.clientHeight;
    camera.updateProjectionMatrix();
  }).observe(host);

  renderer.setAnimationLoop(() => {
    camera.position.set(Math.sin(azimuth) * distance, Math.sin(elevation) * distance,
      Math.cos(azimuth) * distance).add(target);
    camera.lookAt(target);
    const now = performance.now();
    if (!framePending && now - lastRequest > 95) {
      lastRequest = now;
      updateFrame(now);
    }
    for (const [id, mesh] of meshes) {
      mesh.material.color.set(highlight.size && !highlight.has(id) ? "#829589" : "#ffffff");
    }
    for (const [id, ghost] of ghosts) {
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
        }),
      });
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

