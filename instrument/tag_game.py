"""Local, vision-led camera tag with server-authoritative voxel navigation."""
import base64
import heapq
import json
import math
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections import deque

import numpy as np
from scipy import ndimage

from adaptive_selection import selection_indices
from scene import describe_slice
from assembly import dock

COLORS = ['#ffb667', '#77d6c1', '#a9bcff', '#f39dc4', '#d7df84', '#c3a2e8']
NEIGHBORS = [(1,0,0),(-1,0,0),(0,1,0),(0,-1,0),(0,0,1),(0,0,-1)]
MODEL = 'qwen3.5:4b'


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
        raise ValueError('Add at least two unmuted visual fragments before starting Tag.')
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
        self.cell = span/24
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
        labels, count = ndimage.label(~self.blocked)
        if not count:
            raise ValueError('No connected flight space is available. Use a more open collage.')
        sizes = np.bincount(labels.ravel()); sizes[0] = 0
        self.free = labels == int(sizes.argmax())
        if int(self.free.sum()) < 150:
            raise ValueError('Not enough connected flight space. Use a more open collage.')
        self.cells = np.argwhere(self.free)
        distance = ndimage.distance_transform_edt(~occupied)
        near = self.cells[distance[tuple(self.cells.T)] <= 4.5]
        self.spawns = near if len(near) >= 40 else self.cells

    def index(self, position):
        return tuple(np.floor((np.asarray(position)-self.origin)/self.cell).astype(int))

    def point(self, index):
        return self.origin+(np.asarray(index)+.5)*self.cell

    def allowed(self, index):
        return all(0<=index[a]<self.shape[a] for a in range(3)) and bool(self.free[index])

    def clear(self, start, end, sight=False):
        delta = np.asarray(end)-start
        steps = max(1, int(np.linalg.norm(delta)/self.cell*5)+1)
        grid = self.surface if sight else ~self.free
        for t in np.linspace(0,1,steps+1):
            index = self.index(np.asarray(start)+delta*t)
            if not all(0<=index[a]<self.shape[a] for a in range(3)) or grid[index]:
                return False
        return True

    def path(self, start, goal):
        start, goal = self.index(start), self.index(goal)
        if not self.allowed(start) or not self.allowed(goal):
            return []
        queue = [(0,start)]; previous = {}; cost = {start:0}
        while queue:
            _, current = heapq.heappop(queue)
            if current == goal:
                route = [current]
                while current in previous:
                    current = previous[current]; route.append(current)
                return [self.point(c) for c in route[-2::-1]]
            for delta in NEIGHBORS:
                neighbor = tuple(current[a]+delta[a] for a in range(3))
                score = cost[current]+1
                if self.allowed(neighbor) and score < cost.get(neighbor, math.inf):
                    cost[neighbor] = score; previous[neighbor] = current
                    priority = score+sum(abs(neighbor[a]-goal[a]) for a in range(3))
                    heapq.heappush(queue, (priority,neighbor))
        return []


