"""Windows runner check of the installed program, in its real window (not a separate browser).

  python packaging/windows_check.py <Setup.exe> <build.json> <expected bundled commit> <out_dir>

1 install      silent, into a folder like CD's (spaces, dots, a note of the user inside)
2 offline      firewall blocks the program: bundled code runs, gap label does not change on zoom
3 certificate  GitHub's root certificate removed from the Windows store: the code update still works
4 powershell   the fallback download works; a saved setting and the update survive a restart
5 program      an older program finds a newer Setup, "Update now" is clicked, Setup replaces it and restarts it

The window is driven through WebView2's debugging port. Needs: pip install playwright (no browser download).
"""
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

EXE = "PML CPO.exe"
PORT = 8765
CDP = 9333
OLD_REF = "9a588ad4d0260bdd27cf2a72cc9570c9e1066a1b"   # older commit of the update branch: forces a download
INSTALL = Path(r"D:\check\0. Google Drive Local\4. Obsidian\CPO\Software\FAU-MLA-PIC-Alignment")


def ps(script):
    r = subprocess.run(["pwsh", "-NoProfile", "-Command", script], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr or r.stdout)
    return r.stdout.strip()


def api(path, body=None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", data=data), timeout=10) as r:
        return json.loads(r.read().decode("utf-8"))


def wait(what, fn, seconds):
    t0 = time.time()
    while time.time() - t0 < seconds:
        try:
            v = fn()
            if v:
                return v
        except (OSError, ValueError, KeyError):
            pass
        time.sleep(1)
    raise AssertionError(f"timeout after {seconds} s: {what}")


def kill_all():
    subprocess.run(["taskkill", "/IM", EXE, "/F", "/T"], capture_output=True)

    def gone():
        try:
            api("/api/version")
            return False
        except OSError:
            return True
    wait("server gone after the program is closed", gone, 20)


class App:
    def __init__(self, appdata, **env):
        self.base = Path(appdata) / "PML CPO"
        full = dict(os.environ, APPDATA=str(appdata), FAU_PIC_CHECK_SECONDS="20", FAU_PIC_UPDATE_REF=OLD_REF,
                    WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=f"--remote-debugging-port={CDP}", **env)
        self.proc = subprocess.Popen([str(INSTALL / EXE)], env=full)

    def running(self):
        return wait("viewer server", lambda: api("/api/version")["running"], 120)

    def status(self, state, seconds=150):
        f = self.base / "runtime" / "status.json"

        def look():
            s = json.loads(f.read_text(encoding="utf-8"))
            return s if s["state"] == state else None
        return wait(f"status '{state}'", look, seconds)


def page_do(fn):
    """Run fn(page) on the page inside the program's window."""
    from playwright.sync_api import sync_playwright
    wait("window debugging port", lambda: urllib.request.urlopen(f"http://127.0.0.1:{CDP}/json/version", timeout=2), 60)
    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp(f"http://127.0.0.1:{CDP}")
        page = b.contexts[0].pages[0]
        page.wait_for_selector("#stage canvas", timeout=60000)
        time.sleep(3)
        return fn(page)


def desktop_shot(path):
    ps(f"""Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
$bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
[System.Drawing.Graphics]::FromImage($bmp).CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
$bmp.Save('{path}')""")


def titles():
    return ps("Get-Process | Where-Object MainWindowTitle | ForEach-Object MainWindowTitle").splitlines()


def zoom_labels(page):
    def label():
        return page.evaluate("[...document.querySelectorAll('#legend .note')].map(n => n.textContent)"
                             ".filter(t => /layer gap/.test(t)).join('|')")
    box = page.locator("#stage canvas").bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    before = label()
    image0 = page.locator("#stage canvas").screenshot()
    for _ in range(5):
        page.mouse.wheel(0, -300)
    time.sleep(1)
    changed = page.locator("#stage canvas").screenshot() != image0
    return {"before": before, "after": label(), "picture_changed": changed}


def main(argv):
    setup, manifest, commit, out = Path(argv[1]).resolve(), json.loads(Path(argv[2]).read_text()), argv[3], Path(argv[4]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    r = {"bundled_commit": commit[:7], "build": manifest["build"]}
    new_appdata = lambda: Path(tempfile.mkdtemp())
    app = None
    try:
        # 1 install
        INSTALL.mkdir(parents=True)
        (INSTALL / "my note.md").write_text("keep me")
        subprocess.run([str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/DIR={INSTALL}"], check=True)
        assert (INSTALL / EXE).is_file(), "program not in the chosen folder"
        r["1_install"] = "ok"

        # 2 offline
        ps(f"New-NetFirewallRule -DisplayName pmlcheck -Direction Outbound -Program '{INSTALL / EXE}' -Action Block | Out-Null;"
           "Set-NetFirewallProfile -All -Enabled True")
        app = App(new_appdata())
        assert app.running() == commit[:7], f"bundled code is {app.running()}, expected {commit[:7]}"
        off = app.status("offline")
        z = page_do(zoom_labels)
        r["window_titles"] = [t for t in titles() if "PML" in t]
        desktop_shot(out / "window_offline.png")
        r["2_offline"] = {"message": off["message"], "zoom": z}
        assert z["before"] == z["after"] and "True scale" in z["before"] and z["picture_changed"], z
        assert "PML CPO" in r["window_titles"], r["window_titles"]
        kill_all()
        ps("Remove-NetFirewallRule -DisplayName pmlcheck")

        # 3 missing root certificate
        r["3_certificate"] = {"chain": ps("""$c = New-Object Net.Sockets.TcpClient('api.github.com', 443)
$s = New-Object Net.Security.SslStream($c.GetStream()); $s.AuthenticateAsClient('api.github.com')
$ch = New-Object Security.Cryptography.X509Certificates.X509Chain; $ch.ChainPolicy.RevocationMode = 'NoCheck'
[void]$ch.Build((New-Object Security.Cryptography.X509Certificates.X509Certificate2($s.RemoteCertificate)))
$ch.ChainElements | ForEach-Object { $_.Certificate.Subject }
$root = $ch.ChainElements[$ch.ChainElements.Count - 1].Certificate.Thumbprint
foreach ($st in 'Root', 'AuthRoot') { Remove-Item "Cert:\\LocalMachine\\$st\\$root" -ErrorAction SilentlyContinue }""").splitlines()}
        plain = subprocess.run([sys.executable, "-c", "import urllib.request as u; u.urlopen('https://api.github.com/', timeout=20)"],
                               capture_output=True, text=True)
        r["3_certificate"]["plain_python"] = "works" if plain.returncode == 0 else plain.stderr.strip().splitlines()[-1]
        app = App(new_appdata())
        app.status("updated")
        assert app.running() == OLD_REF[:7]
        r["3_certificate"]["program"] = "updated"
        kill_all()

        # 4 PowerShell download, settings and update after a restart
        appdata = new_appdata()
        app = App(appdata, FAU_PIC_FORCE_POWERSHELL="1")
        app.status("updated")
        params = api("/api/params")
        params.pop("_source", None)
        api("/api/save", dict(params, desktop_test="kept"))
        assert (app.base / "user.json").is_file(), "settings not in the user's folder"
        kill_all()
        app = App(appdata)
        assert app.running() == OLD_REF[:7], "update lost after a restart"
        assert api("/api/params").get("desktop_test") == "kept", "setting lost after a restart"
        r["4_powershell_and_restart"] = "ok"
        kill_all()

        # 5 program update by a click
        class Release(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                name = self.path.strip("/")
                url = f"http://127.0.0.1:{self.server.server_port}/"
                body = {"release": lambda: json.dumps({"assets": [
                            {"name": n, "browser_download_url": url + n} for n in ("build.json", setup.name)]}).encode(),
                        "build.json": lambda: json.dumps(manifest).encode(),
                        setup.name: setup.read_bytes}[name]()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Release)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        id_file = next(INSTALL.rglob("build_id.txt"))
        id_file.write_text("0")      # pretend this program is an older build
        app = App(appdata, FAU_PIC_RELEASE_API=f"http://127.0.0.1:{srv.server_port}/release")
        app.running()
        wait("the Setup is offered", lambda: (app.base / "updates" / setup.name).exists(), 120)

        def click(page):
            page.wait_for_selector("#pml-update button", timeout=60000)
            desktop_shot(out / "window_update_button.png")
            page.click("#pml-update button")
        try:
            page_do(click)
        except Exception as e:      # the window closes under the click; the checks below decide
            print("click:", type(e).__name__, str(e)[:200])
        app.proc.wait(60)
        wait("the Setup replaces the program", lambda: id_file.read_text().strip() == str(manifest["build"]), 180)
        assert app.running() == commit[:7], "restarted program should run its own newer code"
        assert api("/api/params").get("desktop_test") == "kept", "setting lost in the program update"
        assert (INSTALL / "my note.md").read_text() == "keep me", "the user's file in the folder is gone"
        time.sleep(5)
        desktop_shot(out / "window_after_update.png")
        r["5_program_update"] = "ok"
        r["ok"] = True
    except BaseException as e:
        r["ok"], r["error"] = False, f"{type(e).__name__}: {e}"
        desktop_shot(out / "window_failure.png")
        for name in ("app.log", "server.log", "runtime/status.json"):
            f = app.base / name if app else None
            if f and f.exists():
                print(f"--- {name}\n{f.read_text(encoding='utf-8', errors='replace')[-3000:]}")
    finally:
        subprocess.run(["taskkill", "/IM", EXE, "/F", "/T"], capture_output=True)
        (out / "result.json").write_text(json.dumps(r, indent=1), encoding="utf-8")
        print(json.dumps(r, indent=1))
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
