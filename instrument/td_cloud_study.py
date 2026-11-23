"""Render isolated cloud studies inside TD without changing the live forest or music."""
from pathlib import Path
import json
import math
import time
import numpy as np

HERE=Path(__file__).resolve().parent
OUT=HERE/'_processing/point-cloud-study'
manifest=json.loads((OUT/'manifest.json').read_text(encoding='utf-8'))
net=root.op('playground_cloud_study') or root.create(baseCOMP,'playground_cloud_study')


def node(kind,name):
    return net.op(name) or net.create(kind,name)


# Circular camera-facing splats cover a surface; crossed triangles retain the baseline.
vertices=['v 0 0 0']+[f'v {math.cos(i*math.tau/16)} {math.sin(i*math.tau/16)} 0' for i in range(16)]
faces=[f'f 1 {i+2} {(i+1)%16+2}' for i in range(16)]
(OUT/'splat.obj').write_text('\n'.join(vertices+faces)+'\n')
(OUT/'cross.obj').write_text('v -1 -.88 0\nv 1 -.88 0\nv 0 1.12 0\nv 0 -.88 -1\nv 0 -.88 1\nf 1 2 3\nf 4 5 3\n')
callback=node(textDAT,'channels_callback')
callback.text="""def onCook(scriptOp):
    values=scriptOp.fetch('values',None)
    if values is not None:
        scriptOp.copyNumpyArray(values)
"""
channels=node(scriptCHOP,'points')
channels.par.callbacks=callback.path
channels.store('values',np.zeros((7,1),dtype='f'))
channels.cook(force=True)
material=node(constantMAT,'surface_color')
geo=node(geometryCOMP,'facility')
for child in geo.children:
    if hasattr(child,'render'):
        child.render=child.display=False
primitive=geo.op('splat') or geo.create(fileSOP,'splat')
primitive.par.file=(OUT/'splat.obj').as_posix()
primitive.display=primitive.render=True
geo.par.material=material.path
geo.par.instancing=True
geo.par.instanceop=channels.path
geo.par.instancetx,geo.par.instancety,geo.par.instancetz='chan1','chan2','chan3'
geo.par.instancesx,geo.par.instancesy,geo.par.instancesz='chan7','chan7','chan7'
geo.par.instancecolorop=channels.path
geo.par.instancer,geo.par.instanceg,geo.par.instanceb='chan4','chan5','chan6'
geo.render=True
target=node(nullCOMP,'target')
camera=node(cameraCOMP,'camera')
camera.par.lookat=target.path
camera.par.tx,camera.par.ty,camera.par.tz=0,0,5
camera.par.fov=43
render=node(renderTOP,'sharp_core')
render.par.geometry=geo.path
render.par.camera=camera.path
render.par.resolutionw,render.par.resolutionh=960,960
render.par.bgcolora=1
shader=node(glslTOP,'finish_shader')
shader.inputConnectors[0].connect(render)
pixel=node(textDAT,'finish_pixel')
pixel.text='''uniform vec4 uStudy;
out vec4 fragColor;
vec3 highlight(vec2 uv) {
    vec3 c=texture(sTD2DInputs[0],uv).rgb;
    float bright=smoothstep(.48,.86,max(c.r,max(c.g,c.b)));
    float occupied=smoothstep(.04,.18,length(c-uStudy.yzw));
    return c*bright*occupied;
}
void main() {
    vec2 uv=vUV.st;
    vec3 core=texture(sTD2DInputs[0],uv).rgb;
    vec3 halo=vec3(0.);
    for(int i=0;i<12;i++) {
        float a=float(i)*6.2831853/12.;
        vec2 offset=vec2(cos(a),sin(a))*uTD2DInfos[0].res.xy;
        halo+=highlight(uv+offset*2.0)*.65+highlight(uv+offset*4.5)*.35;
    }
    halo/=12.;
    fragColor=TDOutputSwizzle(vec4(core+halo*uStudy.x*(1.-core),1.));
}'''
shader.par.pixeldat=pixel.path
shader.par.vec0name='uStudy'
records=[]
started=time.time()


def display(name,stage,angle,background):
    with np.load(OUT/f'{name}-{stage}.npz') as data:
        points=data['points'].copy()
        a=math.radians(angle)
        rotation=np.array([[math.cos(a),0,math.sin(a)],[0,1,0],[-math.sin(a),0,math.cos(a)]],dtype='f')
        points=points@rotation.T
        radii=np.broadcast_to(data['radius'],(len(points),)).astype('f').reshape(-1,1)
        values=np.concatenate((points,data['colors'],radii),axis=1)
    primitive.par.file=(OUT/('cross.obj' if stage=='baseline' else 'splat.obj')).as_posix()
    channels.store('values',np.ascontiguousarray(values.T))
    channels.cook(force=True)
    color=manifest['backgrounds'][background]
    render.par.bgcolorr,render.par.bgcolorg,render.par.bgcolorb=color
    shader.par.vec0valuex=.22 if stage=='depth' else .18 if stage in ('particles','thick') else 0
    shader.par.vec0valuey,shader.par.vec0valuez,shader.par.vec0valuew=color
    render.cook(force=True)
    shader.cook(force=True)
    errors=[error for operator in [primitive,channels,render,shader] for error in operator.errors()]
    if errors:
        raise RuntimeError(str(errors))
    return len(points)


for stage in manifest['stages']:
    for sample in manifest['samples']:
        name=sample['name']
        for angle in manifest['angles']:
            for background in manifest['backgrounds']:
                count=display(name,stage,angle,background)
                filename=f'{name}-{stage}-{angle:02}-{background}.png'
                shader.save(str(OUT/filename),asynchronous=False)
                records.append(dict(name=name,stage=stage,angle=angle,background=background,file=filename,points=count))
        print('Rendered',stage,name,flush=True)
display('slide','thick',45,'dark')
callback.nodeX,callback.nodeY=-200,200
channels.nodeX,channels.nodeY=0,200
geo.nodeX,geo.nodeY=200,200
material.nodeX,material.nodeY=200,0
camera.nodeX,camera.nodeY=0,-160
target.nodeX,target.nodeY=-180,-160
render.nodeX,render.nodeY=200,-160
shader.nodeX,shader.nodeY=400,-160
pixel.nodeX,pixel.nodeY=400,0
source=node(textDAT,'rebuild_study')
source.text=Path(__file__).read_text(encoding='utf-8')
net.save(str(OUT/'Playground-Point-Cloud-Study.tox'))
(OUT/'exports.json').write_text(json.dumps(dict(renderer='TouchDesigner',resolution=[960,960],
   elapsed_seconds=time.time()-started,images=records,errors=[]),indent=2),encoding='utf-8')
print('POINT_CLOUD_STUDY_READY',len(records),'native PNG renders; main forest unchanged.')
