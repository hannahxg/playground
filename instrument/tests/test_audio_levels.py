"""Audition/Live gain parity and protection for quiet, sparse and silent recordings."""
import json
from pathlib import Path
import subprocess
import sys
import unittest
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from audio_levels import quiet_level, POLICY


class QuietLevelTests(unittest.TestCase):
    rate=8000

    def tone(self,amplitude,seconds=1):
        return (amplitude*np.sin(np.arange(round(seconds*self.rate))*2*np.pi*200/self.rate)).astype('f')

    def test_normal_audio_and_sparse_audible_events_stay_unchanged(self):
        self.assertEqual(quiet_level(self.tone(.08),self.rate)['gain'],1)
        sparse=np.concatenate((self.tone(.2,.1),np.zeros(self.rate*40,dtype='f')))
        self.assertEqual(quiet_level(sparse,self.rate)['gain'],1)

    def test_quiet_selection_is_lifted_but_not_the_normal_section(self):
        data=np.concatenate((self.tone(.002),self.tone(.1)))
        before=data.copy()
        quiet=quiet_level(data[:self.rate],self.rate)
        self.assertGreater(quiet['boost_db'],20)
        self.assertAlmostEqual(quiet['active_db']+quiet['boost_db'],-30,places=4)
        self.assertEqual(quiet_level(data[self.rate:],self.rate)['gain'],1)
        np.testing.assert_array_equal(data,before)

    def test_headroom_and_gain_cap_protect_transients(self):
        data=(.0005*np.sin(np.arange(96000)*2*np.pi*200/48000)).astype('f');data[500]=.7
        result=quiet_level(data,48000)
        self.assertTrue(result['headroom_limited'])
        self.assertLessEqual(result['peak']*result['gain'],POLICY['ceiling']+1e-7)
        self.assertLessEqual(quiet_level(self.tone(.0001),self.rate)['boost_db'],30)

    def test_silence_invalid_samples_and_short_stereo(self):
        result=quiet_level(np.zeros((100,2)),self.rate)
        self.assertEqual(result['gain'],1)
        self.assertIsNone(result['active_db'])
        with self.assertRaises(ValueError):quiet_level(np.array([np.nan]),self.rate)
        with self.assertRaises(ValueError):quiet_level(np.array([]),self.rate)
        stereo=np.column_stack((self.tone(.08,.035),-self.tone(.08,.035)))
        self.assertEqual(quiet_level(stereo,self.rate)['gain'],1)

    def test_browser_and_python_use_the_same_selection_and_policy(self):
        inputs=[(self.tone(.08),0,1),(self.tone(.002),.1,.7),
                (self.tone(.0002,.035),0,.035),
                (np.column_stack((self.tone(.002),self.tone(.001))),0,1),
                (np.zeros(200,dtype='f'),0,.025)]
        cases=[];expected=[]
        for data,start,end in inputs:
            channels=data.T if data.ndim==2 else data[None,:]
            cases.append(dict(channels=channels.tolist(),start=start,end=end,rate=self.rate))
            expected.append(quiet_level(data[round(start*self.rate):round(end*self.rate)],self.rate))
        script="""const {quietLevel}=await import(process.argv[1]);
let input='';for await(const chunk of process.stdin)input+=chunk;
const {policy,cases}=JSON.parse(input);
console.log(JSON.stringify(cases.map(c=>{
const channels=c.channels.map(x=>new Float32Array(x));
return quietLevel({sampleRate:c.rate,length:channels[0].length,numberOfChannels:channels.length,
getChannelData:i=>channels[i]},c.start,c.end,policy);
})));"""
        result=subprocess.run(['node','--input-type=module','-e',script,
            (Path(__file__).resolve().parents[1]/'audio.js').as_uri()],
            input=json.dumps(dict(policy=POLICY,cases=cases)),capture_output=True,text=True,check=True)
        actual=json.loads(result.stdout)
        for a,b in zip(actual,expected):
            self.assertAlmostEqual(a['gain'],b['gain'],places=7)
            self.assertAlmostEqual(a['boost_db'],b['boost_db'],places=7)


if __name__=='__main__':unittest.main()
