"""TouchDesigner frame callback embedded by the forest builder."""
import json
import math
from pathlib import Path
import time
import numpy as np
import sys
import hashlib
sys.path.insert(0,str(Path(RUNTIME).parents[1]))
from adaptive_selection import selection_indices
from render_contract import scene_members

last_frame = 0
drift = {}
particles = {}
levels = {}
reduced = {}
counts = {}
frame_times = []
last_metrics = 0
last_display = None
last_camera = None
last_target = None
assembly_nodes = None
slices = {}
runtime = Path(RUNTIME)
state_file = runtime / "state.json"
frame_file = runtime / "frame.jpg"
temporary_frame = runtime / "frame-next.jpg"


def load_particles(key, point_file):
    if key not in particles:
        with np.load(point_file) as data:
            points = data["points"].copy()
            colors = np.clip((data["color"] - .075) * 1.2, 0, 1)
            velocities = data["velocity"].copy()
            radii = data['radius'].copy()
            levels[key] = {budget: data[f'lod_{budget}'].copy() for budget in (6000,12000)
                           if f'lod_{budget}' in data}
        particles[key] = (points, colors, velocities, radii)
    return particles[key]


def sliced_particles(voice, stage):
    signature = (stage["fragment"], *stage["crop"], *stage["center"], *stage["matrix"],str(stage.get('selection')))
    cached = slices.get(voice)
    if cached and cached[0] == signature:
        return cached[1]
    key = stage["fragment"]
    points, colors, velocity, radii = load_particles(key, CARDS[key][3])
    if stage.get('selection'):
        selected=selection_indices(points,stage['selection'])
    else:
        lo, hi = float(points[:, 0].min()), float(points[:, 0].max())
        left, right = lo + (hi - lo) * np.asarray(stage["crop"])
        selected = (points[:, 0] >= left) & (points[:, 0] <= right)
    base = points[selected]
    matrix = np.asarray(stage["matrix"], dtype="f").reshape(3, 3)
    center = np.asarray(stage["center"], dtype="f")
    xyz = (base - center) @ matrix.T
    rgb = colors[selected]
    vel = velocity[selected] @ matrix.T
    result = (xyz.astype("f"), rgb, vel, radii[selected])
    slices[voice] = (signature, result)
    return result


def draw(network, name, voice, fragment, position, rotation, scale, state, now, index, stage=None, limit=None):
    card = network.op(name)
    if card is None:
        return False
    key = fragment
    previous = drift.get(voice, 0)
    loop = previous + .24 * (state["loops"].get(voice, 0) - previous)
    drift[voice] = loop
    hit_at, gain = state["hits"].get(voice, (0, 0))
    age = max(0, (now - hit_at) / .9)
    pulse = gain * math.sin(math.pi * age) ** .7 if age < 1 else 0
    preview = state.get("preview") or {}
    listening = 0.0
    if preview.get("fragment") == key:
        elapsed = now - preview.get("at", 0)
        remaining = preview.get("duration", 0) - elapsed
        if elapsed >= 0 and remaining > 0:
            listening = min(1, elapsed / .15, remaining / .25) * (.65 + .15 * math.sin(now * 5))
    energy = max(pulse, loop * .5, listening * .55)
    phase = index * 2.399
    breath = (.68 * math.sin(now * .62 + phase) + .32 * math.sin(now * .91 - phase)) * (1 - min(1, energy))
    if state.get('display',{}).get('mode') in ('edit','tag'):
        loop = pulse = listening = energy = breath = 0
    x, y, z = position
    rx, ry, rz = rotation
    card.par.tx = x + math.sin(now * 1.7 + x) * loop * .1 + breath * .015
    card.par.ty = y + math.sin(now * 1.15 + z) * loop * .06 + breath * .02
    card.par.tz = z
    card.par.rx = rx
    card.par.ry = ry + math.sin(now * .8) * loop * 2 + breath * .5
    card.par.rz = rz + pulse * 2.5 + listening * math.sin(now * 3) * .6
    card.par.sx = card.par.sy = card.par.sz = scale * (1 + energy * .025 + breath * .004)
    if stage:
        points, colors, velocities, radii = sliced_particles(voice, stage)
        if limit and len(points)>limit:
            chosen=np.linspace(0,len(points)-1,limit,dtype=int)
            points, colors, velocities, radii = points[chosen],colors[chosen],velocities[chosen],radii[chosen]
    else:
        points, colors, velocities, radii = load_particles(key, CARDS[key][3])
        if limit and len(points) > limit:
            cache_key = (key,limit)
            if cache_key not in reduced:
                chosen = levels[key].get(limit)
                if chosen is None:
                    chosen = np.linspace(0,len(points)-1,limit,dtype=int)
                reduced[cache_key] = (points[chosen], colors[chosen], velocities[chosen], radii[chosen])
            points, colors, velocities, radii = reduced[cache_key]
    counts[name] = len(points)
    if not len(points):
        card.render = False
        return False
    card.render = True
    channels = network.op(name + "_points")
    signature = (round(energy, 3), len(points), tuple(stage["crop"]) if stage else None,
                 tuple(stage["matrix"]) if stage else None, str(stage.get('selection')) if stage else None, key)
    if energy > 0 or channels.fetch("visual_state", None) != signature:
        fringe = (np.arange(len(points)) % 8 == 0).astype("f")[:, None]
        positions = points + velocities * (.22 * pulse + .06 * listening) * fringe
        positions[:, 2] += np.sin(points[:, 1] * 4 + points[:, 0] * 2 - now * 5) * energy * .025
        coverage = 1 if stage else min(1.4,(len(particles[key][0])/len(points))**.35)
        values = np.concatenate((positions, colors, (radii*coverage)[:,None]),axis=1)
        channels.store("values", np.ascontiguousarray(values.T))
        channels.store("visual_state", signature)
        channels.cook(force=True)
    return True


