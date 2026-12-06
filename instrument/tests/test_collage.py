"""Complete selections, bounded polyphony, fair rotation and stable large scenes."""
import asyncio
import copy
from pathlib import Path
import sys
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import uuid
import numpy as np
import soundfile as sf

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from collage_runtime import CollageScore
from scene import display_layout
from tag_game import frozen_scene, VoxelWorld
import instrument.tests.test_composition as fixtures


class ScoreTests(unittest.TestCase):
    def setUp(self):
        self.score=CollageScore()
        self.launched=[];self.stopped=[]
        self.launch=lambda slot,entry,offset:self.launched.append((slot,entry['id'],offset,self.score.clock))
        self.stop=self.stopped.append

    def configure(self,count=30,duration=2.):
        self.score.configure([dict(id=str(i),key=str(i),seconds=duration,volume=.5) for i in range(count)],self.stop)

    def tick(self,t,frozen=False,finished=None):
        self.score.advance(t,frozen,self.launch,self.stop,finished)

    def test_three_hundred_members_rotate_fairly_without_exceeding_eight(self):
        self.configure(300,.8)
        for t in np.arange(0,120,.04):
            self.tick(float(t))
            self.assertLessEqual(len(self.score.active),8)
            ids=[cue['entry']['id'] for cue in self.score.active.values()]
            self.assertEqual(len(ids),len(set(ids)))
        self.assertEqual(set(self.score.plays),{x[1] for x in self.launched})
        self.assertGreaterEqual(min(self.score.plays.values()),1)

    def test_complete_seventy_four_second_selection_is_not_reset_at_eight(self):
        self.configure(1,74.)
        self.tick(0)
        for t in (8,16,32,60,73.99):self.tick(t)
        self.assertEqual(len(self.launched),1)
        self.assertEqual(self.stopped,[])
        self.tick(74.01)
        self.assertEqual(self.stopped,[0])

    def test_slow_launch_does_not_cut_a_live_clip_short(self):
        self.configure(1,2)
        self.tick(0)
        self.tick(3,finished=lambda slot,cue:False)
        self.assertEqual(self.stopped,[])
        self.tick(4,finished=lambda slot,cue:True)
        self.assertEqual(self.stopped,[0])

    def test_freeze_preserves_score_time_and_resumes_at_saved_offset(self):
        self.configure(1,12)
        self.tick(0);self.tick(3);self.tick(3.1,True)
        self.tick(30,True);self.tick(31,False)
        self.assertEqual(self.score.clock,3)
        self.assertEqual(self.launched[-1][2],3)
        self.tick(32)
        self.assertEqual(self.score.clock,4)

    def test_removed_members_and_changed_samples_cannot_launch_later(self):
        self.configure(30)
        self.tick(0)
        self.score.configure([],self.stop)
        for t in range(1,20):self.tick(t)
        self.assertEqual(len(self.launched),1)
        self.assertEqual(self.score.active,{})


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        helper=fixtures.CompositionTests();helper.setUp()
        self.addCleanup(helper.doCleanups)
        self.app,self.track=helper.app,helper.track

    def test_three_hundred_members_round_trip_with_stable_ids_and_slots(self):
        tracks=[dict(self.track,id=str(uuid.uuid4()),mode='loop') for _ in range(300)]
        result=self.app.update(dict(operation='sync',tracks=tracks,bpm=120))
        self.assertEqual(len(result['tracks']),300)
        slots=[t['slot'] for t in result['tracks']]
        self.assertEqual(len(set(slots)),300)
        with patch('threading.Thread.start'):
            restored=type(self.app)(self.app.catalog,{})
        self.assertEqual(restored.state['tracks'],self.app.state['tracks'])

    def test_importing_a_saved_draft_restores_its_original_visual_slots(self):
        original=[dict(self.track,slot=11)]
        self.app.update(dict(operation='sync',tracks=original,bpm=100))
        before=copy.deepcopy(self.app.state)
        self.app.update(dict(operation='sync',tracks=[dict(self.track,id=str(uuid.uuid4()))],bpm=100))
        self.app.update(dict(operation='sync',tracks=before['tracks'],bpm=100))
        self.assertEqual(self.app.state,before)

    def test_loop_preserves_full_duration_and_late_content_at_any_tempo(self):
        path=self.app.source_path('1')
        data=np.zeros((12*48000,1),dtype='f')
        data[10*48000:11*48000]=.25
        sf.write(path,data,48000)
        track=dict(self.track,mode='loop',start=0,end=12)
        for bpm in (100,160):
            key,wav=self.app.render(track,bpm)
            output,rate=sf.read(wav)
            self.assertEqual(len(output),12*rate)
            self.assertGreater(float(np.max(output[10*rate:11*rate])),.2)

    def test_overview_is_bounded_and_reused_without_source_changes(self):
        before=self.app.source_path('1').read_bytes()
        first=self.app.waveform('1');second=self.app.waveform('1')
        self.assertEqual(first,second)
        self.assertLessEqual(len(first['peaks']),2048)
        self.assertEqual(first['duration'],2)
        self.assertEqual(before,self.app.source_path('1').read_bytes())

    def test_native_silence_between_cues_is_not_a_game_disconnect(self):
        self.app.observed=dict(playing=True,collage={'active_count':0},voices={},game_gate_supported=True)
        self.app.observed_at=time.time()
        self.assertTrue(self.app.game_music_status('b'*32)['running'])

    def test_all_selected_geometry_persists_when_muted_or_waiting(self):
        x,y=np.meshgrid(np.linspace(-1,1,12),np.linspace(-.7,.7,10))
        cloud=np.column_stack((x.ravel(),y.ravel(),np.sin(x.ravel())*.1)).astype('f')
        fragments={'f':dict(id='f',visual_center=[0,0,0],visual_fit=1)}
        audio={'1':dict(duration=2)}
        tracks=[dict(self.track,id=str(i),slot=i,fragment='f',mode='loop',start=0,end=2,
                     mute=i%2==0) for i in range(30)]
        playback=dict(play=True,playing=True,tracks=tracks,active=[])
        layout=display_layout(playback,fragments,2,audio,{'f':cloud})
        self.assertEqual(len(layout['cards']),30)
        snapshot,points=frozen_scene(tracks,fragments,audio,{'f':cloud})
        self.assertEqual(len(snapshot['cards']),30)
        self.assertTrue(np.isfinite(points).all())
        VoxelWorld(points)

    def test_collage_service_prepares_members_and_stop_preempts_remaining_work(self):
        tracks=[dict(self.track,id=str(uuid.uuid4()),mode='loop') for _ in range(30)]
        self.app.update(dict(operation='sync',tracks=tracks,bpm=120))
        self.app.update(dict(operation='play'))
        calls=[]
        actual=dict(playing=False,bpm=120,voices={},collage_supported=True,collage=None)
        app=self.app
        async def call(operation,payload=None):
            calls.append(operation)
            if operation=='collage' and payload['entries']:
                self.assertLessEqual(len(payload['entries']),7)
                actual.update(playing=True,collage={'active_count':1})
                app.update(dict(operation='stop'))
            elif operation=='stop':actual.update(playing=False,collage=None)
            return copy.deepcopy(actual) if operation=='status' else {'ok':True}
        async def run():
            task=asyncio.create_task(app.serve_collage(call,actual))
            try:
                async with asyncio.timeout(5):
                    while not ('collage' in calls and calls[-1]=='status' and not actual['playing']):
                        await asyncio.sleep(.01)
                self.assertFalse(actual['playing'])
            finally:
                task.cancel();await asyncio.gather(task,return_exceptions=True)
        asyncio.run(run())


if __name__=='__main__':unittest.main()
