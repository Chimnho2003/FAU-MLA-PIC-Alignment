"""PML CPO desktop app: its own window around the local viewer.

From source:  python -m desktop.main            (needs pywebview: pip install -r requirements-desktop.txt)
Packaged:     PML CPO.exe               (PyInstaller, see packaging/)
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


def build_id():
    """Build number of this program, written by the Windows build (0 when run from source)."""
    base = Path(sys._MEIPASS) if FROZEN else REPO_ROOT
    try:
        return int((base / "build_id.txt").read_text(encoding="ascii").strip())
    except (OSError, ValueError):
        return 0


def data_dir():
    return Path(os.environ.get("APPDATA") or Path.home()) / config.APP_FOLDER


def _ensure_stdio(data):
    """The packaged program has no console: print goes to app.log (this session and the one before)."""
    if FROZEN or sys.stdout is None:
        log = Path(data) / "app.log"
        if log.exists():
            log.replace(log.with_name("app.previous.log"))
        sys.stdout = sys.stderr = open(log, "w", encoding="utf-8", buffering=1)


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


def _wait_for_exit(pid):
    """Block until process `pid` has ended."""
    if sys.platform == "win32":
        import ctypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenProcess.restype = ctypes.c_void_p
        k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        handle = k.OpenProcess(0x00100000, False, pid)   # SYNCHRONIZE
        if handle:
            k.WaitForSingleObject(handle, 0xFFFFFFFF)
    else:
        while os.getppid() == pid:
            time.sleep(1)


def _exit_with_parent(pid):
    _wait_for_exit(pid)
    os._exit(0)


def serve(argv):
    """Child process: run the viewer server from the code folder argv[0] on port argv[1].
    argv[3] is the window's process: if it ends (also by a crash), the server ends too."""
    code, port, commit = Path(argv[0]), argv[1], argv[2]
    threading.Thread(target=_exit_with_parent, args=(int(argv[3]),), daemon=True).start()
    sys.path.insert(0, str(code / "src"))
    from fau_pic_sim import app
    # settings and status always go to the per-user folder, even if the downloaded app.py is older
    if os.environ.get("FAU_PIC_USER_FILE"):
        app.USER_PATH = Path(os.environ["FAU_PIC_USER_FILE"])
    app.main(["--port", port, "--no-browser", "--commit", commit])


