"""Behavioral checks for temporary feedback on managed Live tracks."""
import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

# Live's Python host is unavailable in the test runner; model only its used objects.
class TagAudioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / 'live_remote.py'
        spec = importlib.util.spec_from_file_location('tag_live_under_test', path)
        cls.module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {'Live': types.ModuleType('Live'),
            '_Framework': types.ModuleType('_Framework'),
            '_Framework.ControlSurface': types.SimpleNamespace(ControlSurface=object)}):
            spec.loader.exec_module(cls.module)

    def setUp(self):
        self.remote = self.module.PlaygroundLive.__new__(self.module.PlaygroundLive)
        self.remote.tag_pulses = []
        self.song = types.SimpleNamespace(is_playing=True)
        self.remote.song = lambda: self.song
        self.level = types.SimpleNamespace(value=.65)
        self.track = types.SimpleNamespace(mute=False,
            mixer_device=types.SimpleNamespace(volume=self.level),
            clip_slots=[types.SimpleNamespace(has_clip=True, clip=types.SimpleNamespace(is_playing=True))])
        self.remote.tracks = lambda owner: {2: self.track}

    def pulse(self):
        return self.remote.dispatch({'owner': 'a'*32, 'operation': 'tag_pulse'})

    def test_stopped_transport_never_starts(self):
        self.song.is_playing=False
        self.assertFalse(self.pulse()['pulsed'])
        self.assertEqual(self.level.value,.65)
        self.assertFalse(self.song.is_playing)

    def test_feedback_restores_original_level(self):
        with patch.object(self.module.time,'monotonic',return_value=10):
            self.assertTrue(self.pulse()['pulsed'])
        self.assertAlmostEqual(self.level.value,.65*.55)
        with patch.object(self.module.time,'monotonic',return_value=11):
            self.remote.restore_tag_pulses()
        self.assertAlmostEqual(self.level.value,.65)
        self.assertEqual(self.remote.tag_pulses,[])

    def test_manual_mix_change_takes_precedence(self):
        self.pulse();self.level.value=.3
        self.remote.restore_tag_pulses(force=True)
        self.assertEqual(self.level.value,.3)

    def test_muted_track_is_not_used(self):
        self.track.mute=True
        self.assertFalse(self.pulse()['pulsed'])
        self.assertEqual(self.level.value,.65)
