from io import BytesIO
from email.message import Message
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch
import developer_runs as dev


class DeveloperRuns(TestCase):
    def setUp(self):
        cache = TemporaryDirectory()
        self.addCleanup(cache.cleanup)
        root = patch.object(dev, "ROOT", Path(cache.name))
        root.start()
        self.addCleanup(root.stop)

    def call(self, action, key="", body=b"{}", origin="http://localhost:8000"):
        headers = Message()
        for name, value in {"Origin": origin, "Host": "localhost:8000", "X-Wingman-Test": "1",
                            "X-Test-Action": action, "X-Test-Run": key,
                            "Content-Length": str(len(body))}.items():
            headers[name] = value
        handler = SimpleNamespace(headers=headers, rfile=BytesIO(body), send_json=Mock(),
                                  server=SimpleNamespace(server_port=8000))
        dev.handle(handler)
        return handler.send_json.call_args.args

    def test_delete_and_expiry(self):
        key = self.call("start", body=b"sample")[1]["id"]
        self.assertEqual(self.call("report", key)[0], 200)
        folder = dev.ROOT / key
        self.assertEqual((folder / "original.bin").read_bytes(), b"sample")
        self.assertEqual(self.call("clear", origin="https://accessory-five.vercel.app")[0], 403)
        self.assertEqual(self.call("discard", "../")[0], 400)
        self.assertTrue(folder.exists())
        with patch.object(dev.time, "time", return_value=int(key[:10]) + dev.DAY):
            dev.purge()
        self.assertFalse(folder.exists())
        self.assertFalse(dev.write(folder, "comparison.json", {}))

    def test_delete_all_and_discard(self):
        key = self.call("start")[1]["id"]
        self.call("start")
        self.assertEqual(self.call("discard", key)[0], 200)
        self.assertEqual(len(list(dev.ROOT.iterdir())), 1)
        self.assertEqual(self.call("clear")[0], 200)
        self.assertFalse(list(dev.ROOT.iterdir()))
