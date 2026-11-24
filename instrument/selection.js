// The server supplies the region and threshold; the same formula clips the fallback cloud.
export function insideSelection(x,y,region) {
  if(!region || region.limit===null) return true;
  const dx=x-region.center[0],dy=y-region.center[1],[a,b]=region.axis;
  const u=(dx*a+dy*b)/Math.max(.01,region.size[0]);
  const v=(-dx*b+dy*a)/Math.max(.01,region.size[1]);
  let metric;
  if(region.kind==='box') metric=Math.max(Math.abs(u),Math.abs(v));
  else {
    const theta=Math.atan2(v,u),radius=Math.hypot(u,v);
    if(region.kind==='arc') {
      const angle=theta-region.angle;
      metric=Math.max(Math.abs(Math.atan2(Math.sin(angle),Math.cos(angle)))/Math.PI,Math.abs(radius-.72)*.7);
    } else metric=radius*(1+.16*Math.sin(theta*3)+.09*Math.cos(theta*5));
  }
  return metric<=region.limit+1e-9;
}
