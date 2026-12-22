"""Random-pose study of MLA read-back (simulated transmission DHM, default noise).

Usage: python scripts/mla_pose_study.py START COUNT OUT_CSV [SEED]
Poses drawn from a fixed seed (default 2026), uniform dx, dy in +-20 um and rotation in +-1 deg.
Truth at the reference point (nominal plate centre, x = 480 um): dX = dx, dY = -480*sin(rot) + dy.
"""
import csv
import math
import os
import sys
import json
import tempfile

import numpy as np

from fau_pic_sim import dhm
from fau_pic_sim.params import DEFAULT_PATH, Params

REF = 480.0


def simulate_pose(dx, dy, rot):
    with open(DEFAULT_PATH, encoding="utf-8") as fh:
        d = json.load(fh)
    d["dhm"]["mla_pose_dx_um"]["value"] = dx
    d["dhm"]["mla_pose_dy_um"]["value"] = dy
    d["dhm"]["mla_pose_rot_deg"]["value"] = rot
    p = Params(d)
    out = dhm.simulate(p)
    rec = dhm.reconstruct(p, out)
    fd, path = tempfile.mkstemp(suffix=".mat")
    os.close(fd)
    dhm.export_mat(path, p, out, rec)
    return path


def main():
    start, count, out_csv = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
    seed = int(sys.argv[4]) if len(sys.argv) > 4 else 2026
    rng = np.random.default_rng(seed)
    poses = [(rng.uniform(-20, 20), rng.uniform(-20, 20), rng.uniform(-1, 1)) for _ in range(50)]
    rows = []
    for i in range(start, min(start + count, 50)):
        dx, dy, rot = poses[i]
        path = simulate_pose(dx, dy, rot)
        try:
            r = dhm.mla_outline_pose(path)
        finally:
            os.remove(path)
        tdx, tdy = dx, -REF * math.sin(math.radians(rot)) + dy
        rows.append([i, dx, dy, rot, tdx, tdy, r["dx_ref_um"], r["dy_ref_um"], r["rot_deg"],
                     r["dx_ref_um"] - tdx, r["dy_ref_um"] - tdy, r["rot_deg"] - rot])
    new = not os.path.exists(out_csv)
    with open(out_csv, "a", newline="") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["pose", "in_dx", "in_dy", "in_rot", "true_dX_ref", "true_dY_ref", "meas_dX_ref",
                        "meas_dY_ref", "meas_rot", "err_dX", "err_dY", "err_rot"])
        w.writerows(rows)
    print("done", len(rows))


if __name__ == "__main__":
    main()
