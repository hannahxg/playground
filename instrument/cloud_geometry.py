"""Prepare cached, masked depth-relief particles for the full local forest."""
from pathlib import Path
import hashlib
import json
import math
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps
from scipy.ndimage import gaussian_filter, distance_transform_edt

HERE=Path(__file__).resolve().parent
REVISION='5426e4f0f36572d16453bbda7a8389317b1bef99'
MODEL_FOLDER=HERE/'_processing/point-cloud-study/models/depth-anything-v2-small'
DEPTH_CACHE=HERE/'_processing/forest-depth'
_model=None
_processor=None


def predict(image,source_hash):
    global _model,_processor
    DEPTH_CACHE.mkdir(parents=True,exist_ok=True)
    path=DEPTH_CACHE/(source_hash[:24]+'.npy')
    if path.exists():
        result=np.load(path)
        if result.shape==(image.height,image.width):return result
    import torch
    if _model is None:
        from transformers import AutoImageProcessor,AutoModelForDepthEstimation
        torch.set_num_threads(4)
        _processor=AutoImageProcessor.from_pretrained(MODEL_FOLDER,local_files_only=True)
        _model=AutoModelForDepthEstimation.from_pretrained(MODEL_FOLDER,local_files_only=True).eval()
    inputs=_processor(images=image,return_tensors='pt')
    with torch.inference_mode():prediction=_model(**inputs).predicted_depth
    result=torch.nn.functional.interpolate(prediction.unsqueeze(1),size=(image.height,image.width),
             mode='bicubic',align_corners=False).squeeze().numpy()
    np.save(path,result)
    return result


def regularize(prediction,mask,wide_surface=False):
    low,high=np.percentile(prediction[mask],[3,97])
    depth=np.clip((prediction-low)/max(1e-6,high-low),0,1)
    depth=gaussian_filter(depth*mask,1.2)/np.maximum(gaussian_filter(mask.astype('f'),1.2),1e-6)
    yy,xx=np.indices(mask.shape,dtype='f')
    u=(xx-mask.shape[1]/2)/max(mask.shape);v=(yy-mask.shape[0]/2)/max(mask.shape)
    basis=np.stack((np.ones_like(u),u,v,u*u,u*v,v*v),axis=-1)
    reliable=cv2.erode(mask.astype('uint8'),np.ones((3,3),'uint8'))>0
    indices=np.flatnonzero(reliable if reliable.sum()>=12 else mask)
    indices=indices[np.linspace(0,len(indices)-1,min(8000,len(indices))).astype(int)]
    design=basis.reshape(-1,6)[indices];values=depth.ravel()[indices];keep=np.ones(len(values),dtype=bool)
    for _ in range(5):
        coefficients=np.linalg.lstsq(design[keep],values[keep],rcond=None)[0]
        residual=values-design@coefficients
        deviation=np.median(np.abs(residual[keep]-np.median(residual[keep])))
        proposed=np.abs(residual)<max(.05,3*deviation)
        if proposed.sum()>=12:keep=proposed
    fitted=np.clip(basis@coefficients,0,1)
    smooth=gaussian_filter(depth*mask,8)/np.maximum(gaussian_filter(mask.astype('f'),8),1e-6)
    detail=.4 if wide_surface else .04
    return fitted*(1-detail)+smooth*detail


def build_cloud(source_path,number,mask_path,target):
    from facility_masks import TRACES
    from point_cloud_study import source_mask
    raw=ImageOps.exif_transpose(Image.open(source_path)).convert('RGB')
    image=ImageOps.contain(raw,(960,780))
    if number in {10,410,4}:
        mask=Image.fromarray(source_mask(image,{10:'swing',410:'seesaw',4:'slide'}[number]).astype('uint8')*255)
    elif mask_path:
        mask=Image.open(mask_path).convert('L').resize(image.size,Image.Resampling.NEAREST)
    else:
        width,height,paths=TRACES[number]
        mask=Image.new('L',image.size);draw=ImageDraw.Draw(mask)
        sx,sy=image.width/width,image.height/height
        for stroke,vertices in paths:
            points=[(round(x*sx),round(y*sy)) for x,y in vertices]
            if stroke:draw.line(points,fill=255,width=max(1,round(stroke*sx)),joint='curve')
            else:draw.polygon(points,fill=255)
    if mask.getbbox() is None:raise ValueError(f'Empty facility mask: {source_path.name}')
    source_hash=hashlib.sha256(source_path.read_bytes()+REVISION.encode()).hexdigest()
    prediction=predict(image,source_hash)
    foreground=np.asarray(mask)>=128
    depth=regularize(prediction,foreground,wide_surface=number==4 or foreground.mean()>.18)
    bbox=mask.getbbox();rgba=image.convert('RGBA');rgba.putalpha(mask)
    crop=rgba.crop(bbox);crop.thumbnail((835,680))
    offset=((960-crop.width)//2,(780-crop.height)//2)
    canvas=Image.new('RGBA',(960,780));canvas.paste(crop,offset)
    relief=cv2.resize(depth[bbox[1]:bbox[3],bbox[0]:bbox[2]],crop.size,interpolation=cv2.INTER_LINEAR)
    depth_canvas=np.zeros((780,960),dtype='f')
    depth_canvas[offset[1]:offset[1]+crop.height,offset[0]:offset[0]+crop.width]=relief
    pixels=np.asarray(canvas);inside=pixels[:,:,3]>=128;y,x=np.nonzero(inside)
    px=(x/960-.5)*2.55;py=(.5-y/780)*2.07
    span=max(np.ptp(px),np.ptp(py));z=(depth_canvas[y,x]-.5)*.9*span/2.65
    # Match the particle study's projected spacing at a fixed reference camera.
    focal=960/(2*math.tan(math.radians(43/2)))
    projected=np.column_stack((px,py))*focal/(5-z[:,None])
    _,chosen=np.unique(np.floor(projected/2.7).astype('i'),axis=0,return_index=True)
    if len(chosen)>18000:chosen=chosen[np.linspace(0,len(chosen)-1,18000,dtype=int)]
    x,y,px,py,z=x[chosen],y[chosen],px[chosen],py[chosen],z[chosen]
    inward=distance_transform_edt(inside)
    thickness=np.clip(inward[y,x]*(2.55/960)*.8,.006,.045)
    front=np.column_stack((px,py,z));back=front[::2].copy();back[:,2]-=thickness[::2]
    points=np.concatenate((front,back));center=(points[:,2].min()+points[:,2].max())/2
    points[:,2]=center+(points[:,2]-center)*3
    color=pixels[y,x,:3].astype('f')/255
    color=np.clip((np.clip((color-.5)*1.12+.5,0,1)**.72)*1.05+.02,0,1)
    color=np.concatenate((color,color[::2]*.72))
    rng=np.random.default_rng(number)
    color=np.clip(color*(.9+rng.random((len(color),1))*.24),0,1)
    encoded=color/1.2+.075  # Existing consumers decode this storage convention.
    velocity=rng.normal(0,.38,points.shape).astype('f')
    radius=rng.uniform(.86,1.12,len(points)).astype('f')
    lod={f'lod_{budget}':rng.choice(len(points),min(len(points),budget),replace=False).astype('i')
         for budget in (6000,12000)}
    np.savez_compressed(target,points=points.astype('f'),color=encoded.astype('f'),velocity=velocity,
                        radius=radius,depth_factor=np.float32(3),**lod)
    return canvas
