"""Dock cropped clouds at their edges, with staggered positions and varied poses."""
from collections import OrderedDict
import hashlib
import math
import numpy as np
from scipy.spatial import cKDTree
from adaptive_selection import selection_indices

_cache=OrderedDict()

def chambers(unit):
    """Three differently oriented, open-ended passages through the growing collage."""
    result=[]
    for center,axis in [((-.95,-.05,-.25),(.06,.08,1)),
                        ((.95,.65,.15),(.68,-.12,.72)),
                        ((.05,-1.15,.55),(-.24,.56,.79))]:
        axis=np.array(axis,dtype=float);axis/=np.linalg.norm(axis)
        right=np.cross([0.,1.,0.],axis);right/=np.linalg.norm(right)
        up=np.cross(axis,right)
        result.append(dict(center=np.array(center)*unit,axis=axis,right=right,up=up,
                           radius=np.array([.65,.72])*unit,half_length=1.9*unit))
    return result


def guide(index,voids,unit,digest):
    """Uneven ribs around connected openings, with depth and height variation."""
    chamber=voids[index%3]
    phase=(index//3)*2.399963229728653+(index%3)*1.37+.25
    phase+=(digest[4]/255-.5)*.5
    radial=1.23+(digest[5]/255-.5)*.25+max(0,index-24)**(1/3)*.23
    depth=(digest[6]/255-.5)*1.6*unit
    # Further material thickens the structure in depth instead of extending a tail.
    depth+=math.sin(index*.87)*min(1.3,max(0,index-18)*.035)*unit
    return (chamber['center']+chamber['right']*math.cos(phase)*radial*unit+
            chamber['up']*math.sin(phase)*radial*unit+chamber['axis']*depth)


def passage_cost(points,voids):
    cost=0.
    for void in voids:
        local=points-void['center']
        within=np.abs(local@void['axis'])<void['half_length']
        radial=np.sqrt((local@void['right']/void['radius'][0])**2+
                       (local@void['up']/void['radius'][1])**2)
        depth=np.maximum(0,1-radial)*within
        cost+=1800*np.mean(depth>0)+350*float(depth.max(initial=0))**2
    return cost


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
    """Grow a repeatable spatial collage around open passages, using surface contacts."""
    ordered=sorted(cards,key=lambda key:int(cards[key]['node'][8:]))
    signature=tuple((key,cards[key]['fragment'],cards[key]['node'],*cards[key]['crop'],
        *cards[key]['center'],cards[key]['scale'],str(cards[key].get('selection')),
        id(clouds[cards[key]['fragment']])) for key in ordered)
    if signature in _cache:
        _cache.move_to_end(signature)
        poses,openings=_cache[signature][1:]
    else:
        poses={};placed=[];prepared={}
        for key in ordered:
            piece=cards[key];source=clouds[piece['fragment']]
            if piece.get('selection'):
                selected=selection_indices(source,piece['selection'])
            else:
                low,high=map(float,(source[:,0].min(),source[:,0].max()))
                left,right=low+(high-low)*np.asarray(piece['crop'])
                selected=np.flatnonzero((source[:,0]>=left)&(source[:,0]<=right))
            selected=selected[np.linspace(0,len(selected)-1,min(480,len(selected)),dtype=int)] if len(selected) else selected
            prepared[key]=(source[selected]-piece['center'])*piece['scale']
        spans=[np.linalg.norm(np.ptp(prepared[key],axis=0)) for key in ordered[:5] if len(prepared[key])]
        unit=float(np.clip(np.median(spans)*.58,.7,2.4)) if spans else 1.
        voids=chambers(unit)
        for index,key in enumerate(ordered):
            piece=cards[key];digest=hashlib.sha256(key.encode()).digest()
            angles=np.array([(digest[0]/255-.5)*1.6,(digest[1]/255-.5)*3.,(digest[2]/255-.5)*2.6])
            # Root orientation remains readable; later pieces have independent poses.
            if not placed:angles*=.35
            matrix=matrix_for(angles)
            pose=dict(rotation=angles.tolist(),matrix=matrix.reshape(-1).tolist(),position=[0.,2.,0.],join=None)
            poses[key]=pose
            points=prepared[key]@matrix.T
            if not len(points):continue
            bounds=np.array([[x,y,z] for x in (piece['bounds'][0][0],piece['bounds'][1][0])
                for y in (piece['bounds'][0][1],piece['bounds'][1][1])
                for z in (piece['bounds'][0][2],piece['bounds'][1][2])])
            bounds=(bounds-piece['center'])@matrix.T*piece['scale']
            low,high=bounds.min(axis=0),bounds.max(axis=0)
            target=guide(index,voids,unit,digest)
            parent_key=None;contact=0.;best=None
            if not placed:
                # Keep even the initial broad patch outside the reserved passage.
                radial=target-voids[0]['center'];radial/=max(.01,np.linalg.norm(radial))
                for push in (0,.3,.6,.9,1.2):
                    candidate=target+radial*push*unit
                    score=passage_cost(points+candidate,voids)+push**2
                    if best is None or score<best[0]:best=(score,candidate.copy(),0.,None)
            else:
                parents=sorted(placed,key=lambda p:np.linalg.norm(p['position']-target)/unit+.16*p['children'])[:4]
                for parent in parents:
                    basis=target-parent['position'];basis/=max(.01,np.linalg.norm(basis))
                    if np.linalg.norm(basis)<.1:basis=np.array([1.,.3,.4]);basis/=np.linalg.norm(basis)
                    side=np.cross(basis,[0.,1.,0.])
                    if np.linalg.norm(side)<.01:side=np.array([1.,0.,0.])
                    side/=np.linalg.norm(side);up=np.cross(side,basis)
                    span=min(np.linalg.norm(high-low),np.linalg.norm(parent['high']-parent['low']))
                    penetration=min(.12,max(.025,span*.06))
                    for lateral,vertical in ((0,0),(.65,0),(-.65,0),(0,.7),(0,-.7),(.45,.5),(-.45,-.5)):
                        direction=basis+side*lateral+up*vertical;direction/=np.linalg.norm(direction)
                        anchor=edge_anchor(parent['points'],direction)
                        child=edge_anchor(points,direction,False)
                        initial=anchor-child-direction*penetration
                        for push in (0,.08,.2):
                            candidate=initial+direction*span*push
                            shifted=points+candidate;lo,hi=low+candidate,high+candidate
                            distance=float(parent['tree'].query(shifted,k=1)[0].min())
                            if distance>.18:
                                continue
                            score=max(0,distance-.06)**2*220
                            score+=np.sum(((candidate-target)/unit)**2)*1.25+.08*parent['children']
                            score+=passage_cost(shifted,voids)
                            nearby=placed if len(placed)<32 else sorted(placed,
                                key=lambda other:np.linalg.norm(candidate-other['position']))[:12]
                            for other in nearby:
                                ratio=overlap(lo,hi,other['low'],other['high'])
                                limit=.30 if other is parent else .13
                                score+=max(0,ratio-limit)**2*65
                                separation=np.linalg.norm(candidate-other['position'])
                                safe=.23*min(np.linalg.norm(high-low),np.linalg.norm(other['high']-other['low']))
                                score+=max(0,safe-separation)**2*35
                            if best is None or score<best[0]:best=(score,candidate.copy(),distance,parent)
            _,position,contact,parent=best
            if parent is not None:
                parent_key=parent['key'];parent['children']+=1
            transformed=points+position
            placed.append(dict(key=key,points=transformed,tree=cKDTree(transformed),
                               low=low+position,high=high+position,position=position,
                               bounds=bounds+position,children=0))
            pose['position']=position.tolist()
            pose['join']=dict(parent=parent_key,distance=contact) if parent_key else None
        offset=np.zeros(3)
        if placed:
            bounds=np.concatenate([p['bounds'] for p in placed])
            offset=np.array([0.,2.,0.])-(bounds.min(axis=0)+bounds.max(axis=0))/2
            for entry in placed:poses[entry['key']]['position']=(entry['position']+offset).tolist()
        openings=[dict(center=(v['center']+offset).tolist(),axis=v['axis'].tolist(),
            right=v['right'].tolist(),up=v['up'].tolist(),radius=v['radius'].tolist(),
            half_length=v['half_length']) for v in voids]
        _cache[signature]=(tuple(clouds[cards[key]['fragment']] for key in ordered),poses,openings)
        while len(_cache)>32:_cache.popitem(last=False)
    for key,pose in poses.items():cards[key].update(pose)
    return openings
