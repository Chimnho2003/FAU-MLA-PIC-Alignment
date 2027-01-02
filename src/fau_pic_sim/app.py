"""Local web app: edit PIC/MLA/FAU/material parameters and view synthetic point clouds in 3D.

Run:  PYTHONPATH=src python -m fau_pic_sim.app          (opens on http://127.0.0.1:8765)
Binds to 127.0.0.1 only. Saves edits to params/user.json (defaults stay in params/default.json).
"""

import argparse
import base64
import json
import os
import re
import threading
import time
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

from . import axes, geometry
from .params import DEFAULT_PATH, InputError, Params

ROOT = Path(__file__).resolve().parents[2]
WEB_INDEX = ROOT / "web" / "index.html"
# The number CD sees (v1.10, v1.11, ...). Raise version.txt in every push to the app's branch. Read once, so it
# always names the code that is running.
VERSION_FILE = ROOT / "version.txt"
VERSION = "v" + VERSION_FILE.read_text(encoding="utf-8").strip() if VERSION_FILE.exists() else "unknown"
# the desktop app sets these to a per-user folder (settings and status survive updates)
USER_PATH = Path(os.environ.get("FAU_PIC_USER_FILE") or ROOT / "params" / "user.json")
RUNTIME_DIR = Path(os.environ.get("FAU_PIC_RUNTIME_DIR") or ROOT / "runtime")
# recorded runs (run-YYYYmmdd-HHMMSS.json) and saved event lists; in the program's per-user folder, so updates keep them
RUN_NAME = re.compile(r"run-\d{8}-\d{6}(-\d+)?")


def recordings_dir():
    return RUNTIME_DIR / "recordings"


def save_new(folder, stem, suffix, text):
    """Write a new file, never over an old one. Returns its path."""
    folder.mkdir(parents=True, exist_ok=True)
    for i in range(1, 1000):
        path = folder / f"{stem}{suffix}" if i == 1 else folder / f"{stem}-{i}{suffix}"
        try:
            with open(path, "x", encoding="utf-8") as f:
                f.write(text)
            return path
        except FileExistsError:
            continue
    raise ValueError("too many files with the same time")

# Old default values that a saved file may still carry. A saved value equal to one of these was not a
# choice of the user, so the new default replaces it.
SUPERSEDED = {("pic", "chip_thickness_um"): 300, ("pic", "chip_length_um"): 2000, ("mla", "plate_height_um"): 140,
              ("fau", "block_margin_um"): 200, ("fau", "gap_to_mla_um"): 100}


# A file saved before the DHM phase noise default became 0.05 rad carries the old 0.03 and the old source text. CD could
# not type this value in the app then, so it is not a choice. A 0.03 picked since has the new source text and stays.
OLD_NOISE_SOURCE = "0.03 is a transfer assumption"
OLD_GAP_SOURCE = "guess; MLA lens apex to PIC facet, assembly gap not received"


def merge_saved(defaults, saved, path=()):
    """Defaults with the saved values put on top. New entries, sources and tags come from the defaults,
    so a file saved by an older version still works."""
    for k, node in defaults.items():
        if not isinstance(node, dict) or not isinstance(saved.get(k), dict):
            continue
        if "value" in node and "tag" in node:
            if path + (k,) == ("dhm", "phase_noise_rad") and saved[k].get("value") == 0.03 \
                    and OLD_NOISE_SOURCE in str(saved[k].get("source", "")):
                continue
            if path + (k,) == ("mla", "gap_to_pic_um") and saved[k].get("value") == 100 \
                    and saved[k].get("source") == OLD_GAP_SOURCE:
                continue
            if path + (k,) == ("mla", "enabled"):        # no setting for it in the app: an old saved "off" is no choice
                continue
            if "value" in saved[k] and SUPERSEDED.get(path + (k,), object()) != saved[k]["value"]:
                node["value"] = saved[k]["value"]
        else:
            merge_saved(node, saved[k], path + (k,))
    if not path:
        defaults.update({k: v for k, v in saved.items() if k not in defaults})   # extra sections are kept
    return defaults


