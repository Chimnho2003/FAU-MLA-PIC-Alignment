"""Desktop app update logic (no network, no GUI)."""
import json
import tempfile
import unittest
from pathlib import Path

from desktop import updater, versions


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
            if "check-runs" in url:
                return PASSED
            if "api.github.com" in url:
                return json.dumps({"sha": sha}).encode()
            return buf.getvalue()
        kind, msg, _ = updater.check(self.bundled, self.data, 1, get=get)
        self.assertEqual(kind, "needs_exe")
        self.assertIn("newer program", msg)
        self.assertIn("releases", msg)


class TestOnlyTestedVersions(unittest.TestCase):
    """A new version is taken only when GitHub's automatic test passed for it."""

    def setUp(self):
        self.td = Path(tempfile.mkdtemp())
        self.bundled = make_code(self.td, "bundled", exe_build=1)
        self.data = self.td / "data"
        self.data.mkdir()

    def check(self, runs):
        def get(url, accept=None, timeout=0):
            if "check-runs" in url:
                return json.dumps({"check_runs": runs}).encode()
            if "codeload" in url:
                raise OSError("download reached")
            return json.dumps({"sha": "f" * 40}).encode()
        return updater.check(self.bundled, self.data, 1, get=get)

    def run_of(self, status, conclusion):
        return {"name": "tests", "status": status, "conclusion": conclusion, "app": {"slug": "github-actions"}}

    def test_held_until_the_tests_pass(self):
        for runs in ([], [self.run_of("in_progress", None)], [self.run_of("completed", "failure")],
                     [self.run_of("completed", "success"), self.run_of("completed", "failure")]):
            self.assertEqual(self.check(runs)[0], "held", runs)

    def test_taken_when_the_tests_passed(self):
        kind, message, _ = self.check([self.run_of("completed", "success")])
        self.assertIn("download reached", message)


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


class TestUpdateNotice(unittest.TestCase):
    def test_script_carries_the_number(self):
        from desktop.main import banner_js
        js = banner_js("v1.10")
        self.assertIn('"PML CPO v1.10 is ready to install."', js)
        self.assertIn("translateX(-50%)", js)
        self.assertNotIn("__TEXT__", js)
        self.assertIn("A new PML CPO program", banner_js(""))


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


# the folders on the user's PC when the cleanup arrived
OLD_SET = ["edd4d6a", "b408e2b", "a36d841", "a63c195", "95faa16", "8420f9c", "e6da41a", "eb55280"]


PASSED = json.dumps({"check_runs": [{"name": "tests", "status": "completed", "conclusion": "success",
                                  "app": {"slug": "github-actions"}}]}).encode()


def zip_get(sha, number=None, fail=False):
    """A fake GitHub: the branch is at `sha`, its zip holds code with version.txt `number`."""
    import io
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(f"REPO-{sha}/src/fau_pic_sim/app.py", "# test\n")
        if number:
            zf.writestr(f"REPO-{sha}/version.txt", number + "\n")

    def get(url, accept=None, timeout=0):
        if "check-runs" in url:
            return PASSED
        if "api.github.com" in url:
            return json.dumps({"sha": sha}).encode()
        if fail:
            raise OSError("connection lost")
        return buf.getvalue()
    return get


