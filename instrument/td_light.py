"""Install an isolated native light render in the running Playground TD project.

Run in TD's Textport with exec(compile(Path(path).read_text(), path, 'exec'),
dict(globals(), __file__=path)). The existing dark network is read only.
"""
from pathlib import Path
import hashlib
import json

folder = Path(__file__).resolve().parent
source = op('/playground_forest')
if source is None:
    raise RuntimeError('Open the Playground forest project first.')
runtime = folder / '_processing' / 'td-light'
runtime.mkdir(parents=True, exist_ok=True)


def dark_signature():
    values = {}
    for item in source.children:
        if hasattr(item, 'text'):
            values[item.name] = hashlib.sha256(item.text.encode()).hexdigest()
    for name, params in {
        'forest_view': ('bgcolorr', 'bgcolorg', 'bgcolorb', 'bgcolora'),
        'fine_particles': ('pointsize', 'blending', 'depthwriting'),
        'fine_reference': ('pointsize', 'alpha'),
    }.items():
        item = source.op(name)
        values[name + '_parameters'] = {key: item.par[key].eval() for key in params}
    return values


before = dark_signature()
cards = source.op('browser_input').module.CARDS
net = source.parent().op('playground_light')
if net is None:
    net = source.parent().copy(source, name='playground_light')
net.nodeX, net.nodeY = source.nodeX, source.nodeY - 600
driver = net.op('browser_input')
driver.par.framestart = False

# Resolve references inside the copy explicitly; no light op depends on dark output.
for item in net.findChildren():
    for index, incoming in enumerate(item.inputs):
        if incoming.path.startswith(source.path + '/'):
            item.inputConnectors[index].connect(net.op(incoming.path[len(source.path) + 1:]))
    for parameter in item.pars():
        if parameter.mode == ParMode.CONSTANT:
            value = parameter.val
            if isinstance(value, str) and source.path + '/' in value:
                parameter.val = value.replace(source.path + '/', net.path + '/')

for name in ('dream_halo', 'dream_trail', 'dream_finish'):
    net.op(name).par.pixeldat = net.op(name + '_pixel').path
net.op('particle_shape').par.pixeldat = net.op('particle_shape_pixel').path
for name in ('fine_particles', 'fine_reference'):
    net.op(name).par.colormap = net.op('particle_shape').path
net.op('dream_history').par.top = net.op('dream_trail').path
net.op('dream_halo').inputConnectors[0].connect(net.op('forest_view'))
net.op('dream_history').inputConnectors[0].connect(net.op('dream_halo'))
net.op('dream_trail').inputConnectors[0].connect(net.op('dream_halo'))
net.op('dream_trail').inputConnectors[1].connect(net.op('dream_history'))
net.op('dream_finish').inputConnectors[0].connect(net.op('forest_view'))
net.op('dream_finish').inputConnectors[1].connect(net.op('dream_trail'))

render = net.op('forest_view')
render.par.camera = net.op('camera').path
render.par.bgcolorr = render.par.bgcolorg = render.par.bgcolorb = 0
render.par.bgcolora = 0

# Use photographic vertex colors, before the dark edition's highlight boost.
driver_code = (folder / 'td_driver.py').read_text(encoding='utf-8')
old_color = 'colors = np.clip((data["color"] - .075) * 1.2, 0, 1)'
if old_color not in driver_code:
    raise RuntimeError('The color-loading contract changed; review the light driver.')
driver_code = driver_code.replace(old_color, 'colors = np.clip(data["color"], 0, 1)', 1)
driver.text = f'RUNTIME = {runtime.as_posix()!r}\nCARDS = {cards!r}\n' + driver_code
# Rebuild the copied CHOP values from these original colors on the next frame.
for item in net.children:
    if item.name.endswith('_points'):
        item.store('visual_state', None)

net.op('dream_halo_pixel').text = '''out vec4 fragColor;
void main() {
    vec4 soft=vec4(0.);
    for(int i=0;i<12;i++) {
        float angle=float(i)*6.2831853/12.;
        vec2 direction=vec2(cos(angle),sin(angle))*uTD2DInfos[0].res.xy;
        soft+=texture(sTD2DInputs[0],vUV.st+direction*2.)*.45;
        soft+=texture(sTD2DInputs[0],vUV.st+direction*5.)*.35;
        soft+=texture(sTD2DInputs[0],vUV.st+direction*9.)*.20;
    }
    // RGB and coverage travel together, independent of particle brightness.
    fragColor=TDOutputSwizzle(soft/12.);
}'''
net.op('dream_trail_pixel').text = '''uniform vec4 uTrail;
out vec4 fragColor;
void main() {
    vec4 current=texture(sTD2DInputs[0],vUV.st);
    vec4 previous=texture(sTD2DInputs[1],vUV.st)*uTrail.x;
    fragColor=TDOutputSwizzle(mix(current,previous,uTrail.x*.35));
}'''
net.op('dream_finish_pixel').text = '''out vec4 fragColor;
void main() {
    vec2 uv=vUV.st;
    vec2 offset=uTD2DInfos[0].res.xy*1.25;
    vec4 core=texture(sTD2DInputs[0],uv);
    vec4 halo=texture(sTD2DInputs[1],uv);
    vec3 paper=vec3(247.,247.,244.)/255.;
    vec3 haloColor=halo.rgb/max(halo.a,.0001);
    vec3 backdrop=mix(paper,clamp(haloColor,0.,1.),clamp(halo.a*.30,0.,.16));

    // Use coverage to give pale silhouettes a narrow edge beneath the particles.
    float nearby=max(texture(sTD2DInputs[0],uv+vec2(offset.x,0.)).a,
                     texture(sTD2DInputs[0],uv-vec2(offset.x,0.)).a);
    nearby=max(nearby,texture(sTD2DInputs[0],uv+vec2(0.,offset.y)).a);
    nearby=max(nearby,texture(sTD2DInputs[0],uv-vec2(0.,offset.y)).a);
    float edge=.14*smoothstep(.04,.68,nearby-core.a);
    backdrop=mix(backdrop,vec3(.53,.50,.47),edge);

    // TD outputs premultiplied RGB. Measure unassociated color, then scale all
    // premultiplied channels together so bright paint keeps its hue and coverage.
    vec3 source=clamp(core.rgb/max(core.a,.0001),0.,1.);
    float brightness=dot(source,vec3(.2126,.7152,.0722));
    float highlightScale=1.-.16*smoothstep(.52,.94,brightness);
    vec3 result=core.rgb*highlightScale+backdrop*(1.-core.a);
    fragColor=TDOutputSwizzle(vec4(result,1.));
}'''
net.op('dream_history').par.resetpulse.pulse()
if not (runtime / 'state.json').exists():
    dark_state = folder / '_processing' / 'td' / 'state.json'
    if dark_state.exists():
        (runtime / 'state.json').write_bytes(dark_state.read_bytes())
driver.par.framestart = True

if dark_signature() != before:
    raise RuntimeError('The dark network changed during light installation.')
report = dict(network=net.path, runtime=str(runtime), dark_network_unchanged=True,
              source_colors='Original photographic vertex RGB',
              core='Transparent native TD render', glow='Separate RGBA diffusion and history',
              dark_signature=before)
(runtime / 'installation.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
print('PLAYGROUND_LIGHT_READY', net.path, 'dark network unchanged')
