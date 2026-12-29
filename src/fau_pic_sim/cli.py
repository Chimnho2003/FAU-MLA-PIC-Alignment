"""Command line: generate synthetic PIC and FAU point clouds (and the MLA when mla.enabled is on) from params/*.json.
Files use the app axes (axes.py): X up, Y along the row, Z along the light, all parts in the assembly.

Example:
    python -m fau_pic_sim.cli --out out/run1
    python -m fau_pic_sim.cli --params my.json --out out/run2 --no-noise
"""

import argparse
import json
from pathlib import Path

import numpy as np

from . import axes, geometry
from .output import write_csv, write_ply
from .params import Params


def main(argv=None):
    ap = argparse.ArgumentParser(description="Synthetic PIC/FAU point clouds (um).")
    ap.add_argument("--params", default=None, help="parameter JSON (default: params/default.json)")
    ap.add_argument("--out", required=True, help="output folder")
    ap.add_argument("--no-noise", action="store_true", help="ideal surfaces, no roughness")
    args = ap.parse_args(argv)

    p = Params.load(args.params)
    rng = np.random.default_rng(p.value("sampling", "seed"))
    density = p.value("sampling", "points_per_um2")
    noise = not args.no_noise

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    parts = {
        "pic": geometry.pic_cloud(p, rng, density, noise=noise),
        "fau": geometry.fau_cloud(p, rng, density, noise=noise),
    }
    if geometry.mla_on(p):
        parts["mla"] = geometry.mla_cloud(p, rng, density, noise=noise)
        parts["mla2"] = geometry.mla_cloud(p, rng, density, noise=noise)     # the second MLA, on the FAU side

    for name, (pts, nrm, lab) in parts.items():
        pts, nrm = axes.export_cloud(name, pts, nrm, p)          # all parts placed in the assembly, user axes
        write_ply(out / f"{name}.ply", pts, nrm, lab)
        write_csv(out / f"{name}.csv", pts, nrm, lab)

    summary = {
        "noise": noise,
        "axes": axes.describe(),
        "points": {name: int(len(c[0])) for name, c in parts.items()},
        "unverified_inputs": [
            {"key": k, "value": v, "tag": t, "source": s} for k, v, t, s in p.unverified()
        ],
    }
    with open(out / "summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print("Points: " + "  ".join(f"{k}={v}" for k, v in summary["points"].items()))
    print(f"Output: {out.resolve()}")
    print(f"Unverified inputs: {len(summary['unverified_inputs'])} (see summary.json)")


if __name__ == "__main__":
    main()
