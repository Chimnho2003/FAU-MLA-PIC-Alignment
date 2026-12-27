"""Transmission DHM forward model for the PIC (stage 3a, assumed setup).

Setup (CD, 2026-12-22): IR source below, light goes up through the chip to a lensless
sensor on top; top view. Object = PIC only for now (MLA and FAU later).

Coordinates in this file are the MODEL frame (x along the light, y along the row, z up). Poses typed in the
app and exported values use the user axes, converted by axes.py.

Object: complex transmittance on a grid in the x-y plane (top view).
  OPD(x,y) = sum_layers (n_layer(x,y) - 1) * t_layer(x,y)        [um]  (total, not height)
  phase    = 2 pi OPD / lambda                                    [rad] (wrapped on the sensor)
  amp      = exp(-alpha/2 * t_total)
Propagation: angular spectrum over sensor_distance_um, sensor pixel pitch.
Sensor: intensity |U|^2 plus Gaussian noise (assumed). No phase retrieval yet.

Physical limits (printed by summary()):
  - phase wraps: total OPD / lambda cycles through the chip (hundreds of cycles);
  - one transmission image gives total OPD only: top and bottom surfaces cannot be told apart.
All values come from params; assumed ones are tagged in params/default.json.
"""
import math

import numpy as np

from . import axes, geometry
from .params import DEFAULT_PATH, Params


def _n(p, key):
    return p.value("materials", key)


def _waveguide_halfwidth(x, G):
    """Half width of the waveguide at x (x <= 0): facet width at 0, linear taper, channel width."""
    w1, w2, L = G["wgF"], G["wgW"], G["taperL"]
    t = np.clip(-x / L, 0.0, 1.0) if L > 0 else np.ones_like(x)
    return 0.5 * (w1 + (w2 - w1) * t)


def _pic_opd(p, X, Y, dx, G, N, pitch, chipT, lc, wgH, uc):
    nSi, nOx = _n(p, "pic_bulk_n_1310"), _n(p, "sio2_n_1310")
    nCore = _n(p, "pic_core_n_1310")
    core_cov = np.zeros_like(X)
    hw = _waveguide_halfwidth(X, G)
    for yc in geometry.core_yz(p, "pic")[0]:
        d = hw - np.abs(Y - yc)
        core_cov = np.maximum(core_cov, np.clip(d / dx + 0.5, 0.0, 1.0))
    return ((nSi - 1) * chipT + (nOx - 1) * lc + (nOx - 1) * uc
            + ((nCore - 1) * core_cov + (nOx - 1) * (1 - core_cov)) * wgH)


def _load_default_params():
    import json
    with open(DEFAULT_PATH, encoding="utf-8") as fh:
        return Params(json.load(fh))


def _pose_map(X, Y, dx, dy, rot_deg):
    """Grid point -> nominal part frame for an in-plane pose: undo the shift (dx, dy), then the rotation."""
    th = -np.deg2rad(rot_deg)  # sign: positive input reads back positive
    Xs, Ys = X - dx, Y - dy
    return np.cos(th) * Xs + np.sin(th) * Ys, -np.sin(th) * Xs + np.cos(th) * Ys


def first_core_y(p, name):
    """Model y of core number 1 (lowest global Y), with its position error."""
    y = geometry.core_yz(p, name)[0]
    return float(y[0] if axes.first_y(2, 1.0) < 0 else y[-1])


def part_origin_xy(p, name):
    """In-plane origin of a part (x, y): PIC = facet, waveguide 1; MLA = vertex of lens 1."""
    if name == "pic":
        return (0.0, first_core_y(p, "pic"))
    if name == "fau":
        return geometry.fau_face_x(p), first_core_y(p, "fau")
    return (p.value("mla", "gap_to_pic_um") - p.value("mla", "lens_sag_um"), first_core_y(p, "mla"))


def _channel_half_um(p):
    """Half-width of the waveguide array: outer waveguide centres plus half a pitch."""
    N, pitch = p.value("pic", "waveguide_count"), p.value("pic", "channel_pitch_um")
    return (N - 1) * pitch / 2 + pitch / 2


_SUB8 = np.linspace(-0.4375, 0.4375, 8)   # 8 sub-samples per pixel side (tilted plate edge)


def _overlap(c, dx, lo, hi):
    """Fraction of each pixel (centre c, width dx) that lies in [lo, hi]."""
    return np.clip((np.minimum(c + dx / 2, hi) - np.maximum(c - dx / 2, lo)) / dx, 0.0, 1.0)


def _complex_plate(lam, O_list):
    """Pixel transmission of a plate edge: average of exp(i k O) over the sub-samples (complex field,
    not OPD). Interior pixels (all samples equal) keep their exact OPD. Returns (opd, amp)."""
    k = 2.0 * np.pi / lam
    T = np.zeros(O_list[0].shape, dtype=complex)
    Osum = np.zeros(O_list[0].shape)
    for O in O_list:
        T += np.exp(1j * k * O)
        Osum += O
    n = len(O_list)
    T /= n; Osum /= n
    interior = np.abs(T) > 1.0 - 1e-12
    opd = np.where(interior, Osum, np.angle(T) / k)
    return opd, np.abs(T)


def _mla_half_y(p):
    """MLA plate half-width in y: outer lens centres plus half a pitch (as in _mla_nm1 and _mla_opd)."""
    N, pitch = p.value("mla", "lens_count"), p.value("mla", "lens_pitch_um")
    return (N - 1) * pitch / 2 + pitch / 2


def _pic_half_y(p):
    """PIC chip half-width in y: chip_width_um / 2 (chip centred on the waveguide row)."""
    return p.value("pic", "chip_width_um") / 2.0


def dhm_pose_from_viewer(q, piv):
    """Model-frame pose (x, y, z, pitch, yaw, roll; pivot piv = (x, y) of the part) -> in-plane DHM pose.
    Viewer map: P' = R(yaw)(P - piv) + piv + t. Equivalent grid form: nominal = R(-yaw)(P' - d),
    with d = piv + t - R(yaw) piv. Returns (dx, dy, rot_deg) for _pose_map."""
    a = np.deg2rad(q["yw"]); c, s_ = np.cos(a), np.sin(a)
    rx = c * piv[0] - s_ * piv[1]; ry = s_ * piv[0] + c * piv[1]
    # DHM rot sense is opposite to the viewer yaw (the DHM map is R(+rot)), so rot = -yaw.
    return piv[0] + q["x"] - rx, piv[1] + q["y"] - ry, float(-q["yw"])


def rot_matrix(q):
    """Model-frame rotation R = Rz(yaw) Ry(pitch) Rx(roll) (same matrix as web/index.html makePose)."""
    d = np.pi / 180.0
    ca, sa = np.cos(q["yw"] * d), np.sin(q["yw"] * d)
    cb, sb = np.cos(q["p"] * d), np.sin(q["p"] * d)
    cc, sc = np.cos(q["r"] * d), np.sin(q["r"] * d)
    return np.array([[ca * cb, ca * sb * sc - sa * cc, ca * sb * cc + sa * sc],
                     [sa * cb, sa * sb * sc + ca * cc, sa * sb * cc - ca * sc],
                     [-sb, cb * sc, cb * cc]])


def _pic_nm1(p, U, V, depth, dx, G, N, pitch, halfY, lc, wgH, uc, chipT):
    """(n - 1) at object points (U, V, depth below the top surface). Layers: cladding to core top,
    core (waveguide coverage), lower cladding, bulk chip. Zero outside the chip."""
    nSi, nOx, nCore = _n(p, "pic_bulk_n_1310"), _n(p, "sio2_n_1310"), _n(p, "pic_core_n_1310")
    cov = _pic_cov(p, U, V, dx, G, -depth, uc, wgH)
    Dtot = uc + wgH + lc + chipT
    val = np.where(depth < uc + wgH + lc, (nOx - 1) + (nCore - nOx) * cov, nSi - 1)
    inside = (U <= 0) & (depth >= 0) & (depth <= Dtot) & (np.abs(V) <= halfY)
    return np.where(inside, val, 0.0)


def _mla_nm1(p, U, V, zrel):
    """(n - 1) at MLA object points; zrel = height from the lens axis. Same bodies as _mla_opd."""
    N = p.value("mla", "lens_count")
    pitch = p.value("mla", "lens_pitch_um")
    R = p.value("mla", "lens_radius_um")
    a = p.value("mla", "lens_base_diameter_um") / 2.0
    sag = p.value("mla", "lens_sag_um")
    Gp = p.value("mla", "gap_to_pic_um")
    thk = p.value("mla", "substrate_thickness_um")
    plateH = p.value("mla", "plate_height_um")
    halfY = (N - 1) * pitch / 2 + pitch / 2
    n_l = p.value("mla", "lens_n_1310") or 1.5
    n_s = p.value("mla", "substrate_n_1310") or 1.45
    Cx = Gp - sag + R
    u = Cx - U
    rho2 = np.where(u >= 0, R * R - u * u, a * a)
    rho = np.sqrt(np.clip(np.minimum(rho2, a * a), 0.0, None))
    idx = np.clip(np.round(V / pitch + (N - 1) / 2), 0, N - 1).astype(int)
    ys, up = geometry.core_yz(p, "mla")
    dy, dz = V - ys[idx], zrel - up[idx]
    in_lens = (U >= Gp - sag) & (U <= Gp) & (dy * dy + dz * dz <= rho * rho)
    in_plate = (U > Gp) & (U <= Gp + thk) & (np.abs(V) <= halfY) & (np.abs(zrel) <= plateH / 2)
    return np.where(in_lens, n_l - 1, np.where(in_plate, n_s - 1, 0.0))


