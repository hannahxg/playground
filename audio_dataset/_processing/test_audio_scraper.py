"""Offline regression tests: synthetic signals stay in TemporaryDirectory only.

Run from any directory with the project interpreter. No real dataset media is used.
"""
from pathlib import Path
import csv
import json
import re
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
import requests
import soundfile as sf
from audio_scraper import (API_URL, AuthenticationError, CollectionError, Collector,
                           FreesoundClient, InvalidAudio, RateLimitError, Settings,
                           classify, license_info, validate_audio)


class Response:
    def __init__(self, status=200, data=None, chunks=(), headers=None, text=''):
        self.status_code = status
        self.data = data
        self.chunks = chunks
        self.headers = headers or {}
        self.closed = False
        self.text = text

    def json(self):
        return self.data

    def close(self):
        self.closed = True

    def iter_content(self, chunk_size):
        for chunk in self.chunks:
            if isinstance(chunk, BaseException):
                raise chunk
            yield chunk


class Session:
    def __init__(self, results):
        self.results = list(results)
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        result = self.results.pop(0)
        if isinstance(result, BaseException):
            raise result
        return result


def sound(sid, group='people', **updates):
    description = {'people': 'Children playing in a playground outdoors.',
                   'equipment': 'An old swing set creaking in a public park.',
                   'environment': 'Birds and wind, public park ambience.'}[group]
    value = {'id': sid, 'name': f'Field recording {sid}', 'description': description,
             'tags': ['field-recording'], 'category': 'Soundscapes',
             'username': 'Recorder', 'license': 'https://creativecommons.org/licenses/by/4.0/',
             'url': f'https://freesound.org/people/Recorder/sounds/{sid}/',
             'duration': 2.0, 'md5': f'{sid:032x}',
             'previews': {'preview-hq-mp3': f'https://cdn.freesound.org/previews/0/{sid}_hq.mp3'}}
    value.update(updates)
    return value


def candidate(sid, group='people', **updates):
    value = sound(sid, group, **updates)
    value.update(group=group, context_evidence='public park', search_queries=['playground'],
                 license_name='CC BY', license_url=value['license'],
                 preview_url=value['previews']['preview-hq-mp3'])
    return value


class Client:
    def __init__(self, sounds=(), media=None):
        self.sounds = list(sounds)
        self.media = media or {}
        self.searches = []
        self.downloads = []

    def search_page(self, query, page):
        self.searches.append((query, page))
        return {'count': len(self.sounds), 'next': None, 'results': self.sounds}

    def download(self, url, path, **options):
        self.downloads.append(url)
        value = self.media[url]
        if isinstance(value, BaseException):
            Path(path).write_bytes(b'interrupted')
            raise value
        Path(path).write_bytes(value)

    def resolve_license(self, value):
        return license_info('https://creativecommons.org/licenses/by/3.0/')


