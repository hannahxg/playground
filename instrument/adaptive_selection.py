"""Deterministic facility-aware visual regions, shared with the TD renderer."""
import math
import re
from collections import OrderedDict
import numpy as np

_cache=OrderedDict()


def profile_for(points,fragment,image):
    """Use source categories and the reviewed silhouette; no new part labels are inferred."""
    text=(fragment.get('name','')+' '+image.get('title','')).lower()
    group=image.get('group','')
    if re.search(r'seesaw|see.saw|teeter',text):family='seesaw'
    elif re.search(r'roundabout|carousel|rotating|merry.?go',text):family='roundabout'
    elif re.search(r'swing|basket',text) or group=='swings':family='swing'
    elif re.search(r'slide|chute|ramp',text) or group=='slides':family='slide'
    elif group=='seesaws_and_roundabouts':family='seesaw'
    else:family='climbing' if group=='climbing' else 'equipment'
    xy=np.asarray(points[:,:2],dtype='float64')
    low,high=xy.min(axis=0),xy.max(axis=0)
    span=np.maximum(high-low,.02)
    center=np.median(xy,axis=0)
    _,vectors=np.linalg.eigh(np.cov(xy.T))
    axis=vectors[:,-1]
    if axis[0]<0:axis=-axis
    anchor=center.copy()
    if family=='slide':
        # Prefer a real diagonal edge of the ramp over the surrounding tower.
        import cv2
        scale=220/max(span)
        raster=np.zeros((240,240),dtype='uint8')
        pixels=np.clip(np.round((xy-low)*scale+8).astype(int),0,239)
        raster[239-pixels[:,1],pixels[:,0]]=255
        raster=cv2.morphologyEx(raster,cv2.MORPH_CLOSE,np.ones((3,3),dtype='uint8'))
        lines=cv2.HoughLinesP(raster,1,np.pi/180,25,minLineLength=35,maxLineGap=12)
        choices=[]
        for line in [] if lines is None else lines.reshape(-1,4):
            a,b,c,d=map(float,line);delta=np.array([c-a,b-d]);length=np.linalg.norm(delta)
            slope=abs(math.atan2(delta[1],delta[0]))%math.pi
            slope=min(slope,math.pi-slope)
            if math.radians(15)<slope<math.radians(76):
                choices.append((length,delta/length,np.array([(a+c)/2-8,239-(b+d)/2-8])/scale+low))
        if choices:
            _,axis,anchor=max(choices,key=lambda row:row[0])
            if axis[0]<0:axis=-axis
        kind,label='box','Diagonal ramp'
        size=[max(span)*.65,max(span)*.23]
    elif family=='swing':
        # A lower, central concentration is a seat candidate, not a semantic guarantee.
        candidates=xy[(xy[:,1]<=np.quantile(xy[:,1],.48)) &
                      (np.abs(xy[:,0]-(low[0]+high[0])/2)<span[0]*.38)]
        if len(candidates)<12:candidates=xy[xy[:,1]<=np.quantile(xy[:,1],.45)]
        counts,edges=np.histogram(candidates[:,1],bins=18)
        index=int(np.argmax(counts));band=candidates[(candidates[:,1]>=edges[index]) &
            (candidates[:,1]<=edges[index+1])]
        anchor=np.median(band if len(band) else candidates,axis=0)
        axis=np.array([1.,0.])
        kind,label='box','Seat-led square'
        size=[max(span)*.38]*2
    elif family=='roundabout':
        kind,label='arc','Curved sector'
        axis=np.array([1.,0.]);size=(span/2).tolist()
    else:
        kind,label='organic','Organic joint' if family=='seesaw' else 'Contour fragment'
        projected=(xy-center)@axis
        nearby=xy[np.abs(projected)<max(span)*.16]
        if len(nearby):anchor=np.median(nearby,axis=0)
        size=[max(span)*.52,max(min(span),max(span)*.35)*.65]
    nearest=np.argmin(np.sum((xy-anchor)**2,axis=1))
    anchor=xy[nearest]
    return dict(version=1,kind=kind,family=family,label=label,anchor=anchor.tolist(),
                axis=axis.tolist(),size=size,travel=float(max(span)*.35))


def region_metric(points,region):
    xy=np.asarray(points[:,:2],dtype='float64')-region['center']
    a,b=region['axis'];sx,sy=region['size']
    u=(xy[:,0]*a+xy[:,1]*b)/max(.01,sx)
    v=(-xy[:,0]*b+xy[:,1]*a)/max(.01,sy)
    if region['kind']=='box':return np.maximum(np.abs(u),np.abs(v))
    theta=np.arctan2(v,u)
    radius=np.hypot(u,v)
    if region['kind']=='arc':
        angle=theta-region['angle']
        angular=np.abs(np.arctan2(np.sin(angle),np.cos(angle)))/math.pi
        return np.maximum(angular,np.abs(radius-.72)*.7)
    return radius*(1+.16*np.sin(theta*3)+.09*np.cos(theta*5))


def selection_indices(points,region):
    if region.get('limit') is None:return np.arange(len(points))
    return np.flatnonzero(region_metric(points,region)<=region['limit']+1e-9)


def select_region(points,crop,profile):
    signature=(id(points),tuple(crop),str(profile))
    if signature in _cache:
        _cache.move_to_end(signature)
        return _cache[signature][1:]
    start,end=crop;middle=(start+end)/2
    # Short rhythmic samples still form coherent patches; this is an artistic time-to-shape mapping.
    coverage=math.sqrt(max(0,end-start))
    anchor=np.array(profile['anchor'],dtype='float64')
    if profile['kind']!='arc':anchor+=np.asarray(profile['axis'])*(middle-.5)*profile['travel']
    region=dict(profile,center=anchor.tolist(),angle=(middle*2-1)*math.pi,coverage=coverage,limit=None)
    if coverage<1:
        metric=region_metric(points,region)
        count=max(1,min(len(points),math.ceil(coverage*len(points))))
        region['limit']=float(np.partition(metric,count-1)[count-1])
    chosen=selection_indices(points,region)
    _cache[signature]=(points,region,chosen)
    while len(_cache)>128:_cache.popitem(last=False)
    return region,chosen
