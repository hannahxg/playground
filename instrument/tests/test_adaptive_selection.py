"""Facility-aware regions retain source geometry and agree across renderers."""
import json
from pathlib import Path
import subprocess
import sys
import unittest
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from adaptive_selection import profile_for,select_region,selection_indices
from scene import display_layout


class AdaptiveSelectionTests(unittest.TestCase):
    def setUp(self):
        x,y=np.meshgrid(np.linspace(-1,1,50),np.linspace(-1,1,40))
        self.points=np.column_stack((x.ravel(),y.ravel(),np.sin(x.ravel())*.2)).astype('f')

    def test_categories_choose_distinct_regions_from_the_silhouette(self):
        expected={'swing':('box','Seat-led square'),'slide':('box','Diagonal ramp'),
                  'seesaw':('organic','Organic joint'),'roundabout':('arc','Curved sector')}
        for family,(kind,label) in expected.items():
            profile=profile_for(self.points,{'name':family},{'group':'equipment'})
            self.assertEqual((profile['kind'],profile['label']),(kind,label))
            np.testing.assert_allclose(np.linalg.norm(profile['axis']),1)
            region,chosen=select_region(self.points,[.2,.3],profile)
            self.assertGreater(len(chosen),0)
            self.assertLess(len(chosen),len(self.points))
            np.testing.assert_array_equal(chosen,selection_indices(self.points,region))

    def test_short_cuts_are_coherent_and_full_selection_restores_every_point(self):
        profile=profile_for(self.points,{'name':'swing'},{})
        source=self.points.copy()
        small,small_indices=select_region(self.points,[0,.01],profile)
        large,large_indices=select_region(self.points,[0,.04],profile)
        self.assertGreaterEqual(len(small_indices),len(self.points)*.1)
        self.assertTrue(set(small_indices)<=set(large_indices))
        full,all_indices=select_region(self.points,[0,1],profile)
        self.assertIsNone(full['limit'])
        self.assertEqual(len(all_indices),len(self.points))
        np.testing.assert_array_equal(self.points,source)

    def test_browser_and_td_selection_match_exactly(self):
        cases=[];expected=[]
        for family in ('swing','slide','seesaw','roundabout'):
            profile=profile_for(self.points,{'name':family},{})
            for crop in ([0,.02],[.2,.5],[.8,1],[0,1]):
                region,chosen=select_region(self.points,crop,profile)
                cases.append(dict(points=self.points.tolist(),region=region))
                expected.append(chosen.tolist())
        script="""const {insideSelection}=await import(process.argv[1]);
let text='';for await(const chunk of process.stdin)text+=chunk;
console.log(JSON.stringify(JSON.parse(text).map(c=>c.points.flatMap((p,i)=>insideSelection(p[0],p[1],c.region)?[i]:[]))));"""
        result=subprocess.run(['node','--input-type=module','-e',script,
           (Path(__file__).resolve().parents[1]/'selection.js').as_uri()],
           input=json.dumps(cases),capture_output=True,text=True,check=True)
        self.assertEqual(json.loads(result.stdout),expected)

    def test_edit_and_performance_use_the_same_region_and_reference_stays_whole(self):
        profile=profile_for(self.points,{'name':'seesaw'},{})
        fragments={'a':dict(id='a',visual_center=[0,0,0],visual_fit=1,selection=profile)}
        audio={'s':dict(duration=100,title='Fixture')}
        track=dict(id='one',slot=0,sound='s',fragment='a',start=5,end=15)
        playback=dict(play=True,playing=True,active=[track])
        editing=display_layout(playback,fragments,2,audio,{'a':self.points},edit=track)
        performing=display_layout(playback,fragments,2,audio,{'a':self.points})
        self.assertEqual(editing['editing']['selection'],performing['cards']['one']['selection'])
        self.assertEqual(editing['editing']['point_count'],performing['cards']['one']['point_count'])
        self.assertIsNone(editing['reference']['selection'])
        self.assertEqual(editing['reference']['point_count'],len(self.points))


if __name__=='__main__':unittest.main()