class NetworkTests(unittest.TestCase):
    def test_authored_project_content_is_english(self):
        project = Path(__file__).resolve().parents[2]
        for relative in ['README.md', 'analysis/README.md', 'audio_dataset/README.md',
                         'audio_dataset/audio_scraper.py', 'audio_dataset/_processing/build_notebook.py']:
            self.assertIsNone(re.search(r'[\u3400-\u9fff]', (project / relative).read_text(encoding='utf-8')), relative)
        for relative in ['audio_dataset/collect_audio.ipynb', 'analysis/image_analysis.ipynb',
                         'analysis/audio_analysis.ipynb', 'image_dataset/collect_images.ipynb']:
            notebook = json.loads((project / relative).read_text(encoding='utf-8'))
            for cell in notebook['cells']:
                self.assertIsNone(re.search(r'[\u3400-\u9fff]', ''.join(cell['source'])), relative)

    def make_client(self, api_results=(), downloads=(), **kwargs):
        self.waits = []
        self.api = Session(api_results)
        self.cdn = Session(downloads)
        return FreesoundClient('test-secret-do-not-log', Settings(request_interval=0),
            api_session=self.api, download_session=self.cdn, sleep=self.waits.append, **kwargs)

    def test_token_only_sent_to_api(self):
        client = self.make_client([Response(data={'results': []})], [Response()])
        client.search_page('playground', 1)
        client.request('https://cdn.freesound.org/previews/1/a.mp3').close()
        self.assertEqual(self.api.calls[0][1]['headers']['Authorization'], 'Token test-secret-do-not-log')
        self.assertNotIn('Authorization', self.cdn.calls[0][1]['headers'])
        self.assertNotIn('test-secret', repr(client))

    def test_authentication_stops_immediately(self):
        for status in [401, 403]:
            client = self.make_client([Response(status)])
            with self.assertRaises(AuthenticationError):
                client.search_page('park', 1)
            self.assertEqual(len(self.api.calls), 1)

    def test_server_failure_retries(self):
        client = self.make_client([Response(503), Response(data={'results': []})])
        self.assertEqual(client.search_page('park', 1), {'results': []})
        self.assertIn(1, self.waits)

    def test_network_exception_does_not_leak_secret(self):
        client = self.make_client([requests.ConnectionError('test-secret-do-not-log')] * 3)
        with self.assertRaises(CollectionError) as caught:
            client.search_page('park', 1)
        self.assertNotIn('test-secret', str(caught.exception))
        self.assertIsNone(caught.exception.__cause__)

    def test_short_rate_limit_waits_then_retries(self):
        client = self.make_client([Response(429, headers={'Retry-After': '7'}), Response()])
        client.request(API_URL, api=True).close()
        self.assertIn(7, self.waits)

    def test_long_rate_limit_stops(self):
        client = self.make_client([Response(429, headers={'Retry-After': '3600'})])
        with self.assertRaises(RateLimitError):
            client.request(API_URL, api=True)
        self.assertNotIn(3600, self.waits)

    def test_bad_host_and_redirect_do_not_receive_key(self):
        client = self.make_client([Response(302)])
        with self.assertRaises(CollectionError):
            client.request('https://example.com/apiv2/search/', api=True)
        with self.assertRaises(CollectionError):
            client.request(API_URL, api=True)
        self.assertFalse(self.api.calls[0][1]['allow_redirects'])

    def test_404_and_invalid_json_are_clear_errors(self):
        client = self.make_client([Response(404), Response(data='not JSON')])
        for _ in range(2):
            with self.assertRaises(CollectionError):
                client.search_page('park', 1)

    def test_license_source_page_uses_no_api_credentials(self):
        client = self.make_client(downloads=[Response(text='<a href="http://creativecommons.org/licenses/by/3.0/">License</a>')])
        self.assertEqual(client.resolve_license(sound(1)), ('CC BY', 'https://creativecommons.org/licenses/by/3.0/'))
        self.assertNotIn('Authorization', self.cdn.calls[0][1]['headers'])


class DataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.test_root = Path(__file__).resolve().parent / 'tests_tmp'
        cls.test_root.mkdir(exist_ok=True)
        cls.tmp = tempfile.TemporaryDirectory(prefix='offline-', dir=cls.test_root)
        cls.base = Path(cls.tmp.name).resolve()
        assert cls.base.is_relative_to(cls.test_root.resolve())
        cls.signals = {}
        for sid in range(1, 8):
            path = cls.base / f'signal{sid}.mp3'
            t = np.arange(44100 * 2) / 44100
            sf.write(path, np.sin(2 * np.pi * (200 + sid * 57) * t) * 0.1,
                     44100, format='MP3')
            cls.signals[sid] = path.read_bytes()
        cls.silent = cls.base / 'silence.mp3'
        sf.write(cls.silent, np.zeros(44100 * 2), 44100, format='MP3')

    @classmethod
    def tearDownClass(cls):
        assert cls.base.is_relative_to(cls.test_root.resolve())
        cls.tmp.cleanup()

    def setUp(self):
        self.tmp_case = tempfile.TemporaryDirectory(dir=self.base)
        self.root = Path(self.tmp_case.name)
        self.settings = Settings(target=3, sample_size=3, request_interval=0)

    def tearDown(self):
        assert Path(self.tmp_case.name).resolve().is_relative_to(self.base)
        self.tmp_case.cleanup()

    def client(self, items):
        return Client(media={s['preview_url']: self.signals[int(s['id'])] for s in items})

    def test_decoder_reads_all_samples(self):
        path = self.root / 'test.mp3'
        path.write_bytes(self.signals[1])
        checked = validate_audio(path, self.settings)
        self.assertAlmostEqual(checked['duration_seconds'], 2, places=2)
        self.assertEqual(checked['channels'], 1)

    def test_corrupt_silence_and_wrong_format_rejected(self):
        bad = self.root / 'corrupt.mp3'
        bad.write_bytes(b'<html>error</html>')
        wav = self.root / 'notmp3.mp3'
        sf.write(wav, np.ones(88200) * 0.1, 44100, format='WAV')
        for path in [bad, self.silent, wav]:
            with self.assertRaises(InvalidAudio):
                validate_audio(path, self.settings)

    def test_quiet_recording_flagged_but_kept(self):
        path = self.root / 'quiet.mp3'
        t = np.arange(88200) / 44100
        sf.write(path, np.sin(2 * np.pi * 440 * t) * 0.0001, 44100, format='MP3')
        self.assertTrue(validate_audio(path, self.settings)['quiet_flag'])

    def test_context_and_license_filters(self):
        self.assertEqual(classify(sound(1))[0], 'people')
        self.assertEqual(classify(sound(2, 'equipment'))[0], 'equipment')
        self.assertIsNone(classify(sound(1, description='Birds in a tree.', name='Birds'))[0])
        self.assertIsNone(classify(sound(1, category='Music'))[0])
        self.assertIsNone(classify(sound(1, description='AI generated playground ambience'))[0])
        self.assertIsNone(license_info('https://creativecommons.org/licenses/by-nc/4.0/'))
        self.assertIsNone(license_info('Attribution'))
        self.assertEqual(license_info('https://creativecommons.org/licenses/by/3.0/')[0], 'CC BY')

    def test_incidental_park_names_and_imitation_are_excluded(self):
        cinema = sound(1, name='Door handle swing', description='A door sound recorded at Point Park Cinema.')
        chair = sound(2, name='Moaning chair', description='A swivel chair that resembles a rusted swing set.')
        for value in [cinema, chair]:
            self.assertIsNone(classify(value)[0])
        dog = sound(3, name='Dog shaking it off', description='My dog after playing in the park.')
        self.assertNotEqual(classify(dog)[0], 'people')

    def test_short_field_recordings_are_prioritized(self):
        long = candidate(1, duration=590)
        short = candidate(2, duration=30)
        client = self.client([long, short])
        collector = Collector(self.root, client, self.settings)
        collector.collect([long, short], goal=1)
        self.assertEqual(client.downloads, [short['preview_url']])

    def test_synth_loops_and_remote_nature_are_excluded(self):
        synth = sound(1, name='Synth loop', description='Synth loop. Go to the playground and merry-go-round.')
        remote = sound(2, name='Forest park', description='Birds and wind in a national park, field recording.')
        for value in [synth, remote]:
            self.assertIsNone(classify(value)[0])
        empty = sound(3, name='Schoolyard ambience, no people', description='Outside ambience in a schoolyard, no people.')
        self.assertEqual(classify(empty)[0], 'environment')

    def test_parallel_collection_commits_exact_target(self):
        items = [candidate(1), candidate(2, 'equipment'), candidate(3, 'environment'), candidate(4)]
        collector = Collector(self.root, self.client(items), self.settings)
        summary = collector.collect(items, workers=4)
        self.assertEqual(summary['saved'], 3)
        self.assertTrue(collector.verify()['passed'])

    def test_parallel_failures_do_not_break_environment_cap(self):
        items = [candidate(1), candidate(2, 'equipment'), candidate(3, 'environment'), candidate(4), candidate(5)]
        client = self.client(items)
        client.media[items[0]['preview_url']] = CollectionError('temporary failure')
        collector = Collector(self.root, client, self.settings)
        summary = collector.collect(items, workers=4)
        self.assertEqual(summary['saved'], 3)
        self.assertLessEqual(summary['by_group']['environment'] * 3, 3)

    def test_parallel_duplicate_previews_are_not_double_counted(self):
        items = [candidate(1), candidate(2), candidate(3, 'equipment'), candidate(4, 'equipment')]
        client = self.client(items)
        client.media[items[1]['preview_url']] = self.signals[1]
        collector = Collector(self.root, client, self.settings)
        summary = collector.collect(items, workers=4)
        self.assertEqual(summary['saved'], 3)
        self.assertEqual(summary['excluded']['duplicate_preview_sha256'], 1)

    def test_preflight_merges_queries_deduplicates_md5_and_caches(self):
        raw = [sound(1), sound(2, 'equipment'), sound(3, 'environment'), sound(4, md5=f'{1:032x}'),
               sound(5, license='https://creativecommons.org/licenses/by-nc/4.0/')]
        client = Client(raw)
        collector = Collector(self.root, client, self.settings)
        candidates, report = collector.candidates(queries=('playground', 'park'))
        self.assertEqual(len(candidates), 3)
        self.assertEqual(candidates[0]['search_queries'], ['playground', 'park'])
        self.assertEqual(report['candidate_capacity_upper_bound'], 3)
        self.assertEqual(report['excluded']['duplicate_source_md5'], 1)
        collector.candidates(queries=('playground', 'park'))
        self.assertEqual(len(client.searches), 2)

    def test_bare_attribution_resolved_with_source_evidence(self):
        collector = Collector(self.root, Client([sound(1, license='Attribution')]), self.settings)
        candidates, _ = collector.candidates(queries=('playground',))
        self.assertEqual(candidates[0]['license_url'], 'https://creativecommons.org/licenses/by/3.0/')

    def test_balanced_collection_csv_gallery_and_idempotent_resume(self):
        items = [candidate(1), candidate(2, 'equipment'), candidate(3, 'environment')]
        client = self.client(items)
        collector = Collector(self.root, client, self.settings)
        summary = collector.collect(items)
        self.assertTrue(summary['complete'])
        self.assertEqual(summary['by_group'], {'people': 1, 'equipment': 1, 'environment': 1})
        self.assertTrue(collector.verify()['passed'])
        Collector(self.root, client, self.settings).collect(items)
        self.assertEqual(len(client.downloads), 3)
        with (self.root / 'metadata.csv').open(encoding='utf-8-sig', newline='') as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(r['listening_review_status'] == 'not_listened' for r in rows))
        self.assertIn('src="audio/freesound_1.mp3"', (self.root / 'gallery.html').read_text(encoding='utf-8'))

    def test_environment_cannot_fill_collection(self):
        items = [candidate(1, 'environment'), candidate(2, 'environment')]
        collector = Collector(self.root, self.client(items), self.settings)
        self.assertEqual(collector.collect(items)['saved'], 0)
        self.assertFalse(collector.verify()['passed'])

    def test_duplicate_preview_different_ids_only_counted_once(self):
        items = [candidate(1), candidate(2)]
        client = Client(media={s['preview_url']: self.signals[1] for s in items})
        collector = Collector(self.root, client, self.settings)
        summary = collector.collect(items)
        self.assertEqual(summary['saved'], 1)
        self.assertEqual(summary['excluded']['duplicate_preview_sha256'], 1)
        self.assertEqual(len(list((self.root / 'audio').iterdir())), 1)

    def test_source_md5_duplicate_only_counted_once(self):
        items = [candidate(1), candidate(2, md5=f'{1:032x}')]
        collector = Collector(self.root, self.client(items), self.settings)
        self.assertEqual(collector.collect(items)['saved'], 1)

    def test_interruption_preserves_success_and_removes_partial(self):
        items = [candidate(1), candidate(2)]
        client = self.client(items)
        client.media[items[1]['preview_url']] = KeyboardInterrupt()
        collector = Collector(self.root, client, self.settings)
        with self.assertRaises(KeyboardInterrupt):
            collector.collect(items)
        self.assertEqual(len(collector.records()), 1)
        self.assertFalse(list((self.root / 'audio').glob('*.part')))
        client.media[items[1]['preview_url']] = self.signals[2]
        resumed = Collector(self.root, client, self.settings)
        self.assertEqual(resumed.collect(items)['saved'], 2)
        self.assertEqual(client.downloads.count(items[0]['preview_url']), 1)

    def test_orphan_from_file_commit_is_recovered_without_download(self):
        item = candidate(1)
        collector = Collector(self.root, None, self.settings)
        (collector.audio / 'freesound_1.mp3').write_bytes(self.signals[1])
        self.assertEqual(collector.collect([item])['saved'], 1)

    def test_changed_existing_audio_is_quarantined(self):
        item = candidate(1)
        collector = Collector(self.root, self.client([item]), self.settings)
        collector.collect([item])
        (collector.audio / 'freesound_1.mp3').write_bytes(b'corrupt')
        collector.restore()
        self.assertEqual(len(collector.records()), 0)
        self.assertTrue(list((collector.processing / 'quarantine/invalid_existing').iterdir()))

    def test_transfer_retry_overwrites_partial_file(self):
        first = Response(chunks=[b'incomplete', requests.ConnectionError()])
        second = Response(chunks=[self.signals[1]])
        waits = []
        client = FreesoundClient('hidden', self.settings, Session([]), Session([first, second]), waits.append)
        target = self.root / 'download.part'
        client.download('https://cdn.freesound.org/previews/1/a.mp3', target)
        self.assertEqual(target.read_bytes(), self.signals[1])

    def test_download_failure_can_be_retried_on_next_run(self):
        item = candidate(1)
        client = self.client([item])
        client.media[item['preview_url']] = CollectionError('temporary failure')
        collector = Collector(self.root, client, self.settings)
        self.assertEqual(collector.collect([item])['saved'], 0)
        client.media[item['preview_url']] = self.signals[1]
        self.assertEqual(collector.collect([item])['saved'], 1)

    def test_gallery_escapes_source_html(self):
        item = candidate(1, name='<script>alert(1)</script>')
        collector = Collector(self.root, self.client([item]), self.settings)
        collector.collect([item])
        page = (self.root / 'gallery.html').read_text(encoding='utf-8')
        self.assertNotIn('<script>alert(1)</script>', page)
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;', page)


if __name__ == '__main__':
    unittest.main(verbosity=2)
