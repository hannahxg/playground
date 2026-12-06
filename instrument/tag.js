import * as THREE from '/three/three.module.js';
import {pointSlices,forestBackground,lightEdition} from '/slices.js';
import {watchViewport,applyViewport} from '/viewport.js';

// The observation renderer is independent of the TD display stream.
export function cameraTag(host, world, fragments, beforeStart=async()=>{}) {
  const panel=document.createElement('section'); panel.className='tag-panel'; panel.setAttribute('aria-label','Playground Games');
  panel.innerHTML=`<div class="tag-heading"><span class="eyebrow">PLAYGROUND GAMES</span><span class="tag-score"></span></div>
    <div class="tag-controls"><span class="tag-count">6 players</span>
    <button class="tag-start">Start</button>
    <select class="tag-mode" aria-label="Game"><option value="tag">Tag</option><option value="hide_and_seek">Hide and Seek</option><option value="musical_statues">Musical Statues</option></select>
    <button class="tag-pause" hidden>Pause</button><button class="tag-retry" hidden>Retry</button>
    <button class="tag-reset" hidden>Reset</button><button class="tag-close" hidden>Close</button>
    <select class="tag-view" aria-label="Game viewpoint" hidden><option value="">Overview</option></select>
    <label class="tag-paths" hidden><input type="checkbox"> Paths</label></div>
    <p class="tag-message" role="status">Let local AI cameras play in your assembled fragments.</p>`;
  host.append(panel);
  const stage=document.createElement('div'); stage.className='tag-stage'; stage.hidden=true; host.append(stage);
  const list=document.createElement('div'); list.className='tag-players'; list.hidden=true; host.append(list);
  const pick=selector=>panel.querySelector(selector);
  const start=pick('.tag-start'),pause=pick('.tag-pause'),reset=pick('.tag-reset'),close=pick('.tag-close');
  const retry=pick('.tag-retry');
  const view=pick('.tag-view'),message=pick('.tag-message'),score=pick('.tag-score');
  const mode=pick('.tag-mode');
  const paths=pick('.tag-paths'),showPaths=paths.querySelector('input');
  let state=null,scene,renderer,slices,camera,observer,target,canvas2d,context,buffer,markers,trails;
  let thumbnailTarget,thumbnailCanvas,thumbnailContext,thumbnailBuffer;
  let applied='',ready=Promise.resolve(),submitted='',pending=false,tdPending=false,tdEpoch=0,lastTD=0,lastThumb=0,thumbIndex=0;
  let lastGoodFrame=0,lastEvent=0,failed=false,loadingScene=false;
  let loadGeneration=0,loadingKey='',loadEpoch=-1,loadFailure=null;
  let space={expected:0,loaded:0,points:0};
  let retryResumeRequested=false;
  let yaw=.6,pitch=.2,distance=12,drag=null,focusPoint=new THREE.Vector3(0,2,0),requestEpoch=0;
  const markerMap=new Map(),trailMap=new Map(),cards=new Map();
  const motionFrames=new Map();
  let frameURL='';
  let viewport=null;
  let overviewFit=null;
  const td=document.createElement('img'); td.className='tag-td'; td.alt=''; td.hidden=true; stage.append(td);
  const spaceStatus=document.createElement('div');spaceStatus.className='game-space-status';
  spaceStatus.setAttribute('role','status');spaceStatus.hidden=true;stage.append(spaceStatus);
  const sceneKey=next=>next.session+':'+(next.game_mode==='hide_and_seek'?next.round:0);
  function showSpace(ready) {
    stage.dataset.spaceReady=String(ready);
    stage.dataset.sceneId=applied;
    stage.dataset.expectedMembers=String(space.expected);
    stage.dataset.loadedMembers=String(space.loaded);
    stage.dataset.pointCount=String(space.points);
    spaceStatus.hidden=ready;
    list.hidden=!ready;
    if(!ready) {td.hidden=true;if(renderer)renderer.domElement.hidden=true;}
  }
  const counting=document.createElement('div');counting.className='game-counting';counting.hidden=true;stage.append(counting);
  const isCounting=player=>state?.game_mode==='hide_and_seek' && state.phase==='hiding' && player?.role==='seeker';
  const timeLeft=seconds=>`${Math.floor(Math.ceil(seconds)/60)}:${String(Math.ceil(seconds)%60).padStart(2,'0')}`;
  async function api(path,data) {
    const response=await fetch(path,data?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}:{});
    const result=await response.json(); if(!response.ok) throw Error(result.error||'The game service is unavailable.');
    return result;
  }
  function initialize() {
    if(renderer) return;
    renderer=new THREE.WebGLRenderer({antialias:true}); renderer.setPixelRatio(Math.min(devicePixelRatio,1.5));
    stage.prepend(renderer.domElement);
    scene=new THREE.Scene(); scene.background=new THREE.Color(forestBackground); slices=pointSlices(scene,fragments);
    markers=new THREE.Group(); trails=new THREE.Group();scene.add(markers,trails);
    camera=new THREE.PerspectiveCamera(43,16/9,.01,150);observer=new THREE.PerspectiveCamera(43,1,.01,150);
    target=new THREE.WebGLRenderTarget(320,180);target.texture.colorSpace=THREE.SRGBColorSpace;
    canvas2d=document.createElement('canvas');canvas2d.width=320;canvas2d.height=180;context=canvas2d.getContext('2d');
    buffer=new Uint8Array(320*180*4);
    // Larger visitor previews never change the model's 320 x 180 observations.
    thumbnailTarget=new THREE.WebGLRenderTarget(640,360);thumbnailTarget.texture.colorSpace=THREE.SRGBColorSpace;
    thumbnailCanvas=document.createElement('canvas');thumbnailCanvas.width=640;thumbnailCanvas.height=360;
    thumbnailContext=thumbnailCanvas.getContext('2d');thumbnailBuffer=new Uint8Array(640*360*4);
    watchViewport(stage,next=>{
      viewport=next;
      renderer.setSize(next.width,next.height,false);
      applyViewport(observer,next);
    });
    renderer.domElement.addEventListener('pointerdown',event=>{
      if(view.value) return; drag={x:event.clientX,y:event.clientY}; renderer.domElement.setPointerCapture(event.pointerId);
    });
    renderer.domElement.addEventListener('pointermove',event=>{
      if(!drag) return;yaw-=(event.clientX-drag.x)*.006;pitch=THREE.MathUtils.clamp(pitch+(event.clientY-drag.y)*.006,-1.1,1.1);
      drag={x:event.clientX,y:event.clientY};
    });
    for(const type of ['pointerup','pointercancel','lostpointercapture']) renderer.domElement.addEventListener(type,()=>drag=null);
    renderer.domElement.addEventListener('wheel',event=>{if(!view.value){event.preventDefault();distance=THREE.MathUtils.clamp(distance*Math.exp(event.deltaY*.001),1,40);}}, {passive:false});
    renderer.setAnimationLoop(render);
  }
  function playerCamera(player,aspect=16/9) {
    camera.clearViewOffset();
    camera.aspect=aspect;camera.updateProjectionMatrix();camera.position.set(...player.position);
    camera.up.set(0,1,0);
    const direction=new THREE.Vector3(...player.direction);
    // Preserve an upright camera even when a route segment is vertical.
    if(Math.abs(direction.y)>.98) camera.up.set(0,0,-1);
    camera.lookAt(camera.position.clone().add(direction));return camera;
  }
  function visibility(player,visible=player?.visible) {
    for(const [id,mesh] of markerMap) mesh.visible=!player||id!==player.id&&visible.includes(id);
    trails.visible=!player;
  }
  function capture(player,visible=player.visible,thumbnail=false) {
    if(loadingScene || !applied || loadFailure)throw Error('The playground space is not ready.');
    const width=thumbnail?640:320,height=thumbnail?360:180;
    const ctx=thumbnail?thumbnailContext:context,pixels=thumbnail?thumbnailBuffer:buffer;
    const output=thumbnail?thumbnailCanvas:canvas2d;
    if(isCounting(player)) {
      ctx.fillStyle='#121619';ctx.fillRect(0,0,width,height);
      ctx.fillStyle='#eeeff0';ctx.font=(thumbnail?'24':'16')+'px sans-serif';ctx.textAlign='center';
      ctx.fillText('Counting… '+timeLeft(state.phase_remaining),width/2,height/2+4);
      return output.toDataURL('image/jpeg',.68);
    }
    // Model observations use authoritative positions; display easing never changes perception.
    for(const other of state.players)markerMap.get(other.id)?.position.set(...other.position);
    visibility(player,visible);renderer.setRenderTarget(thumbnail?thumbnailTarget:target);
    renderer.render(scene,playerCamera(player));renderer.readRenderTargetPixels(thumbnail?thumbnailTarget:target,0,0,width,height,pixels);
    renderer.setRenderTarget(null);
    const image=ctx.createImageData(width,height);
    for(let y=0;y<height;y++)image.data.set(pixels.subarray((height-1-y)*width*4,(height-y)*width*4),y*width*4);
    ctx.putImageData(image,0,0);return output.toDataURL('image/jpeg',thumbnail ? .82 : .68);
  }
  function displayedPose(player,now) {
    const frame=motionFrames.get(player.id);if(!frame)return player;
    const t=THREE.MathUtils.clamp((now-frame.at)/200,0,1);
    return {...player,position:frame.from.clone().lerp(frame.to,t).toArray(),
      direction:frame.aim.clone().lerp(frame.targetAim,t).normalize().toArray()};
  }
  function overviewFraming() {
    if(lightEdition || !viewport || !state.scene?.cards) return 1;
    const key=[applied,yaw,pitch,viewport.width,viewport.height,viewport.fraction].join(':');
    if(overviewFit?.key===key)return overviewFit.scale;
    const vertical=Math.tan(THREE.MathUtils.degToRad(observer.fov/2))*viewport.fraction;
    const horizontal=Math.tan(THREE.MathUtils.degToRad(observer.fov/2))*observer.aspect;
    const sy=Math.sin(yaw),cy=Math.cos(yaw),sp=Math.sin(pitch),cp=Math.cos(pitch);
    let required=2;
    for(const piece of Object.values(state.scene.cards)) {
      const [low,high]=piece.bounds,m=piece.matrix,c=piece.center,p=piece.position,s=piece.scale;
      for(const x0 of [low[0],high[0]])for(const y0 of [low[1],high[1]])for(const z0 of [low[2],high[2]]) {
        const x=x0-c[0],y=y0-c[1],z=z0-c[2];
        const px=(m[0]*x+m[1]*y+m[2]*z)*s+p[0]-focusPoint.x;
        const py=(m[3]*x+m[4]*y+m[5]*z)*s+p[1]-focusPoint.y;
        const pz=(m[6]*x+m[7]*y+m[8]*z)*s+p[2]-focusPoint.z;
        const right=px*cy-pz*sy,up=-px*sp*sy+py*cp-pz*sp*cy;
        const depth=px*sy*cp+py*sp+pz*cy*cp;
        required=Math.max(required,depth+Math.abs(right)/horizontal,depth+Math.abs(up)/vertical);
      }
    }
    overviewFit={key,scale:Math.max(1,required*1.06/state.scene.distance)};
    return overviewFit.scale;
  }
  function render(now) {
    if(!state?.session||!renderer||stage.hidden||loadingScene) return;
    if(now-lastThumb>450&&state.players.length){
      const player=state.players[thumbIndex++%state.players.length];
      cards.get(player.id)?.image.setAttribute('src',capture(player,player.visible,true));lastThumb=now;
    }
    const selected=state.players.find(p=>p.id===view.value);
    counting.hidden=!isCounting(selected);
    renderer.domElement.hidden=!counting.hidden;
    if(!counting.hidden) {
      td.hidden=true;counting.textContent='Counting… '+timeLeft(state.phase_remaining);return;
    }
    for(const player of state.players)markerMap.get(player.id)?.position.set(...displayedPose(player,now).position);
    visibility(selected);
    let active;
    if(selected){active=playerCamera(displayedPose(selected,now),observer.aspect);if(viewport)applyViewport(active,viewport);}
    else {
      const framed=distance*overviewFraming();
      observer.position.set(Math.sin(yaw)*Math.cos(pitch)*framed,Math.sin(pitch)*framed,Math.cos(yaw)*Math.cos(pitch)*framed).add(focusPoint);
      observer.lookAt(focusPoint);active=observer;
    }
    renderer.setRenderTarget(null);renderer.render(scene,active);
    if(now-lastGoodFrame>1600||showPaths.checked&&!selected)td.hidden=true;
    if(!tdPending&&now-lastTD>160){lastTD=now;sendTD(active,selected);}
  }
  async function sendTD(active,selected) {
    tdPending=true;const epoch=tdEpoch;
    try{
      const response=await fetch('/api/td-frame',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({
        camera:active.position.toArray(),target:active.position.clone().add(active.getWorldDirection(new THREE.Vector3())).toArray(),
        aspect:active.aspect,view_shift:viewport?.shift || 0,view:'tag',game_session:state.session,game_player:selected?.id||'',poses:{},preview:null,
        ...(lightEdition ? {edition:'light'} : {})})});
      if(response.status!==200 || response.headers.get('X-Playground-Rendered-Scene')!==applied ||
          Number(response.headers.get('X-Playground-Rendered-Facilities'))!==space.expected) {td.hidden=true;return;}
      const blob=await response.blob();if(epoch!==tdEpoch||stage.hidden||isCounting(state.players.find(p=>p.id===view.value)))return;
      const next=URL.createObjectURL(blob);td.src=next;if(frameURL)URL.revokeObjectURL(frameURL);frameURL=next;
      lastGoodFrame=performance.now();td.hidden=showPaths.checked&&!selected;stage.dataset.renderer='touchdesigner';
    }catch{td.hidden=true;}finally{tdPending=false;}
  }
  function makeCards(players) {
    const ids=players.map(p=>p.id).join();if(list.dataset.players===ids)return;
    list.dataset.players=ids;list.replaceChildren();cards.clear();
    view.replaceChildren(new Option('Overview',''));
    for(const player of players){
      view.add(new Option(player.id,player.id));
      const card=document.createElement('button');card.className='tag-player';card.style.setProperty('--player',player.color);
      const image=document.createElement('img');image.alt=player.id+' first-person camera';
      const text=document.createElement('span'),name=document.createElement('strong'),info=document.createElement('span'),reason=document.createElement('span');
      text.className='tag-caption';
      info.className='tag-meta';reason.className='tag-reason';text.append(name,info,reason);card.append(image,text);
      card.onclick=()=>{view.value=player.id;tdEpoch++;td.hidden=true;};list.append(card);cards.set(player.id,{card,image,name,info,reason});
    }
  }
  function updateGeometry() {
    for(const player of state.players){
      let mesh=markerMap.get(player.id),line=trailMap.get(player.id);
      if(!mesh){
        mesh=new THREE.Mesh(new THREE.SphereGeometry(state.cell*.42,12,8),new THREE.MeshBasicMaterial({color:player.color}));
        markers.add(mesh);markerMap.set(player.id,mesh);
        line=new THREE.Line(new THREE.BufferGeometry(),new THREE.LineBasicMaterial({color:player.color,transparent:true,opacity:.4}));
        trails.add(line);trailMap.set(player.id,line);
      }
      const now=performance.now(),previous=displayedPose(player,now);
      motionFrames.set(player.id,{from:new THREE.Vector3(...previous.position),to:new THREE.Vector3(...player.position),
        aim:new THREE.Vector3(...previous.direction),targetAim:new THREE.Vector3(...player.direction),at:now});
      mesh.position.set(...previous.position);mesh.scale.setScalar(player.role==='seeker'?1.25:1);
      mesh.material.color.set(player.color).multiplyScalar(player.found ? .25 : 1);
      line.geometry.dispose();line.geometry=new THREE.BufferGeometry().setFromPoints(player.trail.map(p=>new THREE.Vector3(...p)));
      const card=cards.get(player.id);card.name.textContent=player.id+' · '+player.role+(player.found?' · Found':'');
      card.info.textContent=(player.error?'Paused — retry':player.status)+(player.latency===null?'':` · ${player.latency}s`);
      card.reason.textContent=player.error||player.reason;
      card.reason.title=card.reason.textContent;
      card.card.dataset.error=String(Boolean(player.error));
      card.card.title=`${card.name.textContent} · ${card.info.textContent} · ${player.decisions} decisions\n${card.reason.textContent}`;
      card.card.setAttribute('aria-label',`${card.name.textContent} camera · ${card.info.textContent}`);
      card.card.setAttribute('aria-pressed',String(view.value===player.id));
    }
  }
  async function apply(next,epoch=requestEpoch) {
    if(epoch!==requestEpoch)return;
    state=next;const active=Boolean(next.session);stage.hidden=!active;
    list.hidden=!active || loadingScene || Boolean(loadFailure) || applied!==sceneKey(next);
    const hide=next.game_mode==='hide_and_seek';
    const statues=next.game_mode==='musical_statues';
    mode.disabled=active||pending;
    mode.title=active?'Close the current game to choose another mode.':'Choose a game';
    if(active)mode.value=next.game_mode;
    panel.dataset.game=next.game_mode;panel.dataset.phase=next.phase;
    host.classList.toggle('tag-active',active);world?.game(active);
    pause.hidden=reset.hidden=close.hidden=view.hidden=!active;
    paths.hidden=!active;
    start.textContent=active?'Resume':'Start';
    start.hidden=active&&next.status==='running';pause.disabled=next.status!=='running';
    score.textContent=active?(statues?(next.phase==='preparing'?`Preparing players ${next.prepared_players} / 6`:
      `Cycle ${next.cycle} · ${{dancing:'Dancing',frozen:'Freeze',waiting_dance:'Starting music…',waiting_freeze:'Muting music…',resuming:'Resuming…'}[next.phase]} ${timeLeft(next.phase_remaining)}`):
      hide?`Round ${next.round} · ${{hiding:'Hiding',seeking:'Seeking',results:'Round Complete'}[next.phase]} ${timeLeft(next.phase_remaining)} · Found ${next.found_count} / 5`:
      `${Math.floor(next.elapsed)}s · ${next.tags} tags`):'';
    if(!active){
      applied='';loadingKey='';loadGeneration++;loadingScene=false;loadFailure=null;
      retry.hidden=true;spaceStatus.hidden=true;tdEpoch++;td.hidden=true;
      slices?.update({cards:{}});space={expected:0,loaded:0,points:0};showSpace(false);spaceStatus.hidden=true;
      message.textContent='Let local AI cameras play in your assembled fragments.';return;
    }
    initialize();
    const key=sceneKey(next);
    if(loadFailure?.key!==key) {loadFailure=null;retry.hidden=true;}
    if(loadFailure) {
      loadingScene=true;showSpace(false);retry.hidden=false;start.disabled=true;
      spaceStatus.textContent='The playground space could not load. Choose Retry.';
      message.textContent=loadFailure.message;return;
    }
    if(applied!==key){
      if(loadingKey===key && loadEpoch===epoch)return;
      const generation=++loadGeneration;
      const current=()=>generation===loadGeneration && epoch===requestEpoch && state?.session && sceneKey(state)===key;
      loadingScene=true;loadingKey=key;loadEpoch=epoch;submitted='';lastEvent=0;tdEpoch++;td.hidden=true;
      space={expected:Object.keys(next.scene?.cards||{}).length,loaded:0,points:0};showSpace(false);
      spaceStatus.textContent='Loading playground space…';
      for(const mesh of [...markerMap.values(),...trailMap.values()]){mesh.parent.remove(mesh);mesh.geometry.dispose();mesh.material.dispose();}
      markerMap.clear();trailMap.clear();motionFrames.clear();list.dataset.players='';
      distance=next.scene.distance;
      camera.far=observer.far=Math.max(150,distance*4);
      camera.updateProjectionMatrix();observer.updateProjectionMatrix();
      focusPoint=new THREE.Vector3(...next.bounds[0]).add(new THREE.Vector3(...next.bounds[1])).multiplyScalar(.5);
      try {
        ready=slices.update(next.scene);const result=await ready;
        if(!current() || result.cancelled)return;
        space={expected:space.expected,loaded:result.loaded,points:result.points};
        if(!result.complete || result.loaded!==space.expected || result.points<=0 || space.expected<2)
          throw Error(slices.error || `Loaded ${result.loaded} of ${space.expected} facility fragments.`);
        applied=key;loadingScene=false;showSpace(true);
      } catch(error) {
        if(!current())return;
        applied='';loadFailure={key,message:'Could not load playground space: '+error.message,resume:next.status==='running'||retryResumeRequested};
        loadingScene=true;showSpace(false);spaceStatus.textContent='The playground space could not load. Choose Retry.';
        retry.hidden=false;start.disabled=true;message.textContent=loadFailure.message;
        if(next.status==='running') {
          const paused=await api('/api/game/control',{operation:'pause',session:next.session}).catch(()=>null);
          if(current() && paused) {state=paused;pause.disabled=true;start.hidden=false;}
        }
        return;
      } finally {if(generation===loadGeneration)loadingKey='';}
      renderer.setSize(stage.clientWidth,stage.clientHeight,false);observer.aspect=stage.clientWidth/stage.clientHeight;observer.updateProjectionMatrix();
    }
    if(applied!==key || loadingScene)return;
    showSpace(true);
    makeCards(next.players);updateGeometry();
    const errors=next.players.filter(p=>p.error).length;
    message.textContent=next.notice|| (errors?`${errors} player(s) need a retry. ${next.status==='paused'?'Resume':'Pause, then Resume'}.`:
      next.status==='paused'?'Game paused. Resume to continue, or Reset to use the current collage.':
      statues?(next.phase==='preparing'?'Preparing six local camera movements before the music starts.':
        next.phase==='frozen'?'Music paused · hold your position · all six players stay in the game.':
        next.phase==='dancing'?'Move with the music · the next pause is automatic.':'Waiting for Ableton to confirm the music cue…'):
      hide?(next.phase==='hiding'?'The seeker is counting. Five cameras are choosing cover.':
        next.phase==='results'?next.outcome+'. Next round starts automatically.':
        next.thinking?'The seeker is deciding locally…':'Stay in view for one second to confirm a find. No sound hints.'):
      next.thinking?'A player is deciding locally…': 'Qwen camera players · drag Overview to orbit · music starts separately');
    if(next.events.length&&next.events.at(-1).id!==lastEvent){
      lastEvent=next.events.at(-1).id;message.textContent=next.events.at(-1).text;
    }
    const ticket=next.observation;
    if(ticket&&submitted!==ticket.id&&!loadingScene){
      submitted=ticket.id;
      const player={id:ticket.player,position:ticket.position,direction:ticket.direction};
      const image=capture(player,ticket.visible.map(p=>p.id)).split(',')[1];
      if(epoch!==requestEpoch || applied!==key)return;
      await api('/api/game/observe',{session:next.session,ticket:ticket.id,image,
        scene_id:applied,facility_count:space.loaded,point_count:space.points});
    }
  }
  async function control(operation) {
    if(pending)return;pending=true;requestEpoch++;const epoch=requestEpoch;
    if(operation==='reset'||operation==='close') {
      loadGeneration++;loadingKey='';applied='';loadingScene=true;loadFailure=null;retry.hidden=true;
      tdEpoch++;td.hidden=true;showSpace(false);spaceStatus.textContent='Loading playground space…';
      slices?.update({cards:{}});
    }
    for(const button of [start,pause,reset,close])button.disabled=true;
    mode.disabled=true;
    try{
      if(operation==='start'||operation==='reset')await beforeStart();
      const next=await api('/api/game/control',{operation,count:6,game_mode:state?.session?state.game_mode:mode.value,
        ...(state?.session ? {session:state.session} : {})});
      if(epoch===requestEpoch)await apply(next,epoch);
    }catch(error){message.textContent=error.message;}
    finally{pending=false;for(const button of [start,pause,reset,close])button.disabled=false;start.disabled=Boolean(loadFailure);pause.disabled=state?.status!=='running';mode.disabled=Boolean(state?.session);}
  }
  retry.onclick=async()=>{
    if(pending || !loadFailure)return;
    const resume=loadFailure.resume,session=state.session,epoch=++requestEpoch;
    retryResumeRequested=resume;
    pending=true;loadFailure=null;applied='';loadingKey='';loadGeneration++;retry.disabled=true;
    try {await apply(await api('/api/game'),epoch);}
    catch(error){message.textContent=error.message;}
    finally{pending=false;retry.disabled=false;retryResumeRequested=false;start.disabled=Boolean(loadFailure);}
    if(resume && !loadFailure && applied && state.session===session)await control('start');
  };
  start.onclick=()=>control('start');pause.onclick=()=>control('pause');reset.onclick=()=>control('reset');close.onclick=()=>control('close');
  view.onchange=()=>{tdEpoch++;td.hidden=true;};
  showPaths.onchange=()=>{tdEpoch++;td.hidden=true;};
  async function poll(){
    const epoch=requestEpoch;
    try{const next=await api('/api/game');if(!pending&&epoch===requestEpoch)await apply(next,epoch);failed=false;}
    catch(error){if(!failed)message.textContent=error.message;failed=true;}
    finally{setTimeout(poll,state?.session?200:1500);}
  }
  poll();
}
