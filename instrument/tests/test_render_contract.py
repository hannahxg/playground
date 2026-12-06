"""Actual TD callback dispatch, frame identity and dynamic facility growth."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace as NS
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from render_contract import scene_members, validated_game_frame


class RenderContractTests(unittest.TestCase):
    def test_members_are_independent_of_game_mode_and_music(self):
        cards={'a':{'point_count':3}}
        for mode in ('perform','tag','future_game'):
            for playing in (True,False):
                self.assertEqual(scene_members(dict(mode=mode,performing=playing,cards=cards)),cards)
        self.assertEqual(scene_members(dict(editing={'point_count':1},reference={'opacity':.12},cards=cards)),
                         {'editing':{'point_count':1},'reference':{'opacity':.12}})

    def test_td_renders_facilities_separately_from_six_markers_at_every_size(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            class Node:
                def __init__(self,name):
                    self.name=name;self.render=False
                    self.par=NS(resetpulse=NS(pulse=lambda:None))
                def cook(self,**kwargs): pass
                def save(self,path,**kwargs): Path(path).write_bytes(b'rendered frame')
            nodes={name:Node(name) for name in ('camera','target','forest_view','edit_reference',
                    'dream_history','dream_trail','dream_finish',*[f'tag_player_{i}' for i in range(1,7)],
                    *[f'tag_player_{i}_material' for i in range(1,7)])}
            network=NS(op=lambda name:nodes.get(name),children=list(nodes.values()))
            env=dict(RUNTIME=str(root),CARDS={},parent=lambda:network)
            driver=Path(__file__).resolve().parents[1]/'td_driver.py'
            exec(compile(driver.read_text(encoding='utf-8'),str(driver),'exec'),env)
            def ensure(net,name):
                if name not in nodes:nodes[name]=Node(name)
                return nodes[name]
            def draw(net,name,voice,fragment,position,rotation,scale,state,now,index,stage=None,limit=None):
                nodes[name].render=True;env['counts'][name]=stage['point_count'];return True
            env.update(ensure_assembly=ensure,draw=draw)
            for count in (2,26,30,60,300):
                cards={str(i):dict(node=f'assembly{i}',fragment='same-source',crop=[0,1],
                                   position=[i,0,0],scale=1,point_count=3) for i in range(count)}
                state=dict(camera=[0,0,20],target=[0,0,0],aspect=1.6,display=dict(mode='tag',performing=True,cards=cards),
                           scene_id=f'session-{count}:0',updated=time.time(),loops={},hits={},
                           markers=[dict(id=f'P{i}',position=[0,0,0],radius=.1,color='#ff0000') for i in range(1,7)])
                (root/'state.json').write_text(json.dumps(state))
                env['last_frame']=0;env['onFrameStart'](0)
                ready=json.loads((root/'frame-ready.json').read_text())
                self.assertEqual(ready['facility_count'],count)
                self.assertEqual(ready['marker_count'],6)
                self.assertEqual(len(nodes['forest_view'].par.geometry.split()),count+6)
                self.assertTrue(validated_game_frame(root,state['scene_id'],count)[0])

    def test_wrong_incomplete_stale_and_replaced_frames_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);payload=b'valid-frame';(root/'frame.jpg').write_bytes(payload)
            valid=dict(scene_id='new:0',facility_count=26,point_count=1000,
                       updated=time.time(),sha256=hashlib.sha256(payload).hexdigest())
            for changes in ({'scene_id':'old:0'},{'facility_count':0},{'facility_count':25},
                            {'point_count':0},{'updated':time.time()-3},{'sha256':'stale'},{}):
                (root/'frame-ready.json').write_text(json.dumps(dict(valid,**changes)))
                result=validated_game_frame(root,'new:0',26)[0]
                self.assertEqual(bool(result),not changes)
            (root/'frame.jpg').write_bytes(b'other-frame')
            self.assertFalse(validated_game_frame(root,'new:0',26)[0])


if __name__=='__main__': unittest.main()
