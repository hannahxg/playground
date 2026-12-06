"""Local, vision-led camera tag with server-authoritative voxel navigation."""
import base64
import json
import math
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections import deque
from itertools import product

import numpy as np
from scipy import ndimage
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra

from adaptive_selection import selection_indices
from scene import describe_slice
from assembly import dock
from hide_seek import HideSeekRules
from musical_statues import MusicalStatues

COLORS = ['#ffb667', '#77d6c1', '#a9bcff', '#f39dc4', '#d7df84', '#c3a2e8']
NEIGHBORS = [v for v in product((-1,0,1),repeat=3) if any(v)]
MODEL = 'qwen3.5:4b'


def turn_toward(direction, target, angle):
    target=target/max(np.linalg.norm(target),1e-8)
    cosine=float(np.clip(np.dot(direction,target),-1,1))
    separation=math.acos(cosine)
    if separation<=angle:return target.copy()
    axis=np.cross(direction,target)
    if np.linalg.norm(axis)<1e-7:
        axis=np.cross(direction,[0.,1,0])
        if np.linalg.norm(axis)<1e-7:axis=np.cross(direction,[1.,0,0])
    axis/=np.linalg.norm(axis)
    return direction*math.cos(angle)+np.cross(axis,direction)*math.sin(angle)+axis*np.dot(axis,direction)*(1-math.cos(angle))


def frozen_scene(tracks, fragments, audio, clouds):
    cards = {}
    for track in tracks:
        if track.get('mute') or track.get('volume', 0) <= 0:
            continue
        if track.get('mode') == 'step' and not any(track.get('steps', [])):
            continue
        piece = describe_slice(track, fragments, audio, clouds)
        if piece and piece['point_count']:
            piece.update(node='assembly'+str(track['slot']),
                         scale=fragments[piece['fragment']]['visual_fit']*1.35)
            cards[track['id']] = piece
    if len(cards) < 2:
        raise ValueError('Add at least two unmuted visual fragments before starting a game.')
    dock(cards, clouds)
    points = []
    for piece in cards.values():
        source = clouds[piece['fragment']]
        if piece.get('selection'):
            selected = selection_indices(source, piece['selection'])
        else:
            low, high = source[:,0].min(), source[:,0].max()
            left, right = low+(high-low)*np.array(piece['crop'])
            selected = np.flatnonzero((source[:,0]>=left)&(source[:,0]<=right))
        points.append((source[selected]-piece['center']) @ np.array(piece['matrix']).reshape(3,3).T
                      * piece['scale'] + piece['position'])
    return dict(mode='tag', performing=True, cards=cards, distance=12), np.concatenate(points)


