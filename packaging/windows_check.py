"""Windows runner check of the installed program, in its real window (not a separate browser).

  python packaging/windows_check.py <Setup.exe> <build.json> <expected bundled commit> <out_dir>

1 install      silent, into a folder like CD's (spaces, dots, a note of the user inside)
2 offline      firewall blocks the program: bundled code runs, the view draws and reacts, sizes do not change on zoom
3 certificate  GitHub's root certificate not yet in the Windows store (Windows fetches it on demand, Python
               alone fails, as on CD's PC): the code update still works
4 powershell   the fallback download works; a saved setting and the update survive a restart
5 self-update  the window opens with FROM_REF, then updates itself to the newest code: the old server is
               replaced and the page works with the new one
6 program      an older program finds a newer Setup, "Update now" is clicked, Setup replaces it and restarts it

The window is driven through WebView2's debugging port. Needs: pip install websocket-client
"""
import http.server
import json
import os
import shutil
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
FROM_REF = "1e6cd40"        # the version before the newest one that was tested: self-update starts here
UPGRADE = Path(r"D:\upgrade\0. Google Drive Local\4. Obsidian\CPO\Software\FAU-MLA-PIC-Alignment")
# the version folders on the user's PC when the cleanup arrived, v1.1 to v1.9 without v1.3
OLD_SET = ["edd4d6a", "b408e2b", "a36d841", "a63c195", "95faa16", "8420f9c", "e6da41a", "eb55280"]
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
    def __init__(self, appdata, folder=None, **env):
        self.base = Path(appdata) / "PML CPO"
        full = dict(os.environ, APPDATA=str(appdata), FAU_PIC_CHECK_SECONDS="20", FAU_PIC_UPDATE_REF=OLD_REF,
                    FAU_PIC_DEBUG_PORT=str(CDP))
        full.update(env)
        self.proc = subprocess.Popen([str((folder or INSTALL) / EXE)], env=full)

    def running(self):
        return wait("viewer server", lambda: api("/api/version")["running"], 120)

    def status(self, state, seconds=150):
        f = self.base / "runtime" / "status.json"

        def look():
            s = json.loads(f.read_text(encoding="utf-8"))
            return s if s["state"] == state else None
        return wait(f"status '{state}'", look, seconds)


class Page:
    """The page inside the program's window, over the DevTools protocol."""

    def __init__(self):
        import websocket

        def target():
            with urllib.request.urlopen(f"http://127.0.0.1:{CDP}/json/list", timeout=5) as r:
                self.targets = json.loads(r.read().decode("utf-8"))
            return next((t for t in self.targets if t["type"] == "page" and f":{PORT}" in t["url"]), None)
        self.targets = None
        try:
            url = wait("the viewer page in the window", target, 60)["webSocketDebuggerUrl"]
        except AssertionError as e:
            raise AssertionError(f"{e}; targets: {self.targets}") from None
        self.ws = websocket.create_connection(url, timeout=30, suppress_origin=True)
        self.n = 0
        self.events = []

    def call(self, method, **params):
        self.n += 1
        self.ws.send(json.dumps({"id": self.n, "method": method, "params": params}))
        while True:
            m = json.loads(self.ws.recv())
            if "method" in m:
                self.events.append(m)
            if m.get("id") == self.n:
                if "error" in m:
                    raise RuntimeError(m["error"])
                return m["result"]

    def js(self, expression):
        r = self.call("Runtime.evaluate", expression=expression, returnByValue=True)
        if "exceptionDetails" in r:
            raise RuntimeError(r["exceptionDetails"])
        return r["result"].get("value")

    def errors(self):
        """Script errors and failed requests of the page, also those from before we attached."""
        self.call("Runtime.enable")
        self.call("Log.enable")
        self.js("1")
        out = []
        for m in self.events:
            a = m.get("params", {})
            if m["method"] == "Runtime.exceptionThrown":
                out.append(a["exceptionDetails"].get("exception", {}).get("description") or a["exceptionDetails"]["text"])
            elif m["method"] == "Runtime.consoleAPICalled" and a["type"] == "error":
                out.append(" ".join(str(x.get("value", x.get("description"))) for x in a["args"]))
            elif m["method"] == "Log.entryAdded" and a["entry"]["level"] == "error" and "favicon" not in a["entry"].get("url", ""):
                out.append(a["entry"]["text"] + " " + a["entry"].get("url", ""))
        return out

    def click_at(self, xy):
        self.mouse("mouseMoved", xy)
        self.mouse("mousePressed", xy, button="left", buttons=1, clickCount=1)
        self.mouse("mouseReleased", xy, button="left", clickCount=1)

    def centre(self, selector):
        return self.js(f"(() => {{ const e = document.querySelector('{selector}'); if (!e) return null;"
                       "const b = e.getBoundingClientRect(); return [b.x + b.width / 2, b.y + b.height / 2]; })()")

    def mouse(self, kind, xy, **more):
        self.call("Input.dispatchMouseEvent", type=kind, x=xy[0], y=xy[1], **more)

    def click(self, selector):
        xy = self.centre(selector)
        self.mouse("mouseMoved", xy)
        self.mouse("mousePressed", xy, button="left", clickCount=1)
        self.mouse("mouseReleased", xy, button="left", clickCount=1)


