// Prepare a quiet, closed route through gaps once; playback only samples the curve.
export function createTourPath(THREE, fragments, {inward=false}={}) {
  if(inward)return createInwardTour(THREE,fragments);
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

function createInwardTour(THREE,fragments) {
  const outer=Math.max(...fragments.map(f=>Math.hypot(f.position[0],f.position[2])));
  const center=(Math.min(...fragments.map(f=>f.position[1]))+Math.max(...fragments.map(f=>f.position[1])))/2;
  const obstacles=fragments.map(f=>{
    const [low,high]=f.visual_bounds || [[-1.3,-1,-.25],[1.3,1,.25]];
    return {x:f.position[0],z:f.position[2],low:f.position[1]+low[1],high:f.position[1]+high[1],
      radius:Math.hypot(Math.max(Math.abs(low[0]),Math.abs(high[0])),Math.max(Math.abs(low[2]),Math.abs(high[2])))};
  });
  const clear=(p,margin=.6)=>!obstacles.some(o=>p.y>o.low-margin && p.y<o.high+margin &&
    (p.x-o.x)**2+(p.z-o.z)**2<(o.radius+margin)**2);
  const count=240, step=.6;
  const radii=Array.from({length:Math.ceil((outer+3)/step)},(_,i)=>1.5+i*step);
  const heights=Array.from({length:15},(_,i)=>center+(i-7)*step);
  const width=heights.length, size=radii.length*width;
  const preferred=i=>({r:outer*(.58+.22*Math.cos(i/count*Math.PI*4)),y:center+.7*Math.sin(i/count*Math.PI*2)});
  const positions=Array.from({length:count},(_,i)=>radii.flatMap(r=>heights.map(y=>
    new THREE.Vector3(Math.sin(i/count*Math.PI*2)*r,y,Math.cos(i/count*Math.PI*2)*r))));
  const free=positions.map(row=>row.map(p=>clear(p)));
  const neighbors=Array.from({length:size},(_,j)=>{
    const r=Math.floor(j/width),h=j%width, values=[];
    for(let dr=-1;dr<=1;dr++)for(let dh=-1;dh<=1;dh++)
      if(r+dr>=0 && r+dr<radii.length && h+dh>=0 && h+dh<width)
        values.push([(r+dr)*width+h+dh,(dr*dr+dh*dh)*1.4]);
    return values;
  });
  const localCost=(i,j)=>{
    const goal=preferred(i);
    return (radii[Math.floor(j/width)]-goal.r)**2*.08+(heights[j%width]-goal.y)**2*.12;
  };
  const starts=Array.from({length:size},(_,j)=>j).filter(j=>free[0][j])
    .sort((a,b)=>localCost(0,a)-localCost(0,b)).slice(0,8);
  let bestCost=Infinity,best;
  for(const start of starts) {
    let cost=new Float64Array(size).fill(Infinity);cost[start]=0;
    const parents=[];
    for(let i=1;i<count;i++) {
      const next=new Float64Array(size).fill(Infinity),parent=new Int16Array(size).fill(-1);
      for(let j=0;j<size;j++)if(free[i][j]) {
        for(const [k,penalty] of neighbors[j])if(cost[k]+penalty<next[j]) {
          next[j]=cost[k]+penalty;parent[j]=k;
        }
        next[j]+=localCost(i,j);
      }
      parents[i]=parent;cost=next;
    }
    for(const [end,penalty] of neighbors[start])if(cost[end]+penalty<bestCost) {
      bestCost=cost[end]+penalty;best=new Array(count);let j=end;
      for(let i=count-1;i>=0;i--) {best[i]=positions[i][j].clone();if(i)j=parents[i][j];}
    }
  }
  if(!best)throw new Error('No clear spiral tour could be prepared for this forest.');
  for(let pass=0;pass<18;pass++) {
    const next=best.map((p,i)=>p.clone().multiplyScalar(.5)
      .addScaledVector(best[(i+count-1)%count],.25).addScaledVector(best[(i+1)%count],.25));
    best=next.map((p,i)=>clear(p) ? p : best[i]);
  }
  const curve=new THREE.CatmullRomCurve3(best,true,'centripetal');
  curve.arcLengthDivisions=2400;curve.updateArcLengths();
  for(let i=0;i<1440;i++)if(!clear(curve.getPointAt(i/1440),.4))
    throw new Error('The spiral tour passes too close to a facility.');
  return curve;
}
