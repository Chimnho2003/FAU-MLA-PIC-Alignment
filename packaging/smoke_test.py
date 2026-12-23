"""Windows runner check: start the INSTALLED program, check the viewer answers and the 3D (2D canvas) view draws.

Usage (after a silent install):  python packaging/smoke_test.py "<path to PML CPO Aligner.exe>" <out_dir>
Needs playwright (pip install playwright; python -m playwright install chromium) on the runner.
Writes <out_dir>/viewer.png and <out_dir>/result.json. Exit code 1 on any failure.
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


def wait_http(url, seconds):
    t0 = time.time()
    while time.time() - t0 < seconds:
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                return r.status
        except OSError:
            time.sleep(1)
    return None


def main(argv):
    exe, out = Path(argv[1]), Path(argv[2])
    out.mkdir(parents=True, exist_ok=True)
    appdata = Path(tempfile.mkdtemp())
    env = dict(os.environ, APPDATA=str(appdata))
    result = {"exe_found": exe.is_file(), "server": None, "canvas": None, "page_errors": [], "exe_alive": None}
    proc = subprocess.Popen([str(exe)], env=env)
    try:
        result["server"] = wait_http(f"http://127.0.0.1:{PORT}/api/version", 90)
        time.sleep(3)
        result["exe_alive"] = proc.poll() is None
        if result["server"] == 200:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                b = p.chromium.launch()
                page = b.new_page(viewport={"width": 1400, "height": 900}, device_scale_factor=1)
                page.on("pageerror", lambda e: result["page_errors"].append(str(e)))
                page.goto(f"http://127.0.0.1:{PORT}/", wait_until="load")
                page.wait_for_selector("#stage canvas", timeout=30000)
                time.sleep(4)
                box = page.eval_on_selector("#stage canvas", "c => ({w: c.width, h: c.height})")
                ink = page.evaluate("""() => {
                    const c = document.querySelector('#stage canvas');
                    const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
                    let n = 0; for (let i = 3; i < d.length; i += 4) if (d[i] > 0) n++;
                    return n;
                }""")
                result["canvas"] = {"size": box, "painted_pixels": ink}
                page.screenshot(path=str(out / "viewer.png"))
                b.close()
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
    ok = (result["exe_found"] and result["server"] == 200 and result["exe_alive"]
          and result["canvas"] and result["canvas"]["painted_pixels"] > 1000 and not result["page_errors"])
    result["ok"] = bool(ok)
    (out / "result.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps(result, indent=1))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
