import json
import unittest

import numpy as np

from fau_pic_sim import dhm
from fau_pic_sim.params import Params, DEFAULT_PATH


def _params():
    return Params(json.load(open(DEFAULT_PATH, encoding="utf-8")))


class TestDhm(unittest.TestCase):
    def test_opd_matches_layer_sum_without_waveguide_core(self):
        p = _params()
        x, y, opd, amp, lam = dhm.pic_object(p, pixel_um=5.0)
        nBulk, nCore, nOx = p.value("materials", "pic_bulk_n_1310"), p.value("materials", "pic_core_n_1310"), p.value("materials", "sio2_n_1310")
        chipT = p.value("pic", "chip_thickness_um"); lc = p.value("pic", "lower_cladding_um")
        wgH = p.value("pic", "waveguide_height_um"); uc = max(0.05, p.value("pic", "core_height_um") - wgH / 2)
        base = (nBulk - 1) * chipT + (nOx - 1) * (lc + uc) + (nOx - 1) * wgH
        self.assertAlmostEqual(opd.min(), base, places=6)        # far from waveguides: SiO2 in core layer
        # sub-pixel coverage at dx=5 um: waveguide adds between 0 and its full step
        self.assertTrue(base < opd.max() <= base + (nCore - nOx) * wgH + 1e-9)

    def test_angular_spectrum_zero_distance_is_identity(self):
        rng = np.random.default_rng(0)
        f = rng.normal(size=(64, 64)) + 1j * rng.normal(size=(64, 64))
        g = dhm.angular_spectrum(f, 1.1, 0.0, 1.31)
        self.assertTrue(np.allclose(f, g, atol=1e-9))

    def test_angular_spectrum_conserves_energy_for_smooth_field(self):
        x = np.linspace(-50, 50, 256)
        X, Y = np.meshgrid(x, x)
        f = np.exp(-(X ** 2 + Y ** 2) / 200.0).astype(complex)
        g = dhm.angular_spectrum(f, float(x[1] - x[0]), 500.0, 1.31)
        self.assertGreater(np.sum(np.abs(g) ** 2) / np.sum(np.abs(f) ** 2), 0.95)

    def test_wrapped_phase_range(self):
        ph = dhm.phase_wrapped(np.linspace(0, 1000, 500), 1.31)
        self.assertTrue(np.all(ph <= np.pi + 1e-12) and np.all(ph > -np.pi - 1e-12))

    def test_simulate_runs_and_reports_limits(self):
        p = _params()
        out = dhm.simulate(p, pixel_um=5.0)
        s = dhm.summary(p, out)
        self.assertGreater(s["phase_cycles_max"], 50)            # PLC default: about 110 wraps (silicon preset gives several hundred)
        self.assertTrue(np.all(out["sensor_I_noisy"] >= 0))


if __name__ == "__main__":
    unittest.main()