class VoxelWorld:
    """Surface occupancy is an artistic approximation, not reconstructed solid geometry."""
    def __init__(self, points):
        points = np.asarray(points, dtype=float)
        if len(points) < 8 or not np.isfinite(points).all():
            raise ValueError('The selected fragments do not contain usable geometry.')
        low, high = points.min(axis=0), points.max(axis=0)
        span = float((high-low).max())
        if span < .1:
            raise ValueError('The collage is too small for a game.')
        self.cell = span/40
        self.origin = low-self.cell*4
        self.shape = tuple((np.ceil((high-low)/self.cell).astype(int)+9).tolist())
        occupied = np.zeros(self.shape, dtype=bool)
        indices = np.floor((points-self.origin)/self.cell).astype(int)
        occupied[tuple(indices.T)] = True
        self.surface = occupied
        self.blocked = ndimage.binary_dilation(occupied, iterations=1)
        for axis in range(3):
            for boundary in (0,-1):
                section = [slice(None)]*3; section[axis] = boundary
                self.blocked[tuple(section)] = True
        self.surface_distance = ndimage.distance_transform_edt(~occupied)
        self.flight_radius = 5.5
        # A surface-following shell, rather than the empty bounding box, is the play space.
        labels, count = ndimage.label(~self.blocked & (self.surface_distance<=self.flight_radius))
        if not count:
            raise ValueError('No connected flight space is available. Use a more open collage.')
        sizes = np.bincount(labels.ravel()); sizes[0] = 0
        self.free = labels == int(sizes.argmax())
        if int(self.free.sum()) < 150:
            raise ValueError('Not enough connected flight space. Use a more open collage.')
        self.cells = np.argwhere(self.free)
        self.gradients = np.array(np.gradient(self.surface_distance))
        near = self.cells[self.surface_distance[tuple(self.cells.T)] <= 3.4]
        self.spawns = near if len(near) >= 40 else self.cells
        self.nodes = np.full(self.shape,-1,dtype=np.int32)
        self.nodes[tuple(self.cells.T)] = np.arange(len(self.cells))
        self.points = self.origin+(self.cells+.5)*self.cell
        rows,columns,weights=[],[],[]
        penalty=1+.22*(self.surface_distance-2.6)**2
        for delta in NEIGHBORS:
            valid=np.ones(len(self.cells),dtype=bool)
            # Every touched face/edge must be free: diagonal moves cannot cut corners.
            for offset in product(*[(0,d) if d else (0,) for d in delta]):
                neighbor=self.cells+offset
                inside=np.all((neighbor>=0)&(neighbor<self.shape),axis=1)
                okay=np.zeros(len(self.cells),dtype=bool)
                okay[inside]=self.free[tuple(neighbor[inside].T)]
                valid &= okay
            source=self.cells[valid];destination=source+delta
            rows.append(self.nodes[tuple(source.T)])
            columns.append(self.nodes[tuple(destination.T)])
            weights.append(np.linalg.norm(delta)*.5*(penalty[tuple(source.T)]+penalty[tuple(destination.T)]))
        self.graph=coo_matrix((np.concatenate(weights),(np.concatenate(rows),np.concatenate(columns))),
                              shape=(len(self.cells),len(self.cells))).tocsr()

    def index(self, position):
        return tuple(np.floor((np.asarray(position)-self.origin)/self.cell).astype(int))

    def point(self, index):
        return self.origin+(np.asarray(index)+.5)*self.cell

    def allowed(self, index):
        return all(0<=index[a]<self.shape[a] for a in range(3)) and bool(self.free[index])

    def clear(self, start, end, sight=False):
        # Test every crossed voxel interval, including very short corner crossings.
        first=(np.asarray(start)-self.origin)/self.cell
        last=(np.asarray(end)-self.origin)/self.cell;delta=last-first
        events=[np.array([0.,1.])]
        for axis in range(3):
            if abs(delta[axis])<1e-10:continue
            planes=np.arange(math.floor(min(first[axis],last[axis]))+1,
                             math.ceil(max(first[axis],last[axis])))
            times=(planes-first[axis])/delta[axis]
            events.append(times[(times>0)&(times<1)])
        times=np.unique(np.concatenate(events))
        samples=np.r_[0.,1.,(times[:-1]+times[1:])*.5]
        indices=np.floor(first+samples[:,None]*delta).astype(int)
        if np.any(indices<0) or np.any(indices>=self.shape):return False
        grid = self.surface if sight else ~self.free
        return not bool(np.any(grid[tuple(indices.T)]))

    def distance(self, position):
        coordinate=(np.asarray(position)-self.origin)/self.cell-.5
        return float(ndimage.map_coordinates(self.surface_distance,coordinate[:,None],order=1,mode='nearest')[0])

    def tangent(self, position, forward):
        index=self.index(position)
        normal=self.gradients[(slice(None),*index)].copy()
        normal/=max(np.linalg.norm(normal),1e-8)
        tangent=forward-normal*np.dot(forward,normal)
        if np.linalg.norm(tangent)<.2:
            tangent=np.cross(normal,[0.,1,0])
        if np.linalg.norm(tangent)<.2:
            tangent=np.cross(normal,[1.,0,0])
        return tangent/max(np.linalg.norm(tangent),1e-8)

    def tree(self, start):
        index=self.index(start)
        if not self.allowed(index): return None
        return dijkstra(self.graph,indices=int(self.nodes[index]),return_predecessors=True)

    def smooth(self, start, route):
        """Shorten and round actual collision-checked routes, not just their drawn traces."""
        anchors=[np.asarray(start)];cursor=0
        while cursor<len(route):
            chosen=cursor
            for index in range(len(route)-1,cursor-1,-1):
                a,b=anchors[-1],route[index]
                if not self.clear(a,b): continue
                # Do not shortcut a contour route out into distant empty air.
                limit=max(3.8,self.distance(a),self.distance(b))+.1
                if max(self.distance(a+(b-a)*t) for t in np.linspace(0,1,7))<=limit:
                    chosen=index;break
            anchors.append(np.asarray(route[chosen]));cursor=chosen+1
        result=[anchors[0]]
        for i in range(1,len(anchors)-1):
            a,b,c=anchors[i-1:i+2]
            ab,bc=b-a,c-b
            trim=min(np.linalg.norm(ab)*.42,np.linalg.norm(bc)*.42,self.cell*2)
            rounded=None
            for fraction in (1.,.5,.25):
                left=b-ab/max(np.linalg.norm(ab),1e-8)*trim*fraction
                right=b+bc/max(np.linalg.norm(bc),1e-8)*trim*fraction
                curve=[(1-t)**2*left+2*(1-t)*t*b+t*t*right for t in np.linspace(0,1,9)]
                chain=[result[-1],*curve,c]
                if all(self.clear(x,y) for x,y in zip(chain,chain[1:])):
                    rounded=curve;break
            result.extend(rounded if rounded is not None else [b])
        if len(anchors)>1: result.append(anchors[-1])
        return [p for p,q in zip(result[1:],result) if np.linalg.norm(p-q)>1e-7]

    def path(self, start, goal, tree=None):
        first,last=self.index(start),self.index(goal)
        if not self.allowed(first) or not self.allowed(last):
            return []
        distances,previous=self.tree(start) if tree is None else tree
        source,target=int(self.nodes[first]),int(self.nodes[last])
        if not math.isfinite(distances[target]): return []
        ids=[target]
        while ids[-1]!=source:
            parent=int(previous[ids[-1]])
            if parent<0:return []
            ids.append(parent)
        raw=[self.points[i] for i in ids[::-1]]+[np.asarray(goal)]
        return self.smooth(start,raw)

    def local_route(self, position, direction, history, tree, avoid=()):
        delta=(self.points-position)/self.cell
        length=np.linalg.norm(delta,axis=1)
        candidates=np.flatnonzero((length>=5)&(length<=12))
        for point in avoid:
            candidates=candidates[np.linalg.norm(self.points[candidates]-point,axis=1)>self.cell*3]
        if not len(candidates): return []
        alignment=delta[candidates]@direction/length[candidates]
        clearance=self.surface_distance[tuple(self.cells[candidates].T)]
        score=alignment*3-.2*abs(length[candidates]-10)-.5*abs(clearance-2.6)
        if history:
            recent=np.asarray(history)[-50::5]
            visited=np.min(np.linalg.norm(self.points[candidates,None,:]-recent[None,:,:],axis=2),axis=1)/self.cell
            score+=np.minimum(visited,3)*.45
        for index in candidates[np.argsort(score)[-6:][::-1]]:
            route=self.path(position,self.points[index],tree)
            chain=[position,*route]
            if route and sum(np.linalg.norm(b-a) for a,b in zip(chain,chain[1:]))<=self.cell*20:
                return route
        return []


