"""Deterministic music-cue, performer freeze and mixer restoration checks."""
import copy
import sys
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tag_game import TagGame, VoxelWorld
from instrument.tests.test_tag_game import fixture
import instrument.tests.test_tag_audio as audio_fixtures
import instrument.tests.test_composition as composition_fixtures


class FakeMusic:
    def __init__(self):
        self.value = dict(connected=True, supported=True, acknowledged=True, muted=True,
                          running=False, pending=False, bpm=120., owned=True, override=False, error='')
        self.commands = []

    def begin_game_music(self, session):
        self.commands.append(('begin', session))
        self.value.update(acknowledged=True, owned=True, override=False)

    def command_game_music(self, session, muted, play=True):
        self.commands.append(('gate', muted, play))

    def keep_game_music(self, session):
        pass

    def end_game_music(self, session):
        self.commands.append(('end', session))
        self.value['owned'] = False

    def game_music_status(self, session):
        return self.value.copy()


class StatuesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scene, cls.cloud = fixture()
        cls.world = VoxelWorld(cls.cloud)

    def setUp(self):
        self.now = 0.
        self.music = FakeMusic()
        def decide(ticket, image):
            return dict(action=ticket['options'][0]['id'], reason='Curl along the nearby surface.')
        self.game = TagGame(lambda: (copy.deepcopy(self.scene), self.cloud), decide=decide,
                            threaded=False, clock=lambda: self.now, music=self.music)
        with patch('tag_game.VoxelWorld', return_value=self.world):
            self.game.control('start', game_mode='musical_statues')

    def step(self, seconds=.1):
        self.now += seconds
        self.game.heartbeat = self.now
        self.game._tick()

    def dance(self):
        for _ in range(6):
            ticket = self.game._observation()
            self.game.ticket = None
            self.game._infer(ticket, '')
        self.step()
        self.assertEqual(self.game.statues.phase, 'waiting_dance')
        self.music.value.update(muted=False, running=True)
        self.step()
        self.assertEqual(self.game.statues.phase, 'dancing')

    def freeze(self):
        self.game.statues.beats_left = .1
        self.step()
        self.assertEqual(self.game.statues.phase, 'waiting_freeze')
        self.music.value['muted'] = True
        self.step()
        self.assertEqual(self.game.statues.phase, 'frozen')

    def test_six_players_prepare_before_acknowledged_music_start(self):
        positions = [p['position'].copy() for p in self.game.players]
        for _ in range(5):
            ticket = self.game._observation()
            self.game.ticket = None
            self.game._infer(ticket, '')
            self.step()
        self.assertEqual(self.game.statues.phase, 'preparing')
        self.assertFalse(any(command == ('gate', False, True) for command in self.music.commands))
        ticket = self.game._observation()
        self.game.ticket = None
        self.game._infer(ticket, '')
        self.step()
        self.assertEqual(self.game.statues.phase, 'waiting_dance')
        self.step()
        for player, position in zip(self.game.players, positions):
            np.testing.assert_array_equal(player['position'], position)
        self.assertTrue(all(p['role'] == 'dancer' for p in self.game.players))

    def test_freeze_holds_positions_and_directions_without_elimination(self):
        self.dance()
        self.step()
        self.freeze()
        poses = [(p['position'].copy(), p['direction'].copy()) for p in self.game.players]
        for _ in range(5): self.step()
        for player, (position, direction) in zip(self.game.players, poses):
            np.testing.assert_array_equal(player['position'], position)
            np.testing.assert_array_equal(player['direction'], direction)
        self.assertEqual(len(self.game.players), 6)
        self.assertEqual(self.game.tags, 0)
        self.assertIsNone(self.game._observation())

    def test_three_cycles_continue_existing_paths_after_music_ack(self):
        self.dance()
        self.assertEqual(self.game.statues.beats_left, 32.)
        for cycle in range(1, 4):
            self.freeze()
            saved = copy.deepcopy(self.game.statues.saved)
            self.game.statues.beats_left = .1
            self.step()
            self.assertEqual(self.game.statues.phase, 'waiting_dance')
            self.assertEqual(self.game.statues.cycle, cycle+1)
            self.step()
            self.assertTrue(self.game.statues.saved)
            self.music.value['muted'] = False
            self.step()
            self.assertEqual(self.game.statues.phase, 'dancing')
            for player in self.game.players:
                np.testing.assert_array_equal(player['path'], saved[player['id']])

    def test_delayed_gate_ack_does_not_start_a_freeze_early(self):
        self.dance()
        self.game.statues.beats_left = .1
        self.step()
        self.step()
        self.assertEqual(self.game.statues.phase, 'waiting_freeze')
        self.assertTrue(any(np.linalg.norm(p['velocity']) > 0 for p in self.game.players))

    def test_old_model_reply_cannot_break_a_freeze(self):
        self.dance()
        self.game.players[0]['path'] = []
        self.game.players[0]['last_decision'] = -100
        ticket = self.game._observation()
        decisions = self.game.players[ticket['index']]['decisions']
        self.freeze()
        self.game._infer(ticket, '')
        self.assertEqual(self.game.players[ticket['index']]['decisions'], decisions)
        self.assertEqual(self.game.players[ticket['index']]['path'], [])

    def test_pause_and_resume_preserve_freeze_duration(self):
        self.dance()
        self.freeze()
        remaining = self.game.statues.beats_left
        self.game.control('pause')
        for _ in range(10): self.step()
        self.assertEqual(self.game.statues.beats_left, remaining)
        self.game.control('start')
        self.step()
        self.assertEqual(self.game.statues.phase, 'frozen')
        self.assertEqual(self.game.statues.beats_left, remaining)

    def test_manual_control_or_connection_loss_pauses_and_releases_music(self):
        self.dance()
        self.music.value['override'] = True
        self.step()
        self.assertEqual(self.game.status, 'paused')
        self.assertEqual(self.music.commands[-1][0], 'end')
        self.assertIn('control changed', self.game.statues.notice)

    def test_resume_reacquires_released_ownership_despite_old_acknowledgement(self):
        self.dance()
        self.game.statues.pause(self.game, release=True)
        self.game.status = 'paused'
        self.assertTrue(self.music.value['acknowledged'])
        self.game.control('start')
        self.assertEqual(self.music.commands[-2][0], 'begin')
        self.assertEqual(self.music.commands[-1], ('gate', False, True))
        self.step()
        self.assertEqual(self.game.statues.phase, 'dancing')

    def test_resume_interrupted_during_frozen_acknowledgement_keeps_freeze(self):
        self.dance()
        self.freeze()
        self.game.control('pause')
        self.game.control('start')
        self.assertEqual(self.game.statues.phase, 'resuming')
        self.game.control('pause')
        self.game.control('start')
        self.assertEqual(self.music.commands[-1], ('gate', True, True))
        self.step()
        self.assertEqual(self.game.statues.phase, 'frozen')

    def test_heartbeat_and_close_release_the_music_lease(self):
        self.dance()
        self.now += 13
        self.game._tick()
        self.assertEqual(self.game.status, 'paused')
        self.assertEqual(self.music.commands[-1][0], 'end')
        self.game.control('close')
        self.assertEqual(self.game.status, 'idle')

    def test_a_short_live_status_gap_holds_motion_without_false_music_cues(self):
        self.dance()
        remaining = self.game.statues.beats_left
        positions = [p['position'].copy() for p in self.game.players]
        self.music.value['connected'] = False
        self.step()
        self.assertEqual(self.game.status, 'running')
        self.assertEqual(self.game.statues.beats_left, remaining)
        for player, position in zip(self.game.players, positions):
            np.testing.assert_array_equal(player['position'], position)
        self.music.value['connected'] = True
        self.step()
        self.assertEqual(self.game.statues.phase, 'dancing')

    def test_persistent_disconnection_pauses_and_releases_music(self):
        self.dance()
        self.music.value['connected'] = False
        self.step()
        self.step(3.1)
        self.assertEqual(self.game.status, 'paused')
        self.assertEqual(self.music.commands[-1][0], 'end')


class GateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        audio_fixtures.TagAudioTests.setUpClass()
        cls.module = audio_fixtures.TagAudioTests.module

    def setUp(self):
        audio_fixtures.TagAudioTests.setUp(self)

    def gate(self, muted=True, session='b'*32, enabled=True):
        return self.remote.dispatch(dict(owner='a'*32, operation='game_gate',
            payload=dict(session=session, enabled=enabled, muted=muted)))

    def test_gate_does_not_change_transport_mute_or_logical_level(self):
        self.gate()
        self.assertEqual(self.level.value, 0)
        self.assertAlmostEqual(self.remote.game_volume('a'*32, 2, self.track), .65)
        self.assertFalse(self.track.mute)
        self.assertTrue(self.song.is_playing)
        self.gate(False)
        self.assertAlmostEqual(self.level.value, .65)

    def test_watchdog_restores_after_five_seconds(self):
        with patch.object(self.module.time, 'monotonic', return_value=10): self.gate()
        with patch.object(self.module.time, 'monotonic', return_value=15.1): self.remote.maintain_game_gates()
        self.assertAlmostEqual(self.level.value, .65)
        self.assertFalse(self.remote.game_gates)

    def test_renewal_and_manual_live_edit_preserve_new_level(self):
        self.gate()
        self.gate()
        self.level.value = .3
        self.remote.maintain_game_gates()
        self.assertEqual(self.level.value, 0)
        self.gate(False)
        self.assertEqual(self.level.value, .3)

    def test_stale_session_release_cannot_unmute_a_new_game(self):
        self.gate()
        self.gate(session='c'*32)
        self.gate(enabled=False)
        self.assertEqual(self.level.value, 0)
        self.gate(enabled=False, session='c'*32)
        self.assertAlmostEqual(self.level.value, .65)

    def test_commit_changes_the_saved_mix_without_leaking_through_gate(self):
        self.gate()
        self.remote.locate = lambda *args: types.SimpleNamespace(clip=types.SimpleNamespace(is_playing=True))
        self.remote.activate(dict(owner='a'*32, voices=[dict(slot=2,key='x',mute=False,volume=.2)],bpm=120,armed=True))
        self.assertEqual(self.level.value, 0)
        self.gate(False)
        self.assertAlmostEqual(self.level.value, .13)


