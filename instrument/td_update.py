"""Synchronize facility nodes and ten independent assembly voices in the live TD scene."""
from pathlib import Path
import json
import math
import numpy as np

folder = Path(__file__).resolve().parent
network = op('/playground_forest')
if network is None:
    raise RuntimeError('Open the Playground particle scene before applying this update.')
driver = network.op('browser_input')
network.op('particle_channels').text = """def onCook(scriptOp):
    values = scriptOp.fetch('values', None)
    if values is not None:
        scriptOp.copyNumpyArray(values)
"""
runtime = driver.module.RUNTIME
assets = folder / '_processing/fragments'
layout = json.loads((assets / 'forest-layout.json').read_text(encoding='utf-8'))
def node(kind,name):
    return network.op(name) or network.create(kind,name)


shape_pixel=node(textDAT,'particle_shape_pixel')
shape_pixel.text='''out vec4 fragColor;
void main() {
    float radius=length((vUV.st-.5)*2.);
    float alpha=1.-smoothstep(.68,1.,radius);
    fragColor=TDOutputSwizzle(vec4(vec3(1.),alpha));
}'''
shape=node(glslTOP,'particle_shape')
shape.par.pixeldat=shape_pixel.path
shape.par.resolutionw,shape.par.resolutionh=64,64
material=node(pointspriteMAT,'fine_particles')
reference_material=node(pointspriteMAT,'fine_reference')
for item in (material,reference_material):
    item.par.colormap=shape.path
    item.par.sizingmodel='perspective'
    item.par.pointsize=.0096
    item.par.pointscaleattrib='PointScale'
    item.par.blending=True
    item.par.alphatest=True
    item.par.alphathreshold=.015
    item.par.depthtest=True
    item.par.depthwriting=item is material
reference_material.par.alpha = .12


def ensure_card(name, material, x, y, point_file=None):
    channels = network.op(name+'_points') or network.create(scriptCHOP, name+'_points')
    channels.par.callbacks = network.op('particle_channels').path
    channels.nodeX, channels.nodeY = x, y+150
    if point_file:
        with np.load(point_file) as data:
            chosen = data['lod_6000'] if 'lod_6000' in data else np.arange(len(data['points']))[::6]
            colors = np.clip((data['color'][chosen]-.075)*1.2, 0, 1)
            coverage = min(1.4, (len(data['points'])/len(chosen))**.35)
            radius=data['radius'][chosen]*coverage
            values = np.concatenate((data['points'][chosen], colors,
                                     radius[:,None]),axis=1)
            channels.store('values', np.ascontiguousarray(values.T))
        channels.cook(force=True)
    elif channels.fetch('values', None) is None or channels.fetch('values').shape[0] != 7:
        channels.store('values', np.ones((7,1), dtype='f'))
        channels.cook(force=True)
    channels.store('visual_state',None)
    card = network.op(name)
    if card is None:
        card = network.create(geometryCOMP, name)
        for child in card.children:
            child.destroy()
    for child in card.children:
        if hasattr(child,'render'):
            child.render=child.display=False
    positions=card.op('positions') or card.create(choptoSOP,'positions')
    positions.par.chop=channels.path
    positions.par.chanscope='chan1 chan2 chan3 chan4 chan5 chan6 chan7'
    positions.par.attscope='P(0) P(1) P(2) Cd(0) Cd(1) Cd(2) PointScale'
    primitive=card.op('fine_particles') or card.create(convertSOP,'fine_particles')
    primitive.inputConnectors[0].connect(positions)
    primitive.par.totype='part'
    primitive.par.prtype='pointsprites'
    primitive.display = primitive.render = True
    card.par.material = material.path
    card.par.instancing = False
    card.render = False
    card.nodeX, card.nodeY = x, y
    return card


