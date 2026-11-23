"""Prepare three isolated point-cloud studies with pinned local depth inference."""
from pathlib import Path
import hashlib
import json
import math
import urllib.request
import csv
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps
from scipy.ndimage import distance_transform_edt, gaussian_filter

HERE = Path(__file__).resolve().parent
OUT = HERE / '_processing/point-cloud-study'
MODEL = 'depth-anything/Depth-Anything-V2-Small-hf'
REVISION = '5426e4f0f36572d16453bbda7a8389317b1bef99'
SAMPLES = [('swing', 10), ('seesaw', 410), ('slide', 4)]


def source_mask(image, name):
    """Use reviewed source-space traces; refine their edges against the original RGB."""
    width, height = image.size
    mask = Image.new('L', image.size)
    draw = ImageDraw.Draw(mask)
    if name == 'swing':
        # Traces are in the original 1280 x 1705 photograph, not thumbnail coordinates.
        paths = [(15, [(443, 0), (430, 520), (423, 1030), (437, 1153)]),
                 (15, [(1056, 0), (1054, 600), (1045, 1050), (1036, 1160)])]
        polygon = [(400,1080),(450,1080),(495,1190),(570,1240),(660,1280),
                   (750,1285),(850,1240),(960,1170),(1035,1110),(1070,1140),
                   (1050,1240),(900,1360),(760,1410),(630,1400),
                   (535,1350),(450,1280),(400,1170)]
        for stroke, points in paths:
            draw.line([(round(x*width/1280),round(y*height/1705)) for x,y in points],
                      fill=255,width=max(3,round(stroke*width/1280)))
        draw.polygon([(round(x*width/1280),round(y*height/1705)) for x,y in polygon],fill=255)
    elif name == 'seesaw':
        paths = [(29,[(95,148),(1081,646)]),(27,[(324,532),(1003,120)]),
                 (22,[(336,751),(539,420),(669,753)]),
                 (12,[(194,170),(225,141),(239,202)]),(12,[(270,196),(294,146)]),
                 (12,[(894,545),(927,500),(939,572)]),(11,[(970,587),(956,531)]),
                 (12,[(945,153),(945,124),(971,116)]),(10,[(337,510),(332,476),(316,469)])]
        for stroke, points in paths:
            draw.line([(round(x*width/1280),round(y*height/855)) for x,y in points],
                      fill=255,width=max(3,round(stroke*width/1280)),joint='curve')
        for polygon in [[(93,136),(158,160),(250,204),(274,230),(225,213),(103,163)],
                        [(963,587),(1082,636),(1070,657),(947,610)],
                        [(935,147),(995,105),(1007,123),(954,166)],
                        [(315,510),(367,488),(389,497),(340,534)]]:
            draw.polygon([(round(x*width/1280),round(y*height/855)) for x,y in polygon],fill=255)
    else:
        mask = Image.open(HERE/'forest_assets/0004.png').convert('L').resize(image.size,Image.Resampling.NEAREST)
    initial = np.asarray(mask)>0
    rgb = np.array(image)
    labels = np.full(initial.shape, cv2.GC_BGD, dtype='uint8')
    outer = cv2.dilate(initial.astype('uint8'),np.ones((9,9),'uint8'))>0
    inner = cv2.erode(initial.astype('uint8'),np.ones((3,3),'uint8'))>0
    labels[outer] = cv2.GC_PR_BGD
    labels[initial] = cv2.GC_PR_FGD
    labels[inner] = cv2.GC_FGD
    if name == 'swing':
        yy=np.arange(height)[:,None]
        seat=yy>height*.62
        blue_metal=(rgb[:,:,2]>=rgb[:,:,1]*.82)&(rgb[:,:,0]<166)
        labels[seat & initial & ~blue_metal]=cv2.GC_PR_BGD
        labels[seat & inner & blue_metal]=cv2.GC_FGD
    cv2.grabCut(rgb,labels,None,np.zeros((1,65)),np.zeros((1,65)),3,cv2.GC_INIT_WITH_MASK)
    refined = (labels == cv2.GC_FGD) | (labels == cv2.GC_PR_FGD)
    # Do not invent disconnected background islands outside the reviewed region.
    refined &= outer
    if name == 'swing':
        refined &= (~seat | blue_metal)
    return refined


def download_model():
    target = OUT/'models/depth-anything-v2-small'
    target.mkdir(parents=True,exist_ok=True)
    for filename in ['config.json','preprocessor_config.json','model.safetensors']:
        path = target/filename
        if path.exists():
            continue
        print('Downloading',filename,flush=True)
        url = f'https://huggingface.co/{MODEL}/resolve/{REVISION}/{filename}'
        temporary = path.with_suffix(path.suffix+'.part')
        with urllib.request.urlopen(url,timeout=60) as source, temporary.open('wb') as output:
            while block := source.read(1024*1024):
                output.write(block)
        temporary.replace(path)
    return target


