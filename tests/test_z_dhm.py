import json
import unittest

import numpy as np

from fau_pic_sim import dhm
from fau_pic_sim.params import Params, DEFAULT_PATH


def _params():
    return Params(json.load(open(DEFAULT_PATH, encoding="utf-8")))


class ZInDhm(unittest.TestCase):
    def test_zero_pose_matches_single_plane(self):
        p = _params()
        out = dhm.simulate(p, pose=None, seed=1)
        x, y, opd, amp, lam = dhm.object_opd(p, include_mla=bool(p.value("dhm", "include_mla")))
        field = amp * np.exp(1j * 2 * np.pi * opd / lam)
        ref = dhm.angular_spectrum(field, float(x[1] - x[0]), p.value("dhm", "sensor_distance_um"), lam)
        np.testing.assert_allclose(out["sensor_I"], np.abs(ref) ** 2, rtol=1e-9, atol=1e-9)

    def test_z_changes_only_its_part_distance(self):
        p = _params()
        q0 = {"x": 0, "y": 0, "z": 0, "p": 0, "yw": 0, "r": 0}
        pose = {"mla": dict(q0, z=12.0)}
        out = dhm.simulate(p, pose=pose, seed=1)
        x, y, opd_p, amp_p, opd_m, amp_m, zp, zm = dhm.object_parts(p, include_mla=True, pose=pose)
        lam = p.value("wavelength_nm") / 1000.0
        D = p.value("dhm", "sensor_distance_um")
        dx = float(x[1] - x[0])
        fp = amp_p * np.exp(1j * 2 * np.pi * opd_p / lam) - 1
        fm = np.exp(1j * 2 * np.pi * 12.0 / lam) * (amp_m * np.exp(1j * 2 * np.pi * opd_m / lam) - 1)
        ref = (dhm.angular_spectrum(np.ones_like(fp), dx, D, lam)
               + dhm.angular_spectrum(fp, dx, D, lam)
               + dhm.angular_spectrum(fm, dx, D - 12.0, lam))
        np.testing.assert_allclose(out["sensor_I"], np.abs(ref) ** 2, rtol=1e-9, atol=1e-9)
        self.assertEqual(zp, 0.0)
        self.assertEqual(zm, 12.0)

    def test_targets_present(self):
        self.assertEqual(dhm.ACCEPTANCE_V5["roll"]["case2"], 0.036)


if __name__ == "__main__":
    unittest.main()