def refraction_shift(q, T_um, n=1.4468, piv=(0.0, 0.0, 0.0)):
    """Lateral (x, y) shift of a vertical ray after a tilted parallel slab of thickness T_um (normal to faces)
    with pose q: enter at the bottom face, leave at the top face, both faces tilted by R. Exact vector Snell.
    The emerging ray is vertical again (parallel faces), displaced by p1 = (x, y) of the exit point."""
    R = rot_matrix(q)
    N = R @ np.array([0.0, 0.0, 1.0])            # face normal (points up, toward the sensor)
    if abs(q["p"]) < 1e-12 and abs(q["r"]) < 1e-12:
        return 0.0, 0.0
    d = np.array([0.0, 0.0, 1.0])                 # light travels up from the source
    Nin = -N                                      # normal facing the incident side
    cosi = -float(Nin @ d)
    cosr = np.sqrt(max(0.0, 1.0 - (1.0 - cosi * cosi) / (n * n)))
    dp = d / n + (cosi / n - cosr) * Nin          # refracted direction into the slab
    s_ = T_um / float(N @ dp)                     # path to the top face (plane N.p = T)
    p1 = s_ * dp
    return float(p1[0]), float(p1[1])


def _chord(base, dirv, cons):
    """Exact chord length (world z) of vertical rays inside a box in the object frame. base (3, ny, nx) is the
    object point at world z = 0; the object point at world z is base + dirv * z. cons: (axis, lo, hi) planes."""
    shape = base.shape[1:]
    zl = np.full(shape, -np.inf)
    zh = np.full(shape, np.inf)
    ok = np.ones(shape, dtype=bool)
    for i, lo, hi in cons:
        bi, di = base[i], dirv[i]
        if abs(di) < 1e-12:
            ok &= (bi >= lo) & (bi <= hi)
        else:
            a, b = (lo - bi) / di, (hi - bi) / di
            zl = np.maximum(zl, np.minimum(a, b))
            zh = np.minimum(zh, np.maximum(a, b))
    return np.where(ok, np.clip(zh - zl, 0.0, None), 0.0)


def ray_opd(p, part, X, Y, q, dz_um=0.05, pitch_dx=None, shift=(0.0, 0.0), return_amp=False):
    """OPD (um) of a rigid part with full pose q along vertical rays. Flat faces and layers are exact
    (interval chord of each box, no sampling). Only the waveguide core coverage (PIC) and the lens
    (MLA) are sampled, every dz_um. Rigid plain tilt: no ramp. No refraction here (added as a shift)."""
    R = rot_matrix(q)
    Rt = R.T
    amp_out = np.ones(np.shape(X), dtype=float)
    X = X - shift[0]          # body image moved by the refraction shift: sample the body at X - shift
    Y = Y - shift[1]
    zc = -p.value("pic", "core_height_um")
    ox, oy = part_origin_xy(p, part)
    piv = np.array([ox, oy, zc])
    t = np.array([q["x"], q["y"], q["z"]])
    S = np.stack([X - t[0] - piv[0], Y - t[1] - piv[1], np.full_like(X, -t[2] - piv[2])])
    base = np.tensordot(Rt, S, axes=(1, 0)) + piv[:, None, None]     # object point at world z = 0
    dirv = Rt[:, 2]                                                 # d(object)/d(world z)
    rmax = float(np.hypot(X - piv[0], Y - piv[1]).max())
    ext = rmax * (abs(np.sin(np.deg2rad(q["p"]))) + abs(np.sin(np.deg2rad(q["r"])))) + 5.0
    out = np.zeros_like(X, dtype=float)
    N = p.value("pic", "waveguide_count")
    pitch = p.value("pic", "channel_pitch_um")
    if part == "pic":
        chipT = p.value("pic", "chip_thickness_um")
        lc = p.value("pic", "lower_cladding_um")
        wgH = p.value("pic", "waveguide_height_um")
        uc = max(0.05, p.value("pic", "core_height_um") - wgH / 2)
        nSi, nOx, nCore = _n(p, "pic_bulk_n_1310"), _n(p, "sio2_n_1310"), _n(p, "pic_core_n_1310")
        Dtot = uc + wgH + lc + chipT
        cH = _pic_half_y(p)
        lat = [(0, -np.inf, 0.0), (1, -cH, cH)]                    # facet side x <= 0, chip width
        out += (nSi - 1) * _chord(base, dirv, lat + [(2, -Dtot, -(uc + wgH + lc))])
        out += (nOx - 1) * _chord(base, dirv, lat + [(2, -uc, 0.0)])
        out += (nOx - 1) * _chord(base, dirv, lat + [(2, -(uc + wgH + lc), -(uc + wgH))])
        out += (nOx - 1) * _chord(base, dirv, lat + [(2, -(uc + wgH), -uc)])        # core slab background
        # waveguide core: sampled coverage correction (core contrast, small)
        G = {"wgF": p.value("pic", "waveguide_facet_width_um"), "wgW": p.value("pic", "waveguide_width_um"),
             "taperL": p.value("pic", "waveguide_taper_length_um")}
        dx = pitch_dx if pitch_dx else p.value("dhm", "pixel_um")
        em = float(np.abs(geometry.core_offsets(p, "pic")[:, 1]).max())
        zs_lo, zs_hi = -(uc + wgH) - ext - abs(t[2]) - 1 - em, -uc + ext + abs(t[2]) + 1 + em
        k0, k1 = int(np.floor(zs_lo / dz_um)), int(np.ceil(zs_hi / dz_um))
        for zk in (np.arange(k0, k1) + 0.5) * dz_um:
            Pm = base + dirv[:, None, None] * zk
            inside = (Pm[0] <= 0) & (np.abs(Pm[1]) <= _pic_half_y(p)) & (Pm[2] >= -(uc + wgH) - em) & (Pm[2] <= -uc + em)
            if not np.any(inside):
                continue
            cov = _pic_cov(p, Pm[0], Pm[1], dx, G, Pm[2], uc, wgH)
            out += np.where(inside, (nCore - nOx) * cov, 0.0) * dz_um
    else:
        Gp = p.value("mla", "gap_to_pic_um")
        thk = p.value("mla", "substrate_thickness_um")
        plateH = p.value("mla", "plate_height_um")
        sag = p.value("mla", "lens_sag_um")
        a = p.value("mla", "lens_base_diameter_um") / 2.0
        n_s = p.value("mla", "substrate_n_1310") or 1.45
        n_l = p.value("mla", "lens_n_1310") or 1.5
        pH = _mla_half_y(p)
        plate = [(0, Gp, Gp + thk), (1, -pH, pH), (2, zc - plateH / 2, zc + plateH / 2)]
        dpx = pitch_dx if pitch_dx else p.value("dhm", "pixel_um")
        O_list = []
        for ou in _SUB8 * dpx:
            for ov in _SUB8 * dpx:
                b2 = base.copy(); b2[0] = b2[0] + ou; b2[1] = b2[1] + ov
                O_list.append((n_s - 1) * _chord(b2, dirv, plate))
        opd_plate, amp_plate = _complex_plate(p.value("wavelength_nm") / 1000.0, O_list)
        out += opd_plate                                             # flat plate, complex coverage at edges
        amp_out = amp_plate
        # lens: sampled (curved), only in its x window
        sel = (base[0] >= Gp - sag - ext - 1) & (base[0] <= Gp + ext + 1)
        if np.any(sel):
            ii, jj = np.nonzero(sel)                      # only the lens window
            bs = base[:, ii, jj]
            zs_lo, zs_hi = zc - a - ext - abs(t[2]) - 2, zc + a + ext + abs(t[2]) + 2
            k0, k1 = int(np.floor(zs_lo / dz_um)), int(np.ceil(zs_hi / dz_um))
            acc = np.zeros(ii.size)
            for zk in (np.arange(k0, k1) + 0.5) * dz_um:
                Pm = bs + dirv[:, None] * zk
                acc += _mla_lens_nm1(p, Pm[0], Pm[1], Pm[2] - zc) * dz_um
            out[ii, jj] += acc
    return (out, amp_out) if return_amp else out


def _pic_cov(p, U, V, dx, G, Z, uc, wgH):
    """Waveguide coverage at object points (U along the light, V row, Z height), errors of each core included."""
    """Waveguide core coverage (0..1) at object points (U, V)."""
    cov = np.zeros_like(U)
    hw = _waveguide_halfwidth(U, G)
    for yc, dz in zip(*geometry.core_yz(p, "pic")):
        here = (Z > -(uc + wgH) + dz) & (Z <= -uc + dz)
        cov = np.maximum(cov, np.where(here, np.clip((hw - np.abs(V - yc)) / dx + 0.5, 0.0, 1.0), 0.0))
    return cov


def _mla_lens_nm1(p, U, V, zrel):
    """(n_lens - 1) inside the lenses only (plate handled as an exact slab in ray_opd)."""
    N = p.value("mla", "lens_count")
    pitch = p.value("mla", "lens_pitch_um")
    R = p.value("mla", "lens_radius_um")
    a = p.value("mla", "lens_base_diameter_um") / 2.0
    sag = p.value("mla", "lens_sag_um")
    Gp = p.value("mla", "gap_to_pic_um")
    n_l = p.value("mla", "lens_n_1310") or 1.5
    Cx = Gp - sag + R
    u = Cx - U
    rho2 = np.where(u >= 0, R * R - u * u, a * a)
    rho = np.sqrt(np.clip(np.minimum(rho2, a * a), 0.0, None))
    idx = np.clip(np.round(V / pitch + (N - 1) / 2), 0, N - 1).astype(int)
    ys, up = geometry.core_yz(p, "mla")
    dy, dz = V - ys[idx], zrel - up[idx]
    in_lens = (U >= Gp - sag) & (U <= Gp) & (dy * dy + dz * dz <= rho * rho)
    return np.where(in_lens, n_l - 1, 0.0)


def part_ref_z(p, part, q, x):
    """World height of the part's reference plane (object z = 0) at x, under pose q (zero tilt: q z)."""
    R = rot_matrix(q)
    zc = -p.value("pic", "core_height_um")
    piv = np.array([part_origin_xy(p, part)[0], part_origin_xy(p, part)[1], zc])
    P = np.stack([np.asarray(x, float) - piv[0], np.zeros_like(np.asarray(x, float)) - piv[1],
                  np.full_like(np.asarray(x, float), -piv[2])])
    return (R @ P)[2] + piv[2] + q["z"]


