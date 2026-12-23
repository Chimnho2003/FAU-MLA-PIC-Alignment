"""Complex-field MLA plate edge: zero-tilt field unchanged away from edges, read-back follows sub-pixel steps."""
import json
import os
import tempfile
import unittest

import numpy as np
from scipy.io import savemat

from fau_pic_sim import dhm
from fau_pic_sim.params import DEFAULT_PATH, Params


PLATE_H = 2001.0   # at exactly 2000 um the plate phase is almost a whole number of cycles: no edge contrast


def _params(dx=0.0, noise=None):
    d = json.load(open(DEFAULT_PATH, encoding="utf-8"))
    d["mla"]["plate_height_um"]["value"] = PLATE_H
    d["dhm"]["mla_pose_dx_um"]["value"] = dx
    if noise is not None:
        d["dhm"]["phase_noise_rad"]["value"] = noise
        d["dhm"]["amp_noise_frac"]["value"] = noise
    return Params(d)


class ZeroTiltFieldTest(unittest.TestCase):
    def test_plate_interior_and_exterior_unchanged(self):
        p = _params(0.0)
        x, y, opd_p, amp_p, opd_m, amp_m, _, _ = dhm.object_parts(p, pixel_um=1.1, include_mla=True)
        lam = p.value("wavelength_nm") / 1000.0
        k = 2 * np.pi / lam
        field = amp_m * np.exp(1j * k * opd_m)
        Gp = p.value("mla", "gap_to_pic_um"); thk = p.value("mla", "substrate_thickness_um")
        plateH = p.value("mla", "plate_height_um"); n_s = p.value("mla", "substrate_n_1310") or 1.45
        halfY = dhm._mla_half_y(p)
        X, Y = np.meshgrid(x, y, indexing="xy")
        inside = (X > Gp + 2) & (X < Gp + thk - 2) & (np.abs(Y) < halfY - 2)
        outside = (X < Gp - 12) | (X > Gp + thk + 2) | (np.abs(Y) > halfY + 2)   # clear of the lens caps
        expect_in = np.exp(1j * k * (n_s - 1) * plateH)
        self.assertLess(np.max(np.abs(field[inside] - expect_in)), 1e-9)
        self.assertLess(np.max(np.abs(field[outside] - 1.0)), 1e-9)


class SubPixelReadbackTest(unittest.TestCase):
    def _readback_error(self, s):
        p = _params(float(s))
        x, y, opd_p, amp_p, opd_m, amp_m, _, _ = dhm.object_parts(p, pixel_um=1.1, include_mla=True)
        lam = p.value("wavelength_nm") / 1000.0
        field = amp_p * amp_m * np.exp(1j * 2 * np.pi * (opd_p + opd_m) / lam)
        fd, path = tempfile.mkstemp(suffix=".mat"); os.close(fd)
        try:
            savemat(path, {"amplitude": np.abs(field), "phase_wrapped": np.angle(field),
                           "pixel_um": 1.1, "wavelength_um": lam, "x_um": x, "y_um": y})
            r = dhm.mla_readback(path)
        finally:
            os.remove(path)
        self.assertNotIn("edge_not_measurable", r)
        return r["pose_dx_um"] - s

    def test_unpropagated_noise_free_steps_follow_0p1_um(self):
        for s in (0.0, 0.1, 0.5):
            self.assertLess(abs(self._readback_error(s)), 0.01, f"step {s}")


class ReadbackPoseLimitsTest(unittest.TestCase):
    """Subset of the 50-pose run (seed 3031, dX, dY +/-20 um, in-plane rotation +/-1 deg), default noise.
    Limits are set above the measured 50-pose maxima (x 0.30, y 0.20 um, rotation 0.0011 deg)."""

    def test_pose_errors_within_limits(self):
        rng = np.random.default_rng(3031)
        for _ in range(8):
            dx, dy = rng.uniform(-20, 20, 2)
            rot = rng.uniform(-1, 1)
            d = json.load(open(DEFAULT_PATH, encoding="utf-8"))
            d["mla"]["plate_height_um"]["value"] = PLATE_H
            d["dhm"]["mla_pose_dx_um"]["value"] = float(dx)
            d["dhm"]["mla_pose_dy_um"]["value"] = float(dy)
            d["dhm"]["mla_pose_rot_deg"]["value"] = float(rot)
            p = Params(d)
            out = dhm.simulate(p); rec = dhm.reconstruct(p, out)
            fd, path = tempfile.mkstemp(suffix=".mat"); os.close(fd)
            try:
                dhm.export_mat(path, p, out, rec)
                r = dhm.mla_readback(path)
            finally:
                os.remove(path)
            self.assertNotIn("edge_not_measurable", r)
            self.assertLess(abs(r["pose_dx_um"] - dx), 0.35, f"x at pose {dx:.2f},{dy:.2f},{rot:.2f}")
            self.assertLess(abs(r["pose_dy_um"] - dy), 0.25, f"y at pose {dx:.2f},{dy:.2f},{rot:.2f}")
            self.assertLess(abs(r["rotation_deg_from_back_edge"] - rot), 0.005, f"rot at pose {rot:.3f}")


if __name__ == "__main__":
    unittest.main()
