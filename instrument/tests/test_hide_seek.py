"""Hide-and-seek phase, perception and cancellation invariants."""
import copy
import sys
from pathlib import Path
import unittest
from unittest.mock import Mock, patch
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tag_game import TagGame, VoxelWorld
from instrument.tests.test_tag_game import fixture
from hide_seek import HideSeekRules, HIDE_SECONDS, SEEK_SECONDS, RESULT_SECONDS


class HideSeekTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scene, cls.cloud = fixture()
        cls.world = VoxelWorld(cls.cloud)

    def game(self, decide=None):
        self.now = 0.
        self.builder = Mock(side_effect=lambda: (copy.deepcopy(self.scene), self.cloud))
        self.audio = Mock()
        game = TagGame(self.builder, decide=decide or (lambda t, i: dict(action='wait', reason='Observe.')),
                       on_tag=self.audio, threaded=False, clock=lambda: self.now)
        with patch('tag_game.VoxelWorld', return_value=self.world):
            game.control('start', game_mode='hide_and_seek')
        return game

    def step(self, game, seconds=.1):
        self.now += seconds
        game.heartbeat = self.now
        game._tick()

    def seek(self, game):
        game.hide.phase_elapsed = HIDE_SECONDS-.05
        self.step(game)

    def test_counting_blocks_seeker_perception_and_model_turn(self):
        game = self.game()
        self.assertEqual(len(game.players), 6)
        seeker = game.players[0]
        self.assertEqual(seeker['role'], 'seeker')
        self.assertEqual(sum(p['role'] == 'hider' for p in game.players), 5)
        self.assertEqual(game.visible(seeker), [])
        self.assertNotEqual(game.ticket['player'], seeker['id'])
        self.assertEqual(game.ticket['phase'], 'hiding')
        start = seeker['position'].copy()
        seeker['path'] = [game.players[1]['position'].copy()]
        seeker['velocity'] = np.ones(3)
        self.step(game)
        np.testing.assert_array_equal(seeker['position'], start)
        self.assertNotIn('paths', game.snapshot()['observation'])

    def test_hiders_have_real_cover_choices_and_can_settle(self):
        game = self.game()
        ticket = game.ticket
        self.assertTrue(any(option['id'].startswith('cover_') for option in ticket['options']))
        for route in ticket['paths'].values():
            self.assertFalse(game.world.clear(game.hide.base, route[-1], sight=True))
        player = game.players[ticket['index']]
        player['position'] = game.hide.covers[0][0].copy()
        game.ticket = None
        game.cursor = ticket['index']
        game.decide = lambda t, i: dict(action='hide_here', reason='This fragment blocks the base view.')
        ticket = game._observation()
        game._infer(ticket, '')
        self.assertTrue(player['settled'])
        self.assertEqual(player['status'], 'hidden')
        self.assertFalse(game.hide.eligible(player))

    def test_hiders_freeze_and_only_seeker_receives_search_turns(self):
        game = self.game()
        self.seek(game)
        self.assertEqual(game.hide.phase, 'seeking')
        positions = [p['position'].copy() for p in game.players[1:]]
        for player in game.players[1:]:
            player['velocity'] = np.ones(3)
            player['path'] = [game.players[0]['position'].copy()]
        self.step(game)
        for player, position in zip(game.players[1:], positions):
            np.testing.assert_array_equal(player['position'], position)
        self.assertEqual(game._observation()['player'], 'P1')

    def test_search_choices_use_cover_geometry_and_do_not_wait_for_unseen_players(self):
        game = self.game()
        self.seek(game)
        with patch.object(game, 'visible', return_value=[]):
            options, paths = game._options(game.players[0])
        self.assertTrue(any(option['id'].startswith('search_shelter') for option in options))
        self.assertNotIn('wait', [option['id'] for option in options])
        self.assertFalse(any(option['id'].startswith('inspect') for option in options))
        for name, route in paths.items():
            if name.startswith('search_shelter'):
                self.assertTrue(any(np.allclose(route[-1], point) for point in game.hide.covers[0]))

    def test_find_requires_continuous_visibility_and_never_changes_roles_or_audio(self):
        game = self.game()
        self.seek(game)
        with patch.object(game, 'visible', return_value=['P2']):
            for _ in range(8): self.step(game)
            self.assertFalse(game.players[1]['found'])
        with patch.object(game, 'visible', return_value=[]): self.step(game)
        with patch.object(game, 'visible', return_value=['P2']):
            for _ in range(9): self.step(game)
            self.assertFalse(game.players[1]['found'])
            self.step(game)
            self.assertTrue(game.players[1]['found'])
            for _ in range(12): self.step(game)
        self.assertEqual(game.hide.found_order, ['P2'])
        self.assertEqual(game.players[0]['role'], 'seeker')
        self.assertEqual(game.players[1]['role'], 'hider')
        self.assertEqual(game.tags, 0)
        self.audio.assert_not_called()

    def test_real_occlusion_distance_and_field_of_view_prevent_finds(self):
        game = self.game()
        self.seek(game)
        a, b = game.players[:2]
        cell = game.world.cell
        a['position'] = np.array([-cell*2.5, 0, 0])
        b['position'] = -a['position']
        a['direction'] = np.array([1., 0, 0])
        self.assertNotIn('P2', game.visible(a))
        b['position'] = a['position']+np.array([0, cell*3, 0])
        a['direction'] = np.array([0., -1, 0])
        self.assertNotIn('P2', game.visible(a))
        a['direction'] *= -1
        self.assertIn('P2', game.visible(a))
        b['position'] = a['position']+np.array([0, cell*26, 0])
        self.assertNotIn('P2', game.visible(a))

    def test_all_found_rotates_seeker_and_keeps_frozen_scene(self):
        game = self.game()
        scene = game.scene
        self.seek(game)
        with patch.object(game, 'visible', return_value=['P2', 'P3', 'P4', 'P5', 'P6']):
            for _ in range(10): self.step(game)
        self.assertEqual(game.hide.phase, 'results')
        self.assertEqual(game.hide.outcome, 'All five found')
        self.assertIsNone(game._observation())
        game.hide.phase_elapsed = RESULT_SECONDS-.05
        self.step(game)
        self.assertEqual(game.hide.round, 2)
        self.assertEqual(game.players[1]['role'], 'seeker')
        self.assertEqual(game.hide.phase, 'hiding')
        self.assertEqual(game.hide.found_order, [])
        self.assertIs(game.scene, scene)
        self.builder.assert_called_once()

    def test_timeout_reports_unfound_and_pause_does_not_advance(self):
        game = self.game()
        self.seek(game)
        game.hide.phase_elapsed = SEEK_SECONDS-.05
        with patch.object(game, 'visible', return_value=[]): self.step(game)
        self.assertEqual(game.hide.phase, 'results')
        self.assertIn('5 still hidden', game.hide.outcome)
        game.control('pause')
        phase_time = game.hide.phase_elapsed
        for _ in range(60): self.step(game)
        self.assertEqual(game.hide.round, 1)
        self.assertEqual(game.hide.phase_elapsed, phase_time)
        game.control('start')
        game.hide.phase_elapsed = RESULT_SECONDS-.05
        self.step(game)
        self.assertEqual(game.hide.round, 2)

    def test_heartbeat_loss_preserves_phase_and_countdown(self):
        game = self.game()
        left = game.snapshot()['phase_remaining']
        self.now = 13
        game._tick()
        self.assertEqual(game.status, 'paused')
        self.assertEqual(game.snapshot()['phase_remaining'], left)

    def test_late_hiding_decision_cannot_move_a_frozen_hider(self):
        game = self.game(lambda t, i: dict(action=t['options'][0]['id'], reason='Move to cover.'))
        ticket = game.ticket
        self.seek(game)
        player = game.players[ticket['index']]
        game._infer(ticket, '')
        self.assertEqual(player['path'], [])
        self.assertEqual(player['decisions'], 0)

    def test_model_error_pauses_hide_round_and_resume_retries(self):
        game = self.game(lambda t, i: dict(action='teleport', reason='Invalid.'))
        player = game.players[game.ticket['index']]
        game._infer(game.ticket, '')
        self.assertEqual(game.status, 'paused')
        self.assertTrue(player['error'])
        game.control('start')
        self.assertEqual(game.status, 'running')
        self.assertFalse(player['error'])

    def test_invalid_mode_or_inadequate_cover_preserves_existing_game(self):
        game = self.game()
        session = game.session
        with self.assertRaisesRegex(ValueError, 'Close'):
            game.control('start', game_mode='tag')
        with self.assertRaisesRegex(ValueError, 'Choose'):
            game.control('start', game_mode='unknown')
        with patch('tag_game.VoxelWorld', return_value=self.world), \
             patch.object(HideSeekRules, '_cover_positions', return_value=[]):
            with self.assertRaisesRegex(ValueError, 'hiding cover'):
                game.control('reset', game_mode='hide_and_seek')
        self.assertEqual(game.session, session)
        self.assertEqual(game.status, 'running')

    def test_reset_freezes_new_draft_but_waits_for_resume(self):
        game = self.game()
        with patch('tag_game.VoxelWorld', return_value=self.world):
            game.control('reset')
        self.assertEqual(game.status, 'paused')
        self.assertEqual(game.hide.phase, 'hiding')
        self.assertEqual(game.hide.round, 1)
        self.assertEqual(self.builder.call_count, 2)


if __name__ == '__main__':
    unittest.main()
