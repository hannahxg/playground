"""Offline regressions for audio rendering, recovery and versioned playback."""
import copy
import asyncio
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
import uuid
from types import SimpleNamespace

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import composition
from composition import Composition, RATE


class CompositionTests(unittest.TestCase):
    def setUp(self):
        test_root = Path(__file__).resolve().parents[1] / "_processing/tests"
        test_root.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=test_root)
        assert Path(self.temp.name).resolve().is_relative_to(test_root.resolve())
        self.addCleanup(self.temp.cleanup)
        self.home = patch.object(composition, "HERE", Path(self.temp.name) / "instrument")
        self.home.start()
        self.addCleanup(self.home.stop)
        self.catalog = {"1": dict(id="1", group="equipment", duration=2, sha256="fixture",
                                  url="/media/audio/fixture.wav")}
        with patch("threading.Thread.start"):
            self.app = Composition(self.catalog, {})
        tone = .25 * np.sin(2 * np.pi * 300 * np.arange(2 * RATE) / RATE).astype("f")
        self.app.source_path("1").parent.mkdir(parents=True, exist_ok=True)
        sf.write(self.app.source_path("1"), tone, RATE)
        self.track = dict(id=str(uuid.uuid4()), sound="1", fragment=None, start=0, end=.12,
                          mode="step", steps=[i in (0, 4, 8, 12) for i in range(16)],
                          volume=.6, mute=False, variation=0)

    def sync(self, tracks=None, bpm=100):
        result = self.app.update(dict(operation="sync", bpm=bpm,
                                    tracks=[self.track] if tracks is None else tracks))
        if result['tracks']:
            return self.app.update(dict(operation='play'))
        return result

    def test_four_bar_render_cache_and_tempo(self):
        self.sync()
        track = self.app.state["tracks"][0]
        key, path = self.app.render(track, 100)
        audio, rate = sf.read(path)
        self.assertEqual((len(audio), rate), (460800, RATE))
        self.assertTrue(np.isfinite(audio).all())
        self.assertGreater(np.max(np.abs(audio[:6000])), .1)
        self.assertEqual(np.max(np.abs(audio[12000:24000])), 0)
        modified = path.stat().st_mtime_ns
        self.assertEqual(self.app.render(track, 100), (key, path))
        self.assertEqual(path.stat().st_mtime_ns, modified)
        other, second = self.app.render(track, 120)
        self.assertNotEqual(other, key)
        self.assertEqual(sf.info(second).frames, 384000)

    def test_quiet_render_is_audible_without_changing_source_or_normal_gain(self):
        source=self.app.source_path('1')
        data,rate=sf.read(source,dtype='float32')
        track=dict(self.track,mode='loop',end=1)
        normal_key,normal_path=self.app.render(track,100)
        normal,_=sf.read(normal_path)
        self.assertLess(np.max(np.abs(normal)),.251)
        sf.write(source,data*.008,rate,subtype='FLOAT')
        original=source.read_bytes()
        quiet_key,quiet_path=self.app.render(track,100)
        quiet,_=sf.read(quiet_path)
        self.assertNotEqual(normal_key,quiet_key)
        self.assertEqual(source.read_bytes(),original)
        self.assertGreater(np.sqrt(np.mean(quiet**2)),.02)
        self.assertLess(np.max(np.abs(quiet)),.9)
        self.assertEqual(self.app.versions[quiet_key]['renderer'],3)

    def test_first_rhythm_after_ambience_gets_quarter_note_pulse(self):
        previous = copy.deepcopy(self.app.state)
        context = [dict(self.track, mode="loop") for _ in range(6)]
        result = self.app.suggest("1", None, index=6, context=context, bpm=120)
        self.assertEqual([i+1 for i, hit in enumerate(result["steps"]) if hit], [1, 5, 9, 13])
        self.assertLessEqual(result["end"] - result["start"], .326)
        self.assertEqual(result["mode"], "step")
        self.assertEqual(self.app.state, previous)

    def test_loop_and_repeated_source_are_independent(self):
        other = dict(self.track, id=str(uuid.uuid4()), mode="loop", end=.4)
        result = self.sync([self.track, other])
        self.assertEqual([t["slot"] for t in result["tracks"]], [0, 1])
        keys = [self.app.render(t, 100)[0] for t in self.app.state["tracks"]]
        self.assertNotEqual(*keys)
        loop, _ = sf.read(self.app.folder / (keys[1] + ".wav"))
        self.assertGreater(np.sqrt(np.mean(loop ** 2)), .05)

    def test_corrupt_cache_rebuild_and_changed_source_invalidation(self):
        self.sync()
        track = self.app.state["tracks"][0]
        key, path = self.app.render(track, 100)
        path.write_bytes(b"broken cache")
        self.assertEqual(self.app.render(track, 100)[0], key)
        self.assertEqual(sf.info(path).frames, 460800)
        source = self.app.source_path("1")
        data, rate = sf.read(source)
        sf.write(source, data * .5, rate)
        self.assertNotEqual(self.app.render(track, 100)[0], key)

    def test_invalid_change_does_not_replace_draft(self):
        self.sync()
        previous = copy.deepcopy(self.app.state)
        too_many = [dict(self.track, id=str(uuid.uuid4())) for _ in range(11)]
        with self.assertRaises(ValueError):
            self.sync(too_many)
        self.assertEqual(self.app.state, previous)
        with self.assertRaises(ValueError):
            self.sync([dict(self.track, end=9)])
        self.assertEqual(self.app.state, previous)

    def test_actual_playback_outlives_pending_removal(self):
        self.sync()
        key, _ = self.app.render(self.app.state["tracks"][0], 100)
        self.app.observed = dict(playing=True, bpm=100, beat=3,
                                voices={"0": dict(key=key, position=1.8, muted=False, volume=.5)})
        self.app.observed_at = time.time()
        self.sync([])
        snapshot = self.app.snapshot()
        self.assertEqual(snapshot["tracks"], [])
        self.assertEqual(snapshot["active"][0]["id"], self.track["id"])
        self.app.observed["voices"] = {}
        self.assertEqual(self.app.snapshot()["active"], [])

    def test_restart_restores_stopped_draft_and_slots(self):
        self.sync()
        self.assertTrue(self.app.state["play"])
        with patch("threading.Thread.start"):
            restored = Composition(self.catalog, {})
        self.assertFalse(restored.state["play"])
        self.assertEqual(restored.state["tracks"], self.app.state["tracks"])
        self.assertEqual(json.loads(self.app.path.read_text())["owner"], restored.state["owner"])

    def test_selection_does_not_autoplay_and_ten_slots_are_available(self):
        tracks = [dict(self.track,id=str(uuid.uuid4())) for _ in range(10)]
        result = self.app.update(dict(operation='sync',tracks=tracks,bpm=100))
        self.assertFalse(result['play'])
        self.assertEqual([t['slot'] for t in result['tracks']],list(range(10)))
        self.app.update(dict(operation='play'))
        self.app.update(dict(operation='stop'))
        tracks[0]['start'] = .01
        self.assertFalse(self.app.update(dict(operation='sync',tracks=tracks,bpm=100))['play'])

    def test_explicit_resume_retains_current_playback_intent(self):
        self.sync()
        with patch("threading.Thread.start"):
            resumed = Composition(self.catalog, {}, resume=True)
        self.assertTrue(resumed.state["play"])
        self.assertTrue(resumed.initialized)
        self.assertEqual(resumed.state["tracks"], self.app.state["tracks"])

    def test_superseded_preparation_never_commits_old_version(self):
        self.sync()
        calls = []
        app = self.app
        changed = False

        class Client:
            async def call_tool(client, name, arguments):
                nonlocal changed
                op, payload = arguments["operation"], arguments["payload"]
                calls.append((op, payload))
                if op == "prepare" and not changed:
                    changed = True
                    self.track["start"] = .03
                    self.sync()
                value = dict(playing=False, beat=0, bpm=100, voices={}) if op == "status" else {"ok": True}
                return SimpleNamespace(isError=False, structuredContent=value, content=[])

        async def check():
            task = asyncio.create_task(app.serve(Client()))
            try:
                async with asyncio.timeout(3):
                    while app.processed != app.revision:
                        await asyncio.sleep(.02)
                commits = [p for op, p in calls if op == "commit"]
                self.assertEqual(len(commits), 1)
                applied = app.versions[commits[0]["voices"][0]["key"]]
                self.assertEqual(applied["start"], .03)
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        asyncio.run(check())

    def test_failed_preparation_leaves_previous_version_playing(self):
        self.sync()
        key, _ = self.app.render(self.app.state["tracks"][0], 100)
        app = self.app
        observed = dict(playing=True, beat=2, bpm=100,
                        voices={"0": dict(key=key, position=1.2, muted=False, volume=.5)})
        app.initialized = True
        self.track["end"] = .2
        self.sync()
        writes = []

        class Client:
            async def call_tool(client, name, arguments):
                op = arguments["operation"]
                writes.append(op)
                if op == "prepare":
                    raise RuntimeError("Fixture import failure")
                return SimpleNamespace(isError=False, structuredContent=observed if op == "status" else {"ok": True}, content=[])

        async def check():
            task = asyncio.create_task(app.serve(Client()))
            try:
                async with asyncio.timeout(3):
                    while app.processed != app.revision:
                        await asyncio.sleep(.02)
                self.assertNotIn("commit", writes)
                self.assertNotIn("stop", writes)
                self.assertIn("Retry", app.error)
                self.assertEqual(app.snapshot()["active"][0]["end"], .12)
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        asyncio.run(check())

    def test_restarting_unchanged_ensemble_reuses_live_clips(self):
        self.sync()
        track = self.app.state["tracks"][0]
        key, _ = self.app.render(track, 100)
        app = self.app
        app.initialized = True
        observed = dict(playing=False, beat=0, bpm=100, pending=False,
                        voices={"0": dict(key=None, clips=[key], muted=False, volume=.6)})
        writes = []

        class Client:
            async def call_tool(client, name, arguments):
                operation = arguments["operation"]
                writes.append(operation)
                if operation == "commit":
                    observed["playing"] = True
                    observed["voices"]["0"]["key"] = key
                if operation == "stop":
                    observed["playing"] = False
                    observed["voices"]["0"]["key"] = None
                value = copy.deepcopy(observed) if operation == "status" else {"ok": True}
                return SimpleNamespace(isError=False, structuredContent=value, content=[])

        async def check():
            task = asyncio.create_task(app.serve(Client()))
            try:
                for operation in (None, "stop", "play"):
                    if operation:
                        app.update(dict(operation=operation))
                    async with asyncio.timeout(3):
                        while app.processed != app.revision:
                            await asyncio.sleep(.01)
                self.assertEqual(writes.count("commit"), 2)
                self.assertNotIn("prepare", writes)
                self.assertNotIn("cancel", writes)
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        asyncio.run(check())

    def test_stop_preempts_remaining_preparation_and_acknowledges_own_clips(self):
        self.sync([self.track, dict(self.track, id=str(uuid.uuid4()))])
        app = self.app
        app.initialized = True
        writes = []
        stopped = asyncio.Event()
        observed = dict(playing=True, beat=2, bpm=100, pending=False,
                        voices={"0": dict(key="previous", clips=[], position=1, muted=False, volume=.6)})

        class Client:
            async def call_tool(client, name, arguments):
                operation = arguments["operation"]
                writes.append(operation)
                if operation == "prepare":
                    app.update(dict(operation="stop"))
                if operation == "stop":
                    stopped.set()
                if operation == "status" and stopped.is_set():
                    # A slow subsequent poll must not delay the acknowledged stop.
                    await asyncio.sleep(10)
                value = observed if operation == "status" else {"stopped": True}
                return SimpleNamespace(isError=False, structuredContent=value, content=[])

        async def check():
            task = asyncio.create_task(app.serve(Client()))
            try:
                async with asyncio.timeout(3):
                    await stopped.wait()
                    while app.processed != app.revision:
                        await asyncio.sleep(.01)
                self.assertEqual(writes.count("prepare"), 1)
                self.assertNotIn("commit", writes)
                self.assertEqual(writes[writes.index("prepare")+1], "stop")
                self.assertIsNone(app.observed["voices"]["0"]["key"])
                self.assertTrue(app.observed["playing"])
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        asyncio.run(check())


if __name__ == "__main__":
    unittest.main()