def ollama_decide(ticket, image):
    schema = {'type':'object', 'properties':{
        'action':{'type':'string','enum':[o['id'] for o in ticket['options']]},
        'reason':{'type':'string'}}, 'required':['action','reason'], 'additionalProperties':False}
    prompt = dict(role=ticket['role'], memory=ticket['memory'],
                  visible_players=ticket['visible'], legal_actions=ticket['options'])
    request = dict(model=MODEL, stream=False, think=False, keep_alive='5m', format=schema,
        options=dict(num_ctx=4096,num_predict=160,temperature=.4), messages=[
            {'role':'system','content':
             'You are a camera player in a 3D playground Tag game. No human figures exist. '
             'Colored lights are players. You float and can move vertically. '
             'The seeker pursues runners; runners evade the seeker and use occlusion. '
             'Choose one legal action using ONLY your current image, local observations and memory. '
             'Do not invent unseen player positions. Inspect turns help find lost players. '
             'Prefer movement to waiting. Give a short English action reason, not hidden reasoning.'},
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
    def __init__(self, scene_builder, decide=ollama_decide, on_tag=None, threaded=True, clock=time.monotonic):
        self.scene_builder, self.decide, self.on_tag = scene_builder, decide, on_tag
        self.clock = clock; self.lock = threading.RLock()
        self.session = ''; self.generation = 0; self.status = 'idle'; self.players = []
        self.scene = None; self.world = None; self.ticket = None; self.busy = False
        self.events = deque(maxlen=40); self.cursor = 0; self.tags = 0; self.elapsed = 0.
        self.last_tick = self.clock(); self.heartbeat = self.clock(); self.protected_until = 0
        self.event_serial = 0
        self.last_pair = None
        if threaded:
            threading.Thread(target=self._run,daemon=True,name='camera-tag').start()

    def _run(self):
        while True:
            time.sleep(.04)
            with self.lock:
                self._tick()

    def control(self, operation, count=2):
        with self.lock:
            if operation == 'start' and self.status in ('paused','running'):
                self.status = 'running'; self._invalidate()
                for p in self.players:
                    p['error'] = ''; p['status'] = 'ready'
            elif operation in ('start','reset'):
                if count not in (2,6) or isinstance(count,bool):
                    raise ValueError('Choose two or six players.')
                scene, points = self.scene_builder()
                world = VoxelWorld(points)
                rng = np.random.default_rng(11)
                chosen = [world.spawns[rng.integers(len(world.spawns))]]
                for _ in range(1,count):
                    distance = np.min(np.linalg.norm(world.spawns[:,None,:]-np.array(chosen)[None,:,:],axis=2),axis=1)
                    candidates = np.flatnonzero((distance>=4)&(distance<=10))
                    if not len(candidates):
                        raise ValueError('The collage cannot provide separated spawn points for these players.')
                    chosen.append(world.spawns[int(rng.choice(candidates))])
                self._invalidate(); self.session = uuid.uuid4().hex
                self.scene, self.world = scene, world
                self.scene['distance'] = max(4,float(np.linalg.norm(np.ptp(points,axis=0)))*1.15)
                self.players = []
                for i,c in enumerate(chosen):
                    p = world.point(c); toward = world.point(chosen[1 if i==0 else 0])-p
                    if i: toward = -toward
                    toward /= np.linalg.norm(toward)
                    self.players.append(dict(id=f'P{i+1}',color=COLORS[i],position=p,
                        direction=toward,role='seeker' if i==0 else 'runner',path=[],
                        memory=deque(maxlen=5),trail=deque([p.tolist()],maxlen=180),
                        action='Observe',reason='Waiting for a local Qwen decision.',
                        status='ready',error='',decisions=0,latency=None,last_decision=-100))
                self.status = 'running' if operation=='start' else 'paused'
                self.events.clear(); self.tags = 0; self.cursor = 0; self.elapsed = 0.
                self.protected_until = 3.; self.event_serial = 0
                self.last_pair = None
            elif operation == 'pause':
                if self.session:
                    self.status = 'paused'; self._invalidate()
            elif operation == 'close':
                self.status = 'idle'; self._invalidate(); self.session = ''
                self.players = []; self.scene = None; self.world = None
            else:
                raise ValueError('Unknown game operation.')
            self.last_tick = self.heartbeat = self.clock()
            return self.snapshot()

    def _invalidate(self):
        self.generation += 1; self.ticket = None
        for player in self.players:
            player['path'] = []
            if player['status'] in ('thinking','observing'):
                player['status'] = 'ready'

    def _tick(self):
        now = self.clock(); dt = min(.12,max(0,now-self.last_tick)); self.last_tick = now
        if self.status != 'running': return
        if now-self.heartbeat > 12:
            self.status = 'paused'; self._invalidate(); return
        self.elapsed += dt
        for player in self.players:
            remaining = self.world.cell*(3.2 if player['role']=='seeker' else 2.8)*dt
            while player['path'] and remaining>0:
                delta = player['path'][0]-player['position']; length = float(np.linalg.norm(delta))
                if length<1e-7:
                    player['path'].pop(0); continue
                destination = player['path'][0] if length<=remaining else player['position']+delta/length*remaining
                if not self.world.clear(player['position'],destination):
                    player['path']=[]; break
                if length>.00001:
                    player['direction'] = delta/length
                player['position'] = destination.copy(); remaining -= min(remaining,length)
                if np.linalg.norm(destination-player['path'][0])<1e-7:
                    player['path'].pop(0)
            if np.linalg.norm(np.asarray(player['trail'][-1])-player['position'])>self.world.cell*.25:
                player['trail'].append(player['position'].tolist())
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
        found=[]
        for other in self.players:
            if other is player: continue
            delta=other['position']-player['position']; distance=float(np.linalg.norm(delta))
            if distance<1e-7 or (distance<=self.world.cell*25 and
                np.dot(delta/max(distance,1e-7),player['direction'])>=math.cos(math.radians(32)) and
                self.world.clear(player['position'],other['position'],sight=True)):
                found.append(other['id'])
        return found

    def _options(self, player):
        forward=player['direction'].copy()
        right=np.cross(forward,[0,1,0])
        if np.linalg.norm(right)<.1: right=np.array([1.,0,0])
        right/=np.linalg.norm(right)
        directions=dict(forward=forward,back=-forward,left=-right,right=right,
                        up=np.array([0.,1,0]),down=np.array([0.,-1,0]))
        options=[]; paths={}
        for name, direction in directions.items():
            for length in (5,3,1):
                point=player['position']+direction*self.world.cell*length
                goal=self.world.index(point)
                if not self.world.allowed(goal): continue
                point=self.world.point(goal)
                route=self.world.path(player['position'],point)
                if route:
                    paths[name]=route; options.append(dict(id=name,description=f'Fly {name} along a clear route.'))
                    break
        for other in self.players:
            if other['id'] in self.visible(player) and other['role']=='runner' and player['role']=='seeker':
                route=self.world.path(player['position'],other['position'])
                if route:
                    key='pursue_'+other['id']; paths[key]=route[:7]
                    options.append(dict(id=key,description=f"Pursue the currently visible {other['id']} {other['color']}."))
        for name in ('look_left','look_right','look_up','look_down','wait'):
            options.append(dict(id=name,description=name.replace('_',' ')))
        return options,paths

    def _observation(self):
        if self.status!='running' or self.busy: return None
        if self.ticket:
            if self.clock()-self.ticket['created']<8: return self.ticket
            self.players[self.ticket['index']]['status']='ready'; self.ticket=None
        for offset in range(len(self.players)):
            index=(self.cursor+offset)%len(self.players); player=self.players[index]
            if player['error'] or player['path'] or self.elapsed-player['last_decision']<.8: continue
            options,paths=self._options(player)
            visible=[dict(id=p['id'],color=p['color'],role=p['role']) for p in self.players
                     if p['id'] in self.visible(player)]
            self.ticket=dict(id=uuid.uuid4().hex,session=self.session,generation=self.generation,
                index=index,player=player['id'],role=player['role'],options=options,paths=paths,
                visible=visible,memory=list(player['memory']),position=player['position'].tolist(),
                direction=player['direction'].tolist(),created=self.clock())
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
                    'position':p['position'].tolist(),'direction':p['direction'].tolist(),
                    'trail':list(p['trail']),'visible':self.visible(p)})
            return dict(session=self.session,status=self.status,model=MODEL,players=players,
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
                p['status']='error'; p['error']=error; return
            action=result['action']; reason=str(result['reason'])[:240]
            p['path']=ticket['paths'].get(action,[])
            if action.startswith('look_'):
                direction=p['direction']
                yaw=math.atan2(direction[0],direction[2]); pitch=math.asin(float(np.clip(direction[1],-.95,.95)))
                yaw+=.65 if action=='look_left' else -.65 if action=='look_right' else 0
                pitch=np.clip(pitch+(.45 if action=='look_up' else -.45 if action=='look_down' else 0),-.95,.95)
                p['direction']=np.array([math.sin(yaw)*math.cos(pitch),math.sin(pitch),math.cos(yaw)*math.cos(pitch)])
            if p['path']:
                delta=p['path'][0]-p['position']
                if np.linalg.norm(delta)>1e-7: p['direction']=delta/np.linalg.norm(delta)
            p.update(action=action,reason=reason,status='moving' if p['path'] else 'ready',error='')
            p['decisions']+=1
            p['memory'].append(f"Saw {', '.join(v['id']+' '+v['role'] for v in ticket['visible']) or 'no players'}. "
                               f"Chose {action}: {reason}")
