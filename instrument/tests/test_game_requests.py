"""Reject empty observations and stale controls before they reach a live game."""
import io
import json
from pathlib import Path
import sys
import threading
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock,patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server


class GameRequestTests(unittest.TestCase):
    def request(self,path,body,game):
        payload=json.dumps(body).encode()
        handler=server.Handler.__new__(server.Handler)
        handler.path=path;handler.headers={'Host':'127.0.0.1:8773','Content-Length':str(len(payload))}
        handler.rfile=io.BytesIO(payload);handler.json=Mock();handler.send_error=Mock()
        with patch.object(server,'GAME',game):handler.do_POST()
        return handler

    def test_only_complete_current_observations_are_submitted(self):
        game=NS(lock=threading.RLock(),snapshot=Mock(return_value=dict(session='new',round=0,
                    scene={'cards':{'one':{},'two':{}}})),submit=Mock(return_value=True))
        valid=dict(session='new',ticket='ticket',image='image',scene_id='new:0',facility_count=2,point_count=10)
        for changes in ({'scene_id':'old:0'},{'facility_count':0},{'point_count':0},
                        {'point_count':float('nan')},{'point_count':None}):
            handler=self.request('/api/game/observe',dict(valid,**changes),game)
            self.assertEqual(handler.json.call_args.args[1],409)
        game.submit.assert_not_called()
        handler=self.request('/api/game/observe',valid,game)
        self.assertEqual(handler.json.call_args.args[0],{'accepted':True})
        game.submit.assert_called_once_with('new','ticket','image')

    def test_stale_control_cannot_pause_a_replacement_session(self):
        game=NS(lock=threading.RLock(),session='new',control=Mock(return_value={}))
        handler=self.request('/api/game/control',dict(operation='pause',session='old'),game)
        self.assertEqual(handler.json.call_args.args[1],409);game.control.assert_not_called()
        self.request('/api/game/control',dict(operation='pause',session='new'),game)
        game.control.assert_called_once()


if __name__=='__main__':unittest.main()
