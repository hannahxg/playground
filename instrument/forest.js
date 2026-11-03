import * as THREE from "/three/three.module.js";

export function forest(host, fragments, onPick, onDrop, dropZone) {
  const renderer = new THREE.WebGLRenderer({antialias: true});
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  host.append(renderer.domElement);
  const canvas = renderer.domElement;
  const scene = new THREE.Scene();
  scene.background = new THREE.Color("#314b40");
  scene.fog = new THREE.FogExp2("#314b40", .046);
  const camera = new THREE.PerspectiveCamera(43, 1, .1, 80);
  const loader = new THREE.TextureLoader();
  const meshes = new Map();
  const ghosts = new Map();
  const ray = new THREE.Raycaster();
  const geometry = new THREE.PlaneGeometry(2.55, 2.07);
  let azimuth = 0, elevation = .10, distance = 14, drag, highlight = new Set();
  const target = new THREE.Vector3(0, 1.2, -1.2);
  const floor = new THREE.Mesh(new THREE.CircleGeometry(25, 48),
    new THREE.MeshBasicMaterial({color: "#23382d"}));
  floor.rotation.x = -Math.PI / 2;
  floor.position.y = -.75;
  scene.add(floor);
  const trees = new THREE.Group();
  for (let i = 0; i < 48; i++) {
    const trunk = new THREE.Mesh(new THREE.CylinderGeometry(.035, .10, 8, 5),
      new THREE.MeshBasicMaterial({color: i % 2 ? "#253d32" : "#405849"}));
    trunk.position.set(Math.sin(i * 37) * (8 + i % 10), 3.1, -6 + Math.cos(i * 19) * 12);
    trees.add(trunk);
  }
  scene.add(trees);

  fragments.forEach((fragment, i) => {
    const texture = loader.load(fragment.texture);
    texture.colorSpace = THREE.SRGBColorSpace;
    const material = new THREE.MeshBasicMaterial({map: texture, transparent: true, alphaTest: .08,
      side: THREE.DoubleSide, depthWrite: false});
    const mesh = new THREE.Mesh(geometry, material);
    mesh.position.set(((i % 8) - 3.5) * 1.92, .35 + Math.floor(i / 8) * 2.35 + Math.sin(i * 4) * .36,
      Math.cos(i * 2.17) * 1.4 - Math.floor(i / 8) * 3.4);
    mesh.rotation.y = Math.sin(i * 3) * .20;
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

  return {
    highlight(ids) { highlight = new Set(ids); },
    echo(id, continuous) {
      const original = meshes.get(id);
      if (!original) return;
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