cards = {}
for index, fragment in enumerate(layout):
    key = fragment['id']
    point_file = assets/(key+'.npz')
    card = ensure_card(key.replace('-',''), material, (index%12)*180, (index//12)*340, point_file)
    card.par.tx, card.par.ty, card.par.tz = fragment['position']
    degrees = tuple(map(math.degrees, fragment['rotation']))
    card.par.rx, card.par.ry, card.par.rz = degrees
    cards[key] = (card.name, fragment['position'], degrees, point_file.as_posix())
for slot in range(10):
    ensure_card(f'assembly{slot}', material, slot*180, -600)
ensure_card('edit_reference', reference_material, 0, -1000)
driver.text = f'RUNTIME = {runtime!r}\nCARDS = {cards!r}\n' + (folder/'td_driver.py').read_text(encoding='utf-8')
render = network.op('forest_view')
render.par.bgcolorr, render.par.bgcolorg, render.par.bgcolorb = 18/255,22/255,25/255
render.par.bgcolora=1
halo_pixel=node(textDAT,'dream_halo_pixel')
halo_pixel.text='''out vec4 fragColor;
vec3 highlight(vec2 uv) {
    vec3 c=texture(sTD2DInputs[0],uv).rgb;
    return c*smoothstep(.36,.82,max(c.r,max(c.g,c.b)));
}
void main() {
    vec3 halo=vec3(0.);
    for(int i=0;i<12;i++) {
        float angle=float(i)*6.2831853/12.;
        vec2 offset=vec2(cos(angle),sin(angle))*uTD2DInfos[0].res.xy;
        halo+=highlight(vUV.st+offset*1.8)*.48+highlight(vUV.st+offset*4.5)*.34
             +highlight(vUV.st+offset*8.)*.18;
    }
    fragColor=TDOutputSwizzle(vec4(halo/12.,1.));
}'''
halo=node(glslTOP,'dream_halo')
halo.inputConnectors[0].connect(render)
halo.par.pixeldat=halo_pixel.path
history=node(feedbackTOP,'dream_history')
history.inputConnectors[0].connect(halo)
trail_pixel=node(textDAT,'dream_trail_pixel')
trail_pixel.text='''uniform vec4 uTrail;
out vec4 fragColor;
void main() {
    vec3 current=texture(sTD2DInputs[0],vUV.st).rgb;
    vec3 previous=texture(sTD2DInputs[1],vUV.st).rgb;
    fragColor=TDOutputSwizzle(vec4(max(current,previous*uTrail.x),1.));
}'''
trail=node(glslTOP,'dream_trail')
trail.inputConnectors[0].connect(halo)
trail.inputConnectors[1].connect(history)
trail.par.pixeldat=trail_pixel.path
trail.par.vec0name='uTrail'
trail.par.vec0valuex=.35
history.par.top=trail.path
history.par.resetpulse.pulse()
finish_pixel=node(textDAT,'dream_finish_pixel')
finish_pixel.text='''out vec4 fragColor;
void main() {
    vec2 uv=vUV.st,pixel=uTD2DInfos[0].res.xy;
    vec3 core=texture(sTD2DInputs[0],uv).rgb;
    vec3 soft=(texture(sTD2DInputs[0],uv+pixel).rgb+texture(sTD2DInputs[0],uv-pixel).rgb)*.5;
    vec3 halo=texture(sTD2DInputs[1],uv).rgb;
    vec3 color=mix(core,soft,.025)+halo*.65*(1.-core);
    fragColor=TDOutputSwizzle(vec4(color,1.));
}'''
finish=node(glslTOP,'dream_finish')
finish.inputConnectors[0].connect(render)
finish.inputConnectors[1].connect(trail)
finish.par.pixeldat=finish_pixel.path
for index,item in enumerate((render,halo,history,trail,finish)):
    item.nodeX,item.nodeY=index*180,-1300
if globals().get('SAVE_SCENE', True):
    if project.name.startswith('Playground-Performance'):
        project.save()
    else:
        project.save('D:/DFPI/skills_coding/touchdesigner_official_mcp/Playground-Performance.toe')
print('Playground: three scene modes,',len(cards),'facilities and ten voices ready.')
