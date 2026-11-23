"""Validate native renders and assemble an English comparison gallery."""
from pathlib import Path
import hashlib
import json
import html
from PIL import Image, ImageDraw, ImageFont

HERE=Path(__file__).resolve().parent
OUT=HERE/'_processing/point-cloud-study'
manifest=json.loads((OUT/'manifest.json').read_text(encoding='utf-8'))
exports=json.loads((OUT/'exports.json').read_text(encoding='utf-8'))
expected=len(manifest['stages'])*18
assert len(exports['images'])==expected and not exports['errors']
hashes=[]
for record in exports['images']:
    path=OUT/record['file']
    with Image.open(path) as image:
        image.load()
        assert image.size==(960,960)
        assert sum(image.convert('RGB').getextrema()[channel][1]-image.convert('RGB').getextrema()[channel][0] for channel in range(3))>30
    hashes.append(hashlib.sha256(path.read_bytes()).hexdigest())
assert len(set(hashes))==expected,'Some exports repeated a stale frame.'
font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',23)
small=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',17)
title=ImageFont.truetype(str(HERE/'fonts/InstrumentSerif-Regular.ttf'),40)
names=[r['name'] for r in manifest['samples']]


def sheet(background, comparison=False, treatment='depth'):
    tile=450
    example=Image.open(OUT/f'swing-depth-00-{background}.png').convert('RGB')
    canvas=Image.new('RGB',(1440,1580),example.getpixel((0,0)))
    draw=ImageDraw.Draw(canvas)
    ink='#e5eceb' if background=='dark' else '#263a32'
    muted='#a3b2ae' if background=='dark' else '#5b6d64'
    draw.text((34,20),'Playground / '+('Rendering comparison' if comparison else 'Separated particles' if treatment=='particles' else 'Relative-depth study'),font=title,fill=ink)
    draw.text((34,70),background.title()+' background · Native TouchDesigner renders · Same framing in every view',font=small,fill=muted)
    headings=['Existing / 6K','Coverage / original shape','Depth / reviewed masks'] if comparison else ['Front / 0°','Oblique / 45°','Side / 90°']
    for column,label in enumerate(headings):
        draw.text((40+column*470,109),label,font=font,fill=ink)
    for row,name in enumerate(names):
        top=151+row*464
        for column in range(3):
            stage=['baseline','coverage','depth'][column] if comparison else treatment
            angle=0 if comparison else [0,45,90][column]
            image=Image.open(OUT/f'{name}-{stage}-{angle:02}-{background}.png').convert('RGB')
            image=image.resize((tile,tile),Image.Resampling.LANCZOS)
            canvas.paste(image,(25+column*470,top))
        draw.text((36,top+5),name.title(),font=font,fill=ink)
    draw.text((34,1550),'Single-view depth relief + a narrow synthetic back shell. Side views expose missing geometry.',font=small,fill=muted)
    path=OUT/(('rendering-comparison-' if comparison else treatment+'-views-')+background+'.png')
    canvas.save(path)
    return path.name


sheets=[sheet(background,comparison) for comparison in [False,True] for background in ['light','dark']]
sheets += [sheet(background,treatment='particles') for background in ['light','dark']]


def thickness_sheet(background):
    color=Image.open(OUT/f'swing-thick-90-{background}.png').convert('RGB').getpixel((0,0))
    canvas=Image.new('RGB',(1440,1580),color); draw=ImageDraw.Draw(canvas)
    ink='#e5eceb' if background=='dark' else '#263a32'
    muted='#a3b2ae' if background=='dark' else '#5b6d64'
    draw.text((34,20),'Playground / Threefold depth',font=title,fill=ink)
    draw.text((34,70),'Same particles, size, color and camera. Only local Z is scaled around its midpoint.',font=small,fill=muted)
    views=[('particles',90,'Original / side 90°'),('thick',90,'Depth ×3 / side 90°'),('thick',45,'Depth ×3 / oblique 45°')]
    for column,(_,_,label) in enumerate(views):draw.text((40+column*470,109),label,font=font,fill=ink)
    for row,name in enumerate(names):
        top=151+row*464
        for column,(stage,angle,_) in enumerate(views):
            image=Image.open(OUT/f'{name}-{stage}-{angle:02}-{background}.png').convert('RGB')
            canvas.paste(image.resize((450,450),Image.Resampling.LANCZOS),(25+column*470,top))
        draw.text((36,top+5),name.title(),font=font,fill=ink)
    draw.text((34,1550),'Intentional depth exaggeration; no hidden surfaces are reconstructed or filled.',font=small,fill=muted)
    filename=f'thickness-comparison-{background}.png';canvas.save(OUT/filename);return filename


