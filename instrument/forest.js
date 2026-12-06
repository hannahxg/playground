import * as THREE from "/three/three.module.js";
import {pointSlices,particleMaterial,forestBackground,lightEdition} from "/slices.js";
import {createTourPath} from "/tour.js";
import {watchViewport,applyViewport} from '/viewport.js';
import {forestBounds,fitForestDistance,inwardTarget,nearestTourPhase} from '/forest_camera.js';

export function forest(host, fragments, onPick, onDrop, dropZone, catalog, onBack=()=>{}, navigation={}) {
  const modern = !lightEdition;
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
  let hovered = null, pinned = null, pointer = null, cardInside = false, lastHover = 0, lastPointerMove = -Infinity;
  const card = document.createElement('article');
  card.className = 'facility-card'; card.hidden = true; card.setAttribute('aria-label','Facility information');
  const photo = document.createElement('img'), heading = document.createElement('h3');
  const soundInfo = document.createElement('p'), credits = document.createElement('p');
  credits.className='card-credits';
  card.append(photo,heading,soundInfo,credits); host.append(card);
  const cleanTitle = (text, fallback) => {
    const value = String(text||'').replace(/^File:/i,'').replace(/\.(jpg|jpeg|png|webp|mp3|wav|aiff?|flac|ogg)$/i,'')
      .replace(/_/g,' ').replace(/\s*\(\d+\)\s*$/,'').replace(/\s+/g,' ').trim();
    return !value || /^playground\s*\d+$/i.test(value) ? fallback : value;
  };
  function describe(fragment) {
    if (!fragment || card.dataset.fragment === fragment.id) return;
    const image = catalog.images[fragment.image], sound = catalog.audio[fragment.sound];
    card.dataset.fragment=fragment.id;
    const sourceTitle=cleanTitle(image.title,fragment.name).replace(/\s+\d{1,3}$/,'');
    const title=/play|park|swing|slide|climb|seesaw|roundabout|merry|teeter/i.test(sourceTitle)
      ? sourceTitle : fragment.name;
    photo.src=image.url; photo.alt=title;
    heading.textContent=title;
    soundInfo.textContent='Associated sound · '+cleanTitle(sound.title,'Field recording')+
      ' · '+sound.duration.toFixed(1)+' s · '+sound.group;
    credits.replaceChildren();
    for (const [label,item] of [['Photo',image],['Sound',sound]]) {
      const line=document.createElement('span');
      line.textContent=label+' · '+item.creator+' · ';
      if (/^https?:\/\//i.test(item.source_url)) {
        const link=document.createElement('a'); link.textContent=item.license;
        link.href=item.source_url; link.target='_blank'; link.rel='noopener noreferrer'; line.append(link);
      } else line.append(item.license);
      credits.append(line,document.createElement('br'));
    }
  }
  function placeCard() {
    const fragment=hovered || (cardInside ? byId.get(card.dataset.fragment) : null) || pinned;
    if (!fragment || display.mode !== 'explore' || drag?.moved) { card.hidden=true; return; }
    describe(fragment);
    const mesh=meshes.get(fragment.id);
    const position=mesh.localToWorld(new THREE.Vector3(...fragment.visual_center)).project(camera);
    if (position.z < -1 || position.z > 1 || Math.abs(position.x)>1.05 || Math.abs(position.y)>1.05) {
      card.hidden=true; return;
    }
    card.hidden=false;
    card.style.maxHeight=Math.max(100,host.clientHeight-24)+'px';
    const x=(position.x+1)*host.clientWidth/2, y=(1-position.y)*host.clientHeight/2;
    let near=x,far=x;
    if (focus?.fragment.id===fragment.id) {
      const [low,high]=fragment.visual_bounds;
      const projected=[];
      for(const px of [low[0],high[0]]) for(const py of [low[1],high[1]]) for(const pz of [low[2],high[2]]) {
        const corner=mesh.localToWorld(new THREE.Vector3(px,py,pz)).project(camera);
        if(corner.z>-1&&corner.z<1) projected.push((corner.x+1)*host.clientWidth/2);
      }
      if(projected.length) {near=Math.min(...projected);far=Math.max(...projected);}
    }
    const left=far+22+card.offsetWidth<host.clientWidth-12 ? far+22 : near-card.offsetWidth-22;
    card.style.left=Math.max(12,Math.min(host.clientWidth-card.offsetWidth-12,left))+'px';
    card.style.top=Math.max(12,Math.min(host.clientHeight-card.offsetHeight-12,y-card.offsetHeight/2))+'px';
  }
  card.addEventListener('pointerenter',()=>{cardInside=true; lastMotion=performance.now();});
  card.addEventListener('pointerleave',()=>{cardInside=false; hovered=null; lastMotion=performance.now();});
  const audioFocus = document.createElement('div');
  audioFocus.className = 'audio-focus'; audioFocus.hidden = true; host.append(audioFocus);
  const scene = new THREE.Scene();
  const slices = pointSlices(scene, fragments);
  scene.background = new THREE.Color(forestBackground);
  const camera = new THREE.PerspectiveCamera(43, 1, .1, 80);
  let viewport={fraction:1,shift:0};
  const loader = new THREE.TextureLoader();
  const meshes = new Map();
  const sourcePoints=new Map();
  const poses={};
  const ray = new THREE.Raycaster();
  ray.params.Points.threshold = .035;
  const geometry = new THREE.PlaneGeometry(2.55, 2.07);
  let azimuth = .18, elevation = .21, distance = 15, cameraDistance = 15, drag, highlight = new Set();
  let lastMotion = -Infinity, lastCameraInput = -Infinity, resumedAt = -Infinity, gameActive = false;
  const travelOffset = new THREE.Vector3(), panOffset = new THREE.Vector3();
  let focus = null;
  let previousFrame = performance.now();
  const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
  const target = new THREE.Vector3(0, 2, 0);
  const bounds=forestBounds(THREE,fragments);
  const tour = createTourPath(THREE, fragments, {inward:modern});
  let manualOrbit=null, joining=null;
  const overviewDistance=()=>fitForestDistance(THREE,camera,viewport,bounds);
  const tourTarget=phase=>inwardTarget(THREE,tour,phase,bounds.center);
  let tourPhase = 0, tourEnabled = !reducedMotion.matches, lookYaw = 0, lookPitch = 0;
  const tourButton = document.createElement('button');
  tourButton.className = 'tour-control';
  const navigationBar=document.createElement('nav');
  navigationBar.className='forest-navigation'; navigationBar.setAttribute('aria-label','Scene navigation');
  const collageButton=document.createElement('button');
  collageButton.className='collage-control';collageButton.textContent='Go to Collage';
  collageButton.addEventListener('click',()=>navigation.onCollage?.());
  if(modern) {navigationBar.append(tourButton,collageButton);host.append(navigationBar);}
  function tourState(now=performance.now()) {
    if(gameActive || display.mode!=='explore')return 'inactive';
    if(!tourEnabled)return 'paused';
    if(focus)return 'focus';
    if(document.hidden)return 'hidden';
    if(modern && joining)return 'joining';
    if(drag)return 'drag';
    if(hovered || cardInside)return 'hover';
    if(preview && preview.at>resumedAt && now<preview.until+350)return 'audition';
    if(now-lastMotion<900 && resumedAt<lastMotion)return 'interaction';
    return 'moving';
  }
  function tourLabel() {
    const state=tourState();
    if(modern) {
      const other=viewIntent==='edit'||viewIntent==='collage';
      const label=other ? 'Return to Forest' : focus || !tourEnabled ? 'Resume Tour' : 'Pause Tour';
      if(tourButton.textContent!==label)tourButton.textContent=label;
      tourButton.setAttribute('aria-pressed',String(!other && !focus && !tourEnabled));
      tourButton.title=state==='hover' ? 'Tour temporarily paused while inspecting a facility.' : label;
      collageButton.hidden=viewIntent==='collage';
      collageButton.disabled=!navigation.hasCollage?.();
      collageButton.title=collageButton.disabled ? 'Add a playground facility to view a collage.' : 'View the collage without changing music playback.';
      navigationBar.hidden=gameActive;
      return;
    }
    const label=display.mode==='edit' ? 'Back to Forest' : focus ? 'Return to forest' : state==='moving' ? 'Pause tour' : 'Resume tour';
    if(tourButton.textContent!==label)tourButton.textContent=label;
    const pressed=String(display.mode==='explore'&&state!=='moving');
    if(tourButton.getAttribute('aria-pressed')!==pressed)tourButton.setAttribute('aria-pressed',pressed);
    const title=state==='hover' ? 'Paused while inspecting a facility. Click to resume now.' :
      state==='audition' ? 'Paused while listening. Click to resume now.' :
      state==='interaction' ? 'Resuming after camera interaction. Click to resume now.' : label;
    if(tourButton.title!==title)tourButton.title=title;
  }
  tourLabel(); if(!modern)host.append(tourButton);
  tourButton.addEventListener('click', () => {
    if(modern) {
      if(viewIntent!=='explore')onBack();
      else if(focus || !tourEnabled)resumeTour();
      else {tourEnabled=false;joining=null;lastMotion=performance.now();tourLabel();}
      return;
    }
    if(display.mode==='edit') onBack();
    else if (focus) { leaveFocus(); if (tourEnabled) resumeTour(); }
    else {
      if(tourState()==='moving') {tourEnabled=false;lastMotion=performance.now();}
      else {tourEnabled=true;resumeTour();}
      tourLabel();
    }
  });
  function resumeTour() {
    if(modern) {
      focus=null;pinned=null;manualOrbit=null;
      panOffset.set(0,0,0);travelOffset.set(0,0,0);
      tourPhase=nearestTourPhase(tour,camera.position);
      const goal=tour.getPointAt(tourPhase);
      joining={from:camera.position.clone(),looking:target.clone(),at:performance.now(),
        duration:THREE.MathUtils.clamp(camera.position.distanceTo(goal)*60,1200,2400)};
      tourEnabled=true;
    }
    // Explicit resume takes precedence over an earlier hover or audition hold.
    hovered=null; pointer=null; cardInside=false;
    resumedAt=lastMotion=performance.now();
    tourLabel();
  }
  reducedMotion.addEventListener('change', () => {
    if (reducedMotion.matches) { tourEnabled = false; tourLabel(); }
  });
  camera.position.copy(tour.getPointAt(0));
  if(modern)target.copy(tourTarget(0));
  else target.copy(camera.position).addScaledVector(tour.getTangentAt(0), 3);
  camera.lookAt(target);

  function leaveFocus() {
    focus=null; pinned=null; hovered=null; pointer=null; cardInside=false;
    panOffset.set(0,0,0);
    lastMotion=performance.now(); tourLabel();
  }
  function focusFacility(fragment) {
    if(modern) {tourEnabled=false;joining=null;manualOrbit=null;}
    panOffset.set(0,0,0);
    const mesh=meshes.get(fragment.id);
    mesh.updateMatrixWorld(true);
    const center=mesh.localToWorld(new THREE.Vector3(...fragment.visual_center));
    const [low,high]=fragment.visual_bounds;
    const width=high[0]-low[0], height=high[1]-low[1], depth=high[2]-low[2];
    const halfFov=Math.tan(THREE.MathUtils.degToRad(camera.fov/2));
    const framed=Math.max(height/viewport.fraction,width/camera.aspect)/(2*halfFov*.6)+depth*.5;
    const offset=camera.position.clone().sub(center);
    if (offset.lengthSq()<.01) camera.getWorldDirection(offset).negate();
    const horizontal=Math.max(.1,Math.hypot(offset.x,offset.z));
    offset.y=THREE.MathUtils.clamp(offset.y,-horizontal*.2,horizontal*.3);
    offset.normalize().multiplyScalar(Math.max(2.4,framed));
    focus={fragment,offset,from:camera.position.clone(),looking:target.clone(),
      at:performance.now(),duration:reducedMotion.matches ? 0 : 1200,progress:0};
    hovered=null; pointer=null; cardInside=false;
    lastMotion=performance.now(); tourLabel();
  }
  window.addEventListener('keydown',event=>{
    if(event.key==='Escape' && !event.defaultPrevented && !document.body.classList.contains('library-open')) {
      if(gameActive)return;
      if(display.mode==='edit' || (modern && viewIntent==='collage')) onBack();
      else if(focus) modern ? resumeTour() : leaveFocus();
    }
  });
  document.addEventListener('visibilitychange',()=>{
    hovered=null;pointer=null;cardInside=false;
    tourLabel();
  });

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
      side: THREE.DoubleSide, depthWrite: false, colorWrite:false});
    const mesh = new THREE.Mesh(geometry, material);
    mesh.position.set(...fragment.position);
    mesh.rotation.set(...fragment.rotation);
    mesh.userData.fragment = fragment;
    meshes.set(fragment.id, mesh);
    const towards=Math.atan2(camera.position.x-fragment.position[0],camera.position.z-fragment.position[2]);
    mesh.rotation.y=towards+Math.sin(meshes.size*2.4)*.4;
    scene.add(mesh);
  });

  // Reuse the same real cloud data in the browser; photos remain invisible pick surfaces.
  let nextSource=0;
  async function loadSources() {
    while (nextSource<fragments.length) {
      const fragment=fragments[nextSource++];
      try {
        const {data}=await slices.source(fragment.id);
        const positions=[],colors=[];
        for(let i=0;i<data.length;i+=6) {
          positions.push(data[i],data[i+1],data[i+2]);
          colors.push(data[i+3],data[i+4],data[i+5]);
        }
        const geometry=new THREE.BufferGeometry();
        geometry.setAttribute('position',new THREE.Float32BufferAttribute(positions,3));
        geometry.setAttribute('color',new THREE.Float32BufferAttribute(colors,3));
        const points=new THREE.Points(geometry,particleMaterial());
        sourcePoints.set(fragment.id,points);scene.add(points);
      } catch(error) {host.dataset.sourceError=error.message;}
    }
  }
  for(let worker=0;worker<4;worker++) loadSources();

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
    if (event.button !== 0 && event.button !== 2) return;
    lastMotion = performance.now();
    const pan=event.button===2 || event.shiftKey;
    drag = {id: event.pointerId, x: event.clientX, y: event.clientY, pan,
      fragment:pan ? null : intersect(event), moved: false};
    event.preventDefault();
  });
  canvas.addEventListener('contextmenu',event=>event.preventDefault());
  canvas.title='Drag empty space to look around. Scroll to zoom. Shift-drag or right-drag to pan.';
  function manualCamera() {
    if(!modern || display.mode!=='explore')return;
    tourEnabled=false;joining=null;
    if(!focus && !manualOrbit) {
      manualOrbit=new THREE.Spherical().setFromVector3(camera.position.clone().sub(bounds.center).sub(panOffset));
      manualOrbit.radius=Math.max(.8,manualOrbit.radius);
    }
  }
  canvas.addEventListener('pointerleave', event=>{
    pointer=null;
    if(hovered || cardInside)lastMotion=performance.now();
    if (!card.contains(event.relatedTarget)) hovered=null;
  });
  window.addEventListener("pointermove", event => {
    if (drag) lastMotion = performance.now();
    if (!drag) {
      if (event.target === canvas) {
        lastPointerMove=performance.now();
        pointer={clientX:event.clientX,clientY:event.clientY};
        hovered=focus?.progress<1 ? null : intersect(pointer) || null;
        canvas.style.cursor = hovered ? "grab" : "move";
      }
      return;
    }
    const dx = event.clientX - drag.x, dy = event.clientY - drag.y;
    if (Math.hypot(dx, dy) > 5) drag.moved = true;
    if (!drag.moved) return;
    hovered=null;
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
      lastCameraInput=performance.now();
      manualCamera();
      if (drag.pan) {
        const span=2*camera.position.distanceTo(target)*Math.tan(THREE.MathUtils.degToRad(camera.fov/2));
        const units=span/Math.max(1,host.clientHeight);
        const right=new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld,0);
        const up=new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld,1);
        panOffset.addScaledVector(right,-dx*units).addScaledVector(up,dy*units);
        panOffset.clampLength(0,modern ? bounds.radius*2 : 20);
        if (focus) { focus.manual=true; focus.progress=1; }
      } else if (display.mode === 'explore') {
        if (focus) {
          const orbit=new THREE.Spherical().setFromVector3(focus.offset);
          orbit.theta-=dx*.004;
          orbit.phi=THREE.MathUtils.clamp(orbit.phi+dy*.004,Math.PI*.32,Math.PI*.65);
          focus.offset.setFromSpherical(orbit);
          focus.manual=true; focus.progress=1;
        } else if(modern) {
          manualOrbit.theta-=dx*.004;
          manualOrbit.phi=THREE.MathUtils.clamp(manualOrbit.phi+dy*.004,.12,Math.PI-.12);
        } else {
          lookYaw -= dx * .004;
          lookPitch = THREE.MathUtils.clamp(lookPitch + dy * .004, -.65, .65);
        }
      } else {
        azimuth = display.mode==='perform' ? azimuth-dx*.006 : THREE.MathUtils.clamp(azimuth-dx*.006,-.4,.4);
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
    } else if (event.type === 'pointerup' && !drag.moved && !drag.pan && (!modern || !focus)) leaveFocus();
    drag.label?.remove();
    lastMotion = performance.now();
    drag = null;
    dropZone.classList.remove("drop");
  }
  window.addEventListener("pointerup", release);
  window.addEventListener("pointercancel", release);
  window.addEventListener('blur', () => {
    drag?.label?.remove(); drag = null; dropZone.classList.remove('drop');
    hovered=null; pointer=null; cardInside=false;
    lastMotion = performance.now();
  });
  canvas.addEventListener("wheel", event => {
    event.preventDefault();
    lastCameraInput=lastMotion=performance.now();
    hovered=null; pointer=null;
    const pixels=event.deltaY*(event.deltaMode===1 ? 16 : event.deltaMode===2 ? host.clientHeight : 1);
    const delta=THREE.MathUtils.clamp(pixels,-240,240);
    manualCamera();
    if (display.mode === 'explore' && focus) {
      const radius=THREE.MathUtils.clamp(focus.offset.length()*Math.exp(delta*.0025),.8,modern ? overviewDistance()*1.5 : 24);
      focus.offset.setLength(radius);
      focus.manual=true; focus.progress=1;
    } else if (display.mode === 'explore') {
      if(modern) manualOrbit.radius=THREE.MathUtils.clamp(manualOrbit.radius*Math.exp(delta*.0025),.8,overviewDistance()*1.5);
      else {
        travelOffset.addScaledVector(camera.getWorldDirection(new THREE.Vector3()),-delta*.012);
        travelOffset.clampLength(0,12);
      }
    } else distance = THREE.MathUtils.clamp(distance*Math.exp(delta*.0025),2,Math.max(42,display.distance*3));
  }, {passive: false});
  watchViewport(host,next=>{
    const framing=viewport.fraction/next.fraction;
    if(focus)focus.offset.multiplyScalar(framing);
    if(modern && manualOrbit)manualOrbit.radius=THREE.MathUtils.clamp(manualOrbit.radius*framing,.8,
      fitForestDistance(THREE,camera,next,bounds)*1.5);
    if(display.mode!=='explore')distance=THREE.MathUtils.clamp(distance*framing,2,Math.max(42,display.distance*3));
    viewport=next;
    renderer.setSize(next.width,next.height,false);
    applyViewport(camera,next);
    host.dataset.viewCenterY=String((.5-next.shift)*next.height);
  });

  renderer.setAnimationLoop(() => {
    if (gameActive) { previousFrame = performance.now(); return; }
    const now = performance.now();
    const elapsed = Math.min(100, now - previousFrame) / 1000;
    previousFrame = now;
    const settle = 1-Math.exp(-elapsed*3);
    const manual=now-lastCameraInput<700;
    const response=manual ? 1-Math.exp(-elapsed*24) : settle;
    if (display.mode === 'explore') {
      const state=tourState(now),moving=state==='moving';
      if (moving) {
        tourPhase = (tourPhase+elapsed/(modern ? 120 : 80))%1;
        lookYaw *= 1-settle; lookPitch *= 1-settle;
        travelOffset.multiplyScalar(1-settle); panOffset.multiplyScalar(1-settle);
      }
      const heading = tour.getTangentAt(tourPhase);
      const position = tour.getPointAt(tourPhase).add(travelOffset).add(panOffset);
      const direction = heading.clone().applyAxisAngle(new THREE.Vector3(0,1,0),lookYaw);
      direction.y = Math.sin(lookPitch); direction.normalize();
      let looking = modern ? tourTarget(tourPhase) : position.clone().addScaledVector(direction,3);
      if(modern && manualOrbit) {
        position.copy(bounds.center).add(panOffset).add(new THREE.Vector3().setFromSpherical(manualOrbit));
        looking=bounds.center.clone().add(panOffset);
      }
      if (focus) {
        const mesh=meshes.get(focus.fragment.id);
        mesh.updateMatrixWorld(true);
        const center=mesh.localToWorld(new THREE.Vector3(...focus.fragment.visual_center)).add(panOffset);
        if (focus.manual) {
          camera.position.lerp(center.clone().add(focus.offset),response);
          target.lerp(center,response);
        } else {
          focus.progress=focus.duration ? THREE.MathUtils.clamp((now-focus.at)/focus.duration,0,1) : 1;
          const eased=focus.progress*focus.progress*(3-2*focus.progress);
          camera.position.lerpVectors(focus.from,center.clone().add(focus.offset),eased);
          target.lerpVectors(focus.looking,center,eased);
        }
      } else if(modern && joining) {
        const amount=THREE.MathUtils.clamp((now-joining.at)/joining.duration,0,1);
        const eased=amount*amount*amount*(amount*(amount*6-15)+10);
        camera.position.lerpVectors(joining.from,position,eased);
        target.lerpVectors(joining.looking,looking,eased);
        if(amount===1)joining=null;
      } else if ((!modern || moving || manualOrbit) && ((!hovered && !cardInside) || drag?.moved || manual)) {
        camera.position.lerp(position,response); target.lerp(looking,response);
      }
      host.dataset.tour = moving ? 'moving' : tourEnabled ? 'waiting' : 'paused';
      host.dataset.tourPauseReason=moving ? '' : state;
      host.dataset.tourPhase = tourPhase.toFixed(6);
      if(modern) {
        host.dataset.overviewDistance=overviewDistance().toFixed(2);
        host.dataset.cameraDistance=camera.position.distanceTo(bounds.center).toFixed(2);
      }
    } else {
      if (display.mode === 'perform' && !drag && !reducedMotion.matches && now-lastMotion > 1600) {
        const desired=Math.sin(now*.00009)*.55;
        azimuth+=Math.atan2(Math.sin(desired-azimuth),Math.cos(desired-azimuth))*(1-Math.exp(-elapsed*.4));
      }
      cameraDistance = distance;
      const center = new THREE.Vector3(0,2,0).add(panOffset);
      const position = new THREE.Vector3(Math.sin(azimuth)*cameraDistance, Math.sin(elevation)*cameraDistance,
        Math.cos(azimuth)*cameraDistance).add(center);
      camera.position.lerp(position,response); target.lerp(center,response);
      host.dataset.tour = 'inactive';
    }
    camera.lookAt(target);
    host.dataset.focusedFragment=focus?.fragment.id || '';
    host.dataset.focusState=focus ? focus.progress<1 ? 'moving' : 'settled' : 'none';
    let facingMax=0,index=0;
    for (const [id, mesh] of meshes) {
      const fragment = mesh.userData.fragment;
      mesh.visible = display.mode === 'explore';
      const goal = {position:fragment.position, rotation:fragment.rotation, scale:1};
      mesh.position.lerp(new THREE.Vector3(...goal.position), .12);
      const towards=Math.atan2(camera.position.x-fragment.position[0],camera.position.z-fragment.position[2]);
      const offset=Math.sin(index++*2.4)*.4;
      const wrap=angle=>Math.atan2(Math.sin(angle),Math.cos(angle));
      const follow=1-Math.exp(-elapsed*1.6);
      mesh.rotation.y+=wrap(towards+offset-mesh.rotation.y)*follow;
      mesh.rotation.y=towards+THREE.MathUtils.clamp(wrap(mesh.rotation.y-towards),-.77,.77);
      mesh.rotation.x=goal.rotation[0]*.5;
      mesh.rotation.z=goal.rotation[2]*.65;
      poses[id]=mesh.rotation.toArray().slice(0,3);
      facingMax=Math.max(facingMax,Math.abs(wrap(mesh.rotation.y-towards)));
      const listening = preview?.fragment === id && now < preview.until;
      const pulse = listening ? .014 * Math.sin(now * .009) : 0;
      const scale = goal.scale * (1 + pulse);
      mesh.scale.lerp(new THREE.Vector3(scale, scale, scale), .12);
      mesh.material.color.set(highlight.size && !highlight.has(id) ? "#829589" : "#ffffff");
      const points=sourcePoints.get(id);
      if(points) {
        points.visible=mesh.visible;points.position.copy(mesh.position);points.rotation.copy(mesh.rotation);
        points.scale.copy(mesh.scale);points.material.color.copy(mesh.material.color);
      }
    }
    host.dataset.facingMax=(facingMax*180/Math.PI).toFixed(1);
    if (!document.hidden && !framePending && now - lastRequest > 95) {
      lastRequest = now;
      updateFrame(now);
    }
    slices.animate(now);
    host.dataset.pointError = slices.error;
    host.dataset.slicePoints = String([...slices.objects.values()].filter(mesh=>!mesh.userData.reference)
      .reduce((n, mesh) => n + mesh.userData.pointCount, 0));
    if (live.hidden) renderer.render(scene, camera);
    else { scene.updateMatrixWorld(); camera.updateMatrixWorld(); }
    if (pointer && (hovered || now-lastPointerMove<150) && !drag && !cardInside && !(focus?.progress<1) && now-lastHover>100) {
      hovered=intersect(pointer) || null; lastHover=now;
      if (hovered) lastMotion=now;
    }
    host.dataset.hovered=hovered?.id || '';
    tourLabel();
    placeCard();
  });

  function frameAssembly(value) {
    const vertical=Math.tan(THREE.MathUtils.degToRad(camera.fov/2))*viewport.fraction;
    const horizontal=Math.tan(THREE.MathUtils.degToRad(camera.fov/2))*camera.aspect;
    let required=3.5;
    for(const piece of Object.values(value.cards || {})) {
      const [low,high]=piece.bounds,m=piece.matrix,c=piece.center,p=piece.position,s=piece.scale;
      for(const x0 of [low[0],high[0]]) for(const y0 of [low[1],high[1]]) for(const z0 of [low[2],high[2]]) {
        const x=x0-c[0],y=y0-c[1],z=z0-c[2];
        const px=(m[0]*x+m[1]*y+m[2]*z)*s+p[0];
        const py=(m[3]*x+m[4]*y+m[5]*z)*s+p[1]-2;
        const pz=(m[6]*x+m[7]*y+m[8]*z)*s+p[2];
        for(const yaw of [-.55,0,.55]) {
          const side=px*Math.cos(yaw)-pz*Math.sin(yaw);
          const depth=px*Math.sin(yaw)+pz*Math.cos(yaw);
          required=Math.max(required,depth+Math.abs(side)/horizontal,depth+Math.abs(py)/vertical);
        }
      }
    }
    return required*1.12;
  }

  function applyDisplay(value) {
    const far=Math.max(80,value.distance*8,modern ? overviewDistance()*4 : 0);
    if(camera.far!==far) {camera.far=far;camera.updateProjectionMatrix();}
    const previous = display.mode, next = value.mode;
    if (previous!==next) panOffset.set(0,0,0);
    if (previous !== 'explore' && next === 'explore') lastMotion = performance.now();
    if (next !== 'explore' && (next !== previous || value.editing?.fragment !== display.editing?.fragment)) {
      distance = next==='perform' ? frameAssembly(value) : Math.max(2,value.distance/viewport.fraction); azimuth = 0; elevation = .04;
    } else if (next === 'perform' && Object.keys(value.cards).join() !== Object.keys(display.cards).join()) {
      distance = frameAssembly(value);
    }
    display = value;
    if (next !== 'explore' && focus) leaveFocus();
    tourButton.hidden = !modern && next === 'perform';
    tourButton.classList.toggle('back-to-forest',!modern && next==='edit');
    tourLabel();
    slices.update(display);
    host.dataset.mode = next;
    host.dataset.performing = String(next === 'perform');
    host.dataset.editingTrack = value.editing?.track || value.audio_only?.id || '';
    host.dataset.facilities = String(next === 'perform' ? Object.keys(value.cards).length :
      next === 'edit' ? (value.editing ? 1 : 0) : fragments.length);
    audioFocus.hidden = !value.audio_only;
    audioFocus.textContent = value.audio_only ? 'Audio-only sample · '+value.audio_only.title : '';
    if (next !== 'explore') { hovered=null; pointer=null; cardInside=false; card.hidden=true; }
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
          view_shift:viewport.shift,
          preview: preview && now < preview.until ? {fragment:preview.fragment,
            age:(now-preview.at)/1000, duration:(preview.until-preview.at)/1000} : null,
          edit, view:viewIntent, poses,
          ...(lightEdition ? {edition:'light'} : {}),
        }),
      });
      // Consume the image before a second request so large scenes do not hold
      // a streaming connection while their JSON description is being fetched.
      const frameBlob=await response.blob();
      let next = response.headers.get("X-Playground-Scene");
      const sceneURL=response.headers.get('X-Playground-Scene-URL');
      if(sceneURL) {
        if(updateFrame.sceneURL!==sceneURL) {
          const sceneResponse=await fetch(sceneURL);
          if(!sceneResponse.ok) throw Error('The scene changed. Refreshing…');
          updateFrame.sceneText=await sceneResponse.text();updateFrame.sceneURL=sceneURL;
        }
        next=updateFrame.sceneText;
      }
      if (requestEpoch !== epoch) return;
      if (next) {
        const value = JSON.parse(next);
        applyDisplay(value);
      }
      if (response.status !== 200) throw new Error("TouchDesigner is offline");
      const previous = live.src;
      live.src = URL.createObjectURL(frameBlob);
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
    game(active) {
      if (gameActive===active) return;
      gameActive=active; epoch++; live.hidden=true;
      if (!active) lastMotion=performance.now();
      tourLabel();
    },
    select(id) {
      if(modern && viewIntent!=='explore') {
        edit=null;viewIntent='explore';epoch++;
        applyDisplay({mode:'explore',performing:false,cards:{},distance:15});
      }
      pinned=byId.get(id) || null;
      if (pinned) focusFacility(pinned);
      else leaveFocus();
      placeCard();
    },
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
          crop:[0,1],selection:null,
          center:fragment.visual_center,position:[0,2,0],rotation:[0,0,0],
          matrix:[1,0,0,0,1,0,0,0,1],scale:fragment.visual_fit*1.3,point_count:fragment.point_count};
        applyDisplay({mode:'edit',performing:false,cards:{},editing:piece,
          audio_only:fragment ? null : {id:track.id,title:track.name},distance:4.5});
      }
    },
    perform() { edit = null; viewIntent = modern ? 'collage' : 'perform'; epoch++;tourLabel(); },
    returnToForest() {
      edit=null;viewIntent='explore';epoch++;
      applyDisplay({mode:'explore',performing:false,cards:{},distance:15});
      resumeTour();
    },
    preview(id, duration) {
      const now=performance.now();
      if (duration>0 || (preview && preview.at>resumedAt)) lastMotion=now;
      preview = duration > 0 ? {fragment:id, at:now, until:now + duration * 1000} : null;
    },
    highlight(ids) { highlight = new Set(ids); },
    echo(id, continuous, gain) {
      slices.echo(id, continuous, gain);
    }
  };
}

