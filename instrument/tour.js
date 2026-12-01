// Prepare a quiet, closed route through gaps once; playback only samples the curve.
export function createTourPath(THREE, fragments) {
  const obstacles = fragments.map(f => {
    const matrix = new THREE.Matrix4().compose(new THREE.Vector3(...f.position),
      new THREE.Quaternion().setFromEuler(new THREE.Euler(...f.rotation)), new THREE.Vector3(1, 1, 1)).invert();
    const bounds = f.visual_bounds || [[-1.3, -1, -.25], [1.3, 1, .25]];
    const low=bounds[0],high=bounds[1];
    // Leave clearance for the relief turning gently toward the viewer.
    const radius=Math.hypot(Math.max(Math.abs(low[0]),Math.abs(high[0])),
      Math.max(Math.abs(low[2]),Math.abs(high[2])));
    return {matrix,low,high,position:f.position,radius};
  });
  const point = new THREE.Vector3();
  const clear = (position, margin = .6) => !obstacles.some(o => {
    const vertical=position.y-o.position[1];
    return vertical>o.low[1]-margin-.15 && vertical<o.high[1]+margin+.15 &&
      Math.hypot(position.x-o.position[0],position.z-o.position[2])<o.radius+margin;
  });
  const count = 360;
  const outerRadius = Math.max(...fragments.map(f => Math.hypot(f.position[0], f.position[2])));
  const expanded = fragments.length > 150;
  const radiusCount = expanded ? Math.ceil((outerRadius + 2 - 1.5) / .2) + 1 : 120;
  const radii = Array.from({length:radiusCount}, (_, i) => 1.5+i*(expanded ? .2 : .16));
  const preferred = Array.from({length:count}, (_, i) => expanded ?
    7.5 + (outerRadius*.82 - 7.5) * (.5 - .5*Math.cos(i/count*Math.PI*4)) : 7.5);
  const positions = Array.from({length:count}, (_, i) => {
    const angle = i/count*Math.PI*2;
    return radii.map(r => new THREE.Vector3(Math.sin(angle)*r, 2.5+.12*Math.sin(angle*2), Math.cos(angle)*r));
  });
  const free = positions.map(row => row.map(p => clear(p)));
  let bestCost = Infinity, best;
  const starts = radii.map((r, i) => i).filter(i => free[0][i])
    .sort((a,b) => Math.abs(radii[a]-7.5)-Math.abs(radii[b]-7.5));
  for (const start of starts) {
    let cost = radii.map((r,i) => i === start ? 0 : Infinity);
    const parents = [new Int16Array(radii.length).fill(-1)];
    for (let i=1;i<count;i++) {
      const next = radii.map(() => Infinity), parent = new Int16Array(radii.length).fill(-1);
      for (let j=0;j<radii.length;j++) if (free[i][j]) {
        for (let k=Math.max(0,j-2);k<=Math.min(radii.length-1,j+2);k++) {
          const value = cost[k]+(j-k)**2*3+(radii[j]-preferred[i])**2*.015;
          if (value < next[j]) { next[j]=value; parent[j]=k; }
        }
      }
      parents.push(parent); cost=next;
    }
    for (let end=Math.max(0,start-1);end<=Math.min(radii.length-1,start+1);end++) {
      const total=cost[end]+(end-start)**2*3;
      if (total >= bestCost) continue;
      bestCost=total; best=new Array(count); let j=end;
      for (let i=count-1;i>=0;i--) { best[i]=positions[i][j].clone(); j=parents[i][j]; }
    }
  }
  if (!best) throw new Error('No clear tour route could be prepared for this forest.');
  // Round off radial changes without moving a control point into a facility.
  for (let pass=0;pass<20;pass++) {
    const next=best.map((p,i) => p.clone().multiplyScalar(.5)
      .addScaledVector(best[(i+count-1)%count],.25).addScaledVector(best[(i+1)%count],.25));
    best=next.map((p,i) => clear(p) ? p : best[i]);
  }
  const curve = new THREE.CatmullRomCurve3(best, true, 'centripetal');
  curve.arcLengthDivisions=2400;
  curve.updateArcLengths();
  // The larger planning margin leaves room for interpolation and subtle breathing.
  for (let i=0;i<1440;i++) if (!clear(curve.getPointAt(i/1440), .4)) {
    throw new Error('The prepared tour passes too close to a facility.');
  }
  return curve;
}
