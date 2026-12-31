"""Alignment check: where the part that faces the PIC is, and how far it may be off.

The web page only shows what this module returns, so a movement plan or a motor program can use the same numbers
without a screen.

Limits with lenses (MLA to PIC) are calculated from the part values for 1 dB loss, one axis at a time, with the
formulas of the project's alignment plan (2026-12-24, section 8), for two equal ideal lenses and Gaussian light:
  sideways  d = w sqrt(ln(10) / 10)          w = half the light spot at the PIC       (1.44 um at the defaults)
  along     z = 2 zR sqrt(10^0.1 - 1)        zR = pi w^2 / wavelength                 (22 um)
  pitch,yaw a = d / f                        f = lens focal length                    (0.24 deg)
  roll      r = d / ((N - 1) x pitch)        turning about channel 1                  (0.043 deg)
"""
import math

import numpy as np

from . import axes, dhm, geometry

NEAR_FROM = 0.8        # "NEAR" from 80 % of a limit
KEYS = ("x", "y", "z", "p", "yw", "r")


def zero_pose():
    return dict.fromkeys(KEYS, 0.0)


# The check while there is no MLA: FAU facing the PIC. Fixed values of the 2 dB coarse case (CD, round 58).
FAU_ROWS = [
    {"key": "z", "keys": ["z"], "name": "Z (gap)", "limit": 2.36, "unit": "um",
     "from": "project coupling loss calculation: gap 17.6 +/- 2.36 um"},
    {"key": "xy", "keys": ["x", "y"], "name": "X and Y (side)", "limit": 9.2, "unit": "um",
     "from": "slide 14: first light only. This is not a 2 dB limit; 9.2 um sideways alone loses about 17 dB"},
    {"key": "p", "keys": ["p"], "name": "Pitch", "limit": 0.271, "unit": "deg", "from": "slide 14"},
    {"key": "yw", "keys": ["yw"], "name": "Yaw", "limit": 0.139, "unit": "deg", "from": "slide 14"},
    {"key": "r", "keys": ["r"], "name": "Roll", "limit": 0.082, "unit": "deg", "from": "slide 14"},
]
FAU_NOTE = ("Coarse alignment, 2 dB, one axis at a time (errors together add up). The deck assumes a standard fibre "
            "(9.2 um spot) glued straight to the chip edge, 1310 nm, 16 channels, no lens array. Our PIC has an "
            "assumed 6 um spot, so the real loss is larger. X and Y count together. These limits are fixed: they do "
            "not follow the part values.")


def _two_figures(v):
    return float(f"{v:.2g}")


