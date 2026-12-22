"""Update path test with a second clone: origin -> PC clone (A) -> developer clone (B)."""
import importlib.util
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("launcher", ROOT / "launcher.py")
launcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(launcher)

ENV = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")


def git(cwd, *a):
    r = subprocess.run(["git", *a], cwd=str(cwd), capture_output=True, text=True, env=ENV)
    if r.returncode:
        raise RuntimeError(r.stderr)
    return r.stdout.strip()


class TestLauncherUpdate(unittest.TestCase):
    def setUp(self):
        self.td = Path(tempfile.mkdtemp())
        self.origin = self.td / "origin.git"
        git(self.td, "init", "-q", "--bare", "-b", "main", str(self.origin))
        seed = self.td / "seed"
        git(self.td, "init", "-q", "-b", "main", str(seed))
        (seed / "app.txt").write_text("v1\n")
        (seed / "launcher.py").write_text((ROOT / "launcher.py").read_text())
        (seed / "requirements.txt").write_text("numpy\n")
        git(seed, "add", "-A")
        git(seed, "commit", "-q", "-m", "v1")
        git(seed, "remote", "add", "origin", str(self.origin))
        git(seed, "push", "-q", "-u", "origin", "main")
        self.A = self.td / "pc clone with spaces"
        git(self.td, "clone", "-q", str(self.origin), str(self.A))
        self.B = self.td / "dev"
        git(self.td, "clone", "-q", str(self.origin), str(self.B))

    def _push_from_B(self, text):
        (self.B / "app.txt").write_text(text + "\n")
        git(self.B, "commit", "-q", "-am", text.strip())
        git(self.B, "push", "-q", "origin", "main")
        return git(self.B, "rev-parse", "HEAD")

    def _fake(self):
        calls = []
        def start(commit):
            calls.append(("start", commit))
            return {"commit": commit}
        def stop(h):
            calls.append(("stop", h["commit"]))
        return start, stop, calls

    def test_fast_forward_update_when_clean(self):
        new = self._push_from_B("v2")
        start, stop, calls = self._fake()
        h, (state, msg, commit) = launcher.check_update(self.A, {"commit": "old"}, start, lambda h: True, stop)
        self.assertEqual(state, "updated")
        self.assertEqual(git(self.A, "rev-parse", "HEAD"), new)
        self.assertEqual((self.A / "app.txt").read_text(), "v2\n")

    def test_local_change_blocks_update_and_keeps_work(self):
        new = self._push_from_B("v2")
        (self.A / "app.txt").write_text("my local edit\n")
        start, stop, calls = self._fake()
        h, (state, msg, commit) = launcher.check_update(self.A, {"commit": "old"}, start, lambda h: True, stop)
        self.assertEqual(state, "not updated")
        self.assertEqual((self.A / "app.txt").read_text(), "my local edit\n")
        self.assertNotEqual(git(self.A, "rev-parse", "HEAD"), new)
        self.assertEqual(calls, [])                                  # old server left running

    def test_broken_new_version_rolls_back_and_is_not_retried(self):
        old = git(self.A, "rev-parse", "HEAD")
        new = self._push_from_B("v2 broken")
        start, stop, calls = self._fake()
        h, (state, msg, commit) = launcher.check_update(self.A, {"commit": "old"}, start, lambda h: h["commit"] != new, stop)
        self.assertEqual(state, "rolled back")
        self.assertEqual(git(self.A, "rev-parse", "HEAD"), old)
        self.assertEqual(git(self.A, "rev-parse", "--abbrev-ref", "HEAD"), "main")
        self.assertEqual(commit, new)
        # the same bad commit is skipped on the next check
        h2, (state2, _, _) = launcher.check_update(self.A, h, start, lambda h: True, stop, bad=new)
        self.assertEqual(state2, "up to date")


if __name__ == "__main__":
    unittest.main()