def current_params():
    """Defaults plus the user's saved values, if any. Returns (dict, source label)."""
    data = Params.load(DEFAULT_PATH).to_dict()
    if USER_PATH.exists():
        with open(USER_PATH, encoding="utf-8") as f:
            return merge_saved(data, json.load(f)), "params/user.json"
    return data, "params/default.json"


def checked(data):
    """Part values as Params, refused with a plain message if one of them cannot work."""
    p = Params(data)
    p.validate()
    return p


def generate(data, noise, max_points):
    p = checked(data)
    rng = np.random.default_rng(p.value("sampling", "seed"))
    density = p.value("sampling", "points_per_um2")
    clouds = {
        "pic": geometry.pic_view_cloud(p, rng, noise=noise),
    }
    clouds["fau"] = geometry.fau_view_cloud(p, rng, noise=noise)
    if geometry.mla_on(p):
        clouds["mla"] = geometry.mla_view_cloud(p, rng, noise=noise)       # the page draws it twice: MLA 2 on the FAU side
    out, counts = {}, {}
    sub_rng = np.random.default_rng(0)
    for name, (pts, _nrm, lab) in clouds.items():
        n = len(pts)
        if n > max_points:
            idx = sub_rng.choice(n, max_points, replace=False)
            pts, lab = pts[idx], lab[idx]
        counts[name] = int(n)
        out[name] = {
            "x": np.round(pts[:, 0], 2).tolist(),
            "y": np.round(pts[:, 1], 2).tolist(),
            "z": np.round(pts[:, 2], 2).tolist(),
            "label": lab.astype(int).tolist(),
            "core_err": np.round(geometry.core_offsets(p, name), 4).tolist(),      # [along row, up], um
        }
    return out, counts, len(p.unverified())


def analyse(data, noise, max_points):
    """Run surface analysis on every part; return stats and downsampled per-point fields."""
    from . import analysis

    p = checked(data)
    rng = np.random.default_rng(p.value("sampling", "seed"))
    density = p.value("sampling", "points_per_um2")
    builders = {"pic": geometry.pic_cloud, "fau": geometry.fau_cloud}
    if geometry.mla_on(p):
        builders["mla"] = geometry.mla_cloud
        group = {"group_pitch_um": p.value("mla", "lens_pitch_um"), "group_count": p.value("mla", "lens_count")}
    else:
        group = {"group_pitch_um": p.value("fau", "pitch_um"), "group_count": p.value("fau", "fiber_count")}
    report, parts = {}, {}
    sub_rng = np.random.default_rng(0)
    for name, fn in builders.items():
        pts, nrm, lab = fn(p, rng, density, noise=noise)
        cfg = analysis.AnalysisConfig(extra=dict(group))
        if name == "mla":
            cfg.label_methods = {"mla_lens": "sphere_fit"}
        if name == "fau":
            cfg.edge_ignore_labels = (geometry.LABEL_FAU_FIBER,)  # fiber ends: no geometric edge
        res = analysis.analyse_cloud(pts, nrm, lab, geometry.LABEL_NAMES, cfg)
        report[name] = {
            "metrics": res["metrics"],
            "roughness": res["roughness"],
            "methods": res["methods"],
        }
        n = len(pts)
        idx = sub_rng.choice(n, min(n, max_points), replace=False)
        err = np.degrees(np.arccos(np.clip(np.abs(np.einsum("ni,ni->n", res["normals"][idx], nrm[idx])), 0, 1)))
        parts[name] = {
            "x": np.round(pts[idx, 0], 2).tolist(),
            "y": np.round(pts[idx, 1], 2).tolist(),
            "z": np.round(pts[idx, 2], 2).tolist(),
            "label": lab[idx].astype(int).tolist(),
            "edge": res["edge_pred"][idx].astype(int).tolist(),
            "normal_err": np.round(err, 2).tolist(),
            "core_err": np.round(geometry.core_offsets(p, name), 4).tolist(),
        }
    return {"report": report, "parts": parts}