def ollama_decide(ticket, image):
    schema = {'type':'object', 'properties':{
        'action':{'type':'string','enum':[o['id'] for o in ticket['options']]},
        'reason':{'type':'string'}}, 'required':['action','reason'], 'additionalProperties':False}
    hide = ticket.get('game_mode') == 'hide_and_seek'
    statues = ticket.get('game_mode') == 'musical_statues'
    rules = (
        'You are a camera player in 3D playground Hide and Seek. '
        'During hiding, hiders choose cover actions and then hide_here; stay still once hidden. '
        'During seeking, the seeker searches and inspects currently visible hiders. '
        'Hold your view on a visible hider to let the server confirm a find. You cannot declare a find yourself. '
        'Only IDs in visible_players are visible players. Colored equipment paint is not a player. '
        'If visible_players is empty while seeking, choose search_shelter or movement and scan actions, not waiting. '
        'There are no sound hints. Do not pursue or move any hider during seeking. '
    ) if hide else (
        'You are a camera player in a 3D playground Tag game. '
        'The seeker pursues runners; runners evade the seeker and use occlusion. '
        'Prefer follow_surface or curve actions for exploration, and pursuit when a runner is visible. '
        'Prefer movement to waiting. '
    )
    if statues:
        rules = ('You are one of six camera performers in Musical Statues, not a seeker or a runner. '
                 'Choose an expressive safe route following the nearby fragment surface or curling around an edge. '
                 'The system broadcasts musical starts and freezes to all performers together. '
                 'Never invent hearing audio, human limbs, a winner or eliminated players. '
                 'Prefer movement over standing still; each camera has its own movement choices. ')
    prompt = dict(role=ticket['role'], memory=ticket['memory'],
                  visible_players=ticket['visible'], legal_actions=ticket['options'])
    if hide or statues:
        prompt.update(game_mode=ticket['game_mode'], phase=ticket['phase'])
    request = dict(model=MODEL, stream=False, think=False, keep_alive='5m', format=schema,
        options=dict(num_ctx=4096,num_predict=160,temperature=.4), messages=[
            {'role':'system','content':
             rules+'No human figures exist. '
             'Colored lights are players. You float and can move vertically. '
             'Stay close to the playground fragments: follow their surfaces, curl around edges and use gaps. '
             'Choose one legal action using ONLY your current image, local observations and memory. '
             'Do not invent unseen player positions. Inspect nearby surfaces when a new route is needed. '
             'Give a short English action reason, not hidden reasoning.'},
            {'role':'user','content':json.dumps(prompt),'images':[image]}])
    req = urllib.request.Request('http://127.0.0.1:11434/api/chat',
                                 data=json.dumps(request).encode(),
                                 headers={'Content-Type':'application/json'})
    # A local-only endpoint, no inherited HTTP proxy and no cloud fallback.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=90) as response:
        value = json.load(response)
    result = json.loads(value['message']['content'])
    if not isinstance(result, dict) or result.get('action') not in schema['properties']['action']['enum']:
        raise ValueError('Qwen returned an unavailable action.')
    reason = result.get('reason')
    if not isinstance(reason,str) or not reason.strip() or len(reason)>800:
        raise ValueError('Qwen returned an invalid action explanation.')
    return result


