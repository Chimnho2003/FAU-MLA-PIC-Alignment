"""Write point clouds to ASCII PLY and CSV."""

import numpy as np

from . import axes
from .geometry import LABEL_NAMES


def write_ply(path, points, normals, labels):
    n = len(points)
    header = [
        "ply",
        "format ascii 1.0",
        "comment axes: " + axes.describe() + ", um",
        f"element vertex {n}",
        "property float x",
        "property float y",
        "property float z",
        "property float nx",
        "property float ny",
        "property float nz",
        "property int label",
        "end_header",
    ]
    rows = np.column_stack([points, normals, labels])
    with open(path, "w", encoding="ascii") as f:
        f.write("\n".join(header) + "\n")
        for r in rows:
            f.write(f"{r[0]:.6f} {r[1]:.6f} {r[2]:.6f} {r[3]:.6f} {r[4]:.6f} {r[5]:.6f} {int(r[6])}\n")


def write_csv(path, points, normals, labels):
    names = [LABEL_NAMES[int(l)] for l in labels]
    with open(path, "w", encoding="utf-8") as f:
        f.write("x_um,y_um,z_um,nx,ny,nz,label\n")
        for (x, y, z), (nx, ny, nz), name in zip(points, normals, names):
            f.write(f"{x:.6f},{y:.6f},{z:.6f},{nx:.6f},{ny:.6f},{nz:.6f},{name}\n")
