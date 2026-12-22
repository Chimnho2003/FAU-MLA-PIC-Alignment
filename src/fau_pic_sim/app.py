"""Local web app: edit PIC/MLA/FAU/material parameters and view synthetic point clouds in 3D.

Run:  PYTHONPATH=src python -m fau_pic_sim.app          (opens on http://127.0.0.1:8765)
Binds to 127.0.0.1 only. Saves edits to params/user.json (defaults stay in params/default.json).
"""

import argparse
import copy
import json
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

from . import geometry
from .params import DEFAULT_PATH, Params

ROOT = Path(__file__).resolve().parents[2]
WEB_INDEX = ROOT / "web" / "index.html"
USER_PATH = ROOT / "params" / "user.json"


def current_params():
    """User file if saved, else defaults. Returns (dict, source label)."""
    if USER_PATH.exists():
        with open(USER_PATH, encoding="utf-8") as f:
            return json.load(f), "params/user.json"
    return Params.load(DEFAULT_PATH).to_dict(), "params/default.json"


def generate(data, noise, max_points):
    p = Params(data)
    rng = np.random.default_rng(p.value("sampling", "seed"))
    density = p.value("sampling", "points_per_um2")
    clouds = {
        "pic": geometry.pic_cloud(p, rng, density, noise=noise),
        "fau": geometry.fau_cloud(p, rng, density, noise=noise),
        "mla": geometry.mla_cloud(p, rng, density, noise=noise),
    }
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
        }
    return out, counts, len(p.unverified())


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # keep console quiet
        pass

    def _send(self, code, body, ctype):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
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
            elif self.path == "/api/save":
                data = self._body()
                data.pop("_source", None)
                USER_PATH.parent.mkdir(parents=True, exist_ok=True)
                with open(USER_PATH, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=2, ensure_ascii=False)
                self._json(200, {"path": str(USER_PATH)})
            elif self.path == "/api/reset":
                if USER_PATH.exists():
                    USER_PATH.unlink()
                self._json(200, {"ok": True})
            else:
                self._send(404, "not found", "text/plain")
        except (KeyError, ValueError, TypeError) as e:
            self._json(400, {"error": f"{type(e).__name__}: {e}"})


def main(argv=None):
    ap = argparse.ArgumentParser(description="Local parameter editor and 3D point-cloud viewer.")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args(argv)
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