def desktop_shot(path):
    ps(f"""Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
$bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
[System.Drawing.Graphics]::FromImage($bmp).CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
$bmp.Save('{path}')""")


def titles():
    return ps("Get-Process | Where-Object MainWindowTitle | ForEach-Object MainWindowTitle").splitlines()


VIEW = "#stage canvas:last-of-type"


def view_check(page):
    """Zoom and orbit in the 3D view with real mouse input. Text about sizes must not change with the zoom,
    the picture must, and each input must be drawn quickly."""
    picture = f"document.querySelector('{VIEW}').toDataURL()"
    text = "document.body.innerText.split('\\n').filter(t => /\\bum\\b|mm\\b|scale/i.test(t)).join(' | ')"
    painted = (f"(() => {{ const c = document.querySelector('{VIEW}'); if (!c) return 0; const d = c.getContext('2d')"   # 0: page still loading
               ".getImageData(0, 0, c.width, c.height).data; let n = 0;"
               "for (let i = 3; i < d.length; i += 4) if (d[i]) n++; return n; })()")
    wait("points in the view", lambda: page.js(painted) > 5000, 60)
    time.sleep(2)
    before, image0, xy = page.js(text), page.js(picture), page.centre(VIEW)
    times = []

    def timed(kind, at, **more):
        t0 = time.time()
        page.mouse(kind, at, **more)
        page.js("1")             # answered only after the page has handled the input
        times.append(time.time() - t0)
    for _ in range(5):
        timed("mouseWheel", xy, deltaX=0, deltaY=-300)
    zoomed, after = page.js(picture), page.js(text)
    page.mouse("mousePressed", xy, button="middle", buttons=4, modifiers=8, clickCount=1)
    for k in range(1, 16):
        timed("mouseMoved", (xy[0] + 8 * k, xy[1] + 3 * k), button="middle", buttons=4, modifiers=8)
    page.mouse("mouseReleased", (xy[0] + 120, xy[1] + 45), button="middle", modifiers=8, clickCount=1)
    return {"points_drawn": page.js(painted), "zoom_changes_picture": zoomed != image0,
            "orbit_changes_picture": page.js(picture) != zoomed, "size_text_same": before == after,
            "true_scale": "True scale" in before, "median_ms": round(1000 * sorted(times)[len(times) // 2]),
            "slowest_ms": round(1000 * max(times))}


def arrows_check(page, shot):
    """The +Z arrows at the cores and the move handles, with real mouse input, starting at the home view.
    Positions are read from the page's own drawing lists."""
    box = page.js("(() => { const b = cvEl.getBoundingClientRect(); return [b.x, b.y]; })()")
    at = lambda p: [box[0] + p[0], box[1] + p[1]]                    # canvas -> window
    pose = "JSON.stringify([POSE, CONF])"
    size = "(() => {{ const r = arrows.find(a => a.n === '{}' && a.k === {}); return r ? [Math.hypot(r.b[0]-r.a[0], r.b[1]-r.a[1]), r.hw, (r.a[0]+r.b[0])/2, (r.a[1]+r.b[1])/2] : null; }})()"
    handle = ("(() => {{ const g = gizmoGeom(geom()), S = handleScr(g.c, cvEl.clientWidth, cvEl.clientHeight, true), c = S(g.c),"
              " t = S(vadd(g.c, vmul(axDir('{}'), g.L))); return [c, t, Math.hypot(t[0]-c[0], t[1]-c[1]), !!picked]; }})()")

    def wheel(xy, notches):
        for _ in range(abs(notches)):
            page.mouse("mouseWheel", at(xy), deltaX=0, deltaY=-100 if notches > 0 else 100)
        page.js("1")
    res = {}
    assert not page.js("picked"), "handles shown before any click"
    # click an arrow: handles appear, nothing moves
    before = page.js(pose)
    esc = "window.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape'}))"
    length = "(() => {{ const r = arrows.find(a => a.n === 'fau' && a.k === {}); return Math.hypot(r.b[0]-r.a[0], r.b[1]-r.a[1]); }})()"
    tips = {}
    for k in (0, 7, 15):                             # the very tip of the arrow, in whole window pixels
        tip = page.js(f"(() => {{ const r = arrows.find(a => a.n === 'fau' && a.k === {k}), B = cvEl.getBoundingClientRect();"
                      " return [Math.round(B.x + r.b[0]) - B.x, Math.round(B.y + r.b[1]) - B.y]; })()")
        px = round(page.js(length.format(k)), 1)
        page.click_at(at(tip))
        time.sleep(1)
        tips[f"fau {k + 1}"] = {"arrow_px": px, "picked": page.js("picked ? part + ' ' + (sel[part] + 1) : null")}
        page.js(esc)
    res["tips"] = tips
    assert all(v["picked"] == n and v["arrow_px"] >= 12 for n, v in tips.items()), tips
    assert page.js(pose) == before and not page.js("picked"), tips
    # the "Fibre" list under Move part picks a fibre and shows its handles
    part0 = page.js("part")
    page.js("document.querySelector('[data-part=fau]').click()")
    lst = page.js("(() => { const b = document.getElementById('core-sel'); b.value = '10'; b.dispatchEvent(new Event('change'));"
                  " return {label: document.getElementById('core-label').textContent, choices: b.options.length,"
                  " picked: picked, core: part + ' ' + (sel[part] + 1), handles: !!gizmoGeom(geom())}; })()")
    res["fibre_list"] = lst
    assert lst == {"label": "Fibre", "choices": 16, "picked": True, "core": "fau 11", "handles": True}, lst
    assert page.js(pose) == before, "choosing in the Fibre list moved something"
    page.js(esc)
    hit = page.js("(() => { const W = cvEl.clientWidth, H = cvEl.clientHeight; for (const r of arrows.filter(a => a.n === 'fau')) {"
                  " const B = cvEl.getBoundingClientRect(); for (const t of [0.6, 0.8, 0.4, 1]) {"   # whole window pixels, as a mouse reports them
                  " const x = Math.round(B.x + r.a[0] + t*(r.b[0]-r.a[0])) - B.x, y = Math.round(B.y + r.a[1] + t*(r.b[1]-r.a[1])) - B.y,"
                  " c = underPointer(x, y, W, H).core; if (c && c.n === 'fau') return [x, y, c.n, c.k]; } } return null; })()")
    assert hit, "no clickable FAU arrow at the home view"
    n, k = hit[2], hit[3]
    page.click_at(at(hit[:2]))
    time.sleep(1)
    res["click"] = {"core": f"{n} {k + 1}", "handles_shown": page.js("!!picked && !!gizmoGeom(geom())"),
                    "nothing_moved": page.js(pose) == before}
    assert res["click"]["handles_shown"] and res["click"]["nothing_moved"], res["click"]
    got = page.js("[part, sel[part]]")
    assert got == [n, k], f"clicked {n} core {k + 1} at {hit[:2]}, handles at {got[0]} core {got[1] + 1}"
    shot("handles_home")
    # drag one handle axis at the home view
    home_px = {axis: round(page.js(handle.format(axis))[2], 1) for axis in ("x", "y", "z")}
    zoomed = 0                                       # wheel notches needed until a handle can be grabbed
    while True:
        found_axis = None
        for axis in ("y", "z", "x"):
            c, t, length, _ = page.js(handle.format(axis))
            point = next(([c[0] + f*(t[0]-c[0]), c[1] + f*(t[1]-c[1])] for f in (0.9, 0.8, 1.0, 0.6, 0.45)
                          if page.js(f"(() => {{ const h = underPointer({c[0] + f*(t[0]-c[0])}, {c[1] + f*(t[1]-c[1])},"
                                     " cvEl.clientWidth, cvEl.clientHeight).hit; return h && h.key; })()") == axis), None)
            if point and length >= 12:
                found_axis = axis
                break
        if found_axis:
            axis = found_axis
            break
        assert zoomed < 15, f"no handle axis can be grabbed, even zoomed in; handle lengths at home {home_px}"
        wheel(c, 5)
        time.sleep(1)
        zoomed += 5
    # an axis is about 70 px on screen at the home view (less when it points towards the viewer)
    assert zoomed == 0 and max(home_px.values()) >= 55 and min(home_px.values()) >= 30, (home_px, zoomed)
    ux, uy = (t[0]-c[0]) / length, (t[1]-c[1]) / length
    page.mouse("mouseMoved", at(point))
    page.mouse("mousePressed", at(point), button="left", buttons=1, clickCount=1)
    for i in range(1, 11):
        page.mouse("mouseMoved", at((point[0] + 5*i*ux, point[1] + 5*i*uy)), button="left", buttons=1)
    page.mouse("mouseReleased", at((point[0] + 50*ux, point[1] + 50*uy)), button="left", clickCount=1)
    time.sleep(1)
    moved = page.js(f"POSE['{n}']")
    res["drag"] = {"handle_px_at_home": home_px, "wheel_notches_in_first": zoomed, "axis": axis, "moved_um": moved[axis], "others_zero": all(not v for key, v in moved.items() if key != axis)}
    assert moved[axis] > 0 and res["drag"]["others_zero"], res["drag"]
    shot("handle_dragged")
    page.js("undoMove()")
    assert page.js(pose) == before, "undo did not bring the part back"
    # arrows and handles grow and shrink with the wheel (5 notches = 1.15^5 = 2.01 times)
    a0, h0 = page.js(size.format(n, k)), page.js(handle.format("y"))
    centre = h0[0]
    wheel(centre, 5)
    time.sleep(1)
    a1, h1 = page.js(size.format(n, k)), page.js(handle.format("y"))
    shot("zoomed_in")
    wheel(h1[0], -10)
    time.sleep(1)
    a2, h2 = page.js(size.format(n, k)), page.js(handle.format("y"))
    shot("zoomed_out")
    ratio = lambda a, b: round(a / b, 2)
    wheel(a2 and h2[0], 30)                      # far enough in that the real size is above the minimum again
    time.sleep(1)
    h3 = page.js(handle.format("y"))
    res["zoom"] = {"arrow_len_px_home_in5_out10": [round(a0[0], 1), round(a1[0], 1), round(a2[0], 1)],
                   "arrow_width_px": [round(a0[1], 2), round(a1[1], 2), round(a2[1], 2)],
                   "handle_px_home_in5_out10_in30": [round(h0[2]), round(h1[2]), round(h2[2]), round(h3[2])],
                   "nothing_moved": page.js(pose) == before}
    z = res["zoom"]
    assert (min(a0[0], a1[0], a2[0]) >= 12 and z["nothing_moved"]
            and h2[2] >= 0.8 * h0[2] and h3[2] >= 2 * h0[2]), z     # never below the minimum, grows with a big zoom
    res["errors"] = page.errors()
    assert not res["errors"], res["errors"]
    return res


def start_state(page):
    """What the app opens with: PIC, MLA, the second MLA and FAU, and the two gap fields of the settings."""
    field = lambda form, label: page.js(f"(() => {{ const r = [...document.querySelectorAll('#{form} .row')].find(e => e.textContent.includes('{label}'));"
                                        " const i = r && r.querySelector('input'); return i ? i.value : null; })()")
    return {"pic_on": page.js("$('show-pic').classList.contains('on')"), "mla_on": page.js("$('show-mla').classList.contains('on')"),
            "fau_on": page.js("$('show-fau').classList.contains('on')"), "mla_button_hidden": page.js("$('show-mla').hidden"),
            "drawn": page.js("PARTS(geom()).filter(shownPart).join(' ')"),
            "pair_gap_um": field("form-mla", "Gap between the two MLAs"), "gap_to_second_mla_um": field("form-fau", "Gap to the second MLA")}


START = {"pic_on": True, "mla_on": True, "fau_on": True, "mla_button_hidden": False, "drawn": "pic mla mla2 fau",
         "pair_gap_um": "1000", "gap_to_second_mla_um": "360"}


def mla_check(page, shot):
    """MLA and FAU move on their own (the second MLA with the FAU), and the two settings of the second MLA work."""
    res = {}
    # where one point of each part is drawn, relative to the original position (um)
    shift = lambda: page.js("(() => { draw(); const G = geom(), o = [G.X2, 0, G.zAxis]; return Object.fromEntries(['pic', 'mla', 'mla2', 'fau'].map(n =>"
                            " [n, Math.round(Math.hypot(...(poseFns[n] ? poseFns[n](o) : o).map((v, i) => v - o[i])))])); })()")
    assert shift() == {"pic": 0, "mla": 0, "mla2": 0, "fau": 0}, shift()
    for part, moved in (("mla", ("mla",)), ("fau", ("mla2", "fau"))):
        page.js(f"document.querySelector('[data-part={part}]').click(); (() => {{ const e = $('pose-y'); e.focus(); e.value = '50';"
                " e.dispatchEvent(new Event('input', { bubbles: true })); e.dispatchEvent(new Event('change', { bubbles: true })); e.blur(); })()")
        time.sleep(1)
        res[f"move_{part}"] = shift()
        assert res[f"move_{part}"] == {n: 50 if n in moved else 0 for n in ("pic", "mla", "mla2", "fau")}, res
        shot(f"moved_{part}")
        page.js("$('pose-reset').click()")
        assert shift() == {"pic": 0, "mla": 0, "mla2": 0, "fau": 0}, shift()
    where = lambda: page.js("(() => { const G = geom(); return [Math.round(G.X2), Math.round(G.XF), G.D2]; })()")
    change = lambda label, tag, value: page.js(
        f"(() => {{ const r = [...document.querySelectorAll('#form-mla .row')].find(e => e.textContent.includes(\"{label}\"));"
        f" const i = r.querySelector('{tag}'); i.value = '{value}'; i.dispatchEvent(new Event(i.tagName === 'INPUT' ? 'input' : 'change', {{ bubbles: true }})); }})()")
    a = where()
    change("Gap between the two MLAs", "input", 1500)
    time.sleep(3)
    b = where()
    change("lenses face", "select", 0)
    time.sleep(3)
    c = where()
    res["second_mla_settings"] = {"X2_XF_facing": a, "pair_gap_1500": b, "faces_first_mla": c}
    assert b[0] - a[0] == 500 and b[1] - a[1] == 500 and a[2] == 1 and c[2] == -1 and c[0] != b[0], res
    shot("second_mla_turned")
    assert not page.errors(), page.errors()
    return res


def dhm_check(page, shot):
    """The "DHM images" button, in the installed program (it needs libraries the start page does not)."""
    page.click("#dhm")
    head = lambda: page.js("$('dhmhead').textContent")
    wait("the DHM images", lambda: head().startswith(("DHM images of", "DHM images failed")), 180)
    time.sleep(2)
    res = {"head": head(), "images": page.js("[...$('dhmimgs').querySelectorAll('img')].filter(i => i.naturalWidth > 0).length"),
           "text": page.js("$('dhmtxt').innerText")}
    shot("dhm")
    res["noise_choices"] = page.js("(() => { const s = [...document.querySelectorAll('select')].find(s => [...s.options].some(o => o.value === '0.03'));"
                                   " return s ? [s.value, ...[...s.options].map(o => o.value)] : null; })()")
    assert res["noise_choices"] and res["noise_choices"][0] == "0.05" and "0.03" in res["noise_choices"][1:], res
    assert res["head"].startswith("DHM images of") and res["images"] == 3 and "noise 0.05 rad" in res["text"], res
    page.js("$('dhmbox').hidden = true")
    page.click("#analyse")
    wait("the surface analysis", lambda: page.js("!$('resbox').hidden || /failed/i.test(document.body.innerText)"), 180)
    res["analysis"] = page.js("$('resbox').hidden ? 'failed' : $('results').textContent.slice(0, 120)")
    assert "normal error" in res["analysis"], res
    # the DHM with a microscope lens: much finer pixels, so more memory and time
    page.js("$('resbox').hidden = true; const s = $('dhm-setup'); s.value = '10'; s.dispatchEvent(new Event('change', { bubbles: true }))")
    wait("the lens values", lambda: "0.345" in page.js("$('dhm-optics').textContent"), 30)
    res["lens_hint"] = page.js("$('dhm-optics').textContent.slice(0, 200)")
    assert "pixel 0.345 um" in res["lens_hint"] and "focus depth 8.4 um" in res["lens_hint"], res
    t0 = time.time()
    page.click("#dhm")
    wait("the DHM images with lens", lambda: head().startswith(("DHM images of", "DHM images failed")) and not page.js("$('dhm').disabled"), 400)
    res["lens_dhm"] = {"head": head(), "seconds": round(time.time() - t0),
                       "images": page.js("[...$('dhmimgs').querySelectorAll('img')].filter(i => i.naturalWidth > 0).length"),
                       "text": page.js("$('dhmtxt').innerText")[:600],
                       "server_peak_MB": ps("[int]((Get-Process 'PML CPO' | Measure-Object PeakWorkingSet64 -Maximum).Maximum / 1MB)")}
    shot("dhm_lens")
    assert res["lens_dhm"]["head"].startswith("DHM images of") and res["lens_dhm"]["images"] == 3 and "lens 10x" in res["lens_dhm"]["text"], res
    # the second lens choice
    page.js("const s2 = $('dhm-setup'); s2.value = '20'; s2.dispatchEvent(new Event('change', { bubbles: true }))")
    wait("the 20x values", lambda: page.js("$('dhm-setup').value") == "20" and "0.345" not in page.js("$('dhm-optics').textContent"), 30)
    res["lens20_hint"] = page.js("$('dhm-optics').textContent.slice(0, 200)")
    t0 = time.time()
    page.click("#dhm")
    wait("the DHM images with the 20x lens", lambda: head().startswith(("DHM images of", "DHM images failed")) and not page.js("$('dhm').disabled"), 600)
    res["lens20_dhm"] = {"head": head(), "seconds": round(time.time() - t0),
                         "images": page.js("[...$('dhmimgs').querySelectorAll('img')].filter(i => i.naturalWidth > 0).length"),
                         "text": page.js("$('dhmtxt').innerText")[:600],
                         "server_peak_MB": ps("[int]((Get-Process 'PML CPO' | Measure-Object PeakWorkingSet64 -Maximum).Maximum / 1MB)")}
    shot("dhm_lens20")
    assert res["lens20_dhm"]["head"].startswith("DHM images of") and res["lens20_dhm"]["images"] == 3 and "20x" in res["lens20_dhm"]["text"], res
    # "Find cores" (scipy.ndimage.shift inside the packed program), PIC and FAU, with both lenses and without one
    peak = lambda: ps("[int]((Get-Process 'PML CPO' | Measure-Object PeakWorkingSet64 -Maximum).Maximum / 1MB)")
    for name, value in (("find_10x", "10"), ("find_20x", "20"), ("find_lensless", "lensless")):
        page.js(f"{{ const e = $('dhm-setup'); e.value = '{value}'; e.dispatchEvent(new Event('change', {{ bubbles: true }})); }}")
        time.sleep(1)
        t0 = time.time()
        page.click("#findwg")
        wait("the found cores", lambda: not page.js("$('findwg').disabled") and page.js("$('wghead').textContent").startswith(("PIC:", "Find cores failed")), 900)
        res[name] = {"head": page.js("$('wghead').textContent"), "seconds": round(time.time() - t0),
                     "table_rows": page.js("document.querySelectorAll('#wgbody tr').length"), "server_peak_MB_so_far": peak()}
        shot(name)
        assert res[name]["head"].startswith("PIC:") and "FAU:" in res[name]["head"] and res[name]["table_rows"] > 2, res
    assert res["find_lensless"]["head"] == "PIC: 16 of 16 found, FAU: 16 of 16 found", res
    page.js("$('wgbox').hidden = true")
    page.click("#check-on")
    wait("the alignment check table", lambda: page.js("!!document.querySelector('#check table')"), 30)
    res["alignment_check"] = {"rows": page.js("[...document.querySelectorAll('#check table tr')].slice(1).map(r => [...r.cells].map(c => c.textContent).join(' | '))"),
                              "sources": page.js("document.querySelectorAll('#check details li').length")}
    shot("alignment")
    res["alignment_check"]["title"] = page.js("document.querySelector('#check th').textContent")
    assert res["alignment_check"]["title"] == "MLA to PIC" and res["alignment_check"]["rows"] and res["alignment_check"]["sources"] >= 4, res
    assert not page.errors(), page.errors()
    assert not page.errors(), page.errors()
    assert not page.errors(), page.errors()
    return res


class Release(http.server.BaseHTTPRequestHandler):
    """A release served by this computer, holding the Setup under test."""
    setup_file = manifest = None      # not "setup": the request handler has a method of that name

    def do_GET(self):
        name = self.path.strip("/")
        url = f"http://127.0.0.1:{self.server.server_port}/"
        body = {"release": lambda: json.dumps({"assets": [
                    {"name": n, "browser_download_url": url + n} for n in ("build.json", "PML-CPO-Setup.exe")]}).encode(),
                "build.json": lambda: json.dumps(self.manifest).encode(),
                "PML-CPO-Setup.exe": self.setup_file.read_bytes}[name]()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def serve_release(setup, manifest):
    Release.setup_file, Release.manifest = setup, manifest
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Release)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{srv.server_port}/release"


def install(setup, folder):
    folder.mkdir(parents=True, exist_ok=True)
    subprocess.run([str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/DIR={folder}"], check=True)
    assert (folder / EXE).is_file(), "program not in the chosen folder"


def upgrade_check(published, release, commit, version, build, out, r, apps):
    """From the published program with its pile of old version folders to the program under test, by the
    "Update now" button. Then updates in a row, one cut off halfway, and a start without internet."""
    install(published, UPGRADE)
    appdata = Path(tempfile.mkdtemp())
    data = appdata / "PML CPO"
    vdir = data / "versions"

    def names():
        return sorted(p.name for p in vdir.iterdir() if p.is_dir())

    def start(ref, **env):
        kill_all()
        apps.append(App(appdata, folder=UPGRADE, FAU_PIC_UPDATE_REF=ref, **env))
        apps[-1].running()
        return apps[-1]

    def reaches(ref):
        app = start(ref)
        wait(f"version {ref[:7]} running", lambda: api("/api/version")["running"] == ref[:7], 150)
        wait("the update is saved", lambda: json.loads((data / "runtime" / "status.json").read_text())["commit"]
             in (ref[:7], None), 60)
        time.sleep(5)      # the cleanup follows the save
        return app

    old_build = int(next(UPGRADE.rglob("build_id.txt")).read_text())
    r["from_build"] = old_build
    reaches("eb55280")
    params = api("/api/params")
    params.pop("_source", None)
    api("/api/save", dict(params, upgrade_test="kept"))
    kill_all()
    have = [p for p in vdir.iterdir() if p.is_dir()]
    # the published program names the folder by commit (up to build 27) or by number
    assert len(have) == 1 and have[0].name in ("eb55280", "v1.9"), names()

    def pile_up():
        for name in OLD_SET:
            if not (vdir / name).exists() and not (name == have[0].name or (name == "eb55280" and have[0].name == "v1.9")):
                shutil.copytree(have[0], vdir / name, ignore=shutil.ignore_patterns("commit.txt"))
    outside = [data / "keep.txt", vdir / "my note.txt", vdir / "my folder" / "a.txt", UPGRADE / "my note.md"]
    for f in outside:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("keep me")

    # as on the user's PC: the old program first takes the new code, then offers the new program
    app = start(commit, FAU_PIC_RELEASE_API=release)
    wait("the Setup is offered", lambda: (data / "updates" / "PML-CPO-Setup.exe").exists(), 150)
    page = Page()
    wait("the Update now button", lambda: page.centre("#pml-update button"), 60)
    r["old_program_shows"] = page.js("document.querySelector('header').innerText")
    pile_up()      # after the old program's own cleanup, so the new program finds them all
    r["before"] = names()
    busy = open(vdir / "edd4d6a" / "version_in_use.txt", "w")     # a folder that cannot be deleted right now
    try:
        page.click("#pml-update button")
    except Exception as e:
        print("click:", type(e).__name__, str(e)[:200])
    app.proc.wait(60)
    id_file = next(UPGRADE.rglob("build_id.txt"))
    wait("the Setup replaces the program", lambda: id_file.read_text().strip() == str(build), 180)
    apps[-1].running()
    page = Page()
    wait("the number at the top right", lambda: f"version {version}" in page.js("document.body.innerText"), 90)
    time.sleep(8)
    r["after_upgrade"] = {"top_right": page.js("document.querySelector('header').innerText"), "folders": names()}
    assert commit[:7] not in r["after_upgrade"]["top_right"], "a commit code is still shown"
    assert names() == ["edd4d6a", "my folder", "v1.9"], names()
    assert api("/api/params").get("upgrade_test") == "kept", "setting lost"
    desktop_shot(out / "window_upgraded.png")
    busy.close()
    start(commit)
    time.sleep(8)
    assert names() == ["my folder", "v1.9"], names()
    r["next_start"] = names()

    # updates in a row, going through older versions
    steps = []
    for ref in ("e6da41a", "a36d841"):
        reaches(ref)
        steps.append(names())
    r["updates_in_a_row"] = steps
    assert steps[-1] == ["my folder", "v1.4", "v1.8"], steps

    # the program is stopped while it downloads
    start("a63c195")
    end = time.time() + 60
    while time.time() < end and not any(n.startswith(("tmp", "v1.5")) for n in names()):
        time.sleep(0.02)
    kill_all()
    r["cut_off_left"] = names()
    reaches("a63c195")
    r["after_cut_off"] = names()
    assert r["after_cut_off"] == ["my folder", "v1.4", "v1.5"], r["after_cut_off"]

    # no internet
    kill_all()
    ps(f"New-NetFirewallRule -DisplayName pmlup -Direction Outbound -Program '{UPGRADE / EXE}' -Action Block | Out-Null")
    try:
        app = start(commit)
        app.status("offline")
        time.sleep(3)
        r["offline"] = {"running": api("/api/version")["running"], "folders": names()}
        assert r["offline"] == {"running": "a63c195", "folders": r["after_cut_off"]}, r["offline"]
        kill_all()
    finally:
        ps("Remove-NetFirewallRule -DisplayName pmlup")
    assert all(f.read_text() == "keep me" for f in outside), "a file of the user is gone"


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
        z = view_check(Page())
        r["window_titles"] = [t for t in titles() if "PML" in t]
        desktop_shot(out / "window_offline.png")
        r["2_offline"] = {"message": off["message"], "view": z}
        assert (z["zoom_changes_picture"] and z["orbit_changes_picture"] and z["size_text_same"] and z["true_scale"]
                and z["median_ms"] < 500), z
        assert "PML CPO" in r["window_titles"], r["window_titles"]
        kill_all()
        ps("Remove-NetFirewallRule -DisplayName pmlcheck")

        # 3 missing root certificate
        r["3_certificate"] = {"chain": ps("""$c = New-Object Net.Sockets.TcpClient('api.github.com', 443)
$s = New-Object Net.Security.SslStream($c.GetStream()); $s.AuthenticateAsClient('api.github.com')
$ch = New-Object Security.Cryptography.X509Certificates.X509Chain; $ch.ChainPolicy.RevocationMode = 'NoCheck'
[void]$ch.Build((New-Object Security.Cryptography.X509Certificates.X509Certificate2($s.RemoteCertificate)))
$ch.ChainElements | ForEach-Object { $_.Certificate.Subject }
# the runner switches Windows' automatic root certificates off; a normal PC has them on
Set-ItemProperty HKLM:\\SOFTWARE\\Policies\\Microsoft\\SystemCertificates\\AuthRoot DisableRootAutoUpdate 0 -Type DWord
Remove-ItemProperty HKLM:\\SOFTWARE\\Microsoft\\SystemCertificates\\AuthRoot\\AutoUpdate SyncDeltaTime, LastSyncTime -ErrorAction SilentlyContinue
# whatever chain GitHub uses today (it has changed issuer before): take its issuers out of the root stores
$issuers = $ch.ChainElements | Select-Object -Skip 1 | ForEach-Object { $_.Certificate.Subject }
Get-ChildItem Cert:\\LocalMachine\\Root, Cert:\\LocalMachine\\AuthRoot, Cert:\\CurrentUser\\Root |
  Where-Object { $issuers -contains $_.Subject } |
  Remove-Item -ErrorAction SilentlyContinue
exit 0""").splitlines()}
        plain = subprocess.run([sys.executable, "-c", "import urllib.request as u; u.urlopen('https://api.github.com/', timeout=20)"],
                               capture_output=True, text=True)
        r["3_certificate"]["plain_python"] = "works" if plain.returncode == 0 else plain.stderr.strip().splitlines()[-1]
        assert "CERTIFICATE_VERIFY_FAILED" in r["3_certificate"]["plain_python"], "fault not reproduced"
        app = App(new_appdata())
        app.status("updated")
        assert app.running() == OLD_REF[:7]
        r["3_certificate"]["program"] = "updated"
        page = Page()
        wait("the window shows the updated page", lambda: OLD_REF[:7] in page.js("document.body.innerText"), 30)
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

        # 5 self-update from the version before to the newest code
        if not commit.startswith(FROM_REF):
            data5 = new_appdata()
            app = App(data5, FAU_PIC_UPDATE_REF=FROM_REF)
            app.status("updated")
            assert app.running() == FROM_REF, app.running()
            kill_all()
            app = App(data5, FAU_PIC_UPDATE_REF=commit)
            first = app.running()
            assert first == FROM_REF, f"started with {first}, expected {FROM_REF}"
            wait("the server of the newest code", lambda: api("/api/version")["running"] == commit[:7], 150)
            page = Page()
            wait("the window shows the newest page",
                 lambda: f"version {manifest['version']}" in page.js("document.body.innerText"), 60)
            view = view_check(page)
            # every address the page asks for at its start answers, seen from the page itself
            failed = page.js("performance.getEntriesByType('resource').filter(e => e.responseStatus >= 400).map(e => e.name)")
            asked = page.js("performance.getEntriesByType('resource').map(e => new URL(e.name).pathname)")
            fields = page.js("document.querySelectorAll('input').length")
            r["5_self_update"] = {"from": first, "to": commit[:7], "asked": sorted(set(asked)), "failed": failed,
                                  "input_fields": fields, "view": view}
            assert not failed and fields > 20 and view["orbit_changes_picture"], r["5_self_update"]
            desktop_shot(out / "window_after_self_update.png")
            page.js("location.reload()")          # a fresh page at the home view for the arrow and handle checks
            time.sleep(3)
            page = wait("the reloaded page", lambda: page.js("typeof arrows !== 'undefined' && arrows.length > 10") and page, 90)
            time.sleep(3)
            r["5_arrows_and_handles"] = arrows_check(page, lambda name: desktop_shot(out / f"window_{name}.png"))
            r["5_start"] = start_state(page)
            assert r["5_start"] == START, r["5_start"]
            r["5_mla"] = mla_check(page, lambda name: desktop_shot(out / f"window_{name}.png"))
            # a settings file saved while the MLA was hidden says mla.enabled = false: the MLA still shows
            old = api("/api/params")
            old.pop("_source", None)
            old["mla"]["enabled"]["value"] = False
            api("/api/save", old)
            saved = json.loads((data5 / "PML CPO" / "user.json").read_text())["mla"]["enabled"]["value"]
            page.js("location.reload()")
            time.sleep(3)
            page = wait("the reloaded page", lambda: page.js("typeof arrows !== 'undefined' && arrows.length > 10") and page, 90)
            time.sleep(3)
            r["5_old_saved_mla_off"] = dict(start_state(page), in_file=saved)
            assert r["5_old_saved_mla_off"] == dict(START, in_file=False), r["5_old_saved_mla_off"]
            (data5 / "PML CPO" / "user.json").unlink()
            r["5_dhm_images"] = dhm_check(page, lambda name: desktop_shot(out / f"window_{name}.png"))
            kill_all()

        # 6 program update by a click
        base = Path(appdata) / "PML CPO"
        id_file = next(INSTALL.rglob("build_id.txt"))
        id_file.write_text("0")      # pretend this program is an older build
        state_file = base / "versions" / "state.json"      # and that it downloaded its code itself
        state_file.write_text(json.dumps(dict(json.loads(state_file.read_text()), build=0)))
        app = App(appdata, FAU_PIC_UPDATE_REF=commit, FAU_PIC_RELEASE_API=serve_release(setup, manifest))
        app.running()
        wait("the Setup is offered", lambda: (app.base / "updates" / setup.name).exists(), 120)

        page = Page()
        wait("the Update now button", lambda: page.centre("#pml-update button"), 60)
        desktop_shot(out / "window_update_button.png")
        try:
            page.click("#pml-update button")
        except Exception as e:      # the window may close under the click; the checks below decide
            print("click:", type(e).__name__, str(e)[:200])
        app.proc.wait(60)
        wait("the Setup replaces the program", lambda: id_file.read_text().strip() == str(manifest["build"]), 180)
        got = app.running()
        assert got == commit[:7], f"restarted program runs {got}, expected its own newer code"
        assert api("/api/params").get("desktop_test") == "kept", "setting lost in the program update"
        assert (INSTALL / "my note.md").read_text() == "keep me", "the user's file in the folder is gone"
        time.sleep(5)
        desktop_shot(out / "window_after_update.png")
        r["6_program_update"] = "ok"
        # 7 the published program with old version folders updates to this one
        kill_all()
        apps = [app]
        try:
            subprocess.run([str(INSTALL / "unins000.exe"), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], check=True)
            time.sleep(5)
            r["7_upgrade"] = u = {}
            upgrade_check(Path(argv[5]).resolve(), serve_release(setup, manifest), commit, manifest["version"],
                          manifest["build"], out, u, apps)
        finally:
            app = apps[-1]
        r["ok"] = True
    except BaseException as e:
        r["ok"], r["error"] = False, f"{type(e).__name__}: {e}"
        print(f"::error::Windows check: {r['error']}")
        desktop_shot(out / "window_failure.png")
        for name in ("app.log", "app.previous.log", "server.log", "runtime/status.json"):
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
