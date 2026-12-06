"""A light view must never write a dark camera state or return its frame."""
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server


class EditionIsolationTests(unittest.TestCase):
    def test_large_scene_uses_json_body_and_accepts_distant_camera(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            handler=server.Handler.__new__(server.Handler)
            handler.send_response=Mock();handler.send_header=Mock();handler.end_headers=Mock()
            handler.wfile=io.BytesIO()
            scene=dict(mode='perform',performing=True,cards={str(i):{'description':'x'*180} for i in range(300)})
            with patch.multiple(server,TD_RUNTIME=root/'td',ARRANGEMENT=Mock(snapshot=Mock(return_value={'active':[]})),
                                GAME=None,CATALOG={'audio':{}},FRAGMENTS={},POINT_CLOUDS={}), \
                 patch.object(server,'display_layout',return_value=scene):
                handler.td_frame(dict(camera=[0,2,220],target=[0,2,0],aspect=1.8))
            headers=dict(call.args for call in handler.send_header.call_args_list)
            self.assertNotIn('X-Playground-Scene',headers)
            self.assertTrue(headers['X-Playground-Scene-URL'].startswith('/api/scene?key='))
            key=headers['X-Playground-Scene-URL'].split('=')[1]
            self.assertEqual(len(server.SCENES[key]['cards']),300)

    def test_each_edition_uses_only_its_own_runtime(self):
        for edition in (None, 'light', 'unknown'):
            with self.subTest(edition=edition), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                for name in ('td', 'td-light'):
                    (root / name).mkdir()
                    (root / name / 'state.json').write_bytes(b'previous camera')
                    (root / name / 'frame.jpg').write_bytes(name.encode())
                active = 'td-light' if edition == 'light' else 'td'
                inactive = 'td' if edition == 'light' else 'td-light'
                request = dict(camera=[0, 2, 10], target=[0, 2, 0], aspect=1.5)
                if edition is not None:
                    request['edition'] = edition
                handler = server.Handler.__new__(server.Handler)
                handler.send_response = Mock()
                handler.send_header = Mock()
                handler.end_headers = Mock()
                handler.wfile = io.BytesIO()
                playback = Mock(snapshot=Mock(return_value={'active': []}))
                scene = dict(mode='explore', performing=False, cards={})
                with patch.multiple(server, TD_RUNTIME=root / 'td', ARRANGEMENT=playback,
                                    GAME=None, CATALOG={'audio': {}}, FRAGMENTS={}, POINT_CLOUDS={}), \
                     patch.object(server, 'display_layout', return_value=scene), \
                     patch.object(server, 'browse_levels', return_value={}):
                    handler.td_frame(request)
                handler.send_response.assert_called_once_with(200)
                self.assertEqual(handler.wfile.getvalue(), active.encode())
                self.assertEqual(json.loads((root / active / 'state.json').read_text())['camera'], request['camera'])
                self.assertEqual((root / inactive / 'state.json').read_bytes(), b'previous camera')
                self.assertEqual((root / inactive / 'frame.jpg').read_bytes(), inactive.encode())


if __name__ == '__main__':
    unittest.main()
