"""Desktop app update logic (no network, no GUI)."""
import json
import tempfile
import unittest
from pathlib import Path

from desktop import updater


def make_code(root, name, exe_build=None):
    d = Path(root) / name
    (d / "src" / "fau_pic_sim").mkdir(parents=True)
    (d / "src" / "fau_pic_sim" / "app.py").write_text("# test\n")
    if exe_build is not None:
        (d / "exe_build.txt").write_text(f"{exe_build}\n")
    return d


class TestUpdater(unittest.TestCase):
    def setUp(self):
        self.td = Path(tempfile.mkdtemp())
        self.bundled = make_code(self.td, "bundled", exe_build=1)
        self.data = self.td / "data"
        self.data.mkdir()

    def test_bundled_used_when_no_download(self):
        self.assertEqual(updater.choose_code(self.bundled, self.data, 1), self.bundled)

    def test_active_download_used(self):
        v = make_code(self.data / "versions", "abc1234", exe_build=1)
        updater.save_state(self.data, {"active": v.name, "bad": []})
        self.assertEqual(updater.choose_code(self.bundled, self.data, 1), v)
        self.assertEqual(updater.commit_name(v), "abc1234")
        self.assertEqual(updater.commit_name(self.bundled), "built-in")

    def test_newer_program_prefers_its_own_code(self):
        v = make_code(self.data / "versions", "abc1234", exe_build=1)
        updater.save_state(self.data, {"active": v.name, "bad": [], "build": 7})
        self.assertEqual(updater.choose_code(self.bundled, self.data, 1, 7), v)
        self.assertEqual(updater.choose_code(self.bundled, self.data, 1, 8), self.bundled)

    def test_download_needing_newer_exe_is_not_used(self):
        v = make_code(self.data / "versions", "abc1234", exe_build=2)
        updater.save_state(self.data, {"active": v.name, "bad": []})
        self.assertEqual(updater.choose_code(self.bundled, self.data, 1), self.bundled)

    def test_check_offline_keeps_running(self):
        def fail(url, accept=None, timeout=0):
            raise OSError("no network")
        kind, msg, sha = updater.check(self.bundled, self.data, 1, get=fail)
        self.assertEqual(kind, "offline")
        self.assertIn("no network", msg)

    def test_check_current_when_same_commit(self):
        v = make_code(self.data / "versions", "abc1234", exe_build=1)
        updater.save_state(self.data, {"active": v.name, "bad": []})
        sha = "abc1234" + "0" * 33

        def get(url, accept=None, timeout=0):
            return json.dumps({"sha": sha}).encode()
        self.assertEqual(updater.check(self.bundled, self.data, 1, get=get)[0], "current")

    def test_check_needs_new_exe_message(self):
        sha = "f" * 40
        zip_root = self.td / "zipsrc" / f"REPO-{sha}"
        (zip_root / "src").mkdir(parents=True)
        (zip_root / "exe_build.txt").write_text("2\n")
        import io
        import zipfile
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            for p in zip_root.rglob("*"):
                if p.is_file():
                    zf.write(p, p.relative_to(self.td / "zipsrc"))

        def get(url, accept=None, timeout=0):
            if "api.github.com" in url:
                return json.dumps({"sha": sha}).encode()
            return buf.getvalue()
        kind, msg, _ = updater.check(self.bundled, self.data, 1, get=get)
        self.assertEqual(kind, "needs_exe")
        self.assertIn("newer program", msg)
        self.assertIn("releases", msg)


if __name__ == "__main__":
    unittest.main()


class TestSettingsMigration(unittest.TestCase):
    def test_copies_legacy_once(self):
        from desktop import main as dm
        import desktop.config as cfg
        td = Path(tempfile.mkdtemp())
        legacy = td / "user.json"
        legacy.write_text('{"x": 1}')
        data = td / "data"
        data.mkdir()
        old = cfg.LEGACY_USER_FILES
        cfg.LEGACY_USER_FILES = [str(legacy)]
        try:
            self.assertEqual(dm.migrate_settings(data), legacy)
            self.assertEqual((data / "user.json").read_text(), '{"x": 1}')
            (data / "user.json").write_text('{"x": 2}')
            self.assertIsNone(dm.migrate_settings(data))
            self.assertEqual((data / "user.json").read_text(), '{"x": 2}')
        finally:
            cfg.LEGACY_USER_FILES = old


class TestServerHealth(unittest.TestCase):
    """A foreign server on the port must not count as our viewer (CD's old browser launcher on 8765)."""

    def _serve(self, running):
        import http.server
        import json as _json
        import threading

        body = _json.dumps({"running": running}).encode()

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        return srv.server_address[1]

    def _alive(self):
        class P:
            def poll(self):
                return None
        return P()

    def test_foreign_server_is_not_healthy(self):
        from desktop.main import Server
        port = self._serve("old-code")
        srv = Server(tempfile.mkdtemp(), port)
        srv.start = None
        srv.proc = self._alive()
        srv.expected = "new1234"
        self.assertFalse(srv.healthy(wait_s=2))

    def test_own_commit_is_healthy(self):
        from desktop.main import Server
        port = self._serve("new1234")
        srv = Server(tempfile.mkdtemp(), port)
        srv.proc = self._alive()
        srv.expected = "new1234"
        self.assertTrue(srv.healthy(wait_s=2))

    def test_pick_port_skips_busy_port(self):
        import socket
        from desktop.main import pick_port
        busy = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        busy.bind(("127.0.0.1", 0))
        busy.listen(1)
        self.addCleanup(busy.close)
        taken = busy.getsockname()[1]
        self.assertNotEqual(pick_port(taken, tries=5), taken)


class TestProgramUpdate(unittest.TestCase):
    def _release(self, build, blob, sha256=None):
        import hashlib
        setup_url = "https://example.invalid/setup.exe"
        man = {"build": build, "sha256": sha256 or hashlib.sha256(blob).hexdigest()}
        rel = {"assets": [{"name": "build.json", "browser_download_url": "https://example.invalid/build.json"},
                          {"name": "PML-CPO-Setup.exe", "browser_download_url": setup_url}]}

        def get(url, accept=None, timeout=0):
            if "releases/tags" in url:
                return json.dumps(rel).encode()
            if url.endswith("build.json"):
                return json.dumps(man).encode()
            return blob
        return get

    def test_newer_build_offered_after_sha_check(self):
        data = Path(tempfile.mkdtemp())
        got = updater.installer_offer(3, data, get=self._release(5, b"exe-bytes"))
        self.assertIsNotNone(got)
        self.assertEqual(got[1], 5)
        self.assertEqual(got[0].read_bytes(), b"exe-bytes")

    def test_same_or_older_build_not_offered(self):
        data = Path(tempfile.mkdtemp())
        self.assertIsNone(updater.installer_offer(5, data, get=self._release(5, b"x")))
        self.assertIsNone(updater.installer_offer(9, data, get=self._release(5, b"x")))

    def test_bad_sha_refused(self):
        data = Path(tempfile.mkdtemp())
        with self.assertRaises(OSError):
            updater.installer_offer(3, data, get=self._release(5, b"x", sha256="0" * 64))

    def test_built_commit_names_bundled_code(self):
        d = Path(tempfile.mkdtemp()) / "bundled"
        d.mkdir()
        self.assertEqual(updater.commit_name(d), "built-in")
        (d / "built_commit.txt").write_text("edd4d6a1234567890\n")
        self.assertEqual(updater.commit_name(d), "edd4d6a")