def tilted_propagate(p, part, fpart, x, lam, D, q, width_um=50.0):
    """Propagate one part's field (f - 1) to the sensor for a tilted pose. The part is split into
    overlapping tiles along x (cos^2 windows, sum to 1). Each tile uses its own reference height z_ref
    (exp(i k z_ref) and distance D - z_ref). Net phase ramp of a plain tilt cancels; only the
    distance change (defocus) remains, handled per tile."""
    dx = float(x[1] - x[0])
    xs = x
    out = np.zeros(fpart.shape, dtype=complex)
    hop = width_um / 2.0
    c0 = np.floor(xs.min() / hop) * hop
    centres = np.arange(c0 - hop, xs.max() + 2 * hop, hop)
    for xc in centres:
        w = np.cos(np.pi * np.clip((xs - xc) / (2 * hop), -0.5, 0.5)) ** 2
        w = np.where(np.abs(xs - xc) < hop, w, 0.0)
        if not np.any(w):
            continue
        zr = float(part_ref_z(p, part, q, xc))
        W = np.broadcast_to(w[None, :], fpart.shape) if fpart.ndim == 2 else w
        out += np.exp(1j * 2 * np.pi * zr / lam) * angular_spectrum(fpart * W, dx, D - zr, lam)
    return out


def _mla_pose_xy(p, X, Y, pose=None):
    if pose is not None:
        return _pose_map(X, Y, *pose)
    return _pose_map(X, Y, p.value("dhm", "mla_pose_dx_um"), p.value("dhm", "mla_pose_dy_um"),
                     p.value("dhm", "mla_pose_rot_deg"))


def _mla_opd(p, X, Y, pose=None):
    """MLA side profile seen from the top (light goes along z through the lens and plate).
    Lens: cap along x, lateral radius in (y, z). Along z through (x, y) the chord is 2*sqrt(rho^2 - dy^2),
    where rho is the lateral radius of the cap at that x. Plate: thickness plate_height_um along z."""
    N = p.value("mla", "lens_count")
    pitch = p.value("mla", "lens_pitch_um")
    R = p.value("mla", "lens_radius_um")
    a = p.value("mla", "lens_base_diameter_um") / 2.0
    sag = p.value("mla", "lens_sag_um")
    Gp = p.value("mla", "gap_to_pic_um")
    thk = p.value("mla", "substrate_thickness_um")
    plateH = p.value("mla", "plate_height_um")
    halfY = (N - 1) * pitch / 2 + pitch / 2
    n_l = p.value("mla", "lens_n_1310") or 1.5
    n_s = p.value("mla", "substrate_n_1310") or 1.45
    X, Y = _mla_pose_xy(p, X, Y, pose)
    Cx = Gp - sag + R
    u = Cx - X
    rho2 = np.where(u >= 0, R * R - u * u, a * a)
    rho = np.sqrt(np.clip(np.minimum(rho2, a * a), 0.0, None))
    idx = np.clip(np.round(Y / pitch + (N - 1) / 2), 0, N - 1).astype(int)
    dy = Y - geometry.core_yz(p, "mla")[0][idx]                    # lens height error: no effect on a chord along the view
    in_lens = (X >= Gp - sag) & (X <= Gp) & (np.abs(dy) < rho)
    t_lens = np.where(in_lens, 2.0 * np.sqrt(np.clip(rho * rho - dy * dy, 0.0, None)), 0.0)
    lam = p.value("wavelength_nm") / 1000.0
    k = 2.0 * np.pi / lam
    dxg = float(np.median(np.diff(X[0]))) if X.shape[-1] > 1 else p.value("dhm", "pixel_um")
    # exact pixel coverage of the plate box (overlap length per axis / pixel): continuous in position
    cov = _overlap(X, dxg, Gp, Gp + thk) * _overlap(Y, dxg, -halfY, halfY)
    O = (n_s - 1) * plateH
    T = 1.0 + cov * (np.exp(1j * k * O) - 1.0)                  # complex transmission of the pixel
    full = cov >= 1.0 - 1e-12
    opd_plate = np.where(full, O, np.angle(T) / k)
    amp_plate = np.abs(T)
    return (n_l - 1) * t_lens + opd_plate, amp_plate


def lens_setup(p):
    """None for the lensless DHM. With a microscope lens: the values that follow from it (ideal lens, coherent light,
    air between lens and part). Raises ValueError for values that cannot work."""
    if p.value("dhm", "setup") != "lens":
        return None
    M, NA = p.value("dhm", "lens_magnification"), p.value("dhm", "lens_na")
    cam = p.value("dhm", "lens_camera_pixel_um")
    wide, high = p.value("dhm", "lens_camera_px_wide"), p.value("dhm", "lens_camera_px_high")
    if not (M and M > 0 and NA and 0 < NA < 1 and cam and cam > 0 and wide and high):
        raise ValueError("lens values: magnification and camera pixel above 0, NA between 0 and 1")
    wide, high, dx = int(wide), int(high), cam / M
    if not (64 <= wide <= 4096 and 64 <= high <= 4096):
        raise ValueError("camera pixels must be between 64 and 4096")
    lam = p.value("wavelength_nm") / 1000.0
    return {"M": M, "NA": NA, "dx_um": dx, "nx": high, "ny": wide, "fov_z_um": high * dx, "fov_y_um": wide * dx,
            "resolution_um": lam / NA, "dof_um": lam / (2 * NA ** 2)}


def _facing_gap(p):
    """Gap between the PIC facet and the part that faces it."""
    return p.value("mla", "gap_to_pic_um") if geometry.mla_on(p) else p.value("fau", "gap_to_pic_um")


def lens_view_start(p, lens):
    """Where the lens camera's field starts along x. Centred on the gap; if it is too small to reach the PIC that way,
    it looks at the PIC end instead (the lenses are then out of view). Same rule as lensViewStart in web/index.html."""
    x0 = _facing_gap(p) / 2 - lens["fov_z_um"] / 2
    return x0 if x0 <= -20.0 else -lens["fov_z_um"] / 2


def _tilted(pose):
    return bool(pose) and any(abs(pose[n]["p"]) > 1e-9 or abs(pose[n]["r"]) > 1e-9 for n in ("pic", "mla", "fau") if n in pose)


def lens_filter(field, dx, NA, lam, pad=128):
    """Ideal coherent lens: only spatial frequencies up to NA / wavelength reach the camera."""
    f = np.pad(field, pad, mode="reflect")
    fx, fy = np.fft.fftfreq(f.shape[1], d=dx), np.fft.fftfreq(f.shape[0], d=dx)
    F = np.fft.fft2(f)
    F[(fx[None, :] ** 2 + fy[:, None] ** 2) > (NA / lam) ** 2] = 0
    return np.fft.ifft2(F)[pad:-pad, pad:-pad]


def _fau_opd(p, X, Y):
    """FAU as a thin sheet seen from above: glass block, a glue layer one fibre thick, fibre claddings and cores."""
    x0, L = geometry.fau_face_x(p), p.value("fau", "block_length_um")
    n_glass, n_glue = _n(p, "fau_glass_n_1310"), _n(p, "fau_glue_n_1310")
    n_clad, n_core = _n(p, "smf28_clad_n_1310"), _n(p, "fiber_core_n_1310")
    block = (X >= x0) & (X <= x0 + L) & (np.abs(Y) <= geometry.fau_half_y(p))
    d_clad = p.value("fau", "cladding_diameter_um")

    def chord(a):
        out = np.zeros_like(X)
        for yc in geometry.core_yz(p, "fau")[0]:
            out = np.maximum(out, 2.0 * np.sqrt(np.clip(a * a - (Y - yc) ** 2, 0.0, None)))
        return out

    opd = ((n_glass - 1) * (p.value("fau", "block_height_um") - d_clad) + (n_glue - 1) * d_clad
           + (n_clad - n_glue) * chord(d_clad / 2.0) + (n_core - n_clad) * chord(p.value("fau", "core_diameter_um") / 2.0))
    return np.where(block, opd, 0.0)


