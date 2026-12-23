import json
import unittest

import numpy as np

from fau_pic_sim import dhm
from fau_pic_sim.params import Params, DEFAULT_PATH

LAM = 1.31
D = 1000.0


def _params():
    return Params(json.load(open(DEFAULT_PATH, encoding="utf-8")))


def _patch():
    # 0.5 um object sampling: a neighbour point on a 0.2 rad path differs by ~0.5 rad at 2 um
    dx = 0.5
    x = np.arange(-100.0, 100.0, dx) + dx / 2
    y = np.arange(-100.0, 100.0, dx) + dx / 2
    X, Y = np.meshgrid(x, y)
    A = np.exp(1j * 0.8 * np.sin(2 * np.pi * X / 120.0)) * (0.8 + 0.2 * np.cos(2 * np.pi * Y / 80.0))
    # taper (A - 1) to zero over the outer 40 um: no hard patch edge, so no edge diffraction in either method
    def taper(u):
        return np.clip((100.0 - np.abs(u)) / 40.0, 0.0, 1.0) ** 2 * (np.abs(u) < 100.0)
    return x, y, X, Y, (A - 1.0) * taper(X) * taper(Y), dx


def _brute(p, q, x, y, f, dx):
    """Direct Rayleigh-Sommerfeld sum over exit points (world positions from the rigid pose) to a sensor
    window. Exit field = f * exp(i k Z) (phase at the exit height), as in the model."""
    R = dhm.rot_matrix(q)
    zc = -p.value("pic", "core_height_um")
    piv = np.array([0.0, dhm.part_origin_xy(p, "pic")[1], zc])
    X, Y = np.meshgrid(x, y)
    P = np.stack([X.ravel(), Y.ravel(), np.zeros(X.size)]) - piv[:, None]
    Q = R @ P + piv[:, None] + np.array([q["x"], q["y"], q["z"]])[:, None]
    amp = f.ravel() * np.exp(1j * 2 * np.pi * Q[2] / LAM)
    sx = x[(np.abs(x) <= 10)]
    sy = y[(np.abs(y) <= 10)]
    SX, SY = np.meshgrid(sx, sy)
    out = np.zeros(SX.size, complex)
    for j in range(0, Q.shape[1], 400):
        sl = slice(j, j + 400)
        dxr = SX.ravel()[:, None] - Q[0, None, sl]
        dyr = SY.ravel()[:, None] - Q[1, None, sl]
        dzr = D - Q[2, None, sl]
        r = np.sqrt(dxr ** 2 + dyr ** 2 + dzr ** 2)
        K = (dzr / r) * np.exp(1j * 2 * np.pi * r / LAM) / (r * r) * dx * dx
        out += K @ amp[sl]
    return out.reshape(SX.shape), sx, sy


def _model(p, q, x, f, tiled=True):
    if tiled:
        E = dhm.tilted_propagate(p, "pic", f, x, LAM, D, q)
    else:
        z = float(q["z"])
        E = dhm.angular_spectrum(np.exp(1j * 2 * np.pi * z / LAM) * f, float(x[1] - x[0]), D - z, LAM)
    return E


def _window(E, x, y, sx, sy):
    ix = np.searchsorted(x, sx[0] - 1e-9)
    iy = np.searchsorted(y, sy[0] - 1e-9)
    return E[iy:iy + len(sy), ix:ix + len(sx)]


class TiltedPropagation(unittest.TestCase):
    def setUp(self):
        self.p = _params()
        self.x, self.y, self.X, self.Y, self.f, self.dx = _patch()
        Q0 = {"x": 0.0, "y": 0.0, "z": 0.0, "p": 0.0, "yw": 0.0, "r": 0.0}
        B0, sx, sy = _brute(self.p, Q0, self.x, self.y, self.f, self.dx)
        self.sx, self.sy = sx, sy
        M0 = _window(_model(self.p, Q0, self.x, self.f), self.x, self.y, sx, sy)
        self.c = np.vdot(M0, B0) / np.vdot(M0, M0)     # one calibration constant, from the untilted case
        self.B0 = B0

    def _err(self, q, tiled=True):
        B, sx, sy = _brute(self.p, q, self.x, self.y, self.f, self.dx)
        M = _window(_model(self.p, q, self.x, self.f, tiled=tiled), self.x, self.y, sx, sy)
        return np.linalg.norm(self.c * M - B) / np.linalg.norm(B)

    def test_untilted_matches_brute(self):
        Q0 = {"x": 0.0, "y": 0.0, "z": 0.0, "p": 0.0, "yw": 0.0, "r": 0.0}
        self.assertLess(self._err(Q0), 0.02)

    def test_tilted_tiled_matches_brute(self):
        for q in ({"x": 0.0, "y": 0.0, "z": 0.0, "p": 0.27, "yw": 0.0, "r": 0.0},
                  {"x": 0.0, "y": 0.0, "z": 0.0, "p": 0.5, "yw": 0.0, "r": 0.0},
                  {"x": 0.0, "y": 0.0, "z": 0.0, "p": 0.0, "yw": 0.0, "r": 0.5}):
            e = self._err(q, tiled=True)
            self.assertLess(e, 0.05, msg=f"{q} rel err {e:.4f}")


if __name__ == "__main__":
    unittest.main()