# ---- find the MLA from one image (mla_pose.py) ----
_MLA = {"lock": threading.Lock(), "models": {}, "job": None, "example": None}


def mla_model_state(p):
    """Is the wave model for these values there? If not, compute it in the background and report how far it is."""
    from . import mla_wave
    s = mla_wave.spec(p)
    key = mla_wave.key(s)
    with _MLA["lock"]:
        job = _MLA["job"]
        if mla_wave.load(s) is not None:
            return {"state": "ready"}
        if job and job["key"] == key and job["error"]:
            _MLA["job"] = None
            return {"state": "failed", "error": job["error"]}
        if not job or job["error"]:
            job = _MLA["job"] = {"key": key, "done": 0, "total": 9, "error": None}

            def work():
                try:
                    mla_wave.save(mla_wave.build(s, progress=lambda i, n: job.update(done=i, total=n)))
                except Exception as e:                      # shown on the page
                    traceback.print_exc()
                    job["error"] = f"The wave model could not be computed ({type(e).__name__}: {e})"
                    return
                with _MLA["lock"]:
                    if _MLA["job"] is job:
                        _MLA["job"] = None

            threading.Thread(target=work, daemon=True).start()
        return {"state": "building", "done": job["done"], "total": job["total"]}


def mla_find(body):
    from . import mla_pose
    p = checked(body["params"])
    if not geometry.mla_on(p):
        raise ValueError("the MLA is switched off")
    mod = mla_pose.load_model(p)
    if mod is None:
        raise ValueError("the wave model for these part values is not computed yet")
    if body.get("file"):
        field, y, x = mla_pose.from_mat(p, base64.b64decode(body["file"]))
        return mla_pose.solve(p, mod, field, y, x)
    pose = body.get("pose") or {}
    truth = {k: {**mla_pose.ZERO, **(pose.get(k) or {})} for k in ("mla", "pic")}
    field, y, x = mla_pose.example(p, mod, truth["mla"], truth["pic"])
    _MLA["example"] = mla_pose.to_mat(p, field, y, x)
    return mla_pose.solve(p, mod, field, y, x, true_pose=truth)