class TagGame:
    def __init__(self, scene_builder, decide=ollama_decide, on_tag=None, threaded=True, clock=time.monotonic, music=None):
        self.scene_builder, self.decide, self.on_tag = scene_builder, decide, on_tag
        self.clock = clock; self.lock = threading.RLock()
        self.session = ''; self.generation = 0; self.status = 'idle'; self.players = []
        self.scene = None; self.world = None; self.ticket = None; self.busy = False
        self.events = deque(maxlen=40); self.cursor = 0; self.tags = 0; self.elapsed = 0.
        self.last_tick = self.clock(); self.heartbeat = self.clock(); self.protected_until = 0
        self.event_serial = 0
        self.last_pair = None
        self.game_mode = 'tag'
        self.hide = None
        self.statues = None
        self.music = music
        if threaded:
            threading.Thread(target=self._run,daemon=True,name='camera-tag').start()

    def _run(self):
        while True:
            time.sleep(.04)
            with self.lock:
                self._tick()

    def control(self, operation, count=6, game_mode=None):
        with self.lock:
            if game_mode is not None and game_mode not in ('tag', 'hide_and_seek', 'musical_statues'):
                raise ValueError('Choose Tag, Hide and Seek, or Musical Statues.')
            if operation in ('start', 'reset') and (count != 6 or isinstance(count, bool)):
                raise ValueError('Camera games use six players.')
            if self.session and game_mode is not None and game_mode != self.game_mode:
                raise ValueError('Close the current game before choosing another game.')
            if operation == 'start' and self.status in ('paused','running'):
                if self.statues:
                    self.statues.resume(self)
                    self.status = 'running'
                    for player in self.players:
                        player['error'] = ''
                    self.last_tick = self.heartbeat = self.clock()
                    return self.snapshot()
                self.status = 'running'; self._invalidate()
                for p in self.players:
                    p['error'] = ''
                    p['status'] = 'found' if p.get('found') else 'hidden' if p.get('settled') else 'ready'
                    if self.hide:
                        if self.hide.phase == 'hiding' and p['role'] == 'seeker':
                            p['status'] = 'counting'
                        elif self.hide.phase == 'seeking' and p['role'] == 'hider':
                            p['status'] = 'found' if p.get('found') else 'hidden'
            elif operation in ('start','reset'):
                if count != 6 or isinstance(count,bool):
                    raise ValueError('Camera Tag uses six players.')
                scene, points = self.scene_builder()
                world = VoxelWorld(points)
                rng = np.random.default_rng(11)
                chosen = [world.spawns[rng.integers(len(world.spawns))]]
                for _ in range(1,count):
                    distance = np.min(np.linalg.norm(world.spawns[:,None,:]-np.array(chosen)[None,:,:],axis=2),axis=1)
                    candidates = np.flatnonzero((distance>=5.5)&(distance<=18))
                    if not len(candidates):
                        raise ValueError('The collage cannot provide separated spawn points for these players.')
                    chosen.append(world.spawns[int(rng.choice(candidates))])
                selected_mode = game_mode or (self.game_mode if self.session else 'tag')
                hide = HideSeekRules(world, chosen) if selected_mode == 'hide_and_seek' else None
                statues = MusicalStatues(self.music) if selected_mode == 'musical_statues' else None
                if statues:
                    # Validate Live support before replacing an existing round.
                    status = self.music.game_music_status(statues.session)
                    if not status['connected'] or not status['supported']:
                        raise ValueError('Update PlaygroundLive, restart Ableton and connect it before starting Musical Statues.')
                if self.statues:
                    self.statues.close()
                self._invalidate(); self.session = uuid.uuid4().hex
                self.game_mode, self.hide = selected_mode, hide
                self.statues = statues
                self.scene, self.world = scene, world
                self.scene['distance'] = max(4,float(np.linalg.norm(np.ptp(points,axis=0)))*1.15)
                self.players = []
                for i,c in enumerate(chosen):
                    p = world.point(c); toward = world.point(chosen[1 if i==0 else 0])-p
                    if i: toward = -toward
                    toward /= np.linalg.norm(toward)
                    self.players.append(dict(id=f'P{i+1}',color=COLORS[i],position=p,
                        direction=toward,gaze=toward.copy(),velocity=np.zeros(3),
                        progress_position=p.copy(),progress_at=0.,blocked_goals=deque(maxlen=4),
                        role='seeker' if i==0 else 'runner',path=[],
                        memory=deque(maxlen=5),trail=deque([p.tolist()],maxlen=420),
                        action='Observe',reason='Waiting for a local Qwen decision.',
                        status='ready',error='',decisions=0,latency=None,last_decision=-100))
                self.status = 'running' if operation=='start' else 'paused'
                self.events.clear(); self.tags = 0; self.cursor = 0; self.elapsed = 0.
                self.protected_until = 3.; self.event_serial = 0
                self.last_pair = None
                if self.hide:
                    self.hide.game_elapsed = self.elapsed
                    self.hide.begin(self)
                if self.statues:
                    self.statues.begin(self, paused=operation == 'reset')
            elif operation == 'pause':
                if self.session:
                    if self.statues:
                        self.statues.pause(self)
                    self.status = 'paused'; self._invalidate()
            elif operation == 'close':
                if self.statues:
                    self.statues.close()
                self.status = 'idle'; self._invalidate(); self.session = ''
                self.players = []; self.scene = None; self.world = None
                self.hide = None
                self.statues = None
            else:
                raise ValueError('Unknown game operation.')
            self.last_tick = self.heartbeat = self.clock()
            return self.snapshot()

    def _invalidate(self):
        self.generation += 1; self.ticket = None
        for player in self.players:
            player['path'] = []
            player['velocity']=np.zeros(3)
            if player['status'] in ('thinking','observing','moving'):
                player['status'] = 'ready'

    def _move(self, player, dt):
        cell=self.world.cell;position=player['position'];route=player['path']
        while route and np.linalg.norm(route[0]-position)<cell*.28 and (
                len(route)==1 or self.world.clear(position,route[1])):
            route.pop(0)
        speed=cell*(3.2 if player['role']=='seeker' else 2.8)
        desired=np.zeros(3)
        if route:
            # Look ahead along the rounded route, reducing speed near its end.
            target=route[0];remaining=0.;previous=position;look=speed*.55
            for point in route:
                length=float(np.linalg.norm(point-previous));remaining+=length
                if look>0:
                    candidate=previous+(point-previous)*min(1,look/max(length,1e-8))
                    if self.world.clear(position,candidate):target=candidate
                    look-=length
                previous=point
            delta=target-position;length=float(np.linalg.norm(delta))
            stopping=remaining
            if len(route)>1 and not self.world.clear(position,route[1]):
                stopping=min(stopping,np.linalg.norm(route[0]-position))
            desired=delta/max(length,1e-8)*min(length*2,speed,math.sqrt(max(0,2*cell*6*stopping)))
        velocity=player['velocity']
        change=desired-velocity;length=float(np.linalg.norm(change))
        velocity=velocity+change*min(1-math.exp(-8*dt),cell*6*dt/max(length,1e-8))
        destination=position+velocity*dt
        if self.world.clear(position,destination):
            player['position']=destination
            player['velocity']=velocity
        else:
            # A safety stop has priority over smoothing. Replan rather than cross a surface.
            player['velocity']=np.zeros(3)
            if route and self.world.clear(position,route[0]):
                delta=route[0]-position;length=np.linalg.norm(delta)
                player['position']=position+delta*min(1,cell*dt/max(length,1e-8))
            else:
                player['path']=self.world.path(position,route[-1]) if route else []
        if np.linalg.norm(player['velocity'])>cell*.12 and not player['action'].startswith('look_'):
            player['gaze']=player['velocity']/np.linalg.norm(player['velocity'])
        player['direction']=turn_toward(player['direction'],player['gaze'],dt*2.4)
        if np.linalg.norm(player['position']-player['progress_position'])>cell*.35:
            player['progress_position']=player['position'].copy();player['progress_at']=self.elapsed
        elif player['path'] and self.elapsed-player['progress_at']>2.5:
            # Ask Qwen again when a narrow corner prevents progress; do not loop forever.
            player['blocked_goals'].append((player['path'][-1].copy(),self.elapsed+18))
            player['path']=[];player['velocity']=np.zeros(3)
            player['memory'].append('A narrow corner blocked the last route. Choose a different nearby contour.')
        if not player['path'] and player['status']=='moving':player['status']='ready'
        if np.linalg.norm(np.asarray(player['trail'][-1])-player['position'])>cell*.16:
            player['trail'].append(player['position'].tolist())

    def _tick(self):
        now = self.clock(); dt = min(.12,max(0,now-self.last_tick)); self.last_tick = now
        if self.statues and now-self.heartbeat <= 12:
            self.statues.keepalive()
        if self.status != 'running': return
        if now-self.heartbeat > 12:
            if self.statues:
                self.statues.pause(self, release=True)
            self.status = 'paused'; self._invalidate(); return
        self.elapsed += dt
        if self.statues:
            self.statues.advance(self, dt)
            return
        if self.hide:
            self.hide.advance(self, dt)
            return
        for player in self.players:
            self._move(player,dt)
        if self.elapsed < self.protected_until: return
        if self.last_pair:
            a,b=(next(p for p in self.players if p['id']==key) for key in self.last_pair)
            if np.linalg.norm(a['position']-b['position'])>self.world.cell*3:
                self.last_pair=None
        seeker = next(p for p in self.players if p['role']=='seeker')
        for runner in self.players:
            if runner is seeker: continue
            if self.last_pair and {seeker['id'],runner['id']}==set(self.last_pair): continue
            if np.linalg.norm(seeker['position']-runner['position'])<=self.world.cell*1.5 and \
                    self.world.clear(seeker['position'],runner['position'],sight=True):
                seeker['role']='runner'; runner['role']='seeker'
                self.tags += 1; self.protected_until=self.elapsed+3
                self.last_pair=(seeker['id'],runner['id'])
                self._invalidate(); self.event_serial+=1
                self.events.append(dict(id=self.event_serial,at=round(self.elapsed,2),
                    text=f"{seeker['id']} tagged {runner['id']}",seeker=runner['id']))
                for p in self.players:
                    p['memory'].append(f"Tag: {runner['id']} is now the seeker.")
                if self.on_tag:
                    threading.Thread(target=self.on_tag,daemon=True).start()
                break

    def visible(self, player):
        if self.hide and self.hide.phase == 'hiding' and player['role'] == 'seeker':
            return []
        found=[]
        for other in self.players:
            if other is player: continue
            if self.hide and player['role'] == 'seeker' and other.get('found'):
                continue
            delta=other['position']-player['position']; distance=float(np.linalg.norm(delta))
            if distance<1e-7 or (distance<=self.world.cell*25 and
                np.dot(delta/max(distance,1e-7),player['direction'])>=math.cos(math.radians(32)) and
                self.world.clear(player['position'],other['position'],sight=True)):
                found.append(other['id'])
        return found

    def _options(self, player):
        if self.hide and player['role'] == 'hider':
            return self.hide.hider_options(player)
        forward=player['direction'].copy()
        right=np.cross(forward,[0,1,0])
        if np.linalg.norm(right)<.1: right=np.array([1.,0,0])
        right/=np.linalg.norm(right)
        directions=dict(forward=forward,back=-forward,left=-right,right=right,
                        up=np.array([0.,1,0]),down=np.array([0.,-1,0]))
        tangent=self.world.tangent(player['position'],forward)
        side=np.cross(tangent,[0.,1,0])
        if np.linalg.norm(side)<.2:side=right
        directions.update(follow_surface=tangent,curve_left=tangent-side*.8,curve_right=tangent+side*.8)
        options=[]; paths={}
        tree=self.world.tree(player['position'])
        avoid=[point for point,until in player['blocked_goals'] if until>self.elapsed]
        for name, direction in directions.items():
            direction=direction/max(np.linalg.norm(direction),1e-8)
            route=self.world.local_route(player['position'],direction,list(player['trail']),tree,avoid)
            if route:
                paths[name]=route
                description={'follow_surface':'Follow the nearby fragment contour.',
                    'curve_left':'Curl left around nearby fragment edges.',
                    'curve_right':'Curl right around nearby fragment edges.'}.get(name,f'Fly {name}, keeping close to the fragments.')
                options.append(dict(id=name,description=description))
        for other in self.players:
            if other['id'] in self.visible(player) and other['role']=='runner' and player['role']=='seeker':
                offset=other['position']-player['position'];length=np.linalg.norm(offset)
                goal=player['position']+offset*min(1,self.world.cell*9/max(length,1e-8))
                if not self.world.allowed(self.world.index(goal)):goal=other['position']
                route=self.world.path(player['position'],goal,tree)
                if route and all(np.linalg.norm(route[-1]-point)>self.world.cell*3 for point in avoid):
                    key='pursue_'+other['id']; paths[key]=route
                    options.append(dict(id=key,description=f"Pursue the currently visible {other['id']} {other['color']}."))
        for name in ('look_left','look_right','look_up','look_down','wait'):
            options.append(dict(id=name,description=name.replace('_',' ')))
        if self.hide:
            visible_players = self.visible(player)
            search, routes = self.hide.search_options(player)
            options = search+options
            paths.update(routes)
            if not visible_players:
                options = [option for option in options if option['id'] != 'wait']
            for key in visible_players:
                options.insert(0, dict(id='inspect_'+key, description='Look at the currently visible '+key+' and hold the view to confirm.'))
            for option in options:
                if option['id'] == 'wait':
                    option['description'] = 'Hold your camera still to confirm any visible hider.'
        if self.statues:
            options = [option for option in options if option['id'] in paths]
            if not options:
                options = [dict(id='look_left', description='Turn to inspect a different nearby surface.')]
        return options,paths

    def _observation(self):
        if self.status!='running' or self.busy: return None
        if self.ticket:
            if self.clock()-self.ticket['created']<8: return self.ticket
            self.players[self.ticket['index']]['status']='ready'; self.ticket=None
        for offset in range(len(self.players)):
            index=(self.cursor+offset)%len(self.players); player=self.players[index]
            if self.hide and not self.hide.eligible(player):
                continue
            if self.statues and not self.statues.eligible(player):
                continue
            chain=[player['position'],*player['path']]
            remaining=sum(np.linalg.norm(b-a) for a,b in zip(chain,chain[1:]))
            # Ask before arrival so the current Qwen-authorized leg can keep moving during inference.
            if player['error'] or remaining>self.world.cell*3.5 or self.elapsed-player['last_decision']<.8: continue
            options,paths=self._options(player)
            visible=[dict(id=p['id'],color=p['color'],role=p['role']) for p in self.players
                     if p['id'] in self.visible(player)]
            self.ticket=dict(id=uuid.uuid4().hex,session=self.session,generation=self.generation,
                index=index,player=player['id'],role=player['role'],options=options,paths=paths,
                visible=visible,memory=list(player['memory']),position=player['position'].tolist(),
                direction=player['direction'].tolist(),created=self.clock())
            if self.hide:
                self.ticket.update(game_mode=self.game_mode, phase=self.hide.phase, round=self.hide.round)
            if self.statues:
                self.ticket.update(game_mode=self.game_mode, phase=self.statues.phase)
            player['status']='observing'; self.cursor=(index+1)%len(self.players)
            return self.ticket
        return None

    def snapshot(self, heartbeat=False):
        with self.lock:
            if heartbeat: self.heartbeat=self.clock()
            ticket=self._observation()
            public_ticket={k:v for k,v in ticket.items() if k not in ('paths','created','index')} if ticket else None
            players=[]
            for p in self.players:
                players.append({**{k:p[k] for k in ('id','color','role','action','reason','status','error','decisions','latency')},
                    'found':bool(p.get('found')),
                    'position':p['position'].tolist(),'direction':p['direction'].tolist(),
                    'trail':list(p['trail']),'visible':self.visible(p)})
            return dict(session=self.session,status=self.status,model=MODEL,players=players,
                game_mode=self.game_mode, **(self.statues.snapshot(self) if self.statues else self.hide.snapshot() if self.hide else
                    dict(phase='tag', round=0, phase_remaining=0, found_count=0, found_order=[], outcome='')),
                elapsed=round(self.elapsed,2),tags=self.tags,events=list(self.events),
                observation=public_ticket,thinking=self.busy,
                cell=self.world.cell if self.world else 0,
                bounds=[self.world.origin.tolist(),(self.world.origin+np.array(self.world.shape)*self.world.cell).tolist()]
                    if self.world else None, scene=self.scene)

    def submit(self, session, ticket_id, image):
        if not isinstance(image,str) or not 20<=len(image)<=220000:
            raise ValueError('A small camera JPEG is required.')
        try:
            raw=base64.b64decode(image,validate=True)
            if not raw.startswith(b'\xff\xd8'): raise ValueError
        except (ValueError,TypeError):
            raise ValueError('Invalid camera JPEG.') from None
        with self.lock:
            ticket=self.ticket
            if self.status!='running' or self.busy or not ticket or \
                    ticket['id']!=ticket_id or session!=self.session:
                return False
            self.busy=True; self.ticket=None
            self.players[ticket['index']]['status']='thinking'
        threading.Thread(target=self._infer,args=(ticket,image),daemon=True,name='local-qwen').start()
        return True

    def _infer(self, ticket, image):
        started=self.clock(); result=None; error=''
        try:
            result=self.decide(ticket,image)
            if result.get('action') not in [o['id'] for o in ticket['options']]:
                raise ValueError('Qwen returned an unavailable action.')
        except Exception as exc:
            error='Local Qwen unavailable or invalid reply. Pause and resume to retry. '+str(exc)[:180]
        with self.lock:
            self.busy=False
            if self.status!='running' or ticket['session']!=self.session or ticket['generation']!=self.generation:
                return
            p=self.players[ticket['index']]; p['latency']=round(self.clock()-started,2)
            p['last_decision']=self.elapsed
            if error:
                p['status']='error'; p['error']=error
                if self.hide:
                    self.status='paused'; self._invalidate()
                if self.statues:
                    self.statues.notice = 'Local Qwen needs a retry. Resume to try again.'
                    self.statues.pause(self)
                    self.status = 'paused'
                return
            action=result['action']; reason=str(result['reason'])[:240]
            p['path']=ticket['paths'].get(action,[])
            if p['path'] and any(until>self.elapsed and np.linalg.norm(p['path'][-1]-point)<self.world.cell*3
                                 for point,until in p['blocked_goals']):
                p['path']=[];p['status']='ready';return
            if p['path'] and np.linalg.norm(p['position']-ticket['position'])>self.world.cell*.1:
                p['path']=self.world.path(p['position'],p['path'][-1])
            if p['path']:
                p['progress_at']=self.elapsed;p['progress_position']=p['position'].copy()
            if action.startswith('look_'):
                direction=p['direction']
                yaw=math.atan2(direction[0],direction[2]); pitch=math.asin(float(np.clip(direction[1],-.95,.95)))
                yaw+=.65 if action=='look_left' else -.65 if action=='look_right' else 0
                pitch=np.clip(pitch+(.45 if action=='look_up' else -.45 if action=='look_down' else 0),-.95,.95)
                p['gaze']=np.array([math.sin(yaw)*math.cos(pitch),math.sin(pitch),math.cos(yaw)*math.cos(pitch)])
            if self.hide and action.startswith('inspect_'):
                key = action[len('inspect_'):]
                other = next((other for other in self.players if other['id'] == key), None)
                if other is not None and key in self.visible(p):
                    direction = other['position']-p['position']
                    p['gaze'] = direction/max(np.linalg.norm(direction), 1e-8)
            if self.hide and action == 'hide_here' and self.hide.covered(p):
                p['settled'] = True
                p['velocity'] = np.zeros(3)
            p.update(action=action,reason=reason,status='moving' if p['path'] else 'ready',error='')
            if p.get('settled'):
                p['status'] = 'hidden'
            p['decisions']+=1
            p['memory'].append(f"Saw {', '.join(v['id']+' '+v['role'] for v in ticket['visible']) or 'no players'}. "
                               f"Chose {action}: {reason}")
