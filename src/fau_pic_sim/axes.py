"""Axes the user sees and exports: X up, Y along the row, Z along the light. Right-handed.

The simulation itself works in the MODEL frame and never changes with this setting:
  model x = along the light, from the PIC toward the FAU; model y = along the row; model z = up.
Everything shown, typed or exported goes through this file (the web page gets it from /api/axes).

FRAME is the only setting. X is always up.
  "pic_only" CD's choice: +Z on the PIC and +Z on the MLA both mean closer together. The PIC's own Z points to
             the MLA (its Y is turned too), MLA, FAU and global have +Z into the PIC
  "to_mla"   +Z from the PIC to the MLA for everything
Number 1 of the waveguides and lenses is always at the lowest global Y.

Rotations keep their physical axis: yaw about X (up), pitch about Y (row), roll about Z (light), right-hand sign.
R = RX(yaw) RY(pitch) RZ(roll), the same physical order as the model's Rz(yaw) Ry(pitch) Rx(roll).
"""
import numpy as np

from . import geometry

FRAME = "pic_only"
FRAMES = ("to_mla", "pic_only")
PARTS = ("pic", "mla", "fau", "global")

# rows = user X, Y, Z written in model coordinates
_INTO_PIC = np.array([[0, 0, 1], [0, 1, 0], [-1, 0, 0]], float)
_TO_MLA = np.array([[0, 0, 1], [0, -1, 0], [1, 0, 0]], float)


def basis(part, frame=None):
    frame = frame or FRAME
    if frame not in FRAMES:
        raise ValueError(f"unknown axis frame {frame!r}")
    return _TO_MLA if frame == "to_mla" or part == "pic" else _INTO_PIC


def first_y(count, pitch, frame=None):
    """Model y of waveguide 1 and lens 1: the end of the row with the lowest global Y."""
    return -float(basis("global", frame)[1, 1]) * (count - 1) * pitch / 2.0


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
    if name == "mla2":                # the same build frame, on the FAU side
        x0, d = geometry.second_mla_base(p)
        return (np.column_stack([x0 + d * pts[:, 2], pts[:, 1], pts[:, 0] - p.value("pic", "core_height_um")]),
                np.column_stack([d * nrm[:, 2], nrm[:, 1], nrm[:, 0]]))
    return (np.column_stack([geometry.fau_face_x(p) - pts[:, 0], pts[:, 1], pts[:, 2] + geometry.fau_axis_z(p)]),
            np.column_stack([-nrm[:, 0], nrm[:, 1], nrm[:, 2]]))


def export_cloud(name, points, normals, p, frame=None):
    """All parts in one assembly, so always the global directions. Origin: PIC top, facet, row centre."""
    pts, nrm = place(name, points, normals, p)
    return to_user(pts, "global", frame) + 0.0, to_user(nrm, "global", frame) + 0.0        # + 0.0: no "-0.000000"


def describe(frame=None):
    frame = frame or FRAME
    return ("X up, Y along the row, Z along the light, " +
            ("+Z from the PIC to the MLA" if frame == "to_mla" else "+Z toward the PIC; the PIC's own Z and Y point the other way"))


def for_viewer():
    return {"frame": FRAME, "text": describe(), "basis": {n: basis(n).tolist() for n in PARTS}}