def prepare():
    import torch
    from transformers import AutoImageProcessor, AutoModelForDepthEstimation
    OUT.mkdir(parents=True,exist_ok=True)
    torch.set_num_threads(4)
    model_folder = download_model()
    processor = AutoImageProcessor.from_pretrained(model_folder,local_files_only=True)
    model = AutoModelForDepthEstimation.from_pretrained(model_folder,local_files_only=True).eval()
    rows = {r['filename']:r for r in csv.DictReader((HERE.parent/'image_dataset/metadata.csv').open(encoding='utf-8-sig'))}
    records=[]
    for name,number in SAMPLES:
        source = HERE.parent/'image_dataset/images'/f'playground_{number:04}.jpg'
        image = ImageOps.exif_transpose(Image.open(source)).convert('RGB')
        image.thumbnail((1100,1100))
        mask = source_mask(image,name)
        rgba = image.convert('RGBA'); rgba.putalpha(Image.fromarray(mask.astype('uint8')*255))
        rgba.save(OUT/f'{name}-cutout.png')
        cached = OUT/f'{name}-raw-depth.npy'
        if cached.exists():
            prediction = np.load(cached)
        else:
            print('Estimating depth:',name,flush=True)
            inputs = processor(images=image,return_tensors='pt')
            with torch.inference_mode():
                predicted = model(**inputs).predicted_depth
            prediction = torch.nn.functional.interpolate(predicted.unsqueeze(1),size=mask.shape,
                         mode='bicubic',align_corners=False).squeeze().numpy()
            np.save(cached,prediction)
        low,high = np.percentile(prediction[mask],[3,97])
        depth = np.clip((prediction-low)/max(1e-6,high-low),0,1)
        # Mask-aware smoothing avoids pulling the distant background into thin chains.
        depth = gaussian_filter(depth*mask,1.2)/np.maximum(gaussian_filter(mask.astype('f'),1.2),1e-6)
        # Thin structures inherit unstable background depth. Fit a robust low-frequency
        # relief instead of turning per-pixel errors into ribbons on chains and rails.
        yy,xx=np.indices(mask.shape,dtype='f')
        u=(xx-mask.shape[1]/2)/max(mask.shape)
        v=(yy-mask.shape[0]/2)/max(mask.shape)
        basis=np.stack([np.ones_like(u),u,v,u*u,u*v,v*v],axis=-1)
        reliable=cv2.erode(mask.astype('uint8'),np.ones((3,3),'uint8'))>0
        indices=np.flatnonzero(reliable)
        indices=indices[np.linspace(0,len(indices)-1,min(10000,len(indices))).astype(int)]
        design=basis.reshape(-1,6)[indices]
        values=depth.ravel()[indices]
        keep=np.ones(len(values),dtype=bool)
        for _ in range(5):
            coefficients=np.linalg.lstsq(design[keep],values[keep],rcond=None)[0]
            residual=values-design@coefficients
            deviation=np.median(np.abs(residual[keep]-np.median(residual[keep])))
            keep=np.abs(residual)<max(.05,3*deviation)
        fitted=np.clip(basis@coefficients,0,1)
        smoothed=gaussian_filter(depth*mask,8)/np.maximum(gaussian_filter(mask.astype('f'),8),1e-6)
        detail=.45 if name=='slide' else .04
        depth=fitted*(1-detail)+smoothed*detail
        y,x = np.nonzero(mask)
        rng=np.random.default_rng(number)
        inward = distance_transform_edt(mask)
        edges=np.flatnonzero(inward[y,x]<=1.5)
        edge_count=min(len(edges),18000)
        outline=rng.choice(edges,edge_count,replace=False)
        remaining=np.setdiff1d(np.arange(len(x)),outline)
        chosen=np.concatenate((outline,rng.choice(remaining,min(len(remaining),72000-edge_count),replace=False)))
        x,y=x[chosen],y[chosen]
        bounds = np.argwhere(mask)
        height,width = mask.shape
        span=max(np.ptp(bounds[:,0]),np.ptp(bounds[:,1]))
        scale=2.65/span
        cx,cy=(bounds[:,1].min()+bounds[:,1].max())/2,(bounds[:,0].min()+bounds[:,0].max())/2
        px,py=(x-cx)*scale,(cy-y)*scale
        z=(depth[y,x]-.5)*.9
        front=np.column_stack((px,py,z))
        # A narrow synthetic shell provides a back layer, not a predicted backside.
        thickness=np.clip(inward[y,x]*scale*.8,.008,.055)
        points=np.concatenate((front,front-np.column_stack((np.zeros(len(x)),np.zeros(len(x)),thickness))))
        colors=np.asarray(image)[y,x,:3].astype('f')/255
        # Recover readable midtones from the source while retaining its material colors.
        colors=np.clip((np.clip(((colors-.5)*1.12+.5),0,1)**.72)*1.05+.02,0,1)
        dzdy,dzdx=np.gradient(depth*.9)
        normals=np.column_stack((-dzdx[y,x]/scale,dzdy[y,x]/scale,np.ones(len(x))))
        normals/=np.linalg.norm(normals,axis=1)[:,None]
        light=np.array([-.3,.55,.78]);light/=np.linalg.norm(light)
        lighting=.68+.32*np.clip(normals@light,0,1)
        colors*=lighting[:,None]
        rgb=np.concatenate((colors,colors*.72))
        spacing=math.sqrt(mask.sum()/len(x))*scale
        radius=max(.0018,min(.0055,spacing*.64))
        np.savez_compressed(OUT/f'{name}-depth.npz',points=points.astype('f'),colors=rgb.astype('f'),radius=radius)
        # Rendering-only comparison retains the old geometry and its full precision.
        with np.load(HERE/'_processing/fragments'/f'cut-{number:04}.npz') as old:
            original=old['points'].copy(); old_colors=np.clip((old['color']-.075)*1.2,0,1)
            center=(original.min(0)+original.max(0))/2
            original=(original-center)*2.65/max(np.ptp(original[:,0]),np.ptp(original[:,1]))
            np.savez_compressed(OUT/f'{name}-coverage.npz',points=original,colors=old_colors,radius=.004)
            low_indices=old['lod_6000']
            np.savez_compressed(OUT/f'{name}-baseline.npz',points=original[low_indices],colors=old_colors[low_indices],radius=.0015*2.2)
        info=rows[source.name]
        records.append(dict(name=name,image=source.name,source_url=info['source_url'],creator=info['creator'],
                            license=info['license'],license_url=info['license_url'],points=len(points),radius=radius,
                            depth_range=[float(low),float(high)],mask_pixels=int(mask.sum()),
                            source_sha256=hashlib.sha256(source.read_bytes()).hexdigest()))
        print('Prepared',name,len(points),'points',flush=True)
    model_sha=hashlib.sha256((model_folder/'model.safetensors').read_bytes()).hexdigest()
    manifest=dict(model=MODEL,revision=REVISION,model_sha256=model_sha,device='cpu',samples=records,
                  geometry='Relative-depth relief with a thin synthetic back shell; not a complete reconstructed object.',
                  stages={'baseline':'Existing geometry, 6000 points, crossed-triangle rendering.',
                          'coverage':'Same existing geometry at full precision, circular screen-facing splats.',
                          'depth':'Reviewed source-space masks, estimated relative depth, circular splats and mild shape shading.'},
                  angles=[0,45,90],backgrounds={'light':[.965,.96,.945],'dark':[.025,.035,.045]})
    (OUT/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    print('READY',OUT,flush=True)


def prepare_particles():
    """Keep visible screen-space gaps instead of overlapping splats into a surface."""
    manifest=json.loads((OUT/'manifest.json').read_text(encoding='utf-8'))
    focal=960/(2*math.tan(math.radians(43/2)))
    for sample in manifest['samples']:
        with np.load(OUT/(sample['name']+'-depth.npz')) as data:
            half=len(data['points'])//2
            points=data['points'][:half]
            projection=points[:,:2]*focal/(5-points[:,2,None])
            cells=np.floor(projection/3.2).astype('i')
            _,chosen=np.unique(cells,axis=0,return_index=True)
            # A sparse rear layer retains the slight thickness without filling front gaps.
            indices=np.concatenate((chosen,chosen[::2]+half))
            rng=np.random.default_rng(int(sample['image'].split('_')[1].split('.')[0]))
            colors=np.clip(data['colors'][indices]*(.9+rng.random((len(indices),1))*.24),0,1)
            radii=(.0048*rng.uniform(.86,1.12,len(indices))).astype('f')
            np.savez_compressed(OUT/(sample['name']+'-particles.npz'),points=data['points'][indices],
                                colors=colors.astype('f'),radius=radii)
        sample['particle_points']=len(indices)
        print('Particles',sample['name'],len(indices),flush=True)
    manifest['stages']['particles']='Separated circular particles with screen-space coverage gaps and restrained highlight diffusion; same depth relief.'
    (OUT/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')


def prepare_thickness():
    """Exaggerate only the local depth axis; retain the original particle samples."""
    manifest=json.loads((OUT/'manifest.json').read_text(encoding='utf-8'))
    for sample in manifest['samples']:
        with np.load(OUT/(sample['name']+'-particles.npz')) as data:
            points=data['points'].copy()
            original=float(np.ptp(points[:,2]))
            center=(points[:,2].min()+points[:,2].max())/2
            points[:,2]=center+(points[:,2]-center)*3
            assert np.allclose(np.ptp(points[:,2]),original*3)
            np.savez_compressed(OUT/(sample['name']+'-thick.npz'),points=points,
                                colors=data['colors'],radius=data['radius'])
        sample['thickness_study']={'factor':3,'original_depth_span':original,
                                   'exaggerated_depth_span':float(np.ptp(points[:,2]))}
        print('Depth x3',sample['name'],original,float(np.ptp(points[:,2])),flush=True)
    manifest['stages']['thick']='The identical separated particles with local Z exaggerated 3x around the depth midpoint. Artistic deformation, not recovered backside geometry.'
    (OUT/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')


if __name__=='__main__':
    import sys
    if '--thickness-only' not in sys.argv:
        if '--particles-only' not in sys.argv:
            prepare()
        prepare_particles()
    prepare_thickness()