def limits(p):
    """The limits for these part values: {title, rows, note, used, warnings}."""
    if not geometry.mla_on(p):
        return {"title": "2 dB coarse", "rows": [dict(r) for r in FAU_ROWS], "note": FAU_NOTE, "used": [], "warnings": []}
    spot = float(p.value("pic", "mode_field_um"))
    f = float(p.value("mla", "lens_focal_length_1550_um"))
    lam = p.value("wavelength_nm") / 1000.0
    n_pic, n_mla = p.value("pic", "waveguide_count"), p.value("mla", "lens_count")
    pitch_pic, pitch_mla = p.value("pic", "channel_pitch_um"), p.value("mla", "lens_pitch_um")
    n, pitch = min(n_pic, n_mla), max(pitch_pic, pitch_mla)        # the stricter of the two
    w = spot / 2.0
    side = w * math.sqrt(math.log(10.0) / 10.0)
    along = 2.0 * (math.pi * w * w / lam) * math.sqrt(10.0 ** 0.1 - 1.0)
    tilt = math.degrees(side / f)
    span = (n - 1) * pitch
    side_um, along_um, tilt_deg = round(side, 2), round(along, 1), _two_figures(tilt)
    rows = [
        {"key": "z", "keys": ["z"], "name": "Z (light)", "limit": along_um, "unit": "um",
         "from": "how far the core may be from the lens focus, from the spot size and the wavelength"},
        {"key": "xy", "keys": ["x", "y"], "name": "X and Y (side)", "limit": side_um, "unit": "um",
         "from": f"0.24 x the {spot:g} um spot; agrees with Gradkowski 2025 (paper 23) for a 6 um spot"},
        {"key": "p", "keys": ["p"], "name": "Pitch", "limit": tilt_deg, "unit": "deg",
         "from": f"a tilt moves the spot by focal length ({f:g} um) x angle, up to {side_um:g} um"},
        {"key": "yw", "keys": ["yw"], "name": "Yaw", "limit": tilt_deg, "unit": "deg", "from": "as pitch"},
    ]
    if span > 0:
        rows.append({"key": "r", "keys": ["r"], "name": "Roll", "limit": _two_figures(math.degrees(side / span)),
                     "unit": "deg", "from": f"{n:g} channels at {pitch:g} um span {span:g} um: "
                                            f"the end channel moves {side_um:g} um"})
    used = [["Light spot at the PIC", f"{spot:g} um"], ["Lens focal length", f"{f:g} um"],
            ["Channels", f"{n:g}"], ["Channel pitch", f"{pitch:g} um"], ["Wavelength", f"{lam * 1000:g} nm"]]
    warnings = []
    if pitch_pic != pitch_mla:
        warnings.append(f"PIC pitch {pitch_pic:g} um and lens pitch {pitch_mla:g} um differ: with {n:g} channels the "
                        f"end channel is {abs(pitch_pic - pitch_mla) * (n - 1):g} um off even at the best position. "
                        "The limits do not include this.")
    if n_pic != n_mla:
        warnings.append(f"PIC has {n_pic:g} waveguides, MLA has {n_mla:g} lenses: limits use {n:g} channels.")
    note = ("Calculated for 1 dB loss, one axis at a time (errors together add up). Assumed: two equal ideal lenses, "
            "core and fibre at their focus. The spot size is assumed, not measured. Not vendor or standard values. "
            "X and Y count together, as distance from the light axis.")
    return {"title": "MLA to PIC", "rows": rows, "note": note, "used": used, "warnings": warnings}


def facing_part(p):
    return "mla" if geometry.mla_on(p) else "fau"


def origin(p, part):
    """Core 1 of a part at its original position, model frame, true scale: the point its pose is counted from."""
    ys, up = geometry.core_yz(p, part)
    i = 0 if axes.first_y(2, 1.0) < 0 else len(ys) - 1
    x, _ = dhm.part_origin_xy(p, part)
    return np.array([x, ys[i], up[i] - p.value("pic", "core_height_um")], float)


def relative_pose(p, pose):
    """Pose of the facing part (MLA, or FAU without MLA) as seen from the PIC, in that part's user axes.

    pose: {part: {x, y, z, p, yw, r}}, each the change from the original position in USER axes, counted at core 1.
    With the PIC not moved this is the part's own pose."""
    part = facing_part(p)
    own = {**zero_pose(), **(pose.get(part) or {})}
    pic = {**zero_pose(), **(pose.get("pic") or {})}
    if not any(pic[k] for k in KEYS):
        return own
    a, b = axes.pose_to_model(pic, "pic"), axes.pose_to_model(own, part)
    ra, rb = dhm.rot_matrix(a), dhm.rot_matrix(b)
    pa, pb = origin(p, "pic"), origin(p, part)
    ta, tb = (np.array([q["x"], q["y"], q["z"]]) for q in (a, b))
    w = ra.T @ (pb + tb - pa - ta)
    r = ra.T @ rb
    t = w + pa - pb
    turn = np.degrees([-math.asin(max(-1.0, min(1.0, r[2, 0]))), math.atan2(r[1, 0], r[0, 0]),
                       math.atan2(r[2, 1], r[2, 2])])
    return axes.pose_to_user({"x": t[0], "y": t[1], "z": t[2], "p": turn[0], "yw": turn[1], "r": turn[2]}, part)


def check(p, pose):
    """The limits, plus for each row how far the facing part is off and OK / NEAR / OUT."""
    out = limits(p)
    q = relative_pose(p, pose)
    for row in out["rows"]:
        v = math.hypot(*(q[k] for k in row["keys"]))
        row["value"] = float(v)
        row["state"] = "OUT" if v > row["limit"] + 1e-9 else "NEAR" if v > NEAR_FROM * row["limit"] else "OK"
    out["part"] = facing_part(p)
    out["pose"] = {k: float(q[k]) for k in KEYS}
    out["inside"] = all(r["state"] != "OUT" for r in out["rows"])
    return out
