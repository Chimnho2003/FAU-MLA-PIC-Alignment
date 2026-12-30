"""Saved runs and event lists: written as new files, listed, read back; nothing outside the folder is served."""
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from fau_pic_sim import app


class TestRecordings(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.old, app.RUNTIME_DIR = app.RUNTIME_DIR, Path(self.td.name)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        app.RUNTIME_DIR = self.old
        self.td.cleanup()

    def call(self, path, body=None):
        data = None if body is None else json.dumps(body).encode("utf-8")
        url = f"http://127.0.0.1:{self.server.server_address[1]}{path}"
        with urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=10) as r:
            return json.loads(r.read().decode("utf-8"))

    def test_save_list_read(self):
        self.assertEqual(self.call("/api/recordings"), {"names": []})
        run = {"frames": [{"t": 1}]}
        a, b = (self.call("/api/recordings", run)["name"] for _ in range(2))
        self.assertNotEqual(a, b)                       # a second run never replaces the first
        self.assertEqual(set(self.call("/api/recordings")["names"]), {a, b})
        self.assertEqual(self.call("/api/recordings/" + a), run)

    def test_refused(self):
        (Path(self.td.name) / "status.json").write_text("{}", encoding="utf-8")
        for path, body in (("/api/recordings/../status", None), ("/api/recordings/run-1", None), ("/api/recordings", {})):
            with self.assertRaises(urllib.error.HTTPError):
                self.call(path, body)

    def test_event_list(self):
        path = Path(self.call("/api/log", {"text": "a\r\nb\r\n"})["path"])
        self.assertEqual(path.parent, Path(self.td.name) / "event lists")
        self.assertIn("a", path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
