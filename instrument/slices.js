import * as THREE from "/three/three.module.js";
import {insideSelection} from '/selection.js';

export const lightEdition=document.documentElement.dataset.theme==='light';
export const forestBackground=lightEdition ? '#f7f7f4' : '#121619';

export function particleMaterial(opacity=.94) {
  const material=new THREE.PointsMaterial({size:.0244,vertexColors:true,transparent:true,
    opacity,depthWrite:opacity>.2});
  material.onBeforeCompile=shader=>{
    shader.fragmentShader=shader.fragmentShader.replace('#include <clipping_planes_fragment>',
      '#include <clipping_planes_fragment>\nfloat disc=length(gl_PointCoord*2.-1.); if(disc>1.) discard;')
      .replace('#include <opaque_fragment>',
        'diffuseColor.a*=1.-smoothstep(.68,1.,disc);\n#include <opaque_fragment>');
    if (lightEdition) {
      shader.fragmentShader = shader.fragmentShader.replace('#include <colorspace_fragment>', `
        #include <colorspace_fragment>
        // Match the light TD core in display color, before alpha blending.
        float brightness = dot(gl_FragColor.rgb, vec3(.2126, .7152, .0722));
        gl_FragColor.rgb *= 1. - .16 * smoothstep(.52, .94, brightness);
      `);
    }
  };
  return material;
}

// The browser fallback and picking use the same cropped points and poses as TD.
export function pointSlices(scene, fragments) {
  const sources = new Map(), objects = new Map();
  const byId = new Map(fragments.map(fragment => [fragment.id, fragment]));
  let generation = 0, error = "";
  async function source(id) {
    if (!sources.has(id)) sources.set(id, (async () => {
      const response = await fetch(byId.get(id).cloud);
      if (!response.ok) throw Error("Could not load facility points.");
      const data = new Float32Array(await response.arrayBuffer());
      if(!data.length || data.length%6 || !data.every(Number.isFinite))
        throw Error('Invalid point data for '+id+'.');
      let low = Infinity, high = -Infinity;
      for (let i = 0; i < data.length; i += 6) {
        low = Math.min(low, data[i]); high = Math.max(high, data[i]);
      }
      return {data, low, high};
    })());
    try { return await sources.get(id); }
    catch (failure) { sources.delete(id); throw failure; }
  }
  async function update(display) {
    const serial = ++generation;
    const pieces = display.editing ?
      {editing:display.editing, ...(display.reference ? {reference:display.reference} : {})} : display.cards || {};
    const failures=[];
    for (const [id, mesh] of objects) if (!pieces[id]) {
      scene.remove(mesh); mesh.geometry.dispose(); mesh.material.dispose(); objects.delete(id);
    }
    await Promise.all(Object.entries(pieces).map(async ([id, piece]) => {
      const signature = JSON.stringify(piece);
      if (objects.get(id)?.userData.signature === signature) return;
      try {
        const {data, low, high} = await source(piece.fragment);
        if (serial !== generation) return;
        const left = low + (high - low) * piece.crop[0], right = low + (high - low) * piece.crop[1];
        const positions = [], colors = [], m = piece.matrix, center = piece.center;
        for (let i = 0; i < data.length; i += 6) {
          if (piece.selection ? !insideSelection(data[i],data[i+1],piece.selection) : data[i] < left || data[i] > right) continue;
          const x = data[i] - center[0], y = data[i+1] - center[1], z = data[i+2] - center[2];
          positions.push(m[0]*x+m[1]*y+m[2]*z, m[3]*x+m[4]*y+m[5]*z, m[6]*x+m[7]*y+m[8]*z);
          colors.push(data[i+3], data[i+4], data[i+5]);
        }
        let mesh = objects.get(id);
        if (!mesh) {
          mesh = new THREE.Points(new THREE.BufferGeometry(), particleMaterial());
          objects.set(id, mesh); scene.add(mesh);
        }
        mesh.geometry.dispose();
        mesh.geometry = new THREE.BufferGeometry();
        mesh.geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
        mesh.geometry.setAttribute("color", new THREE.Float32BufferAttribute(colors, 3));
        mesh.visible = positions.length > 0;
        mesh.material.opacity = piece.opacity ?? .94;
        mesh.material.depthWrite = !piece.opacity;
        mesh.renderOrder = piece.opacity ? 0 : 1;
        mesh.position.set(...piece.position); mesh.scale.setScalar(piece.scale);
        mesh.userData = {fragment:byId.get(piece.fragment), signature, baseScale:piece.scale,
          reference:Boolean(piece.opacity), pointCount:positions.length/3};
      } catch (failure) { failures.push({id,fragment:piece.fragment,message:failure.message}); }
    }));
    if(serial!==generation)return {cancelled:true,complete:false};
    const required=Object.entries(pieces).filter(([,piece])=>!piece.opacity && piece.point_count!==0);
    for(const [id,piece] of required)if(!objects.get(id)?.visible || !objects.get(id)?.userData.pointCount) {
      if(!failures.some(f=>f.id===id))failures.push({id,fragment:piece.fragment,message:'No visible facility points.'});
    }
    const loaded=required.filter(([id])=>objects.get(id)?.visible && objects.get(id)?.userData.pointCount>0).length;
    const points=required.reduce((n,[id])=>n+(objects.get(id)?.userData.pointCount||0),0);
    error=failures.map(f=>f.fragment+': '+f.message).join('; ');
    return {cancelled:false,complete:!failures.length,expected:required.length,loaded,points,failures};
  }
  return {
    objects, update, source,
    get error() { return error; },
    echo(id, continuous, gain) {
      const mesh = objects.get(id);
      if (mesh) mesh.userData.hit = {at:performance.now(), gain, continuous};
    },
    animate(now) {
      for (const mesh of objects.values()) {
        const hit = mesh.userData.hit;
        const age = hit ? (now-hit.at)/900 : 1;
        const pulse = age < 1 ? Math.sin(Math.PI*age)*hit.gain : 0;
        mesh.scale.setScalar(mesh.userData.baseScale*(1+pulse*.025));
        mesh.rotation.z = pulse*.025;
      }
    },
  };
}