sheets += [thickness_sheet(background) for background in ['light','dark']]
cards=[]
for sample in manifest['samples']:
    name=sample['name']
    credits=html.escape(sample['creator']+' · '+sample['license'])
    cards.append(f'''<article><h2>{name.title()}</h2><div class="views">'''+''.join(
        f'<figure><a class="full" href="{name}-thick-{angle:02}-dark.png" target="_blank"><img src="{name}-thick-{angle:02}-dark.png" data-name="{name}" data-angle="{angle:02}" alt="{name.title()}, {angle} degree view"></a><figcaption>{label}</figcaption></figure>'
        for angle,label in [(0,'Front / 0°'),(45,'Oblique / 45°'),(90,'Side / 90°')])+f'''</div><p class="credits">{sample['particle_points']:,} separated particles · <a href="{html.escape(sample['source_url'],quote=True)}" target="_blank" rel="noopener noreferrer">{credits}</a></p></article>''')
document='''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Playground / Point-cloud studies</title><style>
*{box-sizing:border-box}body{margin:0;background:#10181b;color:#e4ece8;font:15px/1.5 system-ui,sans-serif}main{max-width:1500px;margin:auto;padding:30px}h1{font:42px Georgia,serif;margin:0}p{max-width:960px;color:#aabbb4}.controls{display:flex;gap:10px;flex-wrap:wrap;margin:24px 0}button{border:0;border-radius:24px;padding:10px 18px;color:inherit;background:#293631;font:inherit;cursor:pointer}button[aria-pressed=true]{background:#bbd0c0;color:#17231c}.views{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}figure{margin:0}img{display:block;width:100%;border-radius:20px}figcaption{padding:8px;color:#aabbb4}h2{font:28px Georgia,serif;margin:30px 0 14px}a{color:inherit}.credits{font-size:12px}.light{background:#f6f5f1;color:#263a32}.light p,.light figcaption{color:#5b6d64}.light button{background:#e3e9df}.light button[aria-pressed=true]{background:#bdd0be}@media(max-width:650px){main{padding:18px}.views{grid-template-columns:1fr}}details{margin:25px 0}summary{cursor:pointer}li{margin:8px 0}
</style></head><body><main><h1>Playground / Point-cloud studies</h1><p>Three isolated facilities. Compare the same camera framing on light and dark backgrounds, then separate rendering coverage from estimated depth. Click a view to open its native 960 × 960 PNG.</p><div class="controls" role="group" aria-label="Background"><button id="dark" aria-pressed="true">Dark background</button><button id="light" aria-pressed="false">Light background</button></div><div class="controls" role="group" aria-label="Study stage"><button data-stage="baseline" aria-pressed="false">Existing / 6K</button><button data-stage="coverage" aria-pressed="false">Coverage / original shape</button><button data-stage="depth" aria-pressed="false">Dense surface / depth</button><button data-stage="particles" aria-pressed="false">Separated particles / original depth</button><button data-stage="thick" aria-pressed="true">Particles / depth ×3</button></div>'''+''.join(cards)+'''<details open><summary>What this comparison establishes</summary><ul><li>Existing and coverage views share the original geometry. Coverage changes the point rendering and uses full precision.</li><li>Depth views also use reviewed source-space masks, regularized relative depth, a narrow synthetic back shell, mild shape shading and restrained highlight diffusion.</li><li>The depth stage changes several factors; it is an exploratory treatment, not an isolated benchmark of the depth model.</li><li>Front, oblique and side views use one fixed camera and scale. Side views are not enlarged to hide missing geometry.</li><li>These are single-view reliefs, not complete 3D reconstructions. Thin chains and unseen backs remain uncertain.</li><li>Separated particles use visible screen-space gaps on the same relief instead of overlapping the points into an opaque surface. </li><li>Particles / depth ×3 keeps those identical points and colors and exaggerates local depth threefold. It does not fill unseen geometry; this is the default view.</li><li>The live forest, arrangement and original datasets have not been replaced.</li></ul></details><p>Model: Depth Anything V2 Small · Revision '''+manifest['revision']+''' · Local inference. <a href="Playground-Point-Cloud-Study.tox">TouchDesigner component</a></p></main><script>
let background='dark',stage='thick';function refresh(){document.body.classList.toggle('light',background==='light');for(const image of document.querySelectorAll('img')){image.src=`${image.dataset.name}-${stage}-${image.dataset.angle}-${background}.png`;image.parentElement.href=image.src;}for(const b of document.querySelectorAll('[data-stage]'))b.setAttribute('aria-pressed',String(b.dataset.stage===stage));for(const key of ['light','dark'])document.getElementById(key).setAttribute('aria-pressed',String(key===background));}for(const key of ['light','dark'])document.getElementById(key).onclick=()=>{background=key;refresh();};for(const b of document.querySelectorAll('[data-stage]'))b.onclick=()=>{stage=b.dataset.stage;refresh();};
</script></body></html>'''
(OUT/'index.html').write_text(document,encoding='utf-8')
(OUT/'validation.json').write_text(json.dumps(dict(native_images=expected,unique_images=len(set(hashes)),sheets=sheets,
    renderer=exports['renderer'],errors=[]),indent=2),encoding='utf-8')
print(json.dumps(dict(gallery=str(OUT/'index.html'),sheets=sheets,verified_images=expected)))
