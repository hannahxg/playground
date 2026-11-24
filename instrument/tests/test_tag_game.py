"""Game invariants: local perception, safe motion and revocable model decisions."""
from pathlib import Path
import base64
import copy
import math
import sys
import threading
import time
import unittest
from unittest.mock import patch

import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tag_game import TagGame, VoxelWorld, frozen_scene


def fixture():
    y,z=np.meshgrid(np.linspace(-2,2,60),np.linspace(-2,2,60))
    points=np.column_stack((np.zeros(y.size),y.ravel(),z.ravel()))
    return {'mode':'tag','performing':True,'cards':{},'distance':10},points


class GameTests(unittest.TestCase):
    def game(self,decide=None):
        self.now=0.
        game=TagGame(fixture,decide or (lambda t,i:dict(action='wait',reason='Scan before moving.')),
                     threaded=False,clock=lambda:self.now)
        game.control('start')
        return game

    def test_start_and_reset_default_to_six_independent_players(self):
        game=self.game()
        for operation in ('start','reset'):
            game.control(operation)
            self.assertEqual(len(game.players),6)
            self.assertEqual(sum(p['role']=='seeker' for p in game.players),1)
            self.assertEqual(len({id(p['memory']) for p in game.players}),6)
            self.assertTrue(all(game.world.allowed(game.world.index(p['position'])) for p in game.players))

    def test_two_player_demo_is_not_available(self):
        game=self.game()
        with self.assertRaisesRegex(ValueError,'six players'):
            game.control('reset',2)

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
        game=self.game();game.players=game.players[:2];a,b=game.players
        a['position']=np.array([-game.world.cell*2.5,0,0]);b['position']=-a['position'];a['direction']=np.array([1.,0,0])
        game.ticket=None
        self.assertEqual(game.visible(a),[])
        ticket=game._observation()
        self.assertEqual(ticket['visible'],[])
        self.assertFalse(any(o['id'].startswith('pursue') for o in ticket['options']))
        self.assertNotIn('players',ticket)

    def test_field_of_view_excludes_players_behind(self):
        game=self.game();game.players=game.players[:2];a,b=game.players
        cell=game.world.cell
        a['position']=np.array([-cell*2.5,-cell*5,0]);b['position']=np.array([-cell*2.5,cell*5,0]);a['direction']=np.array([0.,-1,0])
        self.assertNotIn(b['id'],game.visible(a))
        a['direction']=-a['direction'];self.assertIn(b['id'],game.visible(a))

    def test_tag_role_swap_and_cooldown(self):
        game=self.game();game.players=game.players[:2];a,b=game.players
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

    def test_play_space_hugs_surfaces_instead_of_the_empty_box(self):
        game=self.game();w=game.world
        self.assertLessEqual(w.surface_distance[tuple(w.cells.T)].max(),w.flight_radius)
        for direction in (np.array([0.,1,1]),np.array([0.,-1,-1])):
            player=game.players[0]
            route=w.local_route(player['position'],direction/np.linalg.norm(direction),[],w.tree(player['position']))
            self.assertTrue(route)
            for a,b in zip([player['position']]+route,route):
                for t in np.linspace(0,1,12):
                    point=a+(b-a)*t
                    self.assertTrue(w.allowed(w.index(point)))

    def test_curved_route_is_safe_and_has_no_grid_corner_cutting(self):
        game=self.game();w=game.world
        start=w.point((2,5,5));goal=w.point((6,5,5));route=w.path(start,goal)
        points=np.asarray([start,*route]);segments=np.diff(points,axis=0)
        self.assertTrue(all(w.clear(a,b) for a,b in zip(points,points[1:])))
        # The route has rounded, multi-axis segments rather than only six grid directions.
        self.assertTrue(np.any((np.abs(segments)>1e-5).sum(axis=1)>1))
        unit=segments/np.linalg.norm(segments,axis=1)[:,None]
        self.assertLess(np.max(np.arccos(np.clip(np.sum(unit[1:]*unit[:-1],axis=1),-1,1))),math.pi/2-.01)

    def test_acceleration_turn_rate_and_pause_apply_to_actual_motion(self):
        game=self.game();p=game.players[0];w=game.world
        p['path']=w.local_route(p['position'],np.array([0.,1,1])/2**.5,[],w.tree(p['position']))
        start=p['position'].copy();directions=[]
        for _ in range(80):
            old=p['position'].copy();velocity=p['velocity'].copy();direction=p['direction'].copy()
            game._move(p,.04)
            self.assertTrue(w.clear(old,p['position']))
            self.assertLessEqual(np.linalg.norm(p['velocity']-velocity),w.cell*6*.04+1e-7)
            self.assertLessEqual(math.acos(float(np.clip(np.dot(direction,p['direction']),-1,1))),2.4*.04+1e-6)
            directions.append(p['direction'].copy())
        self.assertGreater(np.linalg.norm(p['position']-start),w.cell)
        game.control('pause');position=p['position'].copy();game._tick()
        np.testing.assert_array_equal(p['position'],position)
        np.testing.assert_array_equal(p['velocity'],np.zeros(3))

    def test_very_short_voxel_corner_crossing_is_blocked(self):
        game=self.game();w=game.world
        delta=np.array([.4,-.4,0.])
        edge=np.argwhere(w.surface).min(axis=0)
        first=np.array([edge[0]-1-.4*.513,edge[1]+.4*.514,w.shape[2]//2+.5])
        a=w.origin+first*w.cell;b=a+delta*w.cell
        self.assertTrue(w.allowed(w.index(a)));self.assertTrue(w.allowed(w.index(b)))
        # The blocked interval occupies only 0.1% of this otherwise clear segment.
        self.assertFalse(w.clear(a,b))

    def test_early_decision_is_rebased_after_player_moves(self):
        game=self.game(lambda t,i:dict(action='forward',reason='Continue along the contour.'))
        w=game.world;p=game.players[0];ticket=game.ticket
        start=w.point((2,5,5));goal=w.point((2,35,5))
        ticket['position']=start.tolist();ticket['paths']['forward']=w.path(start,goal)
        self.assertTrue(any(o['id']=='forward' for o in ticket['options']))
        p['position']=w.point((6,5,5))
        game._infer(ticket,'')
        self.assertEqual(p['decisions'],1);self.assertTrue(p['path'])
        self.assertTrue(all(w.clear(a,b) for a,b in zip([p['position'],*p['path']],p['path'])))
        np.testing.assert_allclose(p['path'][-1],goal)

    def test_blocked_route_requests_a_new_decision_instead_of_sticking(self):
        game=self.game();p=game.players[0];w=game.world
        route=w.local_route(p['position'],np.array([0.,1,0]),[],w.tree(p['position']))
        p['path']=route;p['status']='moving';game.elapsed=3
        position=p['position'].copy()
        with patch.object(w,'clear',return_value=False),patch.object(w,'path',return_value=route):
            game._move(p,.04)
        np.testing.assert_array_equal(p['position'],position)
        self.assertEqual(p['path'],[]);self.assertEqual(p['status'],'ready')
        self.assertEqual(len(p['blocked_goals']),1)
        self.assertIn('blocked',p['memory'][-1])


if __name__=='__main__':unittest.main()
