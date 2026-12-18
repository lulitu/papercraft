"""Local HTTP checks for capture.py. Run with python -I -B tests/capture_server.py."""
import http.client
import io
import mimetypes
import runpy
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / 'skills/papercraft/scripts/capture.py'
capture = runpy.run_path(str(SCRIPT))


class CaptureServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        for ext in ('js', 'mjs', 'json', 'wasm'):
            Path(tmp.name, 'sample.' + ext).write_bytes(b'sample')
        cls.state = {}
        cls.port, cls.url = capture['serve'](tmp.name, cls.state)

    def setUp(self):
        self.state.update(fp=io.BytesIO(), seq=0)
        self.conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        self.addCleanup(self.conn.close)
        self.conn.connect()
        self.sock = self.conn.sock

    def request(self, path, expected, data=None):
        self.conn.request('GET' if data is None else 'POST', path, data)
        reply = self.conn.getresponse()
        body = reply.read()
        self.assertEqual(reply.status, expected)
        self.assertEqual(reply.version, 11)
        self.assertIs(self.conn.sock, self.sock)
        if expected >= 400:
            self.assertEqual(reply.getheader('Content-Length'), '0')
            self.assertEqual(body, b'')
        return reply

    def test_module_types_override_machine_defaults(self):
        with patch.object(mimetypes, 'guess_type', return_value=('text/plain', None)):
            for ext, mime in [('js', 'text/javascript'), ('mjs', 'text/javascript'),
                              ('json', 'application/json'), ('wasm', 'application/wasm')]:
                reply = self.request('/sample.' + ext, 200)
                self.assertEqual(reply.getheader('Content-Type'), mime)

    def test_reuse_after_rejections_and_retries(self):
        self.request('/missing', 404, b'x' * 70000)
        self.request('/sample.js', 200)
        self.request(self.url + '/1', 409, b'future')
        self.request(self.url + '/0', 204, b'first')
        self.request(self.url + '/0', 204, b'first')
        self.request(self.url + '/1', 204, b'second')
        self.request('/sample.mjs', 200)
        self.assertEqual(self.state['fp'].getvalue(), b'firstsecond')
        self.assertEqual(self.state['seq'], 2)

    def test_reject_oversized_chunk_without_reading_body(self):
        self.conn.request('POST', self.url + '/0', headers={'Content-Length': str(capture['MAX_CHUNK'] + 1)})
        reply = self.conn.getresponse()
        self.assertEqual(reply.status, 400)
        self.assertTrue(reply.will_close)
        self.assertEqual(reply.read(), b'')
        self.assertEqual(self.state['seq'], 0)

    def test_incomplete_upload_does_not_consume_sequence_number(self):
        self.conn.request('POST', self.url + '/0', b'part', {'Content-Length': '8'})
        self.sock.shutdown(socket.SHUT_WR)
        reply = self.conn.getresponse()
        self.assertEqual(reply.status, 400)
        self.assertEqual(reply.read(), b'')
        self.assertEqual(self.state['seq'], 0)
        self.assertEqual(self.state['fp'].getvalue(), b'')
        self.conn.connect()
        self.sock = self.conn.sock
        self.request(self.url + '/0', 204, b'complete')
        self.assertEqual(self.state['fp'].getvalue(), b'complete')


if __name__ == '__main__':
    unittest.main()