class TestVersionsAndCleanup(unittest.TestCase):
    def setUp(self):
        self.data = Path(tempfile.mkdtemp())
        self.root = self.data / "versions"
        self.bundled = make_code(tempfile.mkdtemp(), "code")
        (self.bundled / "built_commit.txt").write_text("1111111\n")
        (self.bundled / "version.txt").write_text("1.10\n")
        for name in OLD_SET:
            make_code(self.root, name)
        updater.save_state(self.data, {"active": "eb55280", "bad": [], "build": 19})

    def names(self):
        return sorted(p.name for p in self.root.iterdir() if p.is_dir())

    def start(self, build):
        updater.settle(self.data, build, self.bundled)
        updater.cleanup(self.data)
        return updater.choose_code(self.bundled, self.data, 1, build)

    def test_names(self):
        self.assertEqual(updater.version_name(self.bundled), "v1.10")
        self.assertEqual(updater.version_name(self.root / "eb55280"), "v1.9")
        self.assertEqual(updater.commit_name(self.root / "eb55280"), "eb55280")

    def test_new_program_leaves_only_the_one_before(self):
        outside = [self.data / "user.json", self.data / "keep" / "note.txt", self.root / "my notes" / "a.txt",
                   self.root / "readme.txt"]
        for f in outside:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text("keep")
        self.assertEqual(self.start(25), self.bundled)
        self.assertEqual(self.names(), ["my notes", "v1.9"])
        self.assertTrue(all(f.read_text() == "keep" for f in outside))
        self.assertEqual(updater.load_state(self.data)["previous"], "v1.9")
        self.assertEqual(self.start(25), self.bundled)      # a second start changes nothing
        self.assertEqual(self.names(), ["my notes", "v1.9"])

    def test_old_program_already_downloaded_the_new_code(self):
        new = make_code(self.root, "1111111")          # same commit as the new program carries
        (new / "version.txt").write_text("1.10\n")
        updater.save_state(self.data, {"active": "1111111", "bad": [], "build": 19})
        self.assertEqual(self.start(25), self.bundled)
        self.assertEqual(self.names(), ["v1.9"])

    def test_same_program_keeps_running_download(self):
        st = updater.load_state(self.data)
        st["previous"] = "e6da41a"
        updater.save_state(self.data, st)
        self.assertEqual(self.start(19).name, "v1.9")
        self.assertEqual(self.names(), ["v1.8", "v1.9"])

    def test_two_updates_in_a_row(self):
        from desktop import main as dm

        class Srv:
            def start(self, code, commit):
                self.code = code

            def stop(self):
                pass

            def healthy(self):
                return True

        class Window:
            def run_js(self, js):
                pass
        self.start(0)
        srv = Srv()
        real = updater.check
        for sha, number in (("2" * 40, "1.11"), ("3" * 40, "1.12")):
            updater.check = lambda b, d, e, i=0: real(b, d, e, i, get=zip_get(sha, number))
            try:
                dm.update_step(srv, self.bundled, self.data, Window())
            finally:
                updater.check = real
            self.assertEqual(srv.code.name, "v" + number)
        self.assertEqual(self.names(), ["v1.11", "v1.12"])

    def test_interrupted_and_failed_downloads(self):
        (self.root / "tmpab12cd_9" / "x").mkdir(parents=True)      # program killed during a download
        kind, msg, _ = updater.check(self.bundled, self.data, 1, 25, get=zip_get("2" * 40, "1.11", fail=True))
        self.assertEqual(kind, "offline")
        self.assertNotIn("2222222", msg)
        self.assertEqual(self.start(25), self.bundled)
        self.assertEqual(self.names(), ["v1.9"])

    def test_number_not_raised_does_not_overwrite(self):
        a = updater.download_code("2" * 40, self.data, get=zip_get("2" * 40, "1.11"))
        b = updater.download_code("3" * 40, self.data, get=zip_get("3" * 40, "1.11"))
        self.assertEqual((a.name, b.name), ("v1.11", "v1.11 (2)"))
        self.assertEqual(updater.commit_name(b), "3333333")
        self.assertEqual(updater.download_code("2" * 40, self.data, get=None), a)

    def test_folder_in_use_stays_whole(self):
        busy = self.root / "edd4d6a"
        real = Path.rename

        def rename(p, target):
            if p.name in ("edd4d6a", "v1.1"):
                raise OSError("in use")
            return real(p, target)
        Path.rename = rename
        try:
            self.start(25)
        finally:
            Path.rename = real
        self.assertTrue((busy / "src" / "fau_pic_sim" / "app.py").is_file())
        self.assertEqual(self.names(), ["edd4d6a", "v1.9"])
        self.start(25)
        self.assertEqual(self.names(), ["v1.9"])


if __name__ == "__main__":
    unittest.main()
