"""Dedicated Ableton Control Surface for the local Playground instrument."""
import json
import math
from pathlib import Path
import queue
import socket
import threading
import time
try:
    from .collage_runtime import CollageScore
except ImportError:
    from collage_runtime import CollageScore

import Live
from _Framework.ControlSurface import ControlSurface

VOICE_LIMIT = 8


class PlaygroundLive(ControlSurface):
    def __init__(self, c_instance):
        super().__init__(c_instance)
        self.requests = queue.Queue()
        self.pending = None
        self.failure = ""
        self.tag_pulses = []
        self.game_gates = {}
        self.collages = {}
        self.running = True
        self.listener = socket.socket()
        self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.listener.bind(("127.0.0.1", 9878))
        self.listener.listen(8)
        threading.Thread(target=self.accept, daemon=True).start()
        self.schedule_message(1, self.tick)

    def accept(self):
        while self.running:
            try:
                client, _ = self.listener.accept()
                threading.Thread(target=self.handle, args=(client,), daemon=True).start()
            except OSError:
                break

    def handle(self, client):
        with client:
            client.settimeout(20)
            try:
                data = b""
                while b"\n" not in data and len(data) < 131072:
                    chunk = client.recv(8192)
                    if not chunk:
                        return
                    data += chunk
                request = json.loads(data.split(b"\n", 1)[0])
                reply = queue.Queue()
                self.requests.put((request, reply))
                response = reply.get(timeout=18)
            except Exception as error:
                response = {"error": str(error)}
            client.sendall(json.dumps(response).encode() + b"\n")

    def tick(self):
        if not self.running:
            return
        try:
            self.restore_tag_pulses()
            self.maintain_game_gates()
            if self.pending:
                song = self.song()
                if not song.is_playing or song.current_song_time >= self.pending["beat"]:
                    pending = self.pending
                    self.pending = None
                    self.activate(pending)
            for _ in range(12):
                if self.requests.empty():
                    break
                request, reply = self.requests.get_nowait()
                try:
                    reply.put({"result": self.dispatch(request)})
                except Exception as error:
                    reply.put({"error": str(error)})
            self.advance_collages()
        except Exception as error:
            self.failure = str(error)
            self.log_message("Playground: " + str(error))
        self.schedule_message(1, self.tick)

    def tracks(self, owner):
        prefix = "Playground " + owner[:12] + " / "
        return {int(track.name[len(prefix):]): track for track in self.song().tracks
                if track.name.startswith(prefix) and track.name[len(prefix):].isdigit()}

    def clip_name(self, owner, key):
        return "PG/" + owner + "/" + key

    def locate(self, owner, track, key):
        name = self.clip_name(owner, key)
        return next((slot for slot in track.clip_slots if slot.has_clip and slot.clip.name == name), None)

    def dispatch(self, request):
        owner = request["owner"]
        if len(owner) != 32 or any(c not in "0123456789abcdef" for c in owner):
            raise ValueError("Invalid owner")
        operation = request["operation"]
        payload = request.get("payload", {})
        song = self.song()
        owned = self.tracks(owner)
        if operation == "status":
            voices = {}
            for slot, track in owned.items():
                playing = next((s.clip for s in track.clip_slots if s.has_clip and s.clip.is_playing), None)
                voices[str(slot)] = {
                    "key": playing.name.split("/")[-1] if playing else None,
                    "position": float(playing.playing_position) if playing else 0,
                    "position_unit": "beats" if playing and playing.warping else "seconds",
                    "loop_beats": float(playing.loop_end - playing.loop_start) if playing and playing.warping else None,
                    "muted": track.mute, "volume": self.game_volume(owner, slot, track),
                    "output_volume": track.mixer_device.volume.value,
                    "clips": [s.clip.name.split("/")[-1] for s in track.clip_slots if s.has_clip
                              and s.clip.name.startswith("PG/" + owner + "/")],
                }
            score = getattr(self, 'collages', {}).get(owner)
            collage = score.status() if score else None
            if collage:
                for slot, cue in collage['voices'].items():
                    if slot in voices:
                        voices[slot].update(voice_id=cue['id'], key=cue['key'],
                            position=cue['position'], position_unit='seconds')
            return {"playing": song.is_playing, "beat": float(song.current_song_time),
                    "bpm": song.tempo, "voices": voices, "capacity": VOICE_LIMIT,
                    "pending": bool(self.pending), "error": self.failure,
                    "collage_supported": True, "collage": collage,
                    "game_gate_supported": True,
                    "game_gate": {key:value for key,value in getattr(self, 'game_gates', {}).get(owner, {}).items()
                                  if key in ('session', 'muted')}}
        if operation == 'collage':
            entries = payload['entries']
            seen = set()
            for entry in entries:
                if entry['id'] in seen or not math.isfinite(float(entry['seconds'])) or entry['seconds'] <= 0:
                    raise ValueError('Invalid collage member')
                if not 0 <= float(entry['volume']) <= 1 or not Path(entry['path']).is_file():
                    raise ValueError('Invalid collage asset')
                seen.add(entry['id'])
            if not hasattr(self, 'collages'):
                self.collages = {}
            score = self.collages.get(owner)
            if score is None:
                self.cancel_pending()
                for track in owned.values():
                    track.stop_all_clips(False)
                score = self.collages[owner] = CollageScore()
            score.configure(entries, lambda slot:self.stop_collage_voice(owner, slot))
            for slot, cue in score.active.items():
                track=owned.get(slot)
                if track and not getattr(self,'game_gates',{}).get(owner,{}).get('muted'):
                    track.mixer_device.volume.value=cue['entry']['volume']*.35
            score.expires = time.monotonic()+15
            song.tempo = float(payload['bpm'])
            if entries and not song.is_playing:
                self._transport_owned = True
                song.start_playing()
            self.failure = ''
            return {'configured':len(entries), 'max_active':8}
        if operation == 'collage_keep':
            score = getattr(self, 'collages', {}).get(owner)
            if score:
                score.expires = time.monotonic()+15
            return {'alive':score is not None}
        if operation == 'game_gate':
            session = payload.get('session', '')
            if len(session) != 32 or any(c not in '0123456789abcdef' for c in session):
                raise ValueError('Invalid game session')
            if not isinstance(payload.get('enabled'), bool) or not isinstance(payload.get('muted', False), bool):
                raise ValueError('Invalid game gate')
            if not hasattr(self, 'game_gates'):
                self.game_gates = {}
            gate = self.game_gates.get(owner)
            if not payload['enabled']:
                if gate and gate['session'] == session:
                    self.release_game_gate(owner)
                return {'released': True}
            if gate and gate['session'] != session:
                self.release_game_gate(owner)
                gate = None
            if gate is None:
                self.restore_tag_pulses(force=True)
                gate = dict(session=session, muted=False, levels={})
                self.game_gates[owner] = gate
            if gate['muted'] and not payload['muted']:
                self.restore_gate_levels(gate)
            gate.update(muted=payload['muted'], expires=time.monotonic()+5)
            self.maintain_game_gates()
            return {'session': session, 'muted': gate['muted']}
        if operation == "prepare":
            slot = int(payload["slot"])
            if not 0 <= slot < VOICE_LIMIT:
                raise ValueError("Voice limit")
            path = Path(payload["path"]).resolve()
            # The application renders into its own workspace and only passes WAV assets.
            if path.suffix.lower() != ".wav" or not path.is_file():
                raise ValueError("Missing WAV asset")
            if slot not in owned:
                song.create_audio_track(-1)
                track = song.tracks[-1]
                track.name = "Playground " + owner[:12] + " / " + str(slot)
                track.mixer_device.volume.value = .65
                track.arm = False
                owned[slot] = track
            track = owned[slot]
            existing = self.locate(owner, track, payload["key"])
            if existing:
                if payload.get('one_shot') and not existing.clip.looping and not existing.clip.warping:
                    return {'prepared': True}
                if existing.clip.looping and existing.clip.warping and abs(existing.clip.loop_end - 16) < .0001:
                    return {"prepared": True}
                if existing.clip.is_playing:
                    raise RuntimeError("Stop the invalid clip before retrying")
                existing.delete_clip()
            if self.pending:
                raise RuntimeError("A change is waiting for the next bar")
            candidates = [s for i, s in enumerate(track.clip_slots) if i < 4]
            while len(candidates) < 4:
                song.create_scene(-1)
                candidates = list(track.clip_slots)[:4]
            candidate = next((s for s in candidates if not s.has_clip), None)
            if candidate is None:
                candidate = next((s for s in candidates if s.has_clip and not s.clip.is_playing
                                  and not s.clip.is_triggered and s.clip.name.startswith("PG/" + owner + "/")), None)
                if candidate is None:
                    raise RuntimeError("No free Playground clip slot")
                candidate.delete_clip()
            candidate.create_audio_clip(str(path))
            clip = candidate.clip
            duration = float(payload["seconds"])
            if payload.get('one_shot'):
                clip.looping = False
                clip.warping = False
                clip.start_marker = 0
                clip.end_marker = duration
                clip.name = self.clip_name(owner, payload['key'])
                return {'prepared':True, 'seconds':duration, 'warping':False}
            clip.looping = False
            clip.warping = True
            # Looping requires Warp. Give Live an exact, linear four-bar map.
            clip.add_warp_marker(Live.Clip.WarpMarker(beat_time=16.0, sample_time=duration))
            # The final marker is Live's undeletable shadow tempo marker.
            for marker in list(clip.warp_markers)[:-1]:
                if marker.beat_time not in (0.0, 16.0):
                    clip.remove_warp_marker(marker.beat_time)
            clip.start_marker = 0
            clip.end_marker = 16
            clip.loop_start = 0
            clip.loop_end = 16
            clip.looping = True
            clip.name = self.clip_name(owner, payload["key"])
            return {"prepared": True, "length": clip.length, "loop_end": clip.loop_end,
                    "warping": clip.warping}
        if operation == 'tag_pulse':
            if getattr(self, 'game_gates', {}).get(owner, {}).get('muted'):
                return {'pulsed': False}
            self.restore_tag_pulses(force=True)
            if song.is_playing:
                for slot, track in sorted(owned.items()):
                    if not track.mute and any(s.has_clip and s.clip.is_playing for s in track.clip_slots):
                        parameter=track.mixer_device.volume
                        before=float(parameter.value); reduced=before*.55
                        parameter.value=reduced
                        self.tag_pulses.append((parameter,before,reduced,time.monotonic()+.65))
                        return {'pulsed':True,'slot':slot}
            return {'pulsed':False}
        if operation == "commit":
            # Validate every target before scheduling any state change.
            for item in payload["voices"]:
                track = owned.get(int(item["slot"]))
                if track is None or self.locate(owner, track, item["key"]) is None:
                    raise RuntimeError("Prepared clip is missing")
            payload = dict(payload, owner=owner)
            beat = float(song.current_song_time)
            if song.is_playing:
                # Live's audio engine, rather than the Python timer, launches on the bar.
                for item in payload["voices"]:
                    clip_slot = self.locate(owner, owned[int(item["slot"])], item["key"])
                    if payload.get("restart") or not clip_slot.clip.is_playing:
                        clip_slot.fire(launch_quantization=Live.Song.Quantization.q_bar)
                self.pending = dict(payload, beat=(math.floor(beat / 4) + 1) * 4, armed=True)
            else:
                self.activate(payload)
            self.failure = ""
            return {"queued": True}
        if operation == "stop":
            getattr(self, 'collages', {}).pop(owner, None)
            self.release_game_gate(owner)
            self.restore_tag_pulses(force=True)
            self.cancel_pending()
            for track in owned.values():
                track.stop_all_clips(False)
            if self.transport_owned:
                song.stop_playing()
                self._transport_owned = False
            return {"stopped": True}
        if operation == "cancel":
            self.cancel_pending()
            return {"cancelled": True}
        raise ValueError("Unknown Playground operation")

    def stop_collage_voice(self, owner, slot):
        track = self.tracks(owner).get(slot)
        if track:
            playing=next((s.clip for s in track.clip_slots if s.has_clip and s.clip.is_playing),None)
            position=float(playing.playing_position) if playing else None
            track.stop_all_clips(False)
            return position

    def launch_collage_voice(self, owner, slot, entry, offset):
        self.dispatch(dict(owner=owner, operation='prepare', payload=dict(slot=slot,
            key=entry['key'], path=entry['path'], seconds=entry['seconds'], one_shot=True)))
        track = self.tracks(owner)[slot]
        clip_slot = self.locate(owner, track, entry['key'])
        clip_slot.clip.start_marker = max(0., min(offset, entry['seconds']-.001))
        track.mute = False
        track.mixer_device.volume.value = float(entry['volume'])*.35
        clip_slot.fire(launch_quantization=Live.Song.Quantization.q_no_q)

    def advance_collages(self):
        now = time.monotonic()
        for owner, score in list(getattr(self, 'collages', {}).items()):
            if now >= score.expires:
                for slot in list(score.active):
                    self.stop_collage_voice(owner, slot)
                del self.collages[owner]
                continue
            if not self.song().is_playing:
                score.wall = now
                continue
            frozen = bool(getattr(self, 'game_gates', {}).get(owner, {}).get('muted'))
            score.advance(now, frozen,
                lambda slot, entry, offset:self.launch_collage_voice(owner, slot, entry, offset),
                lambda slot:self.stop_collage_voice(owner, slot),
                lambda slot,cue:self.collage_voice_finished(owner,slot,cue))

    def collage_voice_finished(self, owner, slot, cue):
        track=self.tracks(owner).get(slot)
        clip_slot=self.locate(owner,track,cue['entry']['key']) if track else None
        return not clip_slot or not (clip_slot.clip.is_playing or clip_slot.clip.is_triggered)

    @property
    def transport_owned(self):
        return getattr(self, "_transport_owned", False)

    def cancel_pending(self):
        if self.pending:
            owner = self.pending["owner"]
            owned = self.tracks(owner)
            for item in self.pending["voices"]:
                track = owned.get(int(item["slot"]))
                slot = self.locate(owner, track, item["key"]) if track else None
                if slot and slot.clip.is_triggered:
                    slot.clip.stop()
        self.pending = None

    def activate(self, payload):
        self.restore_tag_pulses(force=True)
        song = self.song()
        owned = self.tracks(payload["owner"])
        keep = {int(item["slot"]) for item in payload["voices"]}
        song.tempo = float(payload["bpm"])
        song.signature_numerator = song.signature_denominator = 4
        for slot, track in owned.items():
            if slot not in keep:
                track.stop_all_clips(False)
                track.mute = True
        for item in payload["voices"]:
            track = owned[int(item["slot"])]
            clip_slot = self.locate(payload["owner"], track, item["key"])
            track.mute = item["mute"]
            level = float(item['volume']) * .65
            gate = getattr(self, 'game_gates', {}).get(payload['owner'])
            if gate and gate['muted']:
                gate['levels'][int(item['slot'])] = (track.mixer_device.volume, level)
                track.mixer_device.volume.value = 0
            else:
                track.mixer_device.volume.value = level
            if not payload.get("armed") and (payload.get("restart") or not clip_slot.clip.is_playing):
                clip_slot.fire(launch_quantization=Live.Song.Quantization.q_no_q)
        if payload["voices"] and payload.get("play", True) and not song.is_playing:
            self._transport_owned = True
            song.start_playing()

    def disconnect(self):
        self.restore_tag_pulses(force=True)
        for owner in list(getattr(self, 'game_gates', {})):
            self.release_game_gate(owner)
        self.running = False
        self.listener.close()
        super().disconnect()

    def restore_tag_pulses(self, force=False):
        keep=[]
        for parameter,before,reduced,until in self.tag_pulses:
            try:
                if force or time.monotonic()>=until or not self.song().is_playing:
                    # A manual mixer change takes precedence over restoration.
                    if abs(parameter.value-reduced)<1e-6:
                        parameter.value=before
                else:
                    keep.append((parameter,before,reduced,until))
            except RuntimeError:
                pass
        self.tag_pulses=keep

    def game_volume(self, owner, slot, track):
        gate = getattr(self, 'game_gates', {}).get(owner, {})
        saved = gate.get('levels', {}).get(slot)
        return saved[1] if saved and gate.get('muted') else track.mixer_device.volume.value

    def restore_gate_levels(self, gate):
        for parameter, level in gate['levels'].values():
            try:
                if abs(parameter.value) < 1e-6:
                    parameter.value = level
            except RuntimeError:
                pass
        gate['levels'].clear()

    def release_game_gate(self, owner):
        gate = getattr(self, 'game_gates', {}).pop(owner, None)
        if gate:
            self.restore_gate_levels(gate)

    def maintain_game_gates(self):
        for owner, gate in list(getattr(self, 'game_gates', {}).items()):
            if time.monotonic() >= gate['expires']:
                self.release_game_gate(owner)
                continue
            if not gate['muted']:
                continue
            for slot, track in self.tracks(owner).items():
                parameter = track.mixer_device.volume
                saved = gate['levels'].get(slot)
                # Capture direct Live mixer edits as the new restoration level.
                if saved is None or abs(parameter.value) > 1e-6:
                    gate['levels'][slot] = (parameter, float(parameter.value))
                parameter.value = 0


def create_instance(c_instance):
    return PlaygroundLive(c_instance)
