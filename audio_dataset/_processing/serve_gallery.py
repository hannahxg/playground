"""Serve only the public gallery, manifest, attribution and validated MP3 files.

The server is loopback-only. Processing files and Jupyter credentials are never
served, and directory listings are disabled.
"""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit
import argparse
import json
import os
import re

ROOT = Path(__file__).resolve().parents[1]


class GalleryHandler(SimpleHTTPRequestHandler):
    def send_head(self):
        path = unquote(urlsplit(self.path).path)
        if path == '/':
            self.send_response(302)
            self.send_header('Location', '/gallery.html')
            self.end_headers()
            return None
        allowed = path in {'/gallery.html', '/metadata.csv', '/attributions.txt'} or bool(
            re.fullmatch(r'/audio/freesound_[1-9][0-9]*\.mp3', path))
        target = (ROOT / path.lstrip('/')).resolve()
        if not allowed or not target.is_relative_to(ROOT) or not target.is_file():
            self.send_error(404, 'This file is not part of the listening gallery.')
            return None
        return super().send_head()

    def end_headers(self):
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Cache-Control', 'no-cache')
        self.send_header('Content-Security-Policy',
            "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
            "media-src 'self'; img-src data:; connect-src 'none'; base-uri 'none'; "
            "form-action 'none'; frame-ancestors 'none'")
        super().end_headers()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=0)
    args = parser.parse_args()
    server = ThreadingHTTPServer(('127.0.0.1', args.port), partial(GalleryHandler, directory=str(ROOT)))
    url = f'http://127.0.0.1:{server.server_port}/gallery.html'
    record = {'pid': os.getpid(), 'port': server.server_port, 'url': url,
              'public_files_only': True, 'loopback_only': True}
    (ROOT / '_processing/gallery_server.json').write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
    print('Listening gallery:', url, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
