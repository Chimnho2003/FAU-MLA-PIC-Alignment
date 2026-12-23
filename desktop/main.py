"""PML CPO Aligner desktop app: its own window around the local viewer.

From source:  python -m desktop.main            (needs pywebview: pip install -r requirements-desktop.txt)
Packaged:     PML CPO Aligner.exe               (PyInstaller, see packaging/)
The same program starts the viewer server as a child process ("--serve"), so the window and the
simulation are separate processes. The simulation code stays in src/ and does not know about the window.
"""
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

from . import config, updater

FROZEN = getattr(sys, "frozen", False)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)   # no console window on Windows
REPO_ROOT = Path(__file__).resolve().parents[1]


def bundled_code_dir():
    return Path(sys._MEIPASS) / "code" if FROZEN else REPO_ROOT


def icon_path():
    base = Path(sys._MEIPASS) if FROZEN else REPO_ROOT
    return base / config.ICON_RELATIVE


def data_dir():
    return Path(os.environ.get("APPDATA") or Path.home()) / config.APP_FOLDER


def _ensure_stdio(data):
    """A windowed .exe has no console: send print output to a log file."""
    if sys.stdout is None or sys.stderr is None:
        log = open(Path(data) / "app.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = log


def write_status(data, state, message, commit):
    rt = Path(data) / "runtime"
    rt.mkdir(parents=True, exist_ok=True)
    (rt / "status.json").write_text(json.dumps({
        "state": state, "message": message, "commit": commit,
        "time": time.strftime("%Y-%m-%d %H:%M:%S")}, indent=1), encoding="utf-8")


def migrate_settings(data):
    """Copy the old browser-version settings once, if the new folder has none. Returns the source or None."""
    target = Path(data) / "user.json"
    if target.exists():
        return None
    for legacy in config.LEGACY_USER_FILES:
        src = Path(legacy)
        if src.is_file():
            shutil.copy2(src, target)
            return src
    return None


def serve(argv):
    """Child process: run the viewer server from the code folder argv[0] on port argv[1]."""
    code, port, commit = Path(argv[0]), argv[1], argv[2]
    sys.path.insert(0, str(code / "src"))
    from fau_pic_sim import app
    # settings and status always go to the per-user folder, even if the downloaded app.py is older
    if os.environ.get("FAU_PIC_USER_FILE"):
        app.USER_PATH = Path(os.environ["FAU_PIC_USER_FILE"])
    app.main(["--port", port, "--no-browser", "--commit", commit])


class Server:
    def __init__(self, data):
        self.data = Path(data)
        self.proc = None

    def start(self, code_dir, commit):
        if FROZEN:
            cmd = [sys.executable]
            cwd = self.data
            env = dict(os.environ)
        else:
            cmd = [sys.executable, "-m", "desktop.main"]
            cwd = REPO_ROOT
            env = dict(os.environ, PYTHONPATH=str(REPO_ROOT))
        env["FAU_PIC_USER_FILE"] = str(self.data / "user.json")
        env["FAU_PIC_RUNTIME_DIR"] = str(self.data / "runtime")
        cmd += ["--serve", str(code_dir), str(config.PORT), commit]
        log = open(self.data / "server.log", "a", encoding="utf-8")
        self.proc = subprocess.Popen(cmd, cwd=str(cwd), env=env, stdout=log, stderr=subprocess.STDOUT,
                                     creationflags=NO_WINDOW)

    def healthy(self, wait_s=30):
        url = f"http://127.0.0.1:{config.PORT}/api/version"
        t0 = time.time()
        while time.time() - t0 < wait_s:
            if self.proc is None or self.proc.poll() is not None:
                return False
            try:
                with urllib.request.urlopen(url, timeout=1) as r:
                    return r.status == 200
            except OSError:
                time.sleep(0.5)
        return False

    def stop(self):
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None


def update_step(srv, bundled, data, window):
    """One update check. Keeps the running version if anything fails."""
    kind, value, sha = updater.check(bundled, data, config.EXE_BUILD)
    if kind == "update":
        st = updater.load_state(data)
        srv.stop()
        srv.start(value, sha[:7])
        if srv.healthy():
            st["active"] = value.name
            updater.save_state(data, st)
            write_status(data, "updated", f"running {sha[:7]}", sha[:7])
            if window is not None:
                window.load_url(f"http://127.0.0.1:{config.PORT}/")
        else:
            srv.stop()
            st.setdefault("bad", []).append(sha[:7])
            updater.save_state(data, st)
            code = updater.choose_code(bundled, data, config.EXE_BUILD)
            srv.start(code, updater.commit_name(code))
            write_status(data, "rolled back", f"{sha[:7]} did not start; running {updater.commit_name(code)}",
                         updater.commit_name(code))
    elif kind == "needs_exe":
        write_status(data, "needs new program", value, updater.commit_name(
            updater.choose_code(bundled, data, config.EXE_BUILD)))
    elif kind == "offline":
        write_status(data, "offline", value, None)


def gui():
    import webview   # pywebview: the window uses Edge WebView2 on Windows (built into Windows 10/11)

    data = data_dir()
    data.mkdir(parents=True, exist_ok=True)
    _ensure_stdio(data)
    copied = migrate_settings(data)
    if copied:
        print("Settings copied from", copied)
    bundled = bundled_code_dir()
    code = updater.choose_code(bundled, data, config.EXE_BUILD)
    commit = updater.commit_name(code)
    srv = Server(data)
    srv.start(code, commit)
    url = f"http://127.0.0.1:{config.PORT}/"
    if srv.healthy():
        window = webview.create_window(config.APP_NAME, url=url, width=1400, height=900, min_size=(1000, 650))
    else:
        window = webview.create_window(
            config.APP_NAME,
            html=f"<h2>The viewer did not start.</h2><p>See {data / 'server.log'}</p>",
            width=900, height=400)
    stop = threading.Event()

    def background():
        every = int(os.environ.get("FAU_PIC_CHECK_SECONDS") or config.CHECK_SECONDS)   # tests shorten it
        while not stop.wait(every):
            try:
                update_step(srv, bundled, data, window)
            except Exception as e:   # never let an update check close the app
                print("update check failed:", e)

    try:
        webview.start(background, icon=str(icon_path()))
    finally:
        stop.set()
        srv.stop()


def run(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "--serve":
        serve(argv[1:])
    else:
        gui()


if __name__ == "__main__":
    run()
