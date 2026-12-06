"""Check strict source-relative cropping and independent spatial voices."""
from pathlib import Path
import sys
import unittest
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scene import display_layout, slice_cloud, browse_levels
from assembly import overlap, dock
from forest_layout import browsing_layout


class SceneTests(unittest.TestCase):
    def setUp(self):
        x = np.linspace(-1, 1, 101)
        self.points = np.column_stack((x, np.sin(x), x * .1)).astype("f")
        self.clouds = {"a": self.points}
        self.fragments = {"a": dict(id="a", visual_center=[0, 0, 0], visual_fit=1,
                                    position=[2, 3, -4], rotation=[.1, .2, .3])}
        self.audio = {"s": {"duration": 100, 'title':'Fixture'}}

    def track(self, **changes):
        return dict(dict(id="one", slot=0, fragment="a", sound="s", start=25, end=75), **changes)

    def layout(self, tracks=(), playing=True, aspect=2, edit=None):
        return display_layout(dict(playing=playing, play=playing, active=list(tracks)),
                              self.fragments, aspect, self.audio, self.clouds, edit)

    def test_full_recording_not_preset_is_reference(self):
        piece = self.layout([self.track()])["cards"]["one"]
        self.assertEqual(piece["crop"], [.25, .75])
        kept = self.points[slice_cloud(self.points, piece["crop"])]
        self.assertTrue(np.all((kept[:, 0] >= -.5) & (kept[:, 0] <= .5)))
        self.assertEqual(len(kept), piece["point_count"])
        self.assertEqual(len(slice_cloud(self.points, [0, 1])), len(self.points))

    def test_tiny_empty_slice_does_not_invent_or_widen_points(self):
        piece = self.layout([self.track(start=50.1, end=50.2)])["cards"]["one"]
        np.testing.assert_allclose(piece["crop"], [.501, .502])
        self.assertEqual(piece["point_count"], 0)
        self.assertEqual(piece["scale"], 1.35)

    def test_repeated_source_retains_independent_crops(self):
        result = self.layout([self.track(), self.track(id="two", slot=1, start=0, end=20)])
        self.assertEqual(list(result["cards"]), ["one", "two"])
        self.assertNotEqual(result["cards"]["one"]["crop"], result["cards"]["two"]["crop"])
        self.assertNotEqual(result["cards"]["one"]["node"], result["cards"]["two"]["node"])

    def test_assembly_has_depth_and_different_orientations(self):
        cards = self.layout([self.track(id=str(i), slot=i) for i in range(10)])["cards"]
        self.assertEqual(len(cards),10)
        centers = np.array([p["position"] for p in cards.values()])
        self.assertEqual(np.linalg.matrix_rank(centers - centers.mean(axis=0)), 3)
        normals = [np.array(p["matrix"]).reshape(3, 3)[:, 2] for p in cards.values()]
        self.assertLess(abs(np.dot(normals[0], normals[2])), .7)
        self.assertGreater(np.ptp(centers[:, 0]), 2)
        for p in cards.values():
            m = np.array(p["matrix"]).reshape(3, 3)
            np.testing.assert_allclose(m @ m.T, np.eye(3), atol=1e-7)

    def test_docking_limits_overlap_and_keeps_real_surface_connections(self):
        x,y,z=np.meshgrid(np.linspace(-1.1,1.1,18),np.linspace(-.7,.7,14),[-.18,0,.18])
        self.points=np.column_stack((x.ravel(),y.ravel(),z.ravel())).astype('f')
        self.clouds['a']=self.points
        cards=self.layout([self.track(id=str(i),slot=i) for i in range(10)])['cards']
        centers=np.array([p['position'] for p in cards.values()])
        self.assertTrue(np.all(np.ptp(centers,axis=0)>2),'The assembly did not extend in all three dimensions.')
        boxes=[]
        for key,piece in cards.items():
            low,high=piece['bounds'];matrix=np.array(piece['matrix']).reshape(3,3)
            corners=np.array([[x,y,z]for x in(low[0],high[0])for y in(low[1],high[1])for z in(low[2],high[2])])
            transformed=(corners-piece['center'])@matrix.T*piece['scale']+piece['position']
            boxes.append((transformed.min(axis=0),transformed.max(axis=0)))
            if piece['join']:
                self.assertIn(piece['join']['parent'],cards)
                self.assertLess(piece['join']['distance'],.2,'A fragment detached from its parent.')
        ratios=[overlap(*boxes[i],*boxes[j]) for i in range(10) for j in range(i)]
        self.assertLess(max(ratios),.45,'Too much of a fragment was buried inside another.')
        expected=self.layout([self.track(id=str(i),slot=i) for i in reversed(range(10))])['cards']
        for key,piece in cards.items():
            np.testing.assert_allclose(expected[key]['position'],piece['position'])
            np.testing.assert_allclose(expected[key]['matrix'],piece['matrix'])

    def test_stop_restores_full_forest_and_edit_stays_in_place(self):
        result = self.layout([self.track()], playing=False)
        self.assertFalse(result["performing"])
        self.assertEqual(result["cards"], {})
        self.assertIsNone(result["editing"])
        edit = self.layout(playing=False, edit=self.track())["editing"]
        self.assertEqual(edit["crop"], [.25, .75])
        self.assertEqual(edit["position"], [0, 2, 0])
        self.assertEqual(edit["center"], [0, 0, 0])

    def test_growth_branches_in_three_dimensions_and_preserves_existing_joins(self):
        x,y,z=np.meshgrid(np.linspace(-1.1,1.1,18),np.linspace(-.7,.7,14),[-.18,0,.18])
        self.clouds['a']=np.column_stack((x.ravel(),y.ravel(),z.ravel())).astype('f')
        tracks=[self.track(id=str(i),slot=i) for i in range(18)]
        cards=self.layout(tracks)['cards']
        centers=np.array([p['position'] for p in cards.values()])
        singular=np.linalg.svd(centers-centers.mean(axis=0),compute_uv=False)
        self.assertLess(singular[0]/singular[-1],3.,'The collage grew into a long, thin chain.')
        parents=[p['join']['parent'] for p in cards.values() if p['join']]
        self.assertGreaterEqual(max(parents.count(key) for key in cards),3)
        larger=self.layout(tracks+[self.track(id='new',slot=18)])['cards']
        for key,piece in cards.items():
            np.testing.assert_allclose(np.array(piece['position'])-cards['0']['position'],
                np.array(larger[key]['position'])-larger['0']['position'],atol=1e-8)
            np.testing.assert_allclose(piece['matrix'],larger[key]['matrix'])

    def test_reserved_openings_have_connected_free_navigation_space(self):
        from scipy import ndimage
        from tag_game import VoxelWorld
        x,y,z=np.meshgrid(np.linspace(-1.1,1.1,18),np.linspace(-.7,.7,14),[-.18,0,.18])
        self.clouds['a']=np.column_stack((x.ravel(),y.ravel(),z.ravel())).astype('f')
        cards=self.layout([self.track(id=str(i),slot=i) for i in range(18)])['cards']
        openings=dock(cards,self.clouds)
        all_points=[]
        for p in cards.values():
            source=self.clouds['a'];source=source[slice_cloud(source,p['crop'])]
            all_points.append((source-p['center'])@np.array(p['matrix']).reshape(3,3).T*p['scale']+p['position'])
        world=VoxelWorld(np.concatenate(all_points))
        passages=0
        for opening in openings:
            local=world.points-opening['center'];along=local@opening['axis']
            radial=(local@opening['right']/opening['radius'][0])**2+(local@opening['up']/opening['radius'][1])**2
            inside=(radial<.85**2)&(np.abs(along)<opening['half_length']*.8)
            grid=np.zeros(world.shape,dtype=bool);grid[tuple(world.cells[inside].T)]=True
            labels,count=ndimage.label(grid)
            for label in range(1,count+1):
                cells=np.argwhere(labels==label)
                points=world.origin+(cells+.5)*world.cell
                if np.ptp((points-opening['center'])@opening['axis'])>opening['half_length']*.7:
                    passages+=1;break
        self.assertGreaterEqual(passages,2,'The reserved spaces did not remain navigable.')

    def test_edit_takes_focus_while_stop_is_being_acknowledged(self):
        result = self.layout([self.track()], edit=self.track(start=0, end=10))
        self.assertEqual(result['mode'],'edit')
        self.assertFalse(result['performing'])
        self.assertEqual(result["editing"]["crop"], [0, .1])
        self.assertEqual(result['reference']['crop'],[0,1])
        self.assertEqual(result['reference']['point_count'],len(self.points))
        self.assertEqual(result['reference']['center'],result['editing']['center'])
        self.assertEqual(self.layout([])["cards"], {})

    def test_audio_only_edit_and_explore_intent(self):
        result=self.layout(edit=self.track(fragment=None))
        self.assertEqual(result['mode'],'edit')
        self.assertIsNone(result['editing'])
        self.assertEqual(result['audio_only']['title'],'Fixture')
        result=display_layout(dict(playing=True,play=True,active=[self.track()]),self.fragments,
                              2,self.audio,self.clouds,view='explore')
        self.assertEqual(result['mode'],'explore')
        self.assertFalse(result['performing'])

    def test_large_forest_lod_stays_within_budget(self):
        fragments={str(i):dict(position=[0,2,0],point_count=36000,visual_height=2) for i in range(150)}
        levels=browse_levels([0,2,1],fragments,2)
        self.assertEqual(len(levels),150)
        self.assertLessEqual(sum(levels.values()),2_000_000)
        self.assertTrue(set(levels.values())<={6000,12000,36000})

    def test_paused_collage_preserves_members_without_claiming_playback(self):
        track=self.track()
        stopped=dict(playing=False,play=False,tracks=[track],active=[])
        collage=display_layout(stopped,self.fragments,2,self.audio,self.clouds,view='collage')
        self.assertEqual(collage['mode'],'perform')
        self.assertFalse(collage['performing'])
        self.assertEqual(list(collage['cards']),['one'])
        playing=display_layout(dict(stopped,playing=True,play=True),self.fragments,2,
                               self.audio,self.clouds,view='collage')
        self.assertTrue(playing['performing'])
        self.assertEqual(collage['cards'],playing['cards'])
        self.assertEqual(collage['distance'],playing['distance'])
        editing=display_layout(stopped,self.fragments,2,self.audio,self.clouds,edit=track,view='collage')
        self.assertEqual(editing['mode'],'edit')

    def test_browsing_spreads_only_dark_heights_without_mutating_sources(self):
        source={'a':dict(position=[1,0,2]),'b':dict(position=[3,8,4])}
        dark=browsing_layout(source)
        self.assertEqual([v['position'][1] for v in dark.values()],[-2,10])
        self.assertEqual(source['a']['position'],[1,0,2])
        self.assertIs(browsing_layout(source,'light'),source)
        self.assertEqual(dark['b']['position'][::2],source['b']['position'][::2])

    def test_camera_fits_supported_aspects(self):
        for aspect in (.6, 2.4, 4):
            result = self.layout([self.track(id=str(i), slot=i) for i in range(8)], aspect=aspect)
            self.assertTrue(3.5 <= result["distance"] <= 38)

    def test_invalid_time_is_rejected(self):
        for changes in (dict(start=float("nan")), dict(end=20)):
            with self.assertRaises(ValueError):
                self.layout([self.track(**changes)])


if __name__ == "__main__":
    unittest.main()
