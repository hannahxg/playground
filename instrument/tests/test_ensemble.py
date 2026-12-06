"""Eight-bar source rendering and simultaneous Live playback beyond eight voices."""
import asyncio
import copy
from pathlib import Path
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch
import uuid

import numpy as np
import soundfile as sf

import test_composition as fixtures
import test_tag_audio as live_fixtures


class RenderTests(unittest.TestCase):
    def setUp(self):
        helper = fixtures.CompositionTests(); helper.setUp()
        self.addCleanup(helper.doCleanups)
        self.app, self.track = helper.app, dict(helper.track, mode='loop', end=1)

    def test_short_loop_fills_eight_bars_with_faded_boundaries(self):
        for bpm in (40, 120, 220):
            _, path = self.app.render(self.track, bpm)
            data, rate = sf.read(path)
            self.assertEqual(len(data), round(32*60/bpm*rate))
            self.assertGreater(np.sqrt(np.mean(data[-rate:-1000]**2)), .05)
            self.assertEqual((data[0], data[-1]), (0, 0))
            self.assertLess(np.max(np.abs(np.diff(data))), .05)

    def test_long_selection_is_not_stretched_and_excludes_late_content(self):
        data = np.zeros(22*48000, dtype='f')
        data[2*48000:3*48000] = .2
        data[18*48000:19*48000] = .5
        sf.write(self.app.source_path('1'), data, 48000)
        _, path = self.app.render(dict(self.track, end=22), 120)
        result, rate = sf.read(path)
        self.assertEqual(len(result), 16*rate)
        self.assertGreater(result[2*rate+1000], .19)
        self.assertEqual(np.max(np.abs(result[4*rate:])), 0)

    def test_mixer_changes_reuse_wav_and_keep_latest_metadata(self):
        key, path = self.app.render(self.track, 120)
        stamp = path.stat().st_mtime_ns
        changed = dict(self.track, volume=.2, mute=True)
        self.assertEqual(self.app.render(changed, 120), (key, path))
        self.assertEqual(path.stat().st_mtime_ns, stamp)
        self.assertEqual(self.app.versions[key]['volume'], .2)
        self.assertTrue(self.app.versions[key]['mute'])

    def test_thirty_members_prepare_before_one_commit_and_reuse_clips(self):
        tracks = [dict(self.track, id=str(uuid.uuid4())) for _ in range(30)]
        self.app.update(dict(operation='sync', tracks=tracks, bpm=120))
        self.app.update(dict(operation='play'))
        app, calls = self.app, []
        actual = dict(playing=False, bpm=120, voices={}, ensemble_supported=True)

        class Client:
            async def call_tool(client, name, arguments):
                op, payload = arguments['operation'], arguments['payload']
                calls.append((op, payload))
                if op == 'prepare':
                    actual['voices'][str(payload['slot'])] = dict(key=None, clips=[payload['key']])
                if op == 'commit':
                    self.assertEqual(len(payload['voices']), 30)
                    actual['playing'] = True
                    for item in payload['voices']:
                        actual['voices'][str(item['slot'])].update(item, position=0, muted=item['mute'])
                return NS(isError=False, structuredContent=copy.deepcopy(actual) if op=='status' else {'ok':True}, content=[])

        async def run():
            task = asyncio.create_task(app.serve(Client()))
            try:
                async with asyncio.timeout(10):
                    while app.processed != app.revision:
                        await asyncio.sleep(.01)
                first = [op for op, _ in calls]
                self.assertEqual(first.count('prepare'), 30)
                self.assertEqual(first.count('commit'), 1)
                self.assertLess(max(i for i,op in enumerate(first) if op=='prepare'), first.index('commit'))
                tracks[0]['volume'] = .1
                app.update(dict(operation='sync', tracks=tracks, bpm=120))
                async with asyncio.timeout(5):
                    while app.processed != app.revision:
                        await asyncio.sleep(.01)
                self.assertEqual(sum(op=='prepare' for op,_ in calls), 30)
                self.assertNotIn('collage', [op for op,_ in calls])
            finally:
                task.cancel(); await asyncio.gather(task, return_exceptions=True)
        asyncio.run(run())


class RemoteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        live_fixtures.TagAudioTests.setUpClass()
        cls.module = live_fixtures.TagAudioTests.module

    def setUp(self):
        self.remote = self.module.PlaygroundLive.__new__(self.module.PlaygroundLive)
        self.remote.tag_pulses = []; self.remote.pending = None; self.remote.failure = ''
        self.remote.game_gates = {}; self.remote.ensemble_leases = {}
        self.owned = {}
        self.song = NS(is_playing=True, tempo=120, current_song_time=0)
        self.remote.song = lambda: self.song
        self.remote.tracks = lambda owner: self.owned
        for n in range(30):
            clip = NS(name=f"PG/{'a'*32}/k{n}", is_playing=True, warping=True,
                      playing_position=3., loop_start=0., loop_end=32.)
            slot = NS(has_clip=True, clip=clip)
            track = NS(mute=False, mixer_device=NS(volume=NS(value=.2)), clip_slots=[slot], stops=0)
            track.stop_all_clips = lambda immediate,t=track: setattr(t, 'stops', t.stops+1)
            self.owned[n] = track

    def request(self, operation, payload=None):
        return self.remote.dispatch(dict(owner='a'*32, operation=operation, payload=payload or {}))

    def test_all_thirty_voices_activate_at_old_level_without_rotation(self):
        self.remote.activate(dict(owner='a'*32, bpm=120, armed=True,
            voices=[dict(slot=n, key=f'k{n}', volume=.6, mute=n==29) for n in range(30)]))
        result = self.request('status')
        self.assertIsNone(result['capacity'])
        self.assertEqual(result['loop_bars'], 8)
        self.assertEqual(len(result['voices']), 30)
        self.assertTrue(result['ensemble_supported'])
        for n, track in self.owned.items():
            self.assertAlmostEqual(track.mixer_device.volume.value, .6*.65)
            self.assertEqual(track.mute, n==29)
            self.assertEqual(track.stops, 0)

    def test_freeze_and_resume_restore_every_member_level(self):
        before = {n:track.mixer_device.volume.value for n,track in self.owned.items()}
        self.request('game_gate', dict(session='b'*32, enabled=True, muted=True))
        self.assertTrue(all(t.mixer_device.volume.value==0 for t in self.owned.values()))
        self.request('game_gate', dict(session='b'*32, enabled=True, muted=False))
        self.assertEqual({n:t.mixer_device.volume.value for n,t in self.owned.items()}, before)

    def test_heartbeat_loss_stops_all_owned_tracks(self):
        self.remote.ensemble_leases['a'*32] = 10
        with patch.object(self.module.time, 'monotonic', return_value=11):
            self.remote.maintain_ensembles()
        self.assertTrue(all(t.stops==1 for t in self.owned.values()))


if __name__ == '__main__':
    unittest.main()
