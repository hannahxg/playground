"""Regressions for additive groove roles and protected foundation variations."""
import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from groove import FOUNDATION, BACKBEAT, OFFBEAT, suggest_pattern


def voice(hits=(), mode="step", **extra):
    return dict(id="voice", mode=mode, mute=False, volume=.65,
                steps=[i in hits for i in range(16)], **extra)


class GrooveTests(unittest.TestCase):
    def test_ambient_layers_do_not_consume_foundation(self):
        result = suggest_pattern([voice(mode="loop") for _ in range(6)])
        self.assertEqual(result["groove_role"], "foundation")
        self.assertEqual([i+1 for i, hit in enumerate(result["steps"]) if hit], [1, 5, 9, 13])

    def test_layers_fill_backbeat_offbeat_then_syncopated_roles(self):
        tracks, roles = [], []
        for i in range(6):
            result = suggest_pattern(tracks)
            roles.append(result["groove_role"])
            tracks.append(dict(id=str(i), mode="step", mute=False, volume=.5, steps=result["steps"]))
        self.assertEqual(roles, ["foundation", "backbeat", "offbeat", "house percussion", "electro answer", "broken percussion"])

    def test_muted_or_silent_foundation_does_not_block_audible_anchor(self):
        for field in (dict(mute=True), dict(volume=0)):
            track = voice(FOUNDATION)
            track.update(field)
            self.assertEqual(suggest_pattern([track])["groove_role"], "foundation")

    def test_variation_keeps_core_accents_and_does_not_touch_other_tracks(self):
        for role, anchors in (("foundation", FOUNDATION), ("backbeat", BACKBEAT), ("offbeat", OFFBEAT)):
            current = voice(anchors)
            others = [voice((0, 7, 12))]
            before = copy.deepcopy(others)
            variants = []
            for variation in range(3):
                result = suggest_pattern(others + [current], current["steps"], "voice", variation)
                self.assertEqual(result["groove_role"], role)
                self.assertTrue(all(result["steps"][i] for i in anchors))
                variants.append(result["steps"])
            self.assertNotEqual(variants[0], variants[1])
            self.assertEqual(others, before)

    def test_custom_patterns_are_preserved_and_new_voice_repairs_missing_pulse(self):
        context = [voice((0, 6, 10, 14)), voice((3, 7, 11, 15))]
        before = copy.deepcopy(context)
        self.assertEqual(suggest_pattern(context)["groove_role"], "foundation")
        self.assertEqual(context, before)

    def test_invalid_grid_rejected(self):
        with self.assertRaises(ValueError):
            suggest_pattern([dict(mode="step", steps=[True])])


if __name__ == "__main__":
    unittest.main()
