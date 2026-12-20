import threading
import unittest
from http.client import HTTPConnection
from unittest.mock import patch

from mac_tunnel import Gateway, LocalServer, ORIGIN


class GatewayTests(unittest.TestCase):
    def setUp(self):
        server = LocalServer(("127.0.0.1", 0), Gateway)
        server.token = "sample"
        self.port = server.server_port
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def call(self, method="GET", path="/api/recording/status", origin=ORIGIN, token="sample"):
        from contextlib import closing
        with closing(HTTPConnection("127.0.0.1", self.port, timeout=3)) as conn:
            conn.request(method, path, headers={"Origin": origin, "Authorization": "Bearer " + token})
            response = conn.getresponse()
            response.read()
            self.assertEqual(response.getheader("Access-Control-Allow-Origin"),
                             ORIGIN if origin == ORIGIN else None)
            return response.status

    def test_scope(self):
        self.assertEqual(self.call("OPTIONS", token=""), 204)
        self.assertEqual(self.call(token="bad"), 401)
        self.assertEqual(self.call("OPTIONS", "/api/agent", token=""), 204)
        self.assertEqual(self.call("POST", "/api/agent", token="bad"), 401)
        self.assertEqual(self.call("GET", "/api/agent"), 405)
        self.assertEqual(self.call("POST", "/api/voice-sample", token="bad"), 401)
        self.assertEqual(self.call("OPTIONS", "/api/voice-sample", token=""), 204)
        self.assertEqual(self.call(origin="https://example.org"), 403)
        self.assertEqual(self.call("POST", "/api/evaluate"), 404)
        self.assertEqual(self.call(path="/"), 404)
        self.assertEqual(self.call("HEAD", "/"), 501)
        with patch("serve_web.recording_status", return_value={"whisper": True}):
            self.assertEqual(self.call(), 200)
