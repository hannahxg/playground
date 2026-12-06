"""Dock cropped clouds at their edges, with staggered positions and varied poses."""
from collections import OrderedDict
import hashlib
import math
import numpy as np
from scipy.spatial import cKDTree
from adaptive_selection import selection_indices

_cache=OrderedDict()

# Each new branch joins one existing fragment instead of sharing a common center.
BRANCHES=[(0,(1,.18,.34)),(0,(-.22,.94,-.4)),(1,(.28,-.22,.96)),
          (2,(-.94,.22,.36)),(3,(.5,.78,.26)),(4,(-.34,.3,-.9)),
          (2,(.62,.42,-.68)),(5,(-.7,-.5,.48)),(6,(.74,.5,-.24))]
ANGLES=[(.12,.18,-.12),(-.32,.84,.37),(.42,-.76,-.25),(-.22,1.36,.68),
        (.58,-1.12,.17),(-.48,.52,-.72),(.28,-.32,.94),(-.61,.97,-.42),
        (.44,-1.48,-.57),(-.17,.34,1.08)]


def matrix_for(angles):
    x,y,z=angles;cx,cy,cz=math.cos(x),math.cos(y),math.cos(z)
    sx,sy,sz=math.sin(x),math.sin(y),math.sin(z)
    return np.array([[1,0,0],[0,cx,-sx],[0,sx,cx]])@np.array(
        [[cy,0,sy],[0,1,0],[-sy,0,cy]])@np.array([[cz,-sz,0],[sz,cz,0],[0,0,1]])


def overlap(low,high,other_low,other_high):
    size=np.maximum(0,np.minimum(high,other_high)-np.maximum(low,other_low))
    volumes=[np.prod(np.maximum(.03,high-low)),np.prod(np.maximum(.03,other_high-other_low))]
    return float(np.prod(size)/max(1e-9,min(volumes)))


def edge_anchor(points,direction,positive=True):
    projection=points@direction
    edge=points[projection>=np.quantile(projection,.96)] if positive else points[projection<=np.quantile(projection,.04)]
    center=np.mean(edge,axis=0)
    return edge[np.argmin(np.sum((edge-center)**2,axis=1))]


def dock(cards,clouds):
    """Use sampled source surfaces for contact; preserve full-resolution render points."""
    ordered=sorted(cards,key=lambda key:int(cards[key]['node'][8:]))
    signature=tuple((key,cards[key]['fragment'],cards[key]['node'],*cards[key]['crop'],
        *cards[key]['center'],cards[key]['scale'],str(cards[key].get('selection')),
        id(clouds[cards[key]['fragment']])) for key in ordered)
    if signature in _cache:
        _cache.move_to_end(signature)
        poses=_cache[signature][1]
    else:
        poses={};placed=[]
        for key in ordered:
            piece=cards[key];source=clouds[piece['fragment']]
            if piece.get('selection'):
                selected=selection_indices(source,piece['selection'])
            else:
                low,high=map(float,(source[:,0].min(),source[:,0].max()))
                left,right=low+(high-low)*np.asarray(piece['crop'])
                selected=np.flatnonzero((source[:,0]>=left)&(source[:,0]<=right))
            slot=int(piece['node'][8:])
            digest=hashlib.sha256(key.encode()).digest()
            if slot < len(ANGLES):
                base = ANGLES[slot]
            else:
                phase = slot*2.399963229728653
                base = (.48*math.sin(phase*.7), math.sin(phase)*1.42, .72*math.cos(phase*.61))
            angles=np.array(base)+np.array([(digest[i]/255-.5)*.16 for i in range(3)])
            matrix=matrix_for(angles)
            pose=dict(rotation=angles.tolist(),matrix=matrix.reshape(-1).tolist(),position=[0.,2.,0.],join=None)
            poses[key]=pose
            if not len(selected):continue
            selected=selected[np.linspace(0,len(selected)-1,min(900 if len(cards)<=30 else 240,len(selected)),dtype=int)]
            points=(source[selected]-piece['center'])@matrix.T*piece['scale']
            bounds=np.array([[x,y,z] for x in (piece['bounds'][0][0],piece['bounds'][1][0])
                for y in (piece['bounds'][0][1],piece['bounds'][1][1])
                for z in (piece['bounds'][0][2],piece['bounds'][1][2])])
            bounds=(bounds-piece['center'])@matrix.T*piece['scale']
            low,high=bounds.min(axis=0),bounds.max(axis=0)
            position=np.zeros(3);parent_key=None;contact=0.
            if placed:
                if len(placed)-1 < len(BRANCHES):
                    parent_index,direction=BRANCHES[len(placed)-1]
                else:
                    # A growing, open scaffold rather than repeated piles at the origin.
                    parent_index = max(0, len(placed)-3)
                    phase = len(placed)*2.399963229728653
                    direction = (math.cos(phase), .65*math.sin(phase*.57), math.sin(phase))
                parent=placed[min(parent_index,len(placed)-1)]
                parent_key=parent['key'];tree=cKDTree(parent['points'])
                basis=np.asarray(direction,dtype='float64');basis/=np.linalg.norm(basis)
                side=np.cross(basis,[0.,1.,0.])
                if np.linalg.norm(side)<.01:side=np.array([1.,0.,0.])
                side/=np.linalg.norm(side)
                up=np.cross(side,basis)
                best=None
                span=min(np.linalg.norm(high-low),np.linalg.norm(parent['high']-parent['low']))
                penetration=min(.12,max(.025,span*.06))
                for bend in (0,.32,-.32,.62,-.62,.9,-.9):
                    d=basis+side*bend+up*math.sin(bend)*.45;d/=np.linalg.norm(d)
                    anchor=edge_anchor(parent['points'],d)
                    child=edge_anchor(points,d,False)
                    initial=anchor-child-d*penetration
                    for push in (0,penetration/max(span,.01),.06,.14,.24):
                        candidate=initial+d*span*push
                        lo,hi=low+candidate,high+candidate
                        distance=float(tree.query(points+candidate,k=1)[0].min())
                        score=max(0,distance-.04)**2*320+abs(bend)*.025+push*.02
                        nearby = placed if len(placed)<32 else sorted(placed,
                            key=lambda other:np.linalg.norm(candidate-other['position']))[:16]
                        for other in nearby:
                            ratio=overlap(lo,hi,other['low'],other['high'])
                            limit=.28 if other is parent else .10
                            score+=max(0,ratio-limit)**2*45
                            separation=np.linalg.norm(candidate-other['position'])
                            safe=.24*min(np.linalg.norm(high-low),np.linalg.norm(other['high']-other['low']))
                            score+=max(0,safe-separation)**2*30
                        if best is None or score<best[0]:best=(score,candidate.copy(),distance)
                _,position,contact=best
            placed.append(dict(key=key,points=points+position,low=low+position,high=high+position,
                               position=position,bounds=bounds+position))
            pose['position']=position.tolist()
            pose['join']=dict(parent=parent_key,distance=contact) if parent_key else None
        if placed:
            bounds=np.concatenate([p['bounds'] for p in placed])
            offset=np.array([0.,2.,0.])-(bounds.min(axis=0)+bounds.max(axis=0))/2
            for entry in placed:poses[entry['key']]['position']=(entry['position']+offset).tolist()
        _cache[signature]=(tuple(clouds[cards[key]['fragment']] for key in ordered),poses)
        while len(_cache)>32:_cache.popitem(last=False)
    for key,pose in poses.items():cards[key].update(pose)
