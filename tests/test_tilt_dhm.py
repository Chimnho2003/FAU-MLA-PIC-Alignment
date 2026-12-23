import json
import unittest

import numpy as np

from fau_pic_sim import dhm
from fau_pic_sim.params import Params, DEFAULT_PATH


def _params():
    return Params(json.load(open(DEFAULT_PATH, encoding="utf-8")))


Q0 = {"x": 0.0, "y": 0.0, "z": 0.0, "p": 0.0, "yw": 0.0, "r": 0.0}


class RayChord(unittest.TestCase):
    def test_zero_tilt_matches_analytic_pic(self):
        p = _params()
        x = -np.arange(20, 400, 5.0)[::-1]
        y = np.arange(-600, 600, 5.0)
        X, Y = np.meshgrid(x, y)
        ray = dhm.ray_opd(p, "pic", X, Y, Q0, pitch_dx=5.0)
        ana = np.where(X <= 0, dhm._pic_opd(p, X, Y, 5.0, {
            "wgF": p.value("pic", "waveguide_facet_width_um"), "wgW": p.value("pic", "waveguide_width_um"),
            "taperL": p.value("pic", "waveguide_taper_length_um")}, 16, p.value("pic", "channel_pitch_um"),
            p.value("pic", "chip_thickness_um"), p.value("pic", "lower_cladding_um"),
            p.value("pic", "waveguide_height_um"),
            max(0.05, p.value("pic", "core_height_um") - p.value("pic", "waveguide_height_um") / 2)), 0.0)
        ana = np.where(np.abs(Y) <= 1206.5, ana, 0.0)
        np.testing.assert_allclose(ray, ana, atol=0.02)

    def test_tilted_blank_region_has_no_ramp(self):
        """Between channels only cladding and bulk: a rigid tilt must not change the chord (no net phase ramp)."""
        p = _params()
        x = -np.arange(60, 400, 5.0)[::-1]
        y = np.arange(-600, 600, 5.0)
        X, Y = np.meshgrid(x, y)
        gap = np.ones_like(X, bool)
        for i in range(16):
            gap &= np.abs(Y - (i - 7.5) * 127.0) > 13.0
        r0 = dhm.ray_opd(p, "pic", X, Y, Q0, pitch_dx=5.0)
        for q in (dict(Q0, p=0.5), dict(Q0, r=0.5), dict(Q0, p=2.0)):
            rq = dhm.ray_opd(p, "pic", X, Y, q, pitch_dx=5.0)
            d = (rq - r0)[gap]
            # ramp = linear trend across the field; a constant offset (1/cos path) is allowed
            A = np.column_stack([np.ones(d.size), X[gap], Y[gap]])
            c = np.linalg.lstsq(A, d, rcond=None)[0]
            span = max(np.ptp(X[gap]), np.ptp(Y[gap]))
            self.assertLess(abs(c[1]) * np.ptp(X[gap]) + abs(c[2]) * np.ptp(Y[gap]), 0.05)
            self.assertLess(np.abs(d - A @ c).max(), 0.14)   # sampling bound: 2 faces * (n-1) * dz


def _splat_opd(p, q, xw, yw, dx_px, du=0.5, dv=0.5, dz=0.5, u_lo=-120.0, v_half=30.0):
    """Brute force: voxels of a block in the object frame, each moved to the world with the rigid
    transform and dropped into the nearest top-view pixel (volume / pixel area)."""
    R = dhm.rot_matrix(q)
    N = p.value("pic", "waveguide_count")
    pitch = p.value("pic", "channel_pitch_um")
    chipT = p.value("pic", "chip_thickness_um")
    lc = p.value("pic", "lower_cladding_um")
    wgH = p.value("pic", "waveguide_height_um")
    uc = max(0.05, p.value("pic", "core_height_um") - wgH / 2)
    G = {"wgF": p.value("pic", "waveguide_facet_width_um"), "wgW": p.value("pic", "waveguide_width_um"),
         "taperL": p.value("pic", "waveguide_taper_length_um")}
    zc = -p.value("pic", "core_height_um")
    piv = np.array([0.0, dhm.part_origin_xy(p, "pic")[1], zc])
    t = np.array([q["x"], q["y"], q["z"]])
    Dtot = uc + wgH + lc + chipT
    u = np.arange(u_lo, 0.0, du) + du / 2
    v = np.arange(-v_half, v_half, dv) + dv / 2
    z = -(np.arange(0.0, Dtot, dz) + dz / 2)          # object z (top surface at 0)
    U, V, Z = np.meshgrid(u, v, z, indexing="ij")
    nm1 = dhm._pic_nm1(p, U, V, -Z, dx_px, G, N, pitch, 1e9, lc, wgH, uc, chipT)
    m = nm1 > 0
    P = np.stack([U[m], V[m], Z[m]]) - piv[:, None]
    Q = R @ P + piv[:, None] + t[:, None]
    w = nm1[m] * du * dv * dz                          # (n-1) * voxel volume (um^3)
    out = np.zeros((len(yw), len(xw)))
    ix = np.floor((Q[0] - xw[0]) / dx_px).astype(int)
    iy = np.floor((Q[1] - yw[0]) / dx_px).astype(int)
    ok = (ix >= 0) & (ix < len(xw)) & (iy >= 0) & (iy < len(yw))
    np.add.at(out, (iy[ok], ix[ok]), w[ok] / dx_px ** 2)
    return out


class BruteForceSplat(unittest.TestCase):
    def test_ray_chord_matches_voxel_splat_under_tilt(self):
        p = _params()
        dx = 5.0
        xw = np.arange(-60.0, -30.0, dx) + dx / 2
        yw = np.arange(-10.0, 10.0, dx) + dx / 2
        X, Y = np.meshgrid(xw, yw)
        for q in (dict(Q0, p=0.5), dict(Q0, r=0.5), dict(Q0, p=1.0, r=-1.0)):
            ray = dhm.ray_opd(p, "pic", X, Y, q, pitch_dx=dx)
            brute = _splat_opd(p, q, xw - dx / 2, yw - dx / 2, dx)
            err = np.abs(ray - brute).max()
            self.assertLess(err, 0.5, msg=f"{q} max err {err:.3f} um")


if __name__ == "__main__":
    unittest.main()