class MusicIntentTests(unittest.TestCase):
    def setUp(self):
        helper = composition_fixtures.CompositionTests()
        helper.setUp()
        self.addCleanup(helper.doCleanups)
        self.app = helper.app
        self.app.update(dict(operation='sync', tracks=[helper.track], bpm=100))
        self.app.observed = dict(playing=False, bpm=100, voices={}, game_gate_supported=True)
        self.app.observed_at = time.time()

    def test_runtime_music_does_not_rewrite_saved_play_intent_or_draft(self):
        before = self.app.path.read_bytes()
        self.app.begin_game_music('b'*32)
        self.app.command_game_music('b'*32, False)
        self.assertTrue(self.app.effective_play())
        self.assertFalse(self.app.state['play'])
        self.app.end_game_music('b'*32)
        self.assertFalse(self.app.effective_play())
        self.assertEqual(self.app.path.read_bytes(), before)

    def test_manual_play_wins_when_game_closes(self):
        self.app.begin_game_music('b'*32)
        self.app.command_game_music('b'*32, True)
        self.app.update(dict(operation='play'))
        self.assertTrue(self.app.game_music['override'])
        self.app.end_game_music('b'*32)
        self.assertTrue(self.app.effective_play())

    def test_old_script_or_disconnection_has_an_actionable_error(self):
        self.app.observed['game_gate_supported'] = False
        with self.assertRaisesRegex(ValueError, 'restart Ableton'):
            self.app.begin_game_music('b'*32)
        self.app.observed_at = 0
        with self.assertRaisesRegex(ValueError, 'Connect Ableton'):
            self.app.begin_game_music('b'*32)

    def test_slow_healthy_live_reply_does_not_block_resume_or_flicker_ui(self):
        self.app.observed_at = time.time()-2.5
        self.assertTrue(self.app.snapshot()['connected'])
        self.assertTrue(self.app.game_music_status('b'*32)['connected'])
        self.app.begin_game_music('b'*32)
        self.assertTrue(self.app.game_music_status('b'*32)['owned'])
        self.app.observed_at = time.time()-6
        self.assertFalse(self.app.snapshot()['connected'])
        with self.assertRaisesRegex(ValueError, 'Connect Ableton'):
            self.app.begin_game_music('b'*32)

    def test_old_native_gate_does_not_imply_local_music_ownership(self):
        self.app.observed['game_gate'] = dict(session='b'*32, muted=True)
        status = self.app.game_music_status('b'*32)
        self.assertTrue(status['acknowledged'])
        self.assertFalse(status['owned'])

    def test_reacquiring_music_schedules_changed_transport_intent(self):
        self.app.begin_game_music('b'*32)
        self.app.command_game_music('b'*32, False)
        revision = self.app.revision
        self.app.begin_game_music('b'*32)
        self.assertGreater(self.app.revision, revision)
        self.assertFalse(self.app.effective_play())


if __name__ == '__main__':
    unittest.main()
