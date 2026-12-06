"""Serve the Playground instrument on loopback."""
import argparse
import asyncio
import json
import math
import mimetypes
import numpy as np
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from urllib.parse import parse_qs, unquote, urlsplit

from bridge import send
from curate import build
from search import Search, rows
from composition import Composition
from scene import display_layout, browse_levels
from forest_layout import browsing_layout
from render_contract import game_scene_id, validated_game_frame
from groove import suggest_pattern
from audio_levels import POLICY
from adaptive_selection import profile_for
from tag_game import TagGame, frozen_scene
import copy
import hashlib

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SEARCH = Search(ROOT)
BLENDER_LOCK = Lock()
CATALOG = {}
FRAGMENTS = {}
FORESTS = {}
POINT_CLOUDS = {}
TD_RUNTIME = HERE / "_processing" / "td"
TD_LOCK = Lock()
ARRANGEMENT = None
GAME = None
SCENES = {}


def game_scene():
    with ARRANGEMENT.lock:
        tracks = copy.deepcopy(ARRANGEMENT.state['tracks'])
    return frozen_scene(tracks, FRAGMENTS, CATALOG['audio'], POINT_CLOUDS)


def prepare():
    for kind, directory in (("audio", "audio_dataset"), ("images", "image_dataset")):
        CATALOG[kind] = {}
        for row in rows(ROOT / directory / "metadata.csv"):
            item_id = row.get("sound_id", row["filename"])
            fields = ("title", "creator", "source_url", "license", "license_url", "tags", "description", "sha256")
            item = {field: row[field] for field in fields}
            item.update(id=item_id, url=f"/media/{kind}/{row['filename']}",
                        group=row.get("group", row.get("source_group")))
            if kind == "audio":
                item["duration"] = float(row["duration_seconds"])
                if item["group"] == "equipment":
                    equipment_labels(item)
            CATALOG[kind][item_id] = item
    for fragment in build():
        with np.load(HERE / "_processing/fragments" / (fragment["id"] + ".npz")) as cloud:
            points = cloud["points"].copy()
            POINT_CLOUDS[fragment["id"]] = points
            low, high = points.min(axis=0), points.max(axis=0)
            colors = np.clip((cloud["color"] - .075) * 1.2, 0, 1)
            binary = HERE / "_processing/fragments" / (fragment["id"] + ".cloud.bin")
            source_cloud = HERE / '_processing/fragments' / (fragment['id']+'.npz')
            if not binary.exists() or binary.stat().st_mtime_ns < source_cloud.stat().st_mtime_ns:
                np.concatenate((points, colors), axis=1).astype("<f4").tofile(binary)
        fragment["cloud"] = f"/fragments/{fragment['id']}.cloud.bin"
        fragment["visual_center"] = ((low + high) / 2).tolist()
        fragment["visual_bounds"] = [low.tolist(), high.tolist()]
        fragment['selection']=profile_for(points,fragment,CATALOG['images'][fragment['image']])
        fragment['visual_height'] = float(high[1]-low[1])
        fragment['point_count'] = len(points)
        fragment["visual_fit"] = min(4, 2.35 / max(.1, float(high[0] - low[0])),
                                      1.85 / max(.1, float(high[1] - low[1])))
        item = CATALOG["audio"][fragment["sound"]]
        fragment["end"] = min(fragment["end"], item["duration"])
        fragment["start"] = min(fragment["start"], max(0, fragment["end"] - .2))
        fragment["texture"] = f"/fragments/{fragment['id']}.png"
        fragment['thumbnail'] = f"/fragments/{fragment['id']}-preview.png"
        FRAGMENTS[fragment["id"]] = fragment
    FORESTS.update(dark=browsing_layout(FRAGMENTS), light=FRAGMENTS)


def equipment_labels(item):
    import re
    label = (item["title"] + " " + item["tags"]).lower()
    families = {
        "seesaw": r"see.?saw|teeter.?totter", "swing": r"swing|ljulj",
        "slide": r"\bslide", "roundabout": r"carousel|roundabout|merry.go.round",
    }
    actions = {
        "single hit": r"clank|\bimpact|\bknock|\bhitting\b", "repeated creak": r"creak|squeak",
        "rattle": r"rattl|chain", "scrape": r"scrap|friction",
    }
    item["facility"] = [name for name, pattern in families.items() if re.search(pattern, label)] or ["unknown"]
    item["action"] = [name for name, pattern in actions.items() if re.search(pattern, label)] or ["unknown"]


