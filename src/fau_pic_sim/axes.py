"""Axes the user sees and exports: X up, Y along the row, Z along the light. Right-handed.

The simulation itself works in the MODEL frame and never changes with this setting:
  model x = along the light, from the PIC toward the FAU; model y = along the row; model z = up.
Everything shown, typed or exported goes through this file (the web page gets it from /api/axes).

FRAME is the only setting:
  "shared"    one frame for all parts, +Z from the MLA into the PIC
  "per_part"  +Z points into the body of each part. PIC as in "shared"; MLA and FAU turned by 180 deg about X

Rotations keep their physical axis: yaw about X (up), pitch about Y (row), roll about Z (light), right-hand sign.
R = RX(yaw) RY(pitch) RZ(roll), the same physical order as the model's Rz(yaw) Ry(pitch) Rx(roll).
"""
import numpy as np

FRAME = "shared"
PARTS = ("pic", "mla", "fau")

# rows = user X, Y, Z written in model coordinates
_INTO_PIC = np.array([[0, 0, 1], [0, 1, 0], [-1, 0, 0]], float)
_INTO_FAU = np.array([[0, 0, 1], [0, -1, 0], [1, 0, 0]], float)


def basis(part, frame=None):
    frame = frame or FRAME
    if frame not in ("shared", "per_part"):
        raise ValueError(f"unknown axis frame {frame!r}")
    return _INTO_FAU if frame == "per_part" and part in ("mla", "fau") else _INTO_PIC


def to_user(vectors, part, frame=None):
    """Model vectors (n x 3, or one) -> user axes. The origin stays the same point."""
    return np.asarray(vectors, float) @ basis(part, frame).T


def to_model(vectors, part, frame=None):
    return np.asarray(vectors, float) @ basis(part, frame)


def _turn_signs(part, frame):
    """+1 where the user axis and the model axis of the same turn point the same way: pitch, yaw, roll."""
    b = basis(part, frame)
    return {"p": b[1, 1], "yw": b[0, 2], "r": b[2, 0]}


def pose_to_model(q, part, frame=None):
    x, y, z = to_model([q["x"], q["y"], q["z"]], part, frame)
    return {"x": float(x), "y": float(y), "z": float(z),
            **{k: float(s * q[k]) for k, s in _turn_signs(part, frame).items()}}


def pose_to_user(q, part, frame=None):
    x, y, z = to_user([q["x"], q["y"], q["z"]], part, frame)
    return {"x": float(x), "y": float(y), "z": float(z),
            **{k: float(s * q[k]) for k, s in _turn_signs(part, frame).items()}}


def place(name, points, normals, p):
    """Part cloud from its own build frame into the assembly, model frame (same placement as the 3D view)."""
    pts, nrm = np.array(points, float), np.array(normals, float)
    if name == "pic":
        return pts, nrm
    gap = p.value("mla", "gap_to_pic_um")
    if name == "mla":                 # built with local x = up, local z = from the MLA into the PIC
        up = -p.value("pic", "core_height_um")
        return (np.column_stack([gap - pts[:, 2], pts[:, 1], pts[:, 0] + up]),
                np.column_stack([-nrm[:, 2], nrm[:, 1], nrm[:, 0]]))
    front = gap + p.value("mla", "substrate_thickness_um") + p.value("fau", "gap_to_mla_um")
    return (np.column_stack([front - pts[:, 0], pts[:, 1], pts[:, 2]]),
            np.column_stack([-nrm[:, 0], nrm[:, 1], nrm[:, 2]]))


def export_cloud(name, points, normals, p, frame=None):
    pts, nrm = place(name, points, normals, p)
    return to_user(pts, name, frame) + 0.0, to_user(nrm, name, frame) + 0.0        # + 0.0: no "-0.000000"


def describe(frame=None):
    frame = frame or FRAME
    return ("X up, Y along the row, Z along the light, " +
            ("+Z from the MLA into the PIC" if frame == "shared" else "+Z into the body of each part"))


def for_viewer():
    return {"frame": FRAME, "text": describe(), "basis": {n: basis(n).tolist() for n in PARTS}}