def pick_port(first=config.PORT, tries=20):
    """First free port from `first` on. Another program (e.g. the old browser launcher) may hold 8765."""
    import socket
    for port in range(first, first + tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise OSError(f"no free port from {first} to {first + tries - 1}")


class Server:
    def __init__(self, data, port):
        self.data = Path(data)
        self.port = port
        self.proc = None
        self.expected = None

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
        cmd += ["--serve", str(code_dir), str(self.port), commit, str(os.getpid())]
        self.expected = commit
        log = open(self.data / "server.log", "a", encoding="utf-8")
        self.proc = subprocess.Popen(cmd, cwd=str(cwd), env=env, stdout=log, stderr=subprocess.STDOUT,
                                     creationflags=NO_WINDOW)

    def healthy(self, wait_s=90):
        """True only if OUR child answers with the commit we started. Another server on the port does not count."""
        url = f"http://127.0.0.1:{self.port}/api/version"
        t0 = time.time()
        while time.time() - t0 < wait_s:
            if self.proc is None or self.proc.poll() is not None:
                return False
            try:
                with urllib.request.urlopen(url, timeout=1) as r:
                    if r.status == 200 and json.loads(r.read().decode("utf-8")).get("running") == self.expected:
                        return True
            except (OSError, ValueError):
                pass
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


def update_step(srv, bundled, data, window, reload=True):
    """One update check. Keeps the running version if anything fails.
    reload=False: the user may have unsaved values on the page, so the page only shows its own "new version" note."""
    kind, value, sha = updater.check(bundled, data, config.EXE_BUILD, build_id())
    if kind == "update":
        st = updater.load_state(data)
        old = updater.choose_code(bundled, data, config.EXE_BUILD, build_id())
        srv.stop()
        srv.start(value, sha[:7])
        if srv.healthy():
            st["previous"] = old.name if old.parent.name == "versions" else None
            st["active"], st["build"] = value.name, build_id()
            updater.save_state(data, st)
            updater.cleanup(data)
            write_status(data, "updated", f"running {updater.version_name(value)}", sha[:7])
            if reload:
                # not load_url: WebView2 ignores the address it already shows, so the old page would stay
                window.run_js("location.reload()")
        else:
            srv.stop()
            st.setdefault("bad", []).append(sha[:7])
            updater.save_state(data, st)
            code = updater.choose_code(bundled, data, config.EXE_BUILD, build_id())
            srv.start(code, updater.commit_name(code))
            write_status(data, "rolled back",
                         f"{updater.version_name(value)} did not start; running {updater.version_name(code)}",
                         updater.commit_name(code))
            if not srv.healthy() and window is not None:
                window.load_html(f"<h2>The viewer did not start.</h2><p>See {data / 'server.log'}</p>")
    elif kind == "held":
        write_status(data, "waiting for tests", value, sha[:7])
    elif kind == "needs_exe":
        write_status(data, "needs new program", value, updater.commit_name(
            updater.choose_code(bundled, data, config.EXE_BUILD, build_id())))
    elif kind == "offline":
        write_status(data, "offline", value, None)
    else:
        write_status(data, "up to date", "", sha[:7])


def use_windows_certificates():
    """Windows fetches many root certificates only when they are first needed. Python reads just those already
    there, so GitHub can fail with CERTIFICATE_VERIFY_FAILED on a PC whose browser works.
    truststore lets Windows itself verify the certificate. This also covers company certificates."""
    try:
        import truststore
        truststore.inject_into_ssl()
    except ImportError:
        pass


BANNER_JS = """(function (text) {
  if (document.getElementById('pml-update')) return true;
  var d = document.createElement('div');
  d.id = 'pml-update';
  d.style.cssText = 'position:fixed;bottom:48px;left:50%;transform:translateX(-50%);z-index:99999;' +
    'background:#0f766e;color:#fff;padding:10px 14px;border-radius:8px;box-shadow:0 4px 16px rgba(0,0,0,.35);' +
    'font:14px "Segoe UI",sans-serif;display:flex;gap:14px;align-items:center';
  var t = document.createElement('span');
  t.textContent = text;
  var b = document.createElement('button');
  b.textContent = 'Update now';
  b.style.cssText = 'padding:5px 14px;cursor:pointer;background:#fff;color:#0f766e;border:0;border-radius:6px;' +
    'font:600 14px "Segoe UI",sans-serif';
  b.onclick = function () { window.pywebview.api.install_update(); };
  d.appendChild(t); d.appendChild(b);
  document.body.appendChild(d);
  return true;
})(__TEXT__);"""


def banner_js(version):
    what = f"PML CPO {version}" if version else "A new PML CPO program"
    return BANNER_JS.replace("__TEXT__", json.dumps(f"{what} is ready to install."))


class Api:
    """Called from the page's Update button."""

    def __init__(self, state):
        self._state = state   # underscore: pywebview must not expose it to the page

    def install_update(self):
        if self._state["pending"] is None:
            return False
        self._state["install"] = True
        threading.Thread(target=self._state["window"].destroy, daemon=True).start()
        return True


def gui():
    use_windows_certificates()
    data = data_dir()
    data.mkdir(parents=True, exist_ok=True)
    _ensure_stdio(data)
    import webview   # the window: Edge WebView2 on Windows 10/11. Imported after app.log is open, so it logs there

    if os.environ.get("FAU_PIC_DEBUG_PORT"):   # tests only: lets the Windows check drive the real window
        webview.settings["REMOTE_DEBUGGING_PORT"] = int(os.environ["FAU_PIC_DEBUG_PORT"])
    copied = migrate_settings(data)
    if copied:
        print("Settings copied from", copied)
    bundled = bundled_code_dir()
    updater.settle(data, build_id(), bundled)
    code = updater.choose_code(bundled, data, config.EXE_BUILD, build_id())
    commit = updater.commit_name(code)
    # replace the last session's status, or the top bar shows an old error until the first check is done
    write_status(data, "checking for updates", "", commit)
    srv = Server(data, pick_port())
    print("Viewer port", srv.port)
    srv.start(code, commit)
    url = f"http://127.0.0.1:{srv.port}/"
    state = {"window": None, "pending": None, "install": False, "shown": False}
    if srv.healthy():
        updater.cleanup(data)
        window = webview.create_window(config.APP_NAME, url=url, width=1400, height=900, min_size=(1000, 650),
                                       js_api=Api(state))
    else:
        window = webview.create_window(
            config.APP_NAME,
            html=f"<h2>The viewer did not start.</h2><p>See {data / 'server.log'}</p>",
            width=900, height=400)
    state["window"] = window
    stop = threading.Event()

    def show_banner():
        try:
            state["shown"] = window.evaluate_js(banner_js(state["pending"][3])) is True
        except Exception as e:
            print("update notice not shown yet:", e)

    def banner_loop():
        """Offer the new program until the page really shows it. A code update can reload the page at the same
        moment, and a script sent during a reload is lost or never answers, so each try has its own thread."""
        while not stop.wait(3):
            if state["pending"] is not None and not state["shown"]:
                threading.Thread(target=show_banner, daemon=True).start()

    def page_loaded():
        state["shown"] = False

    window.events.loaded += page_loaded
    threading.Thread(target=banner_loop, daemon=True).start()

    def background():
        every = int(os.environ.get("FAU_PIC_CHECK_SECONDS") or config.CHECK_SECONDS)   # tests shorten it
        first = True
        delay = 5   # first check soon after start, so a fresh install gets the latest code at once
        while not stop.wait(delay):
            delay = every
            try:
                update_step(srv, bundled, data, window, reload=first)
            except Exception as e:   # never let an update check close the app
                print("update check failed:", e)
            first = False
            try:
                if FROZEN and state["pending"] is None:
                    got = updater.installer_offer(build_id(), data)
                    if got is not None:
                        state["pending"] = got
            except Exception as e:
                print("program update check failed:", e)
            if state["pending"] is not None:
                write_status(data, "program update ready", f"{state['pending'][3] or 'new program'}: click Update now", None)

    try:
        webview.start(background, icon=str(icon_path()))
    finally:
        stop.set()
        srv.stop()
        if state["install"] and state["pending"] is not None:
            run_setup(*state["pending"])


def run_setup(setup, build, sha256, version=""):
    """The window has closed: replace the program. Same folder as before; the Setup starts the app again."""
    if updater.file_sha256(setup) != sha256:
        print("Setup file changed after the download; not running it")
        return
    print("installing program build", build, version)
    subprocess.Popen([str(setup), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/relaunch=1"],
                     creationflags=NO_WINDOW)


def run(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "--serve":
        serve(argv[1:])
    else:
        gui()


if __name__ == "__main__":
    run()
