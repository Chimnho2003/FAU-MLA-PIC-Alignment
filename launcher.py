#!/usr/bin/env python3
"""Start the FAU/MLA/PIC viewer and keep it up to date from GitHub (this branch).

Standard library only. Never resets, force-pushes or deletes local work:
- pulls with fast-forward only, and only when no tracked file has local changes;
- installs requirements.txt when it changed;
- if the new version does not start, moves the branch back and serves the last working one.
Server binds to 127.0.0.1 only.
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PORT = 8765
CHECK_S = 60
RUN = ROOT / "runtime"
STATUS = RUN / "status.json"
REQ = ROOT / "requirements.txt"
# no console window for git, pip and the server when started by the desktop shortcut (Windows only)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def git(root, *args):
    return subprocess.run(["git", *args], cwd=str(root), capture_output=True, text=True, creationflags=NO_WINDOW)


def head(root):
    r = git(root, "rev-parse", "HEAD")
    return r.stdout.strip() if r.returncode == 0 else None


def current_branch(root):
    return git(root, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()


def clean_tracked(root):
    return git(root, "status", "--porcelain", "--untracked-files=no").stdout.strip() == ""


def fetch(root, br):
    r = git(root, "fetch", "--quiet", "origin", br)
    if r.returncode != 0:
        return False, (r.stderr.strip().splitlines() or ["no detail"])[-1]
    return True, ""


def remote_sha(root, br):
    r = git(root, "rev-parse", f"origin/{br}")
    return r.stdout.strip() if r.returncode == 0 else None


def is_ancestor(root, a, b):
    return git(root, "merge-base", "--is-ancestor", a, b).returncode == 0


def changed(root, a, b, path):
    return git(root, "diff", "--name-only", a, b, "--", path).stdout.strip() != ""


def rollback(root, br, old):
    """Move the branch back to `old`. Non-destructive: the new commit stays on GitHub; local changes are kept."""
    git(root, "update-ref", f"refs/heads/{br}", old)
    git(root, "reset", "--keep", old)


def pip_install(root):
    r = subprocess.run([sys.executable, "-m", "pip", "install", "-r", str(REQ)], cwd=str(root), creationflags=NO_WINDOW)
    return r.returncode == 0


def write_status(state, message, commit):
    RUN.mkdir(exist_ok=True)
    STATUS.write_text(json.dumps({"state": state, "message": message, "commit": commit,
                                  "time": time.strftime("%Y-%m-%d %H:%M:%S")}, indent=1), encoding="utf-8")


def check_update(root, handle, start, healthy, stop, bad=None):
    """One update check. start(commit) -> handle; healthy(handle) -> bool; stop(handle).
    Returns (handle, (state, message, new_commit_or_None))."""
    br = current_branch(root)
    ok, err = fetch(root, br)
    if not ok:
        return handle, ("offline", f"could not reach GitHub ({err}); running the current version", None)
    old, new = head(root), remote_sha(root, br)
    if new is None or old == new or new == bad:
        return handle, ("up to date", "", None)
    if not clean_tracked(root):
        return handle, ("not updated", "local changes to tracked files; pull by hand with git pull --ff-only", None)
    if not is_ancestor(root, old, new):
        return handle, ("not updated", "local commits differ from GitHub; not replacing them", None)
    req_changed = changed(root, old, new, "requirements.txt")
    if git(root, "merge", "--ff-only", f"origin/{br}").returncode != 0:
        return handle, ("not updated", "fast-forward pull failed; running the current version", None)
    if req_changed and not pip_install(root):
        rollback(root, br, old)
        return handle, ("rolled back", f"requirements install failed for {new[:7]}; running {old[:7]}", new)
    stop(handle)
    h2 = start(new)
    if healthy(h2):
        return h2, ("updated", f"running {new[:7]}", new)
    stop(h2)
    rollback(root, br, old)
    return start(old), ("rolled back", f"{new[:7]} did not start; running {old[:7]}", new)


class Server:
    def __init__(self, root):
        self.root = root

    def start(self, commit):
        env = dict(os.environ, PYTHONPATH=str(self.root / "src"))
        return subprocess.Popen([sys.executable, "-m", "fau_pic_sim.app", "--port", str(PORT),
                                 "--no-browser", "--commit", commit or "unknown"],
                                cwd=str(self.root), env=env, creationflags=NO_WINDOW)

    def healthy(self, proc, wait_s=20):
        url = f"http://127.0.0.1:{PORT}/api/version"
        t0 = time.time()
        while time.time() - t0 < wait_s:
            if proc.poll() is not None:
                return False
            try:
                with urllib.request.urlopen(url, timeout=1) as r:
                    return r.status == 200
            except OSError:
                time.sleep(0.5)
        return False

    def stop(self, proc):
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(5)
            except subprocess.TimeoutExpired:
                proc.kill()


EDGE_PATHS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]


def find_browser():
    """Edge or Chrome, used only as a chromeless app window (no tabs, no address bar)."""
    for name in ("msedge", "chrome"):
        found = shutil.which(name)
        if found:
            return found
    for p in EDGE_PATHS:
        if os.path.exists(p):
            return p
    return None


def open_app_window(url):
    """Open the viewer in its own window. Returns the browser process, or None if no browser was found."""
    exe = find_browser()
    if exe is None:
        return None
    profile = RUN / "app-profile"   # own profile, so the window is a separate process we can wait on
    return subprocess.Popen([exe, f"--app={url}", f"--user-data-dir={profile}", "--no-first-run",
                             "--window-size=1400,900"])


def prereq_problems():
    problems = []
    if sys.version_info < (3, 9):
        problems.append("Python 3.9 or newer is needed. Install it from python.org and tick Add to PATH.")
    if shutil.which("git") is None:
        problems.append("git is missing. Install Git for Windows from git-scm.com, then open a new window.")
    for mod in ("numpy", "scipy", "PIL"):
        if importlib.util.find_spec(mod) is None:
            name = "pillow" if mod == "PIL" else mod
            problems.append(f"{name} is missing. In this folder run: python -m pip install -r requirements.txt")
    return problems


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    window = "--window" in argv
    problems = prereq_problems()
    if problems:
        for pr in problems:
            print("PROBLEM:", pr)
        input("Fix the problem above, then press Enter to close.")
        return 1
    srv = Server(ROOT)
    commit = head(ROOT)
    write_status("starting", "", commit)
    handle = srv.start(commit)
    if srv.healthy(handle):
        write_status("running", "", commit)
        win = open_app_window(f"http://127.0.0.1:{PORT}/") if window else None
        if win is None:
            webbrowser.open(f"http://127.0.0.1:{PORT}/")
        print(f"Serving http://127.0.0.1:{PORT}/ (version {commit[:7]}). Close this window to stop.")
    else:
        print("The app did not start. Check the messages above.")
    bad = None
    try:
        while True:
            for _ in range(CHECK_S):
                time.sleep(1)
                if window and win is not None and win.poll() is not None:
                    raise KeyboardInterrupt    # app window closed: stop the server too
            if handle.poll() is not None:
                print("The server stopped; restarting the current version.")
                handle = srv.start(head(ROOT))
            handle, (state, msg, new) = check_update(ROOT, handle, srv.start, srv.healthy, srv.stop, bad)
            if state == "rolled back":
                bad = new
            write_status(state, msg, head(ROOT))
            if state not in ("up to date", "offline"):
                print(time.strftime("%H:%M:%S"), state, msg)
    except KeyboardInterrupt:
        pass
    finally:
        srv.stop(handle)
    return 0


if __name__ == "__main__":
    sys.exit(main())