def object_parts(p, pixel_um=None, include_mla=True, pose=None):
    """Per-part object on the top-view grid: (x, y, opd_pic, amp_pic, opd_mla, amp_mla, z_pic, z_mla).
    PIC for x<=0, air gap, MLA for x>Gp-sag. z_* = viewer Z offset (um, up = toward sensor)."""
    lam = p.value("wavelength_nm") / 1000.0
    fov = p.value("dhm", "fov_x_um")
    dx = pixel_um if pixel_um else p.value("dhm", "pixel_um")
    N = p.value("pic", "waveguide_count")
    pitch = p.value("pic", "channel_pitch_um")
    halfY = (N - 1) * pitch / 2 + 2 * pitch
    G = {"wgF": p.value("pic", "waveguide_facet_width_um"), "wgW": p.value("pic", "waveguide_width_um"),
         "taperL": p.value("pic", "waveguide_taper_length_um")}
    chipT = p.value("pic", "chip_thickness_um")
    lc = p.value("pic", "lower_cladding_um")
    wgH = p.value("pic", "waveguide_height_um")
    uc = max(0.05, p.value("pic", "core_height_um") - wgH / 2)
    mla = geometry.mla_on(p)            # off: the second part ("_mla" names below) is the FAU
    other = "mla" if mla else "fau"
    far = (p.value("mla", "gap_to_pic_um") + p.value("mla", "substrate_thickness_um") + 40.0) if mla \
        else geometry.fau_face_x(p) + fov
    xmax = far if include_mla else 0.0
    x = -fov + dx * (np.arange(int(round((fov + xmax) / dx))) + 0.5)
    y = -halfY + dx * (np.arange(int(round(2 * halfY / dx))) + 0.5)
    lens = None if pixel_um else lens_setup(p)
    if lens:                      # the camera sees only its own field, centred on the gap between PIC and MLA
        k = 2 if _tilted(pose) else 1       # a tilted part is calculated on 2 x 2 camera pixels, to fit a normal PC
        dx = k * lens["dx_um"]
        x = lens_view_start(p, lens) + dx * (np.arange(lens["nx"] // k) + 0.5)
        y = -lens["fov_y_um"] / 2 + dx * (np.arange(lens["ny"] // k) + 0.5)
    X, Y = np.meshgrid(x, y, indexing="xy")
    pic_pose, mla_pose = None, None
    if pose is not None:
        chipL = p.value("pic", "chip_length_um")
        if "pic" in pose:
            pic_pose = dhm_pose_from_viewer(pose["pic"], part_origin_xy(p, "pic"))
        if other in pose:
            mla_pose = dhm_pose_from_viewer(pose[other], part_origin_xy(p, other))
    Xp, Yp = X, Y
    if pic_pose is not None:
        Xp, Yp = _pose_map(X, Y, *pic_pose)
    opd_p = np.where((Xp <= 0) & (np.abs(Yp) <= _pic_half_y(p)), _pic_opd(p, Xp, Yp, dx, G, N, pitch, chipT, lc, wgH, uc), 0.0)
    if include_mla and mla:
        opd_m, amp_m_fac = _mla_opd(p, X, Y, pose=mla_pose)
    elif include_mla:
        Xf, Yf = (X, Y) if mla_pose is None else _pose_map(X, Y, *mla_pose)
        opd_m, amp_m_fac = _fau_opd(p, Xf, Yf), np.ones_like(opd_p)
    else:
        opd_m, amp_m_fac = np.zeros_like(opd_p), np.ones_like(opd_p)
    if pose is not None and "pic" in pose and (abs(pose["pic"]["p"]) > 1e-9 or abs(pose["pic"]["r"]) > 1e-9):
        T_pic = p.value("pic", "chip_thickness_um") + p.value("pic", "core_height_um") + p.value("pic", "waveguide_height_um") / 2
        sh = refraction_shift(pose["pic"], T_pic)
        opd_p = ray_opd(p, "pic", X, Y, pose["pic"], pitch_dx=dx, shift=sh)
    if pose is not None and include_mla and mla and "mla" in pose and (abs(pose["mla"]["p"]) > 1e-9 or abs(pose["mla"]["r"]) > 1e-9):
        sh = refraction_shift(pose["mla"], p.value("mla", "plate_height_um"))
        opd_m, amp_m_fac = ray_opd(p, "mla", X, Y, pose["mla"], pitch_dx=dx, shift=sh, return_amp=True)
    alpha = p.value("dhm", "alpha_per_cm") * 1e-4
    amp_p = np.exp(-0.5 * alpha * opd_p)
    amp_m = amp_m_fac * np.exp(-0.5 * alpha * opd_m)
    z_p = float(pose["pic"].get("z", 0.0)) if pose and "pic" in pose else 0.0
    z_m = float(pose[other].get("z", 0.0)) if pose and other in pose else 0.0
    return x, y, opd_p, amp_p, opd_m, amp_m, z_p, z_m


def object_opd(p, pixel_um=None, include_mla=True, pose=None):
    """Object OPD (um) on the top-view grid: PIC for x<=0, air gap, MLA for x>Gp-sag (sum of parts)."""
    x, y, opd_p, amp_p, opd_m, amp_m, _, _ = object_parts(p, pixel_um, include_mla, pose)
    opd = opd_p + opd_m
    amp = amp_p * amp_m
    lam = p.value("wavelength_nm") / 1000.0
    return x, y, opd, amp, lam


def pic_object(p, pixel_um=None):
    """Return (x, y, opd_um, amp) for the PIC field of view (facet region, top view)."""
    lam = p.value("wavelength_nm") / 1000.0
    fov = p.value("dhm", "fov_x_um")
    dx = pixel_um if pixel_um else p.value("dhm", "pixel_um")
    N = p.value("pic", "waveguide_count")
    pitch = p.value("pic", "channel_pitch_um")
    halfY = (N - 1) * pitch / 2 + 2 * pitch
    G = {
        "wgF": p.value("pic", "waveguide_facet_width_um"),
        "wgW": p.value("pic", "waveguide_width_um"),
        "taperL": p.value("pic", "waveguide_taper_length_um"),
    }
    chipT = p.value("pic", "chip_thickness_um")
    lc = p.value("pic", "lower_cladding_um")
    wgH = p.value("pic", "waveguide_height_um")
    coreDepth = p.value("pic", "core_height_um")
    uc = max(0.05, coreDepth - wgH / 2)

    x = -fov + dx * (np.arange(int(round(fov / dx))) + 0.5)      # x from -fov to 0
    y = -halfY + dx * (np.arange(int(round(2 * halfY / dx))) + 0.5)
    X, Y = np.meshgrid(x, y, indexing="xy")                      # shape (ny, nx)

    nSi, nOx = _n(p, "pic_bulk_n_1310"), _n(p, "sio2_n_1310")
    nCore = _n(p, "pic_core_n_1310")
    # core layer: silicon under each waveguide (area coverage by linear sub-pixel estimate), SiO2 elsewhere
    core_cov = np.zeros_like(X)
    hw = _waveguide_halfwidth(X, G)
    for yc in geometry.core_yz(p, "pic")[0]:
        d = hw - np.abs(Y - yc)                                  # >0 inside waveguide
        core_cov = np.maximum(core_cov, np.clip(d / dx + 0.5, 0.0, 1.0))
    opd = ((nSi - 1) * chipT + (nOx - 1) * lc + (nOx - 1) * uc
           + ((nCore - 1) * core_cov + (nOx - 1) * (1 - core_cov)) * wgH)
    alpha = p.value("dhm", "alpha_per_cm") * 1e-4               # 1/um
    amp = np.exp(-0.5 * alpha * (chipT + lc + wgH + uc)) * np.ones_like(opd)
    return x, y, opd, amp, lam


def phase_wrapped(opd_um, lam_um):
    return np.angle(np.exp(1j * 2 * np.pi * opd_um / lam_um))


def angular_spectrum(field, dx_um, z_um, lam_um):
    """Free-space propagation of a sampled field over z (angular spectrum, evanescent cut)."""
    ny, nx = field.shape
    fx = np.fft.fftfreq(nx, d=dx_um)
    fy = np.fft.fftfreq(ny, d=dx_um)
    FX, FY = np.meshgrid(fx, fy, indexing="xy")
    arg = (1.0 / lam_um) ** 2 - FX ** 2 - FY ** 2
    prop = arg > 0
    kz = np.sqrt(np.where(prop, arg, 0.0))
    H = np.where(prop, np.exp(1j * 2 * np.pi * z_um * kz), 0.0)
    return np.fft.ifft2(np.fft.fft2(field) * H)


def simulate(p, seed=None, pixel_um=None, pose=None):
    """Return dict with object amplitude/phase and sensor intensity (noisy) on the grid."""
    x, y, opd_p, amp_p, opd_m, amp_m, z_p, z_m = object_parts(
        p, pixel_um, include_mla=bool(p.value("dhm", "include_mla")), pose=pose)
    lam = p.value("wavelength_nm") / 1000.0
    opd = opd_p + opd_m
    amp = amp_p * amp_m
    dx = float(x[1] - x[0])
    # each part is propagated over its own distance: D - Z (Z up = toward the sensor).
    # Air is field 1 and is propagated once, at D; the parts add as (field - 1).
    lens = None if pixel_um else lens_setup(p)
    z = 0.0 if lens else p.value("dhm", "sensor_distance_um")        # with a lens the camera sees the focus plane
    # incident plane wave has phase k*Z at height Z (uniform shift = global phase, cancels with propagation)
    fp0 = amp_p * np.exp(1j * 2 * np.pi * opd_p / lam) - 1.0
    fm0 = amp_m * np.exp(1j * 2 * np.pi * opd_m / lam) - 1.0
    def tilted(part):
        return pose is not None and part in pose and (abs(pose[part]["p"]) > 1e-9 or abs(pose[part]["r"]) > 1e-9)
    if tilted("pic"):
        term_p = tilted_propagate(p, "pic", fp0, x, lam, z, pose["pic"])
    else:
        term_p = angular_spectrum(np.exp(1j * 2 * np.pi * z_p / lam) * fp0, dx, z - z_p, lam)
    other = "mla" if geometry.mla_on(p) else "fau"
    if tilted(other):
        term_m = tilted_propagate(p, other, fm0, x, lam, z, pose[other])
    else:
        term_m = angular_spectrum(np.exp(1j * 2 * np.pi * z_m / lam) * fm0, dx, z - z_m, lam)
    field_s = angular_spectrum(np.ones_like(fp0), dx, z, lam) + term_p + term_m
    if lens:
        field_s = lens_filter(field_s, dx, lens["NA"], lam)
    I = np.abs(field_s) ** 2
    rng = np.random.default_rng(p.value("sampling", "seed") if seed is None else seed)
    sigma = p.value("dhm", "noise_frac") * I.mean()
    I_noisy = np.clip(I + rng.normal(0.0, sigma, I.shape), 0.0, None)
    return {
        "x": x, "y": y, "dx_um": dx, "lam_um": lam,
        "opd_um": opd, "obj_amp": amp, "obj_phase_wrapped": phase_wrapped(opd, lam),
        "sensor_I": I, "sensor_I_noisy": I_noisy, "z_um": z, "lens": lens,
    }


def summary(p, out):
    lam = out["lam_um"]
    opd = out["opd_um"]
    cycles = opd.max() / lam
    cycles_min = opd.min() / lam
    return {
        "wavelength_nm": lam * 1000,
        "grid_dx_um": out["dx_um"],
        "grid_shape": list(out["opd_um"].shape),
        "opd_um_min": float(opd.min()), "opd_um_max": float(opd.max()),
        "phase_cycles_max": float(cycles), "phase_cycles_min": float(cycles_min),
        "sensor_distance_um": out["z_um"],
        "nyquist_period_um": 2 * out["dx_um"],
        "limit_note": "one image gives total OPD only: top and bottom surfaces are not separable",
        "assumed": ["fov_x_um", "pixel_um", "sensor_distance_um", "noise_frac", "alpha_per_cm"],
    }


def to_png_gray(path, arr):
    """Save a 2-D array as an 8-bit grey PNG (min-max scaled)."""
    from PIL import Image
    a = np.asarray(arr, dtype=float)
    lo, hi = np.nanmin(a), np.nanmax(a)
    img = np.zeros(a.shape, dtype=np.uint8) if hi <= lo else ((a - lo) / (hi - lo) * 255).astype(np.uint8)
    Image.fromarray(img[::-1]).save(path)   # y up


def alias_mask(p, x, y, dx, lam):
    """True where the MLA phase changes by more than pi across one sample (unresolved, aliased).
    Gradient of the OPD is sampled at 5 x 5 points inside each sample (same as a finer grid, locally)."""
    Gp = p.value("mla", "gap_to_pic_um"); sag = p.value("mla", "lens_sag_um")
    ny, nx = len(y), len(x)
    mask = np.zeros((ny, nx), bool)
    if not geometry.mla_on(p):              # no lens rims to resolve
        return mask
    cols = np.where((x > Gp - sag - 2) & (x < Gp + 2))[0]
    if cols.size == 0:
        return mask
    xc = np.broadcast_to(x[cols][None, :], (ny, cols.size))
    yc = np.broadcast_to(y[:, None], (ny, cols.size))
    h = 0.05
    gmax = np.zeros((ny, cols.size))
    sub = np.linspace(-0.5, 0.5, 5) * dx
    for sx in sub:
        for sy in sub:
            X = xc + sx
            Y = yc + sy
            gx = (_mla_opd(p, X + h, Y)[0] - _mla_opd(p, X - h, Y)[0]) / (2 * h)
            gy = (_mla_opd(p, X, Y + h)[0] - _mla_opd(p, X, Y - h)[0]) / (2 * h)
            gmax = np.maximum(gmax, np.hypot(gx, gy))
    phase_change = 2 * np.pi / lam * gmax * dx
    mask[:, cols] = phase_change > np.pi
    return mask


def reconstruct(p, out, seed=None):
    """Assumed reconstructed complex field: blur to resolution, add amplitude and phase noise.
    Outputs: amplitude, wrapped phase, background-referenced wrapped phase (bare PIC = 0) and
    phase unwrapped along y. Units: um, rad. Relative map only (no absolute phase reference)."""
    from scipy.ndimage import gaussian_filter
    dx, lam, x = out["dx_um"], out["lam_um"], out["x"]
    lens = out.get("lens")
    R = lens["resolution_um"] if lens else p.value("dhm", "resolution_um")
    sigma_px = (R / 2.355) / dx
    field = out["obj_amp"] * np.exp(1j * 2 * np.pi * out["opd_um"] / lam)
    if lens:
        blurred = lens_filter(field, dx, lens["NA"], lam)
    else:
        blurred = gaussian_filter(field.real, sigma_px) + 1j * gaussian_filter(field.imag, sigma_px)
    rng = np.random.default_rng(p.value("sampling", "seed") if seed is None else seed)
    amp = np.abs(blurred) * (1 + rng.normal(0, p.value("dhm", "amp_noise_frac"), blurred.shape))
    phase = np.angle(blurred) + rng.normal(0, p.value("dhm", "phase_noise_rad"), blurred.shape)
    wrapped = np.angle(np.exp(1j * phase))
    opd = out["opd_um"]
    pic = np.broadcast_to(x[None, :] < 0, opd.shape)
    chip = pic & (opd > 0)                      # inside the chip (outside the chip width OPD is 0)
    bare = chip & (opd - np.min(opd[chip], initial=np.inf) < 1e-3)
    if not chip.any():                          # the PIC is not in the picture (moved out of view): use the air
        bare = opd == 0
    ref = np.angle(np.mean(np.exp(1j * wrapped[bare]))) if bare.any() else 0.0
    rel = np.angle(np.exp(1j * (wrapped - ref)))
    unwrapped = np.unwrap(rel, axis=0)
    dOPD = (p.value("materials", "pic_core_n_1310") - p.value("materials", "sio2_n_1310")) * p.value("pic", "waveguide_height_um")
    step = 2 * np.pi * dOPD / lam
    alias = alias_mask(p, x, out["y"], dx, lam)
    return {"amp": amp, "phase_wrapped": wrapped, "phase_rel": rel, "phase_unwrapped_rel": unwrapped,
            "alias": alias, "alias_fraction": float(alias.mean()),
            "reference": "PIC bare" if chip.any() else "air", "resolution_um": R, "sigma_px": sigma_px, "wg_step_rad": step,
            "phase_noise_rad": p.value("dhm", "phase_noise_rad"),
            "snr_wg": step / p.value("dhm", "phase_noise_rad")}


def export_mat(path, p, out, rec):
    """Matlab .mat with the reconstructed field, pixel size and wavelength (same reader for lab data)."""
    from scipy.io import savemat
    savemat(path, {
        "amplitude": rec["amp"], "phase_wrapped": rec["phase_wrapped"], "phase_rel": rec["phase_rel"],
        "phase_unwrapped_rel": rec["phase_unwrapped_rel"],
        "pixel_um": float(out["dx_um"]), "wavelength_um": float(out["lam_um"]),
        # global axes: columns run along Z, rows along Y. axis_signs = model (y, x) direction of (Y, Z)
        "z_um": axes.basis("global")[2, 0] * out["x"], "y_um": axes.basis("global")[1, 1] * out["y"],
        "axis_signs": np.array([axes.basis("global")[1, 1], axes.basis("global")[2, 0]]),
        "axes": axes.describe() + "; image: columns = Z, rows = Y",
        "resolution_um": float(rec["resolution_um"]),
        "phase_noise_rad": float(rec["phase_noise_rad"]),
        "alias": rec["alias"].astype(np.uint8),
        "channel_array_half_um": float(_channel_half_um(p)),      # simulated only: limits waveguide search
        "setup": ("transmission, IR from below, " + (f"lens {out['lens']['M']:g}x NA {out['lens']['NA']:g}" if out.get("lens")
                  else "lensless sensor on top") + ", top view; PIC + gap + " + ("MLA" if geometry.mla_on(p) else "FAU") + " (assumed)"),
    }, do_compression=True)


def mat_grid(m):
    """Column and row positions of a .mat in the model frame. Files without axis_signs: z_um means
    -model x (commit 95faa16), x_um means model x (older)."""
    if "z_um" not in m:
        return m["x_um"].squeeze(), m["y_um"].squeeze()
    sy, sz = np.ravel(m["axis_signs"]) if "axis_signs" in m else (1.0, -1.0)
    return sz * m["z_um"].squeeze(), sy * m["y_um"].squeeze()


def true_width_um(p, x_um):
    """Waveguide width at x (x<=0): 3 um at the facet, linear taper over taper length, 0.5 um channel."""
    w1, w2 = p.value("pic", "waveguide_facet_width_um"), p.value("pic", "waveguide_width_um")
    L = p.value("pic", "waveguide_taper_length_um")
    t = min(1.0, max(0.0, -x_um / L))
    return w1 + (w2 - w1) * t


def readback(path, x_col_um=-100.0, thr_rad=0.22):
    """Read the .mat back. Reports waveguides at one PIC column and the limits of one top view."""
    from scipy.io import loadmat
    from scipy.ndimage import gaussian_filter1d
    m = loadmat(path)
    dx = float(m["pixel_um"].squeeze())
    lam = float(m["wavelength_um"].squeeze())
    x, y = mat_grid(m)
    rel = m["phase_rel"]
    col = int(np.argmin(np.abs(x - x_col_um)))
    prof = rel[:, col]
    # a waveguide is only about 0.33 rad high, so single-pixel noise (0.05 rad) is averaged out before the threshold
    on = gaussian_filter1d(prof, 1.0) > thr_rad
    segs, start = [], None
    for i, v in enumerate(on):
        if v and start is None:
            start = i
        if (not v) and start is not None:
            segs.append((start, i - 1))
            start = None
    if start is not None:
        segs.append((start, len(on) - 1))
    # waveguides lie inside the channel array; segments further out are chip-edge steps, not waveguides
    if "channel_array_half_um" in m:                        # simulated files only
        half = float(m["channel_array_half_um"].squeeze())
        segs = [(a, b) for a, b in segs if abs(0.5 * (y[a] + y[b])) <= half]
    centers = np.array([0.5 * (y[a] + y[b]) for a, b in segs])
    widths = np.array([(b - a + 1) * dx for a, b in segs])
    pitch = float(np.median(np.diff(centers))) if len(centers) > 1 else float("nan")
    return {
        "pixel_um": dx, "wavelength_um": lam, "column_x_um": float(x[col]),
        "waveguides_found": len(segs),
        "pitch_um": pitch,
        "width_um_threshold_segment": float(np.median(widths)) if len(widths) else float("nan"),
        "phase_step_rad": float(np.median(prof[on])) if on.any() else float("nan"),
        "recoverable": ["waveguide count", "channel pitch (peak centres)",
                        "waveguide width, broadened by resolution", "phase step above noise"],
        "not_recoverable_from_one_top_view": [
            "absolute index and thickness separately (only total OPD)",
            "which surface is top or bottom (one image is a sum along X, the height)",
            "absolute phase reference (wrapped; relative only)",
            "lens shape seen from the front (side profile only)",
            "waveguide width below the resolution",
        ],
    }


def save_figure(path, arr, title, unit, extent_um, mask=None, fmt="PNG", other="MLA"):
    """PNG with title, colour bar (min/max), a 100 um scale bar and the global axes.
    Top view: image right = model +x (PIC to MLA), image up = model +y."""
    from PIL import Image, ImageDraw, ImageFont
    a = np.asarray(arr, dtype=float)
    lo, hi = float(np.nanpercentile(a, 0.5)), float(np.nanpercentile(a, 99.5))
    if hi <= lo:
        hi = lo + 1e-9
    t = np.clip((a - lo) / (hi - lo), 0, 1)
    stops = np.array([[68, 1, 84], [59, 82, 139], [33, 145, 140], [94, 201, 98], [253, 231, 37]], float)
    idx = t * (len(stops) - 1)
    i0 = np.floor(idx).astype(int).clip(0, len(stops) - 2)
    f = (idx - i0)[..., None]
    rgb = (stops[i0] * (1 - f) + stops[i0 + 1] * f).astype(np.uint8)
    if mask is not None:
        rgb[np.asarray(mask, bool)] = (200, 200, 200)   # grey: unresolved (aliased), not trustworthy
    img = Image.fromarray(rgb[::-1])
    W, H = img.size
    k = max(1, int(round(800 / max(W, 1))))
    img = img.resize((W * k, H * k), Image.NEAREST)
    pad, bar_w = 60, 24
    canvas = Image.new("RGB", (img.size[0] + pad * 2 + bar_w + 90, img.size[1] + 90), "white")
    canvas.paste(img, (pad, 50))
    d = ImageDraw.Draw(canvas)
    font = ImageFont.load_default()
    d.text((pad, 10), f"{title}  [{unit}]", fill="black", font=font)
    bx0, by0 = img.size[0] + pad + 20, 50
    for j in range(img.size[1]):
        v = 1 - j / max(1, img.size[1] - 1)
        ii = v * (len(stops) - 1)
        q = min(int(ii), len(stops) - 2)
        c = stops[q] * (1 - (ii - q)) + stops[q + 1] * (ii - q)
        d.line([(bx0, by0 + j), (bx0 + bar_w, by0 + j)], fill=tuple(int(z) for z in c))
    d.text((bx0 + bar_w + 6, by0), f"{hi:.3g}", fill="black", font=font)
    d.text((bx0 + bar_w + 6, by0 + img.size[1] - 12), f"{lo:.3g}", fill="black", font=font)
    sb_px = int(round(100.0 / extent_um * img.size[0])) if extent_um > 0 else 0
    yb = canvas.size[1] - 20
    d.line([(pad, yb), (pad + sb_px, yb)], fill="black", width=3)
    d.text((pad, yb + 6), "100 um", fill="black", font=font)
    B = axes.basis("global")
    zr, yu = int(B[2, 0]), int(B[1, 1])                           # +1: Z to the right, Y up; -1: the other way
    ox, oy = pad + img.size[0] - 30, yb + (10 if yu > 0 else -10)
    for (ex, ey), name, tx, ty in (((34 * zr, 0), "Z", 43 if zr > 0 else -48, -6), ((0, -22 * yu), "Y", 7, -26 if yu > 0 else 16)):
        d.line([(ox, oy), (ox + ex, oy + ey)], fill="black", width=2)
        ux, uy = np.sign(ex), np.sign(ey)
        d.polygon([(ox + ex + ux * 5, oy + ey + uy * 5), (ox + ex + uy * 4, oy + ey + ux * 4), (ox + ex - uy * 4, oy + ey - ux * 4)], fill="black")
        d.text((ox + tx, oy + ty), name, fill="black", font=font)
    d.text((pad + 90, yb + 6), f"Top view, global axes. Z = along the light, {'PIC to ' + other if zr > 0 else other + ' to PIC'}. X points at you.", fill="black", font=font)
    if mask is not None and np.any(mask):
        d.text((pad, 26), "grey = unresolved at this sampling (phase jump > pi per sample): not trustworthy", fill="black", font=font)
    canvas.save(path, format=fmt)


def pose_notes(pose, p):
    """Plain notes on what limits the DHM image at this pose, model frame (shown in the app)."""
    notes = []
    lam = p.value("wavelength_nm") / 1000.0
    H, n = p.value("mla", "plate_height_um"), p.value("mla", "substrate_n_1310") or 1.45
    mla = geometry.mla_on(p)
    other, H = ("mla", H) if mla else ("fau", p.value("fau", "block_height_um"))
    contrast = 2.0 * abs(np.sin(np.pi * (n - 1) * H / lam))
    if mla and contrast < 0.2:
        notes.append(f"MLA plate edge almost invisible: {(n - 1) * H / lam:.2f} phase cycles through {H:g} um of glass, "
                     f"close to a whole number. A height change of about {lam / (n - 1) / 2:.1f} um brings it back.")
    top = -p.value("pic", "core_height_um") + H / 2 + (pose[other]["z"] if pose and other in pose else 0.0)
    room = p.value("dhm", "sensor_distance_um") - top
    lens = lens_setup(p)
    if lens:
        whose = ("the DHM team's lens, used by them at 638 nm" if (lens["M"], lens["NA"]) == (10, 0.28) else "our assumption")
        notes.append(f"Lens {lens['M']:g}x, NA {lens['NA']:g} ({whose}): an ideal lens is assumed at "
                     f"{lam * 1000:g} nm. The camera sees {lens['fov_z_um']:.0f} um along Z by {lens['fov_y_um']:.0f} um along Y.")
        if _tilted(pose):
            notes.append(f"Because a part is tilted, the image is calculated at {2 * lens['dx_um']:.2f} um, not at the camera pixel.")
    elif room < 100:
        notes.append(f"{other.upper()} top is only {room:.1f} um below the sensor (assumed distance)." if room > 0 else
                     f"{other.upper()} top is {-room:.1f} um above the sensor: this setup is not possible.")
    notes.append("Model treats each part as a thin sheet. For a part this tall the real edge can shift by several um.")
    for part, T in (("pic", p.value("pic", "chip_thickness_um")), (other, H)):
        q = pose.get(part) if pose else None
        if q and max(abs(q["p"]), abs(q["r"])) > 1e-9:
            th = np.deg2rad(max(abs(q["p"]), abs(q["r"])))
            notes.append(f"{part.upper()} tilt smears its edge over {T * np.sin(th):.1f} um.")
    q = pose.get("fau") if pose else None
    if mla and q and any(abs(q[k]) > 1e-9 for k in ("x", "y", "z", "p", "yw", "r")):
        notes.append("FAU is not in the DHM model.")
    return notes


# Acceptance limits from the SWIR DHM handoff v5 (2026-12-15 report, Sections 4-5, Case 1 tolerance and
# Case 2 DHM limit). Used as acceptance checks only, never as model inputs. Z in um, angles in deg.
# The letters here are the HANDOFF's own: its Z = light, X = along the row, Y = chip normal. App: Z, Y, X.
ACCEPTANCE_V5 = {
    "source": "SWIR_DHM_Coarse_to_Fine_Handoff_v5.md, Sec. 5 table (Case 1 tolerance, Case 2 DHM limit)",
    "Z": {"case1": 2.37, "case2": "1.42 to 1.61", "unit": "um"},
    "pitch": {"case1": 0.270, "case2": 0.250, "unit": "deg"},
    "yaw": {"case1": 0.139, "case2": "0.119 to 0.121", "unit": "deg"},
    "roll": {"case1": 0.056, "case2": 0.036, "unit": "deg"},
    "X": {"case1": "radial X-Y <= 9.2 um for direct first light; |X| < 63.5 um (half pitch)",
          "case2": "X only through PIC fiducials (conditional)", "unit": "um"},
    "Y": {"case1": "same radial limit 9.2 um",
          "case2": "not verifiable top-down",
          "why": ("Y-only datum terms (FAU lid-to-core height, Corning block thickness +-0.1 mm, PIC coupler depth) "
                  "are not in the uncertainty budget, and the top view cannot see them. The coarse Y error must land "
                  "inside the fine-scan capture range, or a side view, per-part core map or wide Y scan is needed.")},
    "cases": ("Case 1 = tolerance the link budget allows (v5 Sec. 4). Case 2 = acceptance limit for the DHM "
              "measurement with per-part calibration, i.e. what remains after the DHM's own uncertainty (v5 Sec. 5)."),
    "note": "Design proposals to verify on hardware, not vendor or standard values.",
}


# The check while the MLA is hidden: FAU facing the PIC. Limits of the 2 dB coarse case (CD, round 58).
ALIGNMENT_CHECK_FAU = {
    "title": "2 dB coarse",
    "rows": [
        {"key": "z", "keys": ["z"], "name": "Z (gap)", "limit": 2.36, "unit": "um",
         "from": "Coupling Loss and Handoff deck, slide 14: gap 17.6 +/- 2.36 um"},
        {"key": "xy", "keys": ["x", "y"], "name": "X and Y (side)", "limit": 9.2, "unit": "um",
         "from": "slide 14: first light only. This is not a 2 dB limit; 9.2 um sideways alone loses about 17 dB"},
        {"key": "p", "keys": ["p"], "name": "Pitch", "limit": 0.271, "unit": "deg", "from": "slide 14"},
        {"key": "yw", "keys": ["yw"], "name": "Yaw", "limit": 0.139, "unit": "deg", "from": "slide 14"},
        {"key": "r", "keys": ["r"], "name": "Roll", "limit": 0.082, "unit": "deg", "from": "slide 14"},
    ],
    "note": ("Coarse alignment, 2 dB, one axis at a time (errors together add up). The deck assumes a standard fibre "
             "(9.2 um spot) glued straight to the chip edge, 1310 nm, 16 channels, no lens array. Our PIC has an "
             "assumed 6 um spot, so the real loss is larger. X and Y count together."),
}


# The app's alignment check (CD, round 32): limits for 1 dB loss in the relay PIC core -> lens -> lens -> fibre,
# calculated in CPO\\Software\\Plan\\2026-12-24-Alignment_Plan_After_DHM.md, section 8, in the APP axes
# (Z = light, Y = along the row, X = up). They replace the handoff v5 limits, which were for a fibre array facing the PIC.
ALIGNMENT_CHECK = {
    "rows": [
        {"key": "z", "keys": ["z"], "name": "Z (light)", "limit": 22.0, "unit": "um",
         "from": "how far the core may be from the lens focus: about the Rayleigh length of a 6 um spot at 1310 nm (21.6 um)"},
        {"key": "xy", "keys": ["x", "y"], "name": "X and Y (side)", "limit": 1.44, "unit": "um",
         "from": "0.24 x the 6 um spot; agrees with Gradkowski 2025 (paper 23)"},
        {"key": "p", "keys": ["p"], "name": "Pitch", "limit": 0.24, "unit": "deg",
         "from": "a tilt moves the spot by focal length (350 um) x angle, up to 1.44 um"},
        {"key": "yw", "keys": ["yw"], "name": "Yaw", "limit": 0.24, "unit": "deg", "from": "as pitch"},
        {"key": "r", "keys": ["r"], "name": "Roll", "limit": 0.043, "unit": "deg",
         "from": "16 channels at 127 um span 1905 um: the end channel moves 1.44 um"},
    ],
    "note": ("Calculated for 1 dB loss, one axis at a time (errors together add up). Assumed: a 6 um light spot "
             "(from the 6 um core, not measured), two equal ideal lenses of f = 350 um, core and fibre at their focus, "
             "1310 nm. Not vendor or standard values. X and Y count together, as distance from the light axis."),
}


def dhm_bundle(p, pose=None):
    """Everything the app panel needs: summary, reconstructed images (PNG bytes, base64) and notes.
    pose is in the model frame."""
    import base64
    import io
    out = simulate(p, pose=pose)
    rec = reconstruct(p, out)
    ext = float(out["x"][-1] - out["x"][0])
    figs = {}
    lens = out["lens"]
    how = f", lens {lens['M']:g}x NA {lens['NA']:g}" if lens else ", lensless"
    for key, arr, title, unit, mask in [
        ("amplitude", rec["amp"], "Amplitude (assumed noise)", "a.u.", rec["alias"]),
        ("phase_wrapped", rec["phase_wrapped"], "Phase, wrapped", "rad", rec["alias"]),
        ("phase_rel", rec["phase_rel"], f"Phase, {rec['reference']} = 0", "rad", rec["alias"]),
    ]:
        buf = io.BytesIO()
        save_figure(buf, arr, title + how, unit, ext, mask=mask, fmt="PNG",
                    other="MLA" if geometry.mla_on(p) else "FAU")
        figs[key] = base64.b64encode(buf.getvalue()).decode("ascii")
    s = summary(p, out)
    s["wg_step_rad"] = rec["wg_step_rad"]
    s["snr_wg"] = rec["snr_wg"]
    s["alias_fraction"] = rec["alias_fraction"]
    s["noise_rad"] = rec["phase_noise_rad"]
    s["resolution_um"] = rec["resolution_um"]
    s["lens"] = lens
    return {"summary": s, "images": figs, "pose_notes": pose_notes(pose, p), "targets": ACCEPTANCE_V5}


def _edge_1d(u, coords, plate_side, contrast_min=0.2, half_w=6):
    """Sub-pixel edge on the complex field u along coords (uniform step). plate_side = +1 when the plate is
    at higher coords than the air. Coverage c_i = Re((u_i - a) / (b - a)) is the plate fraction of pixel i,
    so the edge is x_end - dx * sum(c_i). Returns (edge position, contrast |b - a|), or (nan, contrast) when
    the plate and air phasors are too close (for example a phase step of 2 pi): not measurable."""
    if plate_side < 0:
        u, coords = u[::-1], coords[::-1]
    dxs = coords[1] - coords[0]
    d = np.abs(np.diff(u))
    jm = int(np.argmax(d)) + 1                      # first pixel after the jump, on the air side index jm-1
    lo, hi = jm - half_w - 1, jm + half_w
    if lo < 0 or hi >= len(u):
        return float("nan"), 0.0
    # reference levels from pixels well outside the blur of the edge (air: first 3 of the window,
    # plate: last 3). The window itself spans the whole transition.
    a = np.mean(u[lo:lo + 3])
    b = np.mean(u[hi - 2:hi + 1])
    contrast = float(np.abs(b - a))
    if contrast < contrast_min:
        return float("nan"), contrast
    idx = np.arange(lo, hi + 1)
    c = np.clip(np.real((u[idx] - a) / (b - a)), 0.0, 1.0)
    x_end = coords[hi] + np.sign(dxs) * abs(dxs) / 2.0
    e = x_end - dxs * float(np.sum(c))
    return float(e), contrast


# what one top view cannot give, in user axes
NOT_RESOLVED = ["X position (height, along the view axis)", "pitch (tilt about Y)", "roll (tilt about Z)"]


def _user_pose(origin_dx, origin_dy, rot_deg):
    """Measured lens-1 displacement in user axes. DHM rotation has the opposite sense to yaw."""
    q = axes.pose_to_user({"x": origin_dx, "y": origin_dy, "z": 0.0, "p": 0.0, "yw": -rot_deg, "r": 0.0}, "mla")
    return {"Y_um": q["y"], "Z_um": q["z"], "yaw_deg": q["yw"]}


def mla_readback(path, back_guess_um=None):
    """MLA pose from one top view, read on the complex field (amplitude x exp(i phase)).
    Sub-pixel edges (coverage of each pixel by the plate, complex, no phase unwrapping), straight-line
    fits through many rows (back face) and columns (plate ends), outliers removed by MAD.
    Also returns the lens-1 origin offset: the back face lever (x - pivot) is removed from the y reading.
    Not resolved by one top view: see NOT_RESOLVED."""
    from scipy.io import loadmat
    m = loadmat(path)
    x, y = mat_grid(m)
    dx = float(m["pixel_um"].squeeze()); lam = float(m["wavelength_um"].squeeze())
    cplx = m["amplitude"] * np.exp(1j * m["phase_wrapped"])
    pp = _load_default_params()
    Gp = pp.value("mla", "gap_to_pic_um"); thk = pp.value("mla", "substrate_thickness_um")
    sag = pp.value("mla", "lens_sag_um"); N = pp.value("mla", "lens_count"); pitch = pp.value("mla", "lens_pitch_um")
    back_nom = back_guess_um if back_guess_um is not None else Gp + thk
    # back face: plate at x < edge (plate_side -1), search window 40 um around the nominal face
    win = np.where((x > back_nom - 40) & (x < back_nom + 40))[0]
    rows_x, rows_y, contr = [], [], []
    for r in range(0, len(y), 2):
        e, cst = _edge_1d(cplx[r, win], x[win], plate_side=-1)
        if np.isfinite(e):
            rows_x.append(e); rows_y.append(y[r]); contr.append(cst)
    rows_x = np.array(rows_x); rows_y = np.array(rows_y)
    if rows_x.size < 10:
        return {"edge_not_measurable": True, "rows_used": int(rows_x.size)}
    keep = _mad_keep(rows_x - np.median(rows_x)) & _mad_keep(rows_y * 0.0 + rows_x - np.polyval(np.polyfit(rows_y, rows_x, 1), rows_y))
    kx, ky = np.polyfit(rows_y[keep], rows_x[keep], 1)
    x_back = float(np.polyval([kx, ky], 0.0))          # edge at y = 0 from the fit
    rot_deg = float(np.rad2deg(np.arctan(kx)))
    # plate ends: columns across the plate, one end per side of y (plate inside, so plate_side +1 at the
    # low end and -1 at the high end)
    cols = np.where((x > Gp + 20) & (x < back_nom - 20))[0][::2]
    half = N * pitch / 2.0
    ends = []
    for sgn, side in ((-1, +1), (1, -1)):
        yc_list, xc_list = [], []
        for c in cols:
            sel = np.where((sgn * y > half - 40) & (sgn * y < half + 40))[0]
            e, cst = _edge_1d(cplx[sel, c], y[sel], plate_side=side)
            if np.isfinite(e):
                yc_list.append(e); xc_list.append(x[c])
        yc_list = np.array(yc_list); xc_list = np.array(xc_list)
        if yc_list.size < 10:
            return {"edge_not_measurable": True, "rows_used": int(yc_list.size)}
        kk = _mad_keep(yc_list - np.median(yc_list))
        ends.append(np.polyval(np.polyfit(xc_list[kk], yc_list[kk], 1), back_nom))
    yc = 0.5 * (ends[0] + ends[1])
    # The simulated in-plane pose is R(-rot) * nominal + d (rotation about the GRID origin, then shift d).
    # Nominal back-face centre (back_nom, 0) therefore reads at y = -back_nom*sin(rot) + dy.
    th = np.deg2rad(rot_deg); s_ = np.sin(th)
    pose_dx = x_back - back_nom
    pose_dy = yc + back_nom * s_
    origin_dx, origin_dy = mla_origin_displacement(pp, pose_dx, pose_dy, rot_deg)
    return {"pixel_um": dx, "wavelength_um": lam, "x_back_edge_um": x_back,
            "plate_ends_y_um": [float(ends[0]), float(ends[1])], "rotation_deg_from_back_edge": rot_deg,
            "pose_dx_um": float(pose_dx), "pose_dy_um": float(pose_dy),
            "lens1_origin_dx_um": float(origin_dx), "lens1_origin_dy_um": float(origin_dy),
            "rows_used": int(keep.sum()), "contrast_median": float(np.median(contr)),
            "lens1_pose_user": _user_pose(origin_dx, origin_dy, rot_deg),
            "not_resolved_by_one_top_view": list(NOT_RESOLVED)}


def mla_origin_displacement(p, pose_dx, pose_dy, rot_deg):
    """Displacement of the MLA lens-1 vertex (model x, y) from a grid-convention pose (dx, dy, rot).
    The grid map is R(-rot) * nominal + d (rotation about the grid origin, then shift d)."""
    th = np.deg2rad(rot_deg); c, s_ = np.cos(th), np.sin(th)
    N, pitch = p.value("mla", "lens_count"), p.value("mla", "lens_pitch_um")
    x_piv = p.value("mla", "gap_to_pic_um") - p.value("mla", "lens_sag_um")
    yF = first_core_y(p, "mla")
    return (pose_dx + (c - 1.0) * x_piv + s_ * yF, pose_dy - s_ * x_piv + (c - 1.0) * yF)


def _mad_keep(v, k=4.0):
    """Keep values within k robust sigmas (median absolute deviation) of the median."""
    med = np.median(v)
    mad = 1.4826 * np.median(np.abs(v - med)) + 1e-12
    return np.abs(v - med) <= k * mad


def mla_lens_centres(path, x_col_um=None):
    """Lens centres (y) from the smooth top of each lens on one column (about half the sag).
    Per segment where the phase step per sample is below pi: unwrap, fit a parabola, take the vertex."""
    from scipy.io import loadmat
    m = loadmat(path)
    x, y = mat_grid(m)
    ph = m["phase_wrapped"]
    if x_col_um is None:
        x_col_um = -float("nan")
    if not np.isfinite(x_col_um):
        x_col_um = float(x[np.argmin(np.abs(x - 0))])
    col = int(np.argmin(np.abs(x - x_col_um)))
    p_col = ph[:, col]
    # lens model at this column (nominal geometry; the test pose is only used for simulation)
    pp = _load_default_params()
    R = pp.value("mla", "lens_radius_um"); sag = pp.value("mla", "lens_sag_um")
    Gp = pp.value("mla", "gap_to_pic_um"); n_l = pp.value("mla", "lens_n_1310") or 1.5
    lam = float(m["wavelength_um"].squeeze())
    Cx = Gp - sag + R
    rho_col = np.sqrt(max(1e-6, R * R - (Cx - x[col]) ** 2))
    jump = np.abs(np.angle(np.exp(1j * np.diff(p_col))))
    breaks = np.where(jump > 0.9 * np.pi)[0]
    edges = np.concatenate([[0], breaks + 1, [len(p_col)]])
    segs = []
    for a, b in zip(edges[:-1], edges[1:]):
        if b - a >= 25:
            segs.append((a, b, np.polyfit(y[a:b], np.unwrap(p_col[a:b]), 2)[0]))
    c2_max = max((-c for _, _, c in segs if c < 0), default=0.0)
    centres = []
    for a, b in zip(edges[:-1], edges[1:]):
        if b - a < 25:
            continue
        yy = y[a:b]
        q = np.unwrap(p_col[a:b])
        c2, c1, c0 = np.polyfit(yy, q, 2)
        if c2 >= 0:
            continue
        yv = -c1 / (2 * c2)
        # expected curvature of a lens top at this column: phase = 2 pi (n-1) 2 rho / lam, rho from the lens model
        if c2 > -0.1 * c2_max:
            continue
        if yy[0] < yv < yy[-1] and abs(yv - yy.mean()) < 0.25 * (yy[-1] - yy[0]):
            centres.append(float(yv))
    centres = np.array(centres)
    pitch = float(np.median(np.diff(centres))) if len(centres) > 1 else float("nan")
    return {"x_col_um": float(x[col]), "lens_found": int(len(centres)), "centres_um": centres,
            "pitch_um": pitch}


def mla_ref_x_um(p=None):
    """Nominal MLA reference x: plate centre at mid-thickness = gap_to_pic + substrate_thickness / 2.
    (Equals 480 um at the default parameters.)"""
    pp = p if p is not None else _load_default_params()
    return pp.value("mla", "gap_to_pic_um") + pp.value("mla", "substrate_thickness_um") / 2.0


def mla_outline_pose(path, thr=0.3, ref_x_nom_um=None):
    """Fit the MLA plate outline as a rectangle from one top view and report its pose at a
    stated reference point: the nominal plate centre at mid-thickness, x = ref_x_nom_um
    (about half-way between the lens front face and the back face).
    Model of the simulated pose: X = c*X' - s*Y' + dx, Y = s*X' + c*Y' + dy,
    with s = -sin(theta_in), so the reference point moves in y by -ref * sin(theta_in) + dy.
    Returns the measured displacement of the reference point, the in-plane rotation and the
    back edge and end lines. Not resolved by one top view: see NOT_RESOLVED."""
    from scipy.io import loadmat
    m = loadmat(path)
    x, y = mat_grid(m)
    cplx = m["amplitude"] * np.exp(1j * m["phase_wrapped"])
    dX = np.zeros(cplx.shape); dX[:, 1:] = np.abs(np.diff(cplx, axis=1))
    dY = np.zeros(cplx.shape); dY[1:, :] = np.abs(np.diff(cplx, axis=0))
    E = (dX > thr) | (dY > thr)            # rows = y, columns = x
    # convention: dX[:, j] flags the pixel j after a step, so the edge lies on the boundary
    # between pixel centres j-1 and j (midpoint); used below instead of the pixel centre.
    pp = _load_default_params()
    if ref_x_nom_um is None:
        ref_x_nom_um = mla_ref_x_um(pp)
    back0 = pp.value("mla", "gap_to_pic_um") + pp.value("mla", "substrate_thickness_um")
    half = pp.value("mla", "lens_count") * pp.value("mla", "lens_pitch_um") / 2.0

    def robust_line(u, v):
        k, a = np.polyfit(u, v, 1)
        keep = np.abs(v - (a + k * u)) < 3.0
        k, a = np.polyfit(u[keep], v[keep], 1)
        return k, a, int(keep.sum())

    # back edge: X = a_b + k_b * Y
    win = np.where((x > back0 - 70) & (x < back0 + 70))[0]
    yb, xb = [], []
    for r in range(0, len(y), 2):
        hit = win[E[r, win]]
        if hit.size:
            j = hit.max()
            yb.append(y[r]); xb.append(0.5 * (x[j - 1] + x[j]))
    kb, ab, nb = robust_line(np.array(yb), np.array(xb))
    # plate ends: Y = e + m * X, one line per side, from the strongest edge row per column
    cols = np.where((x > 200) & (x < back0 - 90))[0][::4]
    ends = []
    for sgn in (-1, 1):
        rows = np.where(np.abs(y - sgn * half) < 70)[0]
        xs, ys = [], []
        for c in cols:
            seg = E[rows, c]
            if seg.any():
                r = rows[np.argmax(seg)]
                xs.append(x[c]); ys.append(0.5 * (y[r - 1] + y[r]))
        me, ae, ne = robust_line(np.array(xs), np.array(ys))
        ends.append((ae, me, ne))
    (a_u, m_u, n_u), (a_l, m_l, n_l) = ends
    theta_b = np.rad2deg(np.arctan(kb))
    theta_e = -np.rad2deg(np.arctan(0.5 * (m_u + m_l)))
    rot = 0.5 * (theta_b + theta_e)
    y_ref = 0.5 * ((a_u + m_u * ref_x_nom_um) + (a_l + m_l * ref_x_nom_um))
    x_ref = (ab + kb * y_ref) - back0
    # displacement of the MLA origin (lens 1 vertex): rigid map about the reference point, viewer sense
    pp_o = _load_default_params()
    Ox, Oy = part_origin_xy(pp_o, "mla")
    th = np.deg2rad(-rot)                      # viewer yaw = -(DHM rot)
    c_, s_ = np.cos(th), np.sin(th)
    ox_rel, oy_rel = Ox - ref_x_nom_um, Oy
    origin_dx = (c_ - 1.0) * ox_rel - s_ * oy_rel + x_ref
    origin_dy = s_ * ox_rel + (c_ - 1.0) * oy_rel + y_ref
    return {"origin_dx_um": float(origin_dx), "origin_dy_um": float(origin_dy),
            "dx_ref_um": float(x_ref), "dy_ref_um": float(y_ref), "rot_deg": float(rot),
            "rot_from_back_edge_deg": float(theta_b), "rot_from_ends_deg": float(theta_e),
            "ref_x_nom_um": ref_x_nom_um, "back_edge_points": nb,
            "end_points": [n_l, n_u],
            "end_slopes": [float(m_l), float(m_u)],
            "lens1_pose_user": _user_pose(origin_dx, origin_dy, rot),
            "not_resolved_by_one_top_view": list(NOT_RESOLVED)}


def mla_lens_centres_rotated(path, pose, thr=None, half_win_um=60.0, x_apex_nom_um=None):
    """Lens centres along each lens row in the MLA frame, sampled along the rotated lens row
    (not one image column). pose = dict from mla_outline_pose (reference-point displacement and
    rotation). Returns per lens the vertex offset in the MLA frame (should be ~0 for a rigid pose)."""
    from scipy.io import loadmat
    from scipy.ndimage import map_coordinates
    m = loadmat(path)
    x, y = mat_grid(m)
    ph = m["phase_wrapped"]
    dpx = float(m["pixel_um"].squeeze())
    pp = _load_default_params()
    n = int(pp.value("mla", "lens_count")); pitch = pp.value("mla", "lens_pitch_um")
    Gp = pp.value("mla", "gap_to_pic_um"); sag = pp.value("mla", "lens_sag_um")
    if x_apex_nom_um is None:
        x_apex_nom_um = Gp - sag
    th = np.deg2rad(pose["rot_deg"])
    s_, c_ = -np.sin(th), np.cos(th)
    ref = mla_ref_x_um(pp)
    dx = pose["dx_ref_um"] - ref * (c_ - 1.0)
    dy = pose["dy_ref_um"] - s_ * ref
    # image coordinates -> fractional indices of the phase array (rows = y, columns = x)
    def to_idx(X, Y):
        return ((Y - y[0]) / dpx, (X - x[0]) / dpx)
    Yp = (np.arange(n) - (n - 1) / 2.0) * pitch
    out = []
    for i in range(n):
        Xc = c_ * x_apex_nom_um - s_ * Yp[i] + dx
        Yc = s_ * x_apex_nom_um + c_ * Yp[i] + dy
        t = np.arange(-half_win_um, half_win_um + dpx, dpx)     # along the lens row, in image um
        X = Xc - s_ / c_ * t
        Y = Yc + t
        samp = map_coordinates(ph, np.vstack(to_idx(X, Y)), order=1)
        q = np.unwrap(samp)
        c2, c1, c0 = np.polyfit(t, q, 2)
        if c2 >= 0:
            out.append(np.nan); continue
        tv = -c1 / (2 * c2)
        out.append(Yp[i] + tv / c_ - Yp[i])                      # vertex offset in MLA frame
    out = np.array(out)
    return {"offset_um": out, "mean_um": float(np.nanmean(out)), "sd_um": float(np.nanstd(out)),
            "lens_found": int(np.sum(np.isfinite(out)))}
