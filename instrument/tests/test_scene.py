"""Focused checks for performance visibility and browser/TD layout sharing."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scene import display_layout


class SceneTests(unittest.TestCase):
    def test_stopped_restores_full_forest(self):
        self.assertFalse(display_layout(dict(playing=False, play=False, active=[]), {}, 2)["performing"])

    def test_active_sources_only_and_repeated_sources_share_facility(self):
        state = dict(playing=True, play=True, active=[dict(fragment="a"), dict(fragment="a"),
                                                     dict(fragment="b"), dict(fragment=None)])
        result = display_layout(state, {"a": {}, "b": {}, "c": {}}, 2)
        self.assertEqual(list(result["cards"]), ["a", "b"])
        self.assertTrue(result["performing"])
        self.assertGreater(result["cards"]["a"]["scale"], 1)
        self.assertNotEqual(result["cards"]["a"]["position"], result["cards"]["b"]["position"])

    def test_eight_voice_layout_fits_framing_limits(self):
        fragments = {str(i): {} for i in range(8)}
        for aspect in (.6, 2.4, 4):
            result = display_layout(dict(playing=True, play=True,
                active=[dict(fragment=k) for k in fragments]), fragments, aspect)
            self.assertEqual(len(result["cards"]), 8)
            self.assertTrue(6 <= result["distance"] <= 23)


if __name__ == "__main__":
    unittest.main()