def ensure_assembly(network, name):
    card=network.op(name)
    if card is not None:
        return card
    channels=network.create(scriptCHOP,name+'_points')
    channels.par.callbacks=network.op('particle_channels').path
    channels.store('values',np.ones((7,1),dtype='f'))
    card=network.create(geometryCOMP,name)
    for child in list(card.children):
        child.destroy()
    positions=card.create(choptoSOP,'positions')
    positions.par.chop=channels.path
    positions.par.chanscope='chan1 chan2 chan3 chan4 chan5 chan6 chan7'
    positions.par.attscope='P(0) P(1) P(2) Cd(0) Cd(1) Cd(2) PointScale'
    primitive=card.create(convertSOP,'fine_particles')
    primitive.inputConnectors[0].connect(positions)
    primitive.par.totype='part'
    primitive.par.prtype='pointsprites'
    primitive.render=primitive.display=True
    card.par.material=network.op('fine_particles').path
    card.render=False
    index=int(name[8:]);card.nodeX=(index%12)*160;card.nodeY=-2200-(index//12)*220
    channels.nodeX=card.nodeX;channels.nodeY=card.nodeY-80
    return card


def onFrameStart(frame):
    global last_frame, last_metrics, last_display, last_camera, last_target, assembly_nodes
    now = time.time()
    if now - last_frame < .075 or not state_file.exists():
        return
    last_frame = now
    try:
        state = json.loads(state_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if now - state["updated"] > 2:
        return
    network = parent()
    camera = network.op("camera")
    camera.par.tx, camera.par.ty, camera.par.tz = state["camera"]
    target = network.op('target')
    target.par.tx, target.par.ty, target.par.tz = state.get('target', [0, 2, 0])
    camera.par.fov = math.degrees(2 * math.atan(math.tan(math.radians(43 / 2)) * state["aspect"]))
    camera.par.winy=-state.get('view_shift',0)
    render = network.op("forest_view")
    render.par.resolutionh = round(1280 / state["aspect"])
    display = state.get("display", {})
    performing = display.get("performing", False)
    mode = display.get('mode', 'perform' if performing else 'explore')
    editing = display.get("editing")
    poses=state.get('poses',{})
    names = []
    if assembly_nodes is None:
        assembly_nodes={node.name:node for node in network.children if node.name.startswith('assembly') and node.name[8:].isdigit()}
    for node in assembly_nodes.values():
        node.render = False
    for index, (key, (name, position, rotation, point_file)) in enumerate(CARDS.items()):
        visible = mode == 'explore'
        network.op(name).render = visible
        facing=tuple(map(math.degrees,poses[key])) if key in poses else rotation
        position = state.get('forest_positions', {}).get(key, position)
        if visible and draw(network, name, key, key, position, facing, 1, state, now, index,
                            limit=state.get('lod',{}).get(key)):
            names.append(name)
    voices = scene_members(display)
    reference = network.op('edit_reference')
    if reference:
        reference.render = False
    for voice in list(slices):
        if voice not in voices:
            del slices[voice]
    for index, (voice, stage) in enumerate(voices.items()):
        if stage['node'].startswith('assembly'):
            assembly_nodes[stage['node']]=ensure_assembly(network,stage['node'])
        limit=max(1500,min(36000,2_000_000//max(1,len(voices)))) if mode!='edit' else None
        if draw(network, stage["node"], voice, stage["fragment"], stage["position"], [0, 0, 0],
                stage["scale"], state, now, index, stage, limit=limit):
            names.append(stage["node"])
    references={stage['node'] for stage in voices.values() if stage.get('opacity')}
    facility_names=[name for name in names if name not in references and counts.get(name,0)>0]
    facility_count=len(facility_names)
    facility_points=sum(counts[name] for name in facility_names)
    # Explicit geometry selection prevents hidden source nodes leaking into the render.
    for i in range(6):
        name='tag_player_'+str(i+1)
        geo=network.op(name)
        marker=next((m for m in state.get('markers',[]) if m['id']=='P'+str(i+1)),None)
        if marker and geo is None:
            geo=network.create(geometryCOMP,name)
            for child in geo.children: child.destroy()
            sphere=geo.create(sphereSOP,'light_point');sphere.render=sphere.display=True
            mat=network.create(constantMAT,name+'_material');geo.par.material=mat.path
            geo.nodeX,geo.nodeY=i*170,-1650
            mat.nodeX,mat.nodeY=i*170,-1850
        if geo:
            geo.render=bool(marker)
            if marker:
                geo.par.tx,geo.par.ty,geo.par.tz=marker['position']
                geo.par.sx=geo.par.sy=geo.par.sz=marker['radius']*2
                color=marker['color'].lstrip('#')
                mat=network.op(name+'_material')
                mat.par.colorr,mat.par.colorg,mat.par.colorb=[int(color[k:k+2],16)/255 for k in (0,2,4)]
                names.append(name)
    render.par.geometry = " ".join(names) or "/__no_playing_facilities__"
    identity=(mode,round(state.get('view_shift',0),4),tuple((voice,stage['fragment'],*stage['crop']) for voice,stage in voices.items()))
    history=network.op('dream_history')
    motion=math.dist(state['camera'],last_camera) if last_camera else 0
    aim_motion=math.dist(state.get('target',[0,2,0]),last_target) if last_target else 0
    if identity!=last_display or motion>.25 or aim_motion>.35:
        history.par.resetpulse.pulse()
        last_display=identity
    last_camera=state['camera']
    last_target=state.get('target',[0,2,0])
    energized=bool(state.get('preview') or performing)
    network.op('dream_trail').par.vec0valuex=0 if mode=='edit' else .22 if motion>.045 else .72 if energized else .38
    finish = network.op("dream_finish")
    finish.cook(force=True)
    finish.save(str(temporary_frame), asynchronous=False)
    try:
        digest=hashlib.sha256(temporary_frame.read_bytes()).hexdigest()
        temporary_frame.replace(frame_file)
        ready=dict(scene_id=state.get('scene_id',''),facility_count=facility_count,
                   point_count=facility_points,marker_count=len(state.get('markers',[])),
                   sha256=digest,updated=time.time())
        next_ready=runtime/'frame-ready-next.json'
        next_ready.write_text(json.dumps(ready),encoding='utf-8')
        next_ready.replace(runtime/'frame-ready.json')
    except PermissionError:
        pass
    frame_times.append(time.time())
    while frame_times and frame_times[0] < time.time()-30:
        frame_times.pop(0)
    if now-last_metrics > 1:
        elapsed = frame_times[-1]-frame_times[0]
        metrics = dict(mode=mode, point_count=sum(counts.get(name,0) for name in names),
                       facility_count=facility_count,marker_count=len(state.get('markers',[])),
                       visible_objects=len(names), fps=(len(frame_times)-1)/elapsed if elapsed else 0,
                       updated=time.time())
        (runtime/'metrics.json').write_text(json.dumps(metrics),encoding='utf-8')
        last_metrics = now
