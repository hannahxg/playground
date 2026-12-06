"""Render field recordings into bar-aligned loops and control Live through MCP."""
import asyncio
import copy
import hashlib
import json
import math
import logging
from pathlib import Path
import threading
import time
import uuid

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
import sys
from groove import suggest_pattern, LEVELS, LENGTHS
from audio_levels import quiet_level, POLICY

HERE = Path(__file__).resolve().parent
RATE = 48000
LIVE_STATUS_GRACE = 5.


def write_json(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)


class Composition:
    def __init__(self, catalog, fragments, resume=False):
        self.catalog, self.fragments = catalog, fragments
        self.folder = HERE / "_processing" / "arrangement"
        self.folder.mkdir(parents=True, exist_ok=True)
        self.path = self.folder / "state.json"
        self.lock = threading.RLock()
        self.render_lock = threading.RLock()
        self.wave_lock = threading.Lock()
        self.warm_event = threading.Event()
        self.state = dict(owner=uuid.uuid4().hex, bpm=100, tracks=[], play=False)
        if self.path.exists():
            self.state = json.loads(self.path.read_text(encoding="utf-8"))
            if not resume:
                self.state["play"] = False
        self.revision = 0
        self.processed = -1
        self.observed = None
        self.observed_at = 0
        self.live_contact = 0
        self.error = ""
        self.versions = {}
        self.member_versions = {}
        self.member_errors = {}
        self.hashes = {}
        self.busy = False
        self.tag_event = False
        self.tag_audio_status = 'Ready when music is playing.'
        self.game_music = None
        self.initialized = bool(resume)
        self.thread = threading.Thread(target=lambda: asyncio.run(self.run()), daemon=True)
        self.thread.start()
        self.warm_thread = threading.Thread(target=self.prewarm, daemon=True)
        self.warm_thread.start()
        self.warm_event.set()

    def prewarm(self):
        """Cache settled stopped edits without needing a connection to Live."""
        while self.warm_event.wait():
            self.warm_event.clear()
            time.sleep(.3)
            if self.warm_event.is_set():
                continue
            with self.lock:
                desired, revision = copy.deepcopy(self.state), self.revision
            for track in desired['tracks']:
                if revision != self.revision:
                    break
                try:
                    self.render(track, desired['bpm'])
                except (OSError, RuntimeError, ValueError):
                    logging.info('A preview render could not be warmed for %s', track['id'])

    def source_path(self, sound):
        return HERE.parent / "audio_dataset" / "audio" / self.catalog[sound]["url"].rsplit("/", 1)[-1]

    def fingerprint(self, sound):
        path = self.source_path(sound)
        stat = path.stat()
        stamp = (stat.st_size, stat.st_mtime_ns)
        cached = self.hashes.get(sound)
        if cached is None or cached[0] != stamp:
            with path.open("rb") as source:
                self.hashes[sound] = (stamp, hashlib.file_digest(source, "sha256").hexdigest())
        return self.hashes[sound][1]

    def audio(self, sound, channels=False):
        data, rate = sf.read(self.source_path(sound), dtype="float32", always_2d=True)
        if not channels:
            data = data.mean(axis=1)
        if not len(data) or not np.isfinite(data).all():
            raise ValueError("The source recording could not be decoded.")
        if rate != RATE:
            divisor = math.gcd(rate, RATE)
            data = resample_poly(data, RATE // divisor, rate // divisor,axis=0)
        return data.astype("f")

    def suggest(self, sound, fragment, index=0, context=None, bpm=None):
        # Older clients may still send an overall index; ambient voices do not
        # determine the next rhythmic role.
        with self.lock:
            context = copy.deepcopy(self.state["tracks"] if context is None else context)
            tempo = float(self.state["bpm"] if bpm is None else bpm)
        if not math.isfinite(tempo) or not 40 <= tempo <= 220:
            raise ValueError("Use a tempo between 40 and 220 BPM.")
        item = self.catalog[sound]
        preset = self.fragments.get(fragment, {})
        start, end = float(preset.get("start", 0)), min(float(preset.get("end", 10)), item["duration"])
        mode = "loop"
        groove = suggest_pattern(context)
        if end - start < .04:
            start = max(0, end - .04)
        return dict(start=start, end=end, mode=mode, **groove,
                    volume=LEVELS[groove["groove_role"]] if mode == "step" else .38)

    def update(self, payload):
        with self.lock:
            operation = payload["operation"]
            if operation in ("play", "stop", "retry"):
                if operation != 'retry' and self.game_music:
                    self.game_music.update(override=True, play=None, muted=False)
                if operation != "retry":
                    self.state["play"] = operation == "play"
            elif operation == "sync":
                raw = payload["tracks"]
                bpm = float(payload["bpm"])
                if not isinstance(raw, list) or not math.isfinite(bpm) or not 40 <= bpm <= 220:
                    raise ValueError("Use a tempo between 40 and 220 BPM.")
                tracks, used = [], set()
                previous = {t["id"]: t for t in self.state["tracks"]}
                requested, reserved = {}, set()
                for item in raw:
                    slot=item.get('slot',previous.get(item['id'],{}).get('slot'))
                    if slot is not None:
                        if type(slot) is not int or slot<0 or slot in reserved:
                            raise ValueError('Use distinct nonnegative visual slots.')
                        requested[item['id']]=slot
                        reserved.add(slot)
                for item in raw:
                    track_id = str(uuid.UUID(item["id"]))
                    if track_id in used:
                        raise ValueError("Duplicate voice ID.")
                    used.add(track_id)
                    sound = self.catalog[item["sound"]]
                    start, end, volume = map(float, (item["start"], item["end"], item["volume"]))
                    if not all(math.isfinite(n) for n in (start, end, volume)):
                        raise ValueError("Invalid numeric setting.")
                    if not (0 <= start < end <= sound["duration"] + .02 and end - start >= .035 and 0 <= volume <= 1):
                        raise ValueError("Invalid sample range or level.")
                    if item["mode"] not in ("step", "loop") or len(item["steps"]) != 16:
                        raise ValueError("Invalid playback mode or pattern.")
                    slot = requested[track_id] if track_id in requested else next(
                        n for n in range(len(raw)+len(reserved)+1) if n not in reserved)
                    reserved.add(slot)
                    tracks.append(dict(id=track_id, slot=slot, sound=sound["id"],
                                       fragment=item.get("fragment") if item.get("fragment") in self.fragments else None,
                                       start=start, end=end, volume=volume, mode=item["mode"],
                                       steps=[bool(x) for x in item["steps"]], mute=bool(item["mute"]),
                                       variation=int(item.get("variation", 0))))
                self.state.update(tracks=tracks, bpm=bpm)
                if not tracks:
                    self.state["play"] = False
            else:
                raise ValueError("Unknown arrangement action.")
            write_json(self.path, self.state)
            self.revision += 1
            self.error = ""
            self.warm_event.set()
            return self.snapshot()

    def snapshot(self):
        with self.lock:
            state = copy.deepcopy(self.state)
            state['play'] = self.effective_play()
            observed = self.live_observation()
            actual = observed or {}
            voices = actual.get("voices", {})
            # Live reports warped clip positions in beats. The public state uses seconds.
            voices = {slot: dict(voice, position=voice.get("position", 0) *
                      (60 / self.versions[voice["key"]]["bpm"] if voice.get("key") in self.versions
                       and voice.get("position_unit", "beats") == "beats" else 1))
                      for slot, voice in voices.items()}
            state["connected"] = observed is not None
            state["playing"] = bool(actual.get("playing"))
            state["beat"] = actual.get("beat", 0)
            state["actual_bpm"] = actual.get("bpm", state["bpm"])
            state["error"] = self.error
            state["revision"] = self.revision
            state['game_muted'] = bool(actual.get('game_gate', {}).get('muted'))
            state['collage'] = actual.get('collage') or {}
            state['collage']['selected_count'] = len(state['tracks'])
            state["active"] = []
            for voice in voices.values():
                applied = self.versions.get(voice.get("key"))
                if applied and state["playing"] and not state['game_muted'] and not voice.get("muted") and voice.get("volume", 0) > 0:
                    state["active"].append(dict(applied, position=voice.get("position", 0)))
            for track in state["tracks"]:
                voice = next((v for v in voices.values() if v.get('voice_id') == track['id']), {}) \
                    if actual.get('collage') is not None else voices.get(str(track['slot']), {})
                key = voice.get("key") or self.member_versions.get(track['id'])
                applied = self.versions.get(key)
                track["applied"] = copy.deepcopy(applied) if applied else None
                track["position"] = voice.get("position", 0)
                track["live_loop_beats"] = voice.get("loop_beats")
                track["audible"] = bool(voice.get('key') and applied and state["playing"] and not state['game_muted'] and not voice.get("muted")
                                        and voice.get("volume", 0) > 0)
                track['error'] = self.member_errors.get(track['id'], '')
                if track['error']:
                    track['status'] = 'Unavailable'
                elif self.error:
                    track["status"] = "Retry needed"
                elif not state["play"]:
                    track["status"] = "Ready"
                elif track['mute'] or track['volume'] <= 0:
                    track['status'] = 'Muted'
                elif actual.get('collage') is not None and applied and self.same_content(track, applied, state['bpm']):
                    track['status'] = 'Freeze' if state['game_muted'] else 'Playing' if track['audible'] else 'Waiting'
                elif self.busy or self.processed != self.revision or actual.get('collage') is not None:
                    track["status"] = "Preparing"
                elif applied and self.same_content(track, applied, state["bpm"]):
                    track["status"] = 'Freeze' if state['game_muted'] else "Muted" if voice.get("muted") else "Playing"
                else:
                    track["status"] = "Next bar"
            return state

    def effective_play(self):
        music = self.game_music
        return music['play'] if music and music['play'] is not None and not music['override'] else self.state['play']

    def live_observation(self):
        # Live's main thread may take over a second per reply while rendering.
        # Share one bounded freshness policy across controls, UI and game cues.
        fresh = time.time()-self.observed_at < LIVE_STATUS_GRACE or (
            self.busy and time.monotonic()-self.live_contact < LIVE_STATUS_GRACE)
        return self.observed if fresh else None

    def begin_game_music(self, session):
        with self.lock:
            if self.live_observation() is None:
                raise ValueError('Connect Ableton before starting Musical Statues.')
            if not self.observed.get('game_gate_supported'):
                raise ValueError('Update PlaygroundLive and restart Ableton to enable Musical Statues.')
            if not any(not t['mute'] and t['volume'] > 0 and (t['mode']=='loop' or any(t['steps']))
                       for t in self.state['tracks']):
                raise ValueError('Add an audible arrangement before starting Musical Statues.')
            before = self.effective_play()
            self.game_music = dict(session=session, play=None, muted=True, override=False, expires=time.monotonic()+5)
            if self.error or before != self.effective_play():
                self.error = ''
                self.revision += 1

    def command_game_music(self, session, muted, play=True):
        with self.lock:
            music = self.game_music
            if not music or music['session'] != session or music['override']:
                return
            before = self.effective_play()
            music.update(muted=muted, play=play, expires=time.monotonic()+5)
            if before != self.effective_play():
                self.revision += 1

    def keep_game_music(self, session):
        with self.lock:
            if self.game_music and self.game_music['session'] == session:
                self.game_music['expires'] = time.monotonic()+5

    def end_game_music(self, session):
        with self.lock:
            if self.game_music and self.game_music['session'] == session:
                before = self.effective_play()
                self.game_music = None
                if before != self.effective_play():
                    self.revision += 1

    def game_music_status(self, session):
        with self.lock:
            observed = self.live_observation()
            actual = observed or {}
            gate = actual.get('game_gate', {})
            mine = bool(self.game_music and self.game_music['session'] == session)
            return dict(connected=observed is not None, supported=bool(actual.get('game_gate_supported')),
                        owned=mine and not self.game_music['override'],
                        acknowledged=gate.get('session') == session, muted=bool(gate.get('muted')),
                        running=bool(actual.get('playing') and (actual.get('collage') is not None or
                            any(v.get('key') and not v.get('muted') and v.get('volume', 0)>0
                                for v in actual.get('voices', {}).values()))),
                        pending=self.busy or self.processed != self.revision or bool(actual.get('pending')),
                        bpm=float(actual.get('bpm', self.state['bpm'])),
                        override=bool(mine and self.game_music['override']), error=self.error)

    @staticmethod
    def same_content(track, applied, bpm):
        return all(track[key] == applied[key] for key in
                   ("id", "sound", "start", "end", "mode", "steps", "variation", "volume", "mute")) and applied["bpm"] == bpm

    def render(self, track, bpm):
        with self.render_lock:
            return self._render(track, bpm)

    def _render(self, track, bpm):
        bpm = float(bpm)
        record = dict(track, bpm=bpm, source_hash=self.fingerprint(track["sound"]),
                      renderer=4,leveling=POLICY)
        # Collection hashes are captured independently of the browser request.
        key = hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()[:32]
        self.versions[key] = record
        destination = self.folder / (key + ".wav")
        if destination.exists():
            try:
                cached = sf.info(destination)
                expected = 16*60/bpm if track['mode']=='step' else track['end']-track['start']
                if cached.samplerate == RATE and cached.channels == 1 and cached.frames == round(expected * RATE):
                    return key, destination
            except RuntimeError:
                pass
        with sf.SoundFile(self.source_path(track['sound'])) as source:
            source.seek(round(track['start']*source.samplerate))
            sample = source.read(round((track['end']-track['start'])*source.samplerate),
                                 dtype='float32', always_2d=True)
            rate = source.samplerate
        if rate != RATE:
            divisor = math.gcd(rate, RATE)
            sample = resample_poly(sample, RATE//divisor, rate//divisor, axis=0)
        sample = sample[:round((track['end']-track['start'])*RATE)].copy()
        if len(sample) < .03 * RATE or not np.max(np.abs(sample)):
            raise ValueError("The selected sample is empty or silent.")
        adjustment=quiet_level(sample,RATE)
        sample=sample.mean(axis=1)*adjustment['gain']
        if not np.max(np.abs(sample)):
            raise ValueError('The selected sample cancels to silence when mixed to mono.')
        fade = min(round(.008 * RATE), len(sample) // 4)
        sample[:fade] *= np.linspace(0, 1, fade)
        sample[-fade:] *= np.linspace(1, 0, fade)
        length = round(16 * 60 / bpm * RATE) if track['mode']=='step' else len(sample)
        output = np.zeros(length, dtype="f")
        if track["mode"] == "step":
            for step in range(64):
                if track["steps"][step % 16]:
                    start = round(step / 4 * 60 / bpm * RATE)
                    size = min(len(sample), length - start)
                    strength = .8 + .2 * ((step + track["variation"]) % 3) / 2
                    output[start:start + size] += sample[:size] * strength
        else:
            output[:] = sample
        peak=float(np.max(np.abs(output)))
        if peak>.9:
            output*=.9/peak
        temporary = destination.with_suffix(".tmp.wav")
        sf.write(temporary, output, RATE, subtype="PCM_16")
        temporary.replace(destination)
        return key, destination

    def waveform(self, sound):
        """A bounded, cached overview instead of decoded recordings in every card."""
        with self.wave_lock:
            return self._waveform(sound)

    def _waveform(self, sound):
        fingerprint = self.fingerprint(sound)
        path = self.folder / ('wave-'+fingerprint+'.json')
        if path.exists():
            return json.loads(path.read_text(encoding='utf-8'))
        with sf.SoundFile(self.source_path(sound)) as source:
            length, rate = len(source), source.samplerate
            block = max(1, math.ceil(length/2048))
            peaks = []
            for samples in source.blocks(blocksize=block, dtype='float32', always_2d=True):
                peaks.append(float(np.max(np.abs(samples))))
        value = dict(duration=length/rate, peaks=peaks)
        write_json(path, value)
        return value

    async def run(self):
        while True:
            try:
                params = StdioServerParameters(command=sys.executable, args=[str(HERE / "live_mcp.py")])
                async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as client:
                    await client.initialize()
                    await self.serve(client)
            except Exception as error:
                with self.lock:
                    self.error = "Ableton is unavailable. Enable PlaygroundLive in Live and choose Retry."
                    self.observed = None
                await asyncio.sleep(1)

    def tag_pulse(self):
        with self.lock:
            if self.state['play']:
                self.tag_event = True

    async def serve(self, client):
        async def call(operation, payload=None):
            result = await client.call_tool("arrangement", dict(operation=operation, owner=self.state["owner"],
                                                               payload=payload or {}))
            if result.isError:
                raise RuntimeError(result.content[0].text)
            self.live_contact = time.monotonic()
            return result.structuredContent or json.loads(result.content[0].text)

        # Inspect first. A restarted service restores the draft in a stopped state.
        observed = await call("status")
        if observed.get('collage_supported'):
            return await self.serve_collage(call, observed)
        if 'game_gate_supported' in observed:
            raise RuntimeError('Install the updated PlaygroundLive script and restart Live for collage rotation.')
        observed_at = time.time()
        if not self.initialized:
            await call("stop")
            self.initialized = True
        self.processed = -1
        gate_sent = None
        gate_at = 0
        while True:
            with self.lock:
                self.observed, self.observed_at = observed, observed_at
                if observed.get("error"):
                    self.error = "Live could not apply the queued change. Choose Retry."
                revision = self.revision
                desired = copy.deepcopy(self.state)
                desired['play'] = self.effective_play()
            if revision != self.processed:
                self.busy = True
                try:
                    if not desired["play"]:
                        # Stop already cancels pending launches. Do not queue it
                        # behind extra round trips or preparation of other voices.
                        needs_stop = observed.get('pending') or any(
                            voice.get('key') for voice in observed.get('voices', {}).values())
                        if needs_stop:
                            await call("stop")
                        # Live's main thread acknowledged an immediate stop of
                        # our clips. Publish that acknowledgement before polling
                        # again; do not guess the shared song transport state.
                        observed = copy.deepcopy(observed)
                        for voice in observed.get("voices", {}).values():
                            voice.update(key=None, position=0)
                        observed_at = time.time()
                        with self.lock:
                            self.observed, self.observed_at = observed, observed_at
                        self.processed = revision
                        self.error = ""
                    else:
                        if observed.get("pending"):
                            await call("cancel")
                        prepared = []
                        for track in desired["tracks"]:
                            key, path = await asyncio.to_thread(self.render, track, desired["bpm"])
                            if revision != self.revision:
                                break
                            # Content hashes include the source, trim, tempo and
                            # rendering settings. Reuse the matching clip in Live.
                            clips = observed.get("voices", {}).get(str(track["slot"]), {}).get("clips", [])
                            if key not in clips:
                                await call("prepare", dict(slot=track["slot"], key=key, path=str(path),
                                                           seconds=round(16 * 60 / desired["bpm"] * RATE) / RATE))
                            if revision != self.revision:
                                break
                            prepared.append(dict(slot=track["slot"], key=key, mute=track["mute"], volume=track["volume"]))
                        if revision == self.revision:
                            await call("commit", dict(voices=prepared, bpm=desired["bpm"],
                                                      restart=abs(observed["bpm"] - desired["bpm"]) > .001))
                            self.processed = revision
                            self.error = ""
                except Exception as error:
                    logging.warning("Playground preparation failed: %s", error)
                    self.error = "Could not prepare this change. Check Ableton and choose Retry."
                    self.processed = revision
                finally:
                    self.busy = False
            if self.revision != self.processed:
                # A newer intent (especially Stop) preempts the next status poll.
                continue
            with self.lock:
                music = copy.deepcopy(self.game_music)
            if music and time.monotonic() < music['expires']:
                intent = (music['session'], music['muted'])
                if intent != gate_sent or time.monotonic()-gate_at >= 1:
                    await call('game_gate', dict(session=music['session'], enabled=True, muted=music['muted']))
                    gate_sent, gate_at = intent, time.monotonic()
            elif gate_sent:
                await call('game_gate', dict(session=gate_sent[0], enabled=False, muted=False))
                gate_sent = None
            observed = await call("status")
            observed_at = time.time()
            with self.lock:
                pulse = self.tag_event
                self.tag_event = False
                audible = self.state['play'] and observed.get('playing') and any(
                    v.get('key') and not v.get('muted') for v in observed.get('voices',{}).values())
            if pulse and audible:
                try:
                    result = await call('tag_pulse')
                    self.tag_audio_status = 'Tag pulse active.' if result.get('pulsed') else 'No audible Playground track.'
                except Exception:
                    self.tag_audio_status = 'Reload PlaygroundLive to enable Tag sound.'
            await asyncio.sleep(.04)

    async def serve_collage(self, call, observed):
        """Publish prepared members; Live rotates them without per-cue MCP calls."""
        if not self.initialized:
            await call('stop')
            self.initialized = True
        self.processed = -1
        revision, entries, pending = -1, {}, []
        gate_sent, gate_at, keep_at = None, 0., 0.
        while True:
            with self.lock:
                self.observed, self.observed_at = observed, time.time()
                desired = copy.deepcopy(self.state)
                desired['play'] = self.effective_play()
                current = self.revision
            if current != revision:
                revision = current
                self.member_errors.clear()
                entries = {track['id']:entries[track['id']] for track in desired['tracks']
                    if track['id'] in entries and not track['mute'] and track['volume']>0 and
                    self.same_content(track, self.versions[entries[track['id']]['key']], desired['bpm'])}
                pending = [track for track in desired['tracks'] if track['id'] not in entries and
                    not track['mute'] and track['volume']>0 and (track['mode']=='loop' or any(track['steps']))]
                if not desired['play']:
                    if observed.get('collage') is not None or observed.get('pending') or any(
                            voice.get('key') for voice in observed.get('voices',{}).values()):
                        await call('stop')
                    entries, pending = {}, []
                    self.processed = revision
                    self.error = ''
                elif entries:
                    await call('collage', dict(entries=list(entries.values()), bpm=desired['bpm']))
                    keep_at = time.monotonic()
                    self.processed = revision
                else:
                    # Remove obsolete audio before preparing its replacements.
                    await call('collage', dict(entries=[], bpm=desired['bpm']))
            if desired['play'] and pending:
                self.busy = True
                try:
                    for _ in range(min(7 if not entries else 3, len(pending))):
                        track = pending.pop(0)
                        try:
                            key, path = await asyncio.to_thread(self.render, track, desired['bpm'])
                            entry = dict(id=track['id'], key=key, path=str(path),
                                         seconds=sf.info(path).duration, volume=track['volume'])
                            entries[track['id']] = entry
                            self.member_versions[track['id']] = key
                        except (OSError, RuntimeError, ValueError) as error:
                            self.member_errors[track['id']] = str(error)
                            logging.warning('Collage member %s unavailable: %s', track['id'], error)
                        if self.revision != revision:
                            break
                    if self.revision == revision:
                        await call('collage', dict(entries=list(entries.values()), bpm=desired['bpm']))
                        keep_at = time.monotonic()
                        self.processed = revision
                        self.error = ''
                finally:
                    self.busy = False
            if self.revision != revision:
                continue
            if desired['play'] and not pending and not entries:
                self.error = 'No audible samples are available. Check the member errors.' if self.member_errors else ''
                self.processed = revision
            if desired['play'] and time.monotonic()-keep_at > 2:
                await call('collage_keep')
                keep_at = time.monotonic()
            with self.lock:
                music = copy.deepcopy(self.game_music)
            if music and time.monotonic()<music['expires']:
                intent = (music['session'], music['muted'])
                if intent!=gate_sent or time.monotonic()-gate_at >= 1:
                    await call('game_gate', dict(session=music['session'], enabled=True, muted=music['muted']))
                    gate_sent, gate_at = intent, time.monotonic()
            elif gate_sent:
                await call('game_gate', dict(session=gate_sent[0], enabled=False, muted=False))
                gate_sent = None
            observed = await call('status')
            with self.lock:
                pulse, self.tag_event = self.tag_event, False
            if pulse and desired['play']:
                result = await call('tag_pulse')
                self.tag_audio_status = 'Tag pulse active.' if result.get('pulsed') else 'No audible Playground track.'
            await asyncio.sleep(.06)