def mla_save():
    if _MLA["example"] is None:
        raise ValueError("no simulated image yet")
    folder = RUNTIME_DIR / "DHM images"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / time.strftime("mla-example-%Y%m%d-%H%M%S.mat")
    path.write_bytes(_MLA["example"])
    return {"path": str(path)}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # keep console quiet
        pass

    def _send(self, code, body, ctype):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        # no caching: a refresh must show the new page after an update
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        self.send_header("Pragma", "no-cache")
        self.send_header("Expires", "0")
        self.end_headers()
        self.wfile.write(data)

    def _json(self, code, obj):
        self._send(code, json.dumps(obj), "application/json; charset=utf-8")

    def _body(self):
        n = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(n).decode("utf-8")) if n else {}

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self._send(200, WEB_INDEX.read_bytes(), "text/html; charset=utf-8")
        elif self.path == "/api/version":
            status_file = RUNTIME_DIR / "status.json"
            status = json.loads(status_file.read_text(encoding="utf-8")) if status_file.exists() else None
            self._json(200, {"version": VERSION, "running": RUNNING_COMMIT, "started": STARTED, "status": status})
        elif self.path.startswith("/api/preset/"):
            name = self.path[len("/api/preset/"):]
            allowed = {p.stem: p for p in (ROOT / "params" / "presets").glob("*.json")}
            if name in allowed:
                self._json(200, json.loads(allowed[name].read_text(encoding="utf-8")))
            else:
                self._send(404, "not found", "text/plain")
        elif self.path == "/api/recordings":
            names = sorted((p.stem for p in recordings_dir().glob("run-*.json") if RUN_NAME.fullmatch(p.stem)), reverse=True)
            self._json(200, {"names": names})
        elif self.path.startswith("/api/recordings/"):
            name = self.path[len("/api/recordings/"):]
            path = recordings_dir() / f"{name}.json"
            if RUN_NAME.fullmatch(name) and path.is_file():
                self._send(200, path.read_bytes(), "application/json")
            else:
                self._send(404, "not found", "text/plain")
        elif self.path == "/api/axes":
            self._json(200, axes.for_viewer())
        elif self.path == "/api/alignment-check":      # limits of the saved values (a page from before v1.38 asks this)
            from . import alignment
            self._json(200, alignment.limits(Params(current_params()[0])))
        elif self.path == "/api/params":
            data, src = current_params()
            data["_source"] = src
            self._json(200, data)
        else:
            self._send(404, "not found", "text/plain")

    def do_POST(self):
        try:
            if self.path == "/api/generate":
                body = self._body()
                out, counts, unverified = generate(
                    body["params"], bool(body.get("noise", True)), int(body.get("max_points", 12000))
                )
                self._json(200, {"parts": out, "counts": counts, "unverified": unverified})
            elif self.path == "/api/dhm":
                from . import dhm
                body = self._body()
                self._json(200, dhm.dhm_bundle(checked(body["params"]), pose=body.get("pose")))
            elif self.path == "/api/waveguides":
                from . import waveguide_find
                body = self._body()
                self._json(200, waveguide_find.find(checked(body["params"]), pose=body.get("pose"),
                                                    part=body.get("part", "pic")))
            elif self.path == "/api/mla-model":
                self._json(200, mla_model_state(checked(self._body()["params"])))
            elif self.path == "/api/mla-find":
                self._json(200, mla_find(self._body()))
            elif self.path == "/api/mla-save":
                self._body()
                self._json(200, mla_save())
            elif self.path == "/api/check":
                from . import alignment
                body = self._body()
                self._json(200, alignment.check(checked(body["params"]), body.get("pose") or {}))
            elif self.path == "/api/analyze":
                body = self._body()
                self._json(200, analyse(body["params"], bool(body.get("noise", True)), int(body.get("max_points", 12000))))
            elif self.path == "/api/save":
                data = self._body()
                data.pop("_source", None)
                checked(data)                                # never save values that cannot work
                USER_PATH.parent.mkdir(parents=True, exist_ok=True)
                with open(USER_PATH, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=2, ensure_ascii=False)
                self._json(200, {"path": str(USER_PATH)})
            elif self.path == "/api/recordings":
                body = self._body()
                if not isinstance(body.get("frames"), list):
                    raise ValueError("no frames")
                path = save_new(recordings_dir(), time.strftime("run-%Y%m%d-%H%M%S"), ".json", json.dumps(body))
                self._json(200, {"name": path.stem, "path": str(path)})
            elif self.path == "/api/log":
                path = save_new(RUNTIME_DIR / "event lists", time.strftime("events-%Y%m%d-%H%M%S"), ".txt",
                                str(self._body()["text"]))
                self._json(200, {"path": str(path)})
            elif self.path == "/api/reset":
                if USER_PATH.exists():
                    USER_PATH.unlink()
                self._json(200, {"ok": True})
            else:
                self._send(404, "not found", "text/plain")
        except InputError as e:
            self._json(400, {"error": str(e)})
        except (KeyError, ValueError, TypeError) as e:
            self._json(400, {"error": f"{type(e).__name__}: {e}"})
        except Exception as e:                  # always answer, so the page can say what went wrong
            traceback.print_exc()
            self._json(500, {"error": f"The calculation failed ({type(e).__name__}: {e})"})


def _git_head():
    import subprocess
    try:
        r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(ROOT), capture_output=True, text=True, timeout=5)
        return r.stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


RUNNING_COMMIT = "unknown"
STARTED = ""


def main(argv=None):
    global RUNNING_COMMIT, STARTED
    ap = argparse.ArgumentParser(description="Local parameter editor and 3D point-cloud viewer.")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--commit", default=None, help="commit this server runs (set by launcher.py)")
    args = ap.parse_args(argv)
    RUNNING_COMMIT = args.commit or _git_head()
    STARTED = time.strftime("%Y-%m-%d %H:%M:%S")
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    url = f"http://127.0.0.1:{args.port}/"
    print(f"Serving {url}  (Ctrl+C to stop)")
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
