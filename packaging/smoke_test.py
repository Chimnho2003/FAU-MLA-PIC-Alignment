"""Windows runner check of the INSTALLED program.

1. Start it with a short update interval. Wait until it has updated itself from GitHub.
2. Change a setting in the viewer (saved through the app's own API).
3. Stop it, start it again, and check: the setting is kept, the update is still the one running,
   and the viewer draws its canvas.

Usage: python packaging/smoke_test.py "<path to PML CPO.exe>" <out_dir>
Needs: pip install playwright; python -m playwright install chromium
Writes <out_dir>/viewer.png and <out_dir>/result.json. Exit code 1 on failure.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

PORT = 8765
MARKER = "desktop-test-kept"
# an older commit of the update branch: the bundled code differs, so the program must download it.
# The download goes through PowerShell (forced), the path a company certificate would use.
OLD_REF = "9a588ad4d0260bdd27cf2a72cc9570c9e1066a1b"
OLD_SHORT = "9a588ad"


def get_json(path):
    with urllib.request.urlopen(f"http://127.0.0.1:{PORT}{path}", timeout=5) as r:
        return json.loads(r.read().decode("utf-8"))


def post_json(path, body):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def wait_server(seconds=150):
    t0 = time.time()
    while time.time() - t0 < seconds:
        try:
            get_json("/api/version")
            return True
        except OSError:
            time.sleep(1)
    return False


def stop(proc):
    proc.terminate()
    try:
        proc.wait(10)
    except subprocess.TimeoutExpired:
        proc.kill()


def canvas_check(out):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(viewport={"width": 1400, "height": 900}, device_scale_factor=1)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(f"http://127.0.0.1:{PORT}/", wait_until="load")
        page.wait_for_selector("#stage canvas", timeout=60000)
        time.sleep(4)
        ink = page.evaluate("""() => {
            const c = document.querySelector('#stage canvas');
            const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
            let n = 0; for (let i = 3; i < d.length; i += 4) if (d[i] > 0) n++;
            return n;
        }""")
        page.screenshot(path=str(out / "viewer.png"))
        b.close()
    return {"painted_pixels": ink, "page_errors": errors}


def window_check(out):
    """Windows only: window titles of the running program, and a desktop screenshot while it is open."""
    if sys.platform != "win32":
        return None
    ps = r"""
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
$bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
$bmp.Save($env:SHOT_PATH)
Get-Process | Where-Object { $_.MainWindowTitle -ne '' } | ForEach-Object { $_.MainWindowTitle }
"""
    env = dict(os.environ, SHOT_PATH=str(out / "desktop_running.png"))
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, env=env)
    titles = [t.strip() for t in r.stdout.splitlines() if "PML" in t]
    return {"titles": titles, "screenshot": str(out / "desktop_running.png")}


def main(argv):
    exe, out = Path(argv[1]), Path(argv[2])
    out.mkdir(parents=True, exist_ok=True)
    appdata = Path(tempfile.mkdtemp())
    base = appdata / "PML CPO"
    env = dict(os.environ, APPDATA=str(appdata), FAU_PIC_CHECK_SECONDS="20",
               FAU_PIC_UPDATE_REF=OLD_REF, FAU_PIC_FORCE_POWERSHELL="1")
    r = {"exe_found": exe.is_file(), "built_in_commit": None, "update_status": None,
         "running_after_update": None, "setting_saved": False}

    # 1. first run: wait for the self-update from GitHub, then change a setting
    proc = subprocess.Popen([str(exe)], env=env)
    try:
        r["first_start"] = wait_server()
        if r["first_start"]:
            r["built_in_commit"] = get_json("/api/version")["running"]
            t0 = time.time()
            while time.time() - t0 < 300:
                time.sleep(3)
                st_file = base / "runtime" / "status.json"
                if st_file.exists():
                    st = json.loads(st_file.read_text(encoding="utf-8"))
                    if st.get("state") in ("updated", "rolled back", "needs new program", "offline"):
                        r["update_status"] = st
                        break
            r["running_after_update"] = get_json("/api/version")["running"]
            params = get_json("/api/params")
            params.pop("_source", None)
            params["desktop_test"] = MARKER
            post_json("/api/save", params)
            r["setting_saved"] = (base / "user.json").exists()
    finally:
        stop(proc)

    # 2. second run (no more updates): setting kept, same update running, view draws
    proc = subprocess.Popen([str(exe)], env=dict(env, FAU_PIC_CHECK_SECONDS="100000"))
    try:
        r["second_start"] = wait_server()
        if r["second_start"]:
            time.sleep(5)
            r["window"] = window_check(out)
            r["setting_kept"] = get_json("/api/params").get("desktop_test") == MARKER
            r["running_after_restart"] = get_json("/api/version")["running"]
            r["viewer"] = canvas_check(out)
        r["alive"] = proc.poll() is None
    finally:
        stop(proc)

    st = r.get("update_status") or {}
    ok = (r["exe_found"] and r.get("first_start") and r.get("second_start") and r.get("setting_kept")
          and r.get("alive") and r.get("viewer", {}).get("painted_pixels", 0) > 1000
          and not r.get("viewer", {}).get("page_errors")
          and st.get("state") == "updated"
          and r.get("running_after_restart") == r.get("running_after_update")
          and r.get("built_in_commit") not in (None, "built-in")
          and r.get("running_after_update") == OLD_SHORT)
    r["ok"] = bool(ok)
    (out / "result.json").write_text(json.dumps(r, indent=1), encoding="utf-8")
    print(json.dumps(r, indent=1))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