class Handler(BaseHTTPRequestHandler):
    def log_request(self, code="-", size="-"):
        if self.path not in {'/api/td-frame','/api/game','/api/game/observe','/api/arrangement'} or str(code) not in {"200", "204"}:
            super().log_request(code, size)

    def json(self, value, status=200):
        content = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def file(self, directory, name):
        if Path(name).name != name or name in {".", ".."}:
            return self.send_error(404)
        path = directory / name
        if not path.is_file():
            return self.send_error(404)
        import shutil
        with path.open("rb") as source:
            self.send_response(200)
            self.send_header("Content-Type", mimetypes.guess_type(path)[0] or "application/octet-stream")
            self.send_header("Content-Length", str(path.stat().st_size))
            if directory == HERE or name.endswith('.cloud.bin'):
                self.send_header('Cache-Control', 'no-cache')
            self.end_headers()
            shutil.copyfileobj(source, self.wfile)

    def do_GET(self):
        route = urlsplit(self.path)
        if route.path == "/api/catalog":
            edition = parse_qs(route.query).get('edition', ['dark'])[0]
            return self.json({**CATALOG, "audio_leveling":POLICY, "max_voices": None, 'max_active':None, 'loop_bars':8,
                              "fragments": list(FORESTS.get(edition, FORESTS['dark']).values())})
        if route.path == "/api/arrangement":
            return self.json(ARRANGEMENT.snapshot())
        if route.path == '/api/waveform':
            sound = parse_qs(route.query).get('id', [''])[0]
            if sound not in CATALOG['audio']:
                return self.json({'error':'Unknown sound.'}, 404)
            return self.json(ARRANGEMENT.waveform(sound))
        if route.path == '/api/scene':
            key=parse_qs(route.query).get('key',[''])[0]
            value=SCENES.get(key)
            return self.json(value if value else {'error':'Scene expired; retry the frame.'},200 if value else 404)
        if route.path == '/api/game':
            value=GAME.snapshot(heartbeat=True)
            value['audio_status']=ARRANGEMENT.tag_audio_status
            return self.json(value)
        if route.path == "/api/search":
            params = parse_qs(route.query)
            kind = params.get("kind", [""])[0]
            query = params.get("q", [""])[0].strip()
            if kind not in CATALOG or not query or len(query) > 180:
                return self.json({"error": "Enter a query of up to 180 characters."}, 400)
            try:
                return self.json({"ids": SEARCH.rank(kind, query)})
            except Exception as exc:
                self.log_error("Search failed: %s", exc)
                return self.json({"error": "The local search model could not load."}, 503)
        if route.path in {"/", "/app.js", "/forest.js", "/forest_camera.js", "/tour.js", "/slices.js", "/selection.js", "/audio.js", "/style.css", '/tag.js', '/viewport.js'}:
            return self.file(HERE, route.path[1:] or "index.html")
        if route.path.startswith("/three/"):
            return self.file(HERE / "node_modules/three/build", route.path.rsplit("/", 1)[-1])
        if route.path.startswith("/fonts/"):
            return self.file(HERE / "fonts", route.path.rsplit("/", 1)[-1])
        if route.path.startswith("/fragments/"):
            return self.file(HERE / "_processing/fragments", route.path.rsplit("/", 1)[-1])
        parts = route.path.split("/")
        if len(parts) == 4 and parts[1] == "media" and parts[2] in CATALOG:
            directory = "image_dataset/images" if parts[2] == "images" else "audio_dataset/audio"
            return self.file(ROOT / directory, unquote(parts[3]))
        self.send_error(404)

    def do_POST(self):
        if self.path not in {"/api/blender", "/api/td-frame", "/api/arrangement", "/api/suggest", "/api/groove", '/api/game/control', '/api/game/observe'}:
            return self.send_error(404)
        try:
            host = self.headers.get("Host", "")
            if host.split(":")[0] not in {"127.0.0.1", "localhost"} or self.headers.get("Origin") not in (None, f"http://{host}"):
                return self.send_error(403)
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= (250000 if self.path=='/api/game/observe' else 4*1024*1024):
                raise ValueError
            tracks = json.loads(self.rfile.read(size))
            if self.path == '/api/game/control':
                if tracks.get('session'):
                    with GAME.lock:
                        if tracks['session'] != GAME.session:
                            return self.json({'error':'The game session changed. Please retry.'},409)
                        return self.json(GAME.control(tracks['operation'], tracks.get('count',6), tracks.get('game_mode')))
                return self.json(GAME.control(tracks['operation'], tracks.get('count',6), tracks.get('game_mode')))
            if self.path == '/api/game/observe':
                with GAME.lock:
                    game=GAME.snapshot()
                    if (not game['session'] or tracks.get('scene_id') != game_scene_id(game)
                            or tracks.get('facility_count') != len((game.get('scene') or {}).get('cards',{}))
                            or not isinstance(tracks.get('point_count'),(int,float))
                            or not math.isfinite(tracks['point_count']) or tracks['point_count']<=0):
                        return self.json({'error':'The playground space is not ready. Reload or retry the space.'},409)
                return self.json({'accepted':GAME.submit(tracks['session'],tracks['ticket'],tracks['image'])})
            if self.path == "/api/arrangement":
                return self.json(ARRANGEMENT.update(tracks))
            if self.path == "/api/suggest":
                return self.json(ARRANGEMENT.suggest(tracks["sound"], tracks.get("fragment"),
                                                     context=tracks.get("context"), bpm=tracks.get("bpm")))
            if self.path == "/api/groove":
                return self.json(suggest_pattern(tracks["context"], tracks.get("current_steps"),
                                                tracks.get("exclude"), tracks.get("variation", 0)))
            if self.path == "/api/td-frame":
                return self.td_frame(tracks)
            if not isinstance(tracks, list) or len(tracks) > 64:
                raise ValueError
            data = []
            for track in tracks:
                sound = CATALOG["audio"][track["sound"]]
                fragment = FRAGMENTS.get(track.get("fragment"))
                steps = [i for i, enabled in enumerate(track["steps"][:16]) if enabled is True]
                if track["mode"] not in ("step", "loop"):
                    raise ValueError
                if track["mute"] or float(track["volume"]) <= 0 or (track["mode"] == "step" and not steps):
                    continue
                texture = str(HERE / "_processing/fragments" / (fragment["id"] + ".png")) if fragment else None
                data.append(dict(name=fragment["name"] if fragment else sound["title"],
                                 texture=texture, steps=steps, mode=track["mode"], sound=sound["id"]))
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            if self.path.startswith('/api/game/'):
                return self.json({'error':str(exc) or 'Invalid game request.'},400)
            return self.json({"error": "Invalid arrangement."}, 400)
        try:
            with BLENDER_LOCK:
                asyncio.run(asyncio.wait_for(send(data), timeout=25))
        except Exception as exc:
            self.log_error("Blender transfer failed: %s", exc)
            return self.json({"error": "Could not reach Blender MCP. Start its add-on server and retry."}, 503)
        self.json({"tracks": len(data)})

    def td_frame(self, state):
        # Visual editions have separate cameras, frame files and TD networks.
        runtime = TD_RUNTIME.parent / 'td-light' if state.get('edition') == 'light' else TD_RUNTIME
        camera = [float(value) for value in state["camera"]]
        target = [float(value) for value in state.get("target", [0, 2, 0])]
        aspect = float(state["aspect"])
        view_shift=float(state.get('view_shift',0))
        if not math.isfinite(view_shift) or not 0<=view_shift<.5:
            raise ValueError
        if any(len(vector) != 3 or not all(math.isfinite(x) and abs(x) <= 10000 for x in vector)
               for vector in (camera, target)):
            raise ValueError
        if math.dist(camera, target) < .01:
            raise ValueError
        if not math.isfinite(aspect):
            raise ValueError
        poses=state.get('poses',{})
        if not isinstance(poses,dict) or len(poses)>len(FRAGMENTS):
            raise ValueError
        for key,angles in poses.items():
            if key not in FRAGMENTS or not isinstance(angles,list) or len(angles)!=3 or not all(
                    isinstance(value,(int,float)) and math.isfinite(value) and abs(value)<=20 for value in angles):
                raise ValueError
        now = time.time()
        loops, hits = {}, {}
        playback = ARRANGEMENT.snapshot()
        display = display_layout(playback, FRAGMENTS, min(4, max(.6, aspect)),
                                 CATALOG["audio"], POINT_CLOUDS, state.get("edit"), state.get('view'))
        game = GAME.snapshot() if GAME else None
        game_view = state.get('view') == 'tag'
        # Other open tabs must not replace a frozen game's TD scene with a forest.
        if game and game['session'] and not game_view:
            self.send_response(204)
            self.send_header('Content-Length', '0')
            self.end_headers()
            return
        markers = []
        if game_view:
            if not game or game['session'] != state.get('game_session') or game['status']=='idle':
                return self.json({'error':'The game view has expired.'},409)
            display = game['scene']
            selected = next((p for p in game['players'] if p['id']==state.get('game_player')),None)
            visible = selected['visible'] if selected else [p['id'] for p in game['players']]
            markers = [dict(id=p['id'],position=p['position'],color=(
                           '#'+''.join(f'{round(int(p["color"][index:index+2],16)*.25):02x}' for index in (1,3,5))
                           if p.get('found') else p['color']),radius=game['cell']*.42)
                       for p in game['players'] if p['id'] in visible]
        preview = state.get("preview") or {}
        preview_id = preview.get("fragment")
        if preview_id in FRAGMENTS:
            age, duration = float(preview.get("age", 0)), float(preview.get("duration", 0))
            if not all(math.isfinite(x) for x in (age, duration)):
                raise ValueError
            preview = dict(fragment=preview_id, at=now - max(0, age), duration=min(60, max(0, duration)))
        else:
            preview = None
        for applied in playback["active"]:
            key = applied["id"]
            if not applied.get("fragment"):
                continue
            volume = applied["volume"]
            if applied["mode"] == "loop":
                loops[key] = max(volume, loops.get(key, 0))
            else:
                bpm = applied["bpm"]
                position = applied["position"] * bpm / 60
                offsets = [((position - step / 4) % 4) * 60 / bpm
                           for step, enabled in enumerate(applied["steps"]) if enabled]
                if offsets and min(offsets) < .9:
                    age = min(offsets)
                    current = hits.get(key)
                    if current is None or current[0] < now - age:
                        hits[key] = [now - age, volume]
        forest = FORESTS.get('light' if state.get('edition') == 'light' else 'dark', FRAGMENTS)
        lod = browse_levels(camera, forest, aspect) if display['mode'] == 'explore' else {}
        clean = dict(camera=camera, target=target, aspect=min(4, max(.6, aspect)), view_shift=view_shift, loops=loops, hits=hits, lod=lod,
                     scene_id=game_scene_id(game) if game_view else '',
                     preview=preview, display=display, poses=poses, markers=markers, updated=now,
                     forest_positions={key: item['position'] for key, item in forest.items()}
                     if state.get('edition') != 'light' and display['mode'] == 'explore' else {})
        with TD_LOCK:
            runtime.mkdir(parents=True, exist_ok=True)
            temporary = runtime / "state-next.json"
            temporary.write_text(json.dumps(clean), encoding="utf-8")
            try:
                temporary.replace(runtime / "state.json")
            except PermissionError:
                pass
            acknowledged=None
            if game_view:
                content,acknowledged=validated_game_frame(runtime,clean['scene_id'],len(display.get('cards',{})))
            else:
                frame = runtime / "frame.jpg"
                try:
                    content = frame.read_bytes() if now - frame.stat().st_mtime < 1.5 else b""
                except (FileNotFoundError, PermissionError):
                    content = b""
        self.send_response(200 if content else 204)
        self.send_header("Cache-Control", "no-store")
        if acknowledged:
            self.send_header('X-Playground-Rendered-Scene',acknowledged['scene_id'])
            self.send_header('X-Playground-Rendered-Facilities',str(acknowledged['facility_count']))
        description=json.dumps(display,separators=(',',':'))
        if len(description)<12000:
            self.send_header('X-Playground-Scene',description)
        else:
            key=hashlib.sha256(description.encode()).hexdigest()[:24]
            with TD_LOCK:
                SCENES[key]=display
                if len(SCENES)>32:
                    SCENES.pop(next(iter(SCENES)))
            self.send_header('X-Playground-Scene-URL','/api/scene?key='+key)
        self.send_header("Content-Length", str(len(content)))
        if content:
            self.send_header("Content-Type", "image/jpeg")
        self.end_headers()
        if content:
            self.wfile.write(content)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--resume", action="store_true", help="Retain Live playback during a deliberate service reload.")
    args = parser.parse_args()
    prepare()
    ARRANGEMENT = Composition(CATALOG["audio"], FRAGMENTS, resume=args.resume)
    GAME = TagGame(game_scene, on_tag=ARRANGEMENT.tag_pulse, music=ARRANGEMENT)
    print(f"Playground: http://127.0.0.1:{args.port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()

