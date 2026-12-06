// Conservative bounds include the full relief while facilities turn toward the camera.
export function forestBounds(THREE, fragments) {
  const box = new THREE.Box3();
  for (const item of fragments) {
    const [low, high] = item.visual_bounds || [[-1.3,-1,-.25],[1.3,1,.25]];
    const radius = Math.hypot(...low.map((v,i)=>Math.max(Math.abs(v),Math.abs(high[i]))));
    const center = new THREE.Vector3(...item.position);
    box.expandByPoint(center.clone().addScalar(radius));
    box.expandByPoint(center.clone().addScalar(-radius));
  }
  if (box.isEmpty()) box.set(new THREE.Vector3(-1,0,-1),new THREE.Vector3(1,4,1));
  return box.getBoundingSphere(new THREE.Sphere());
}

export function fitForestDistance(THREE, camera, viewport, bounds) {
  const half = THREE.MathUtils.degToRad(camera.fov / 2);
  const angle = Math.atan(Math.tan(half) * Math.min(viewport.fraction, camera.aspect));
  return bounds.radius / Math.sin(angle) * 1.08;
}

export function inwardTarget(THREE, tour, phase, center) {
  // Look into the clearing, slightly ahead, rather than steering with every bend.
  const ahead = tour.getPointAt((phase + .035) % 1);
  return center.clone().lerp(ahead, .18);
}

export function nearestTourPhase(tour, position) {
  let best=0, distance=Infinity;
  for(let i=0;i<720;i++) {
    const phase=i/720, next=tour.getPointAt(phase).distanceToSquared(position);
    if(next<distance) {distance=next;best=phase;}
  }
  return best;
}
