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
material = network.op('particle_material')
reference_material = network.op('reference_material') or network.create(constantMAT, 'reference_material')
reference_material.par.alpha = .12
for name, value in [('blending', True), ('depthwrite', False)]:
    parameter = getattr(reference_material.par, name, None)
    if parameter is not None:
        parameter.val = value


def ensure_card(name, material, x, y, point_file=None):
    channels = network.op(name+'_points') or network.create(scriptCHOP, name+'_points')
    channels.par.callbacks = network.op('particle_channels').path
    channels.nodeX, channels.nodeY = x, y+150
    if point_file:
        with np.load(point_file) as data:
            chosen = data['lod_6000'] if 'lod_6000' in data else np.arange(len(data['points']))[::6]
            colors = np.clip((data['color'][chosen]-.075)*1.2, 0, 1)
            coverage = min(2.2, (len(data['points'])/len(chosen))**.5)
            values = np.concatenate((data['points'][chosen], colors,
                                     np.full((len(chosen),1),coverage,dtype='f')),axis=1)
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
    primitive = card.op('particle') or card.create(fileSOP, 'particle')
    primitive.par.file = (folder/'particle.obj').as_posix()
    for parameter in primitive.pars('*'):
        if parameter.name in ('loadonstartpulse','reloadpulse'):
            parameter.pulse()
    primitive.display = primitive.render = True
    card.par.material = material.path
    card.par.instancing = True
    card.par.instanceop = channels.path
    card.par.instancetx, card.par.instancety, card.par.instancetz = 'chan1','chan2','chan3'
    card.par.instancesx, card.par.instancesy, card.par.instancesz = 'chan7','chan7','chan7'
    card.par.instancecolorop = channels.path
    card.par.instancer, card.par.instanceg, card.par.instanceb = 'chan4','chan5','chan6'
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
render.par.bgcolorr, render.par.bgcolorg, render.par.bgcolorb = .965,.96,.945
network.op('diffused_light').par.size = 1.5
network.op('mist_finish').par.cross = .018
if globals().get('SAVE_SCENE', True):
    if project.name.startswith('Playground-Performance'):
        project.save()
    else:
        project.save('D:/DFPI/skills_coding/touchdesigner_official_mcp/Playground-Performance.toe')
print('Playground: three scene modes,',len(cards),'facilities and ten voices ready.')
