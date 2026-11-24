"""Game invariants: local perception, safe motion and revocable model decisions."""
from pathlib import Path
import base64
import copy
import sys
import threading
import time
import unittest

import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tag_game import TagGame, VoxelWorld, frozen_scene


def fixture():
    y,z=np.meshgrid(np.linspace(-2,2,60),np.linspace(-2,2,60))
    points=np.column_stack((np.zeros(y.size),y.ravel(),z.ravel()))
    return {'mode':'tag','performing':True,'cards':{},'distance':10},points


class GameTests(unittest.TestCase):
    def game(self,decide=None,count=2):
        self.now=0.
        game=TagGame(fixture,decide or (lambda t,i:dict(action='wait',reason='Scan before moving.')),
                     threaded=False,clock=lambda:self.now)
        game.control('start',count)
        return game

    def test_two_and_six_independent_players(self):
        for count in (2,6):
            game=self.game(count=count)
            self.assertEqual(len(game.players),count)
            self.assertEqual(sum(p['role']=='seeker' for p in game.players),1)
            self.assertEqual(len({id(p['memory']) for p in game.players}),count)
            self.assertTrue(all(game.world.allowed(game.world.index(p['position'])) for p in game.players))

    def test_motion_and_path_do_not_cross_surface(self):
        game=self.game();w=game.world
        start=w.point((2,5,5));end=w.point((6,5,5))
        route=w.path(start,end)
        self.assertTrue(route)
        for a,b in zip([start]+route,route):self.assertTrue(w.clear(a,b))
        game.players[0]['position']=start;game.players[0]['path']=route
        for _ in range(30):
            self.now+=.04;game._tick()
            self.assertTrue(w.allowed(w.index(game.players[0]['position'])))
        self.assertGreater(np.linalg.norm(game.players[0]['position']-start),0)
        self.assertFalse(w.allowed((-1,0,0)))

    def test_occluded_opponent_is_not_in_observation(self):
        game=self.game();a,b=game.players
        a['position']=np.array([-.6,0,0]);b['position']=np.array([.6,0,0]);a['direction']=np.array([1.,0,0])
        game.ticket=None
        self.assertEqual(game.visible(a),[])
        ticket=game._observation()
        self.assertEqual(ticket['visible'],[])
        self.assertFalse(any(o['id'].startswith('pursue') for o in ticket['options']))
        self.assertNotIn('players',ticket)

    def test_field_of_view_excludes_players_behind(self):
        game=self.game();a,b=game.players
        a['position']=np.array([-.5,-1,0]);b['position']=np.array([-.5,1,0]);a['direction']=np.array([0.,-1,0])
        self.assertNotIn(b['id'],game.visible(a))
        a['direction']=-a['direction'];self.assertIn(b['id'],game.visible(a))

    def test_tag_role_swap_and_cooldown(self):
        game=self.game();a,b=game.players
        a['position']=game.world.point((2,5,5));b['position']=a['position']+np.array([.02,0,0])
        game.elapsed=4;self.now=.04;game._tick()
        self.assertEqual(game.tags,1);self.assertEqual(b['role'],'seeker')
        self.now+=.04;game._tick();self.assertEqual(game.tags,1)
        self.assertEqual(len(game.events),1)
        # Protection expiring alone must not exchange roles repeatedly in place.
        game.elapsed=9;self.now+=.04;game._tick();self.assertEqual(game.tags,1)

    def test_old_ticket_rejected_after_pause_and_reset(self):
        game=self.game();old=game.snapshot()['observation'];session=game.session
        image=base64.b64encode(b'\xff\xd8'+b'x'*30).decode()
        game.control('pause');self.assertFalse(game.submit(session,old['id'],image))
        game.control('reset',6);self.assertNotEqual(game.session,session)
        self.assertFalse(game.submit(session,old['id'],image));self.assertEqual(game.status,'paused')

    def test_inflight_result_discarded_after_pause(self):
        gate=threading.Event()
        def decide(ticket,image):
            gate.wait(2);return dict(action='forward',reason='Move to cover.')
        game=self.game(decide);ticket=game.ticket
        # Directly invoke inference to exercise cancellation without network or JPEG fixtures.
        game.busy=True;t=threading.Thread(target=game._infer,args=(ticket,''));t.start()
        game.control('pause');gate.set();t.join(2)
        self.assertEqual(game.players[0]['decisions'],0);self.assertEqual(game.players[0]['path'],[])

    def test_invalid_answer_pauses_player_instead_of_faking_ai(self):
        game=self.game(lambda t,i:dict(action='teleport',reason='Cheat.'))
        ticket=game.ticket;game._infer(ticket,'')
        self.assertTrue(game.players[0]['error']);self.assertEqual(game.players[0]['decisions'],0)
        self.assertEqual(game.players[0]['path'],[])

    def test_single_model_ticket_and_local_memory(self):
        game=self.game();ticket=game.ticket
        game._infer(ticket,'')
        self.assertEqual(game.players[0]['decisions'],1)
        self.assertEqual(len(game.players[0]['memory']),1)
        self.assertEqual(len(game.players[1]['memory']),0)
        game.busy=True;self.assertIsNone(game._observation())

    def test_heartbeat_pauses_unattended_game(self):
        game=self.game();self.now=13;game._tick()
        self.assertEqual(game.status,'paused')

    def test_scene_freezes_draft_and_preserves_crops(self):
        _,cloud=fixture();cloud=cloud[:,[1,2,0]]
        fragments={'a':dict(id='a',visual_fit=1)};audio={'s':dict(duration=10)}
        tracks=[dict(id=str(i),slot=i,fragment='a',sound='s',start=2,end=8,volume=.5,
                     mode='loop',mute=False) for i in range(2)]
        before=copy.deepcopy(tracks)
        scene,points=frozen_scene(tracks,fragments,audio,{'a':cloud})
        self.assertEqual(tracks,before);self.assertEqual(len(scene['cards']),2)
        self.assertTrue(all(c['crop']==[.2,.8] for c in scene['cards'].values()))
        self.assertTrue(np.isfinite(points).all())
        tracks[0]['end']=5;self.assertEqual(scene['cards']['0']['crop'],[.2,.8])

    def test_missing_visual_space_is_actionable_error(self):
        with self.assertRaisesRegex(ValueError,'at least two'):
            frozen_scene([],{}, {},{})
        with self.assertRaisesRegex(ValueError,'usable geometry'):
            VoxelWorld(np.empty((0,3)))


if __name__=='__main__':unittest.main()
