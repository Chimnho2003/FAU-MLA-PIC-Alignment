import json
import os
import tempfile
import unittest

import numpy as np
from scipy.io import loadmat

from fau_pic_sim import dhm
from fau_pic_sim.params import Params, DEFAULT_PATH


def _p():
    return Params(json.load(open(DEFAULT_PATH, encoding="utf-8")))


class TestDhmIO(unittest.TestCase):
    def test_object_regions_gap_is_air_and_mla_adds_opd(self):
        p = _p()
        x, y, opd, amp, lam = dhm.object_opd(p, pixel_um=2.0)
        gp = p.value("mla", "gap_to_pic_um"); sag = p.value("mla", "lens_sag_um")
        self.assertEqual(float(opd[:, (x > 0.5) & (x < gp - sag - 1)].max()), 0.0)
        self.assertGreater(opd[:, (x > gp - sag) & (x <= gp)].max(), 30.0)
        inchip = (x < 0)[None, :] & (np.abs(y)[:, None] <= dhm._pic_half_y(p))
        self.assertGreater(opd[inchip].min(), 100.0)   # PLC default chip OPD about 144 um; silicon preset gives 700+

    def test_mat_roundtrip_and_readback_finds_waveguides(self):
        p = _p()
        out = dhm.simulate(p, pixel_um=1.1)
        rec = dhm.reconstruct(p, out)
        with tempfile.TemporaryDirectory() as td:
            f = os.path.join(td, "dhm.mat")
            dhm.export_mat(f, p, out, rec)
            m = loadmat(f)
            self.assertAlmostEqual(float(m["pixel_um"].squeeze()), out["dx_um"], places=9)
            self.assertAlmostEqual(float(m["wavelength_um"].squeeze()), out["lam_um"], places=9)
            rb = dhm.readback(f)
        self.assertEqual(rb["waveguides_found"], p.value("pic", "waveguide_count"))
        self.assertAlmostEqual(rb["pitch_um"], p.value("pic", "channel_pitch_um"), delta=2 * out["dx_um"])
        # the waveguide step is about 0.31 rad: 6 times the default noise (0.05 rad), over 10 times the best case (0.03)
        self.assertGreater(rec["snr_wg"], 5)
        self.assertGreater(rec["wg_step_rad"] / 0.03, 10)

    def test_readback_counts_waveguides_at_any_noise_draw(self):
        p = _p()
        out = dhm.simulate(p, pixel_um=1.1)
        with tempfile.TemporaryDirectory() as td:
            f = os.path.join(td, "dhm.mat")
            for seed in (1, 2, 3):
                dhm.export_mat(f, p, out, dhm.reconstruct(p, out, seed=seed))
                self.assertEqual(dhm.readback(f)["waveguides_found"], p.value("pic", "waveguide_count"))


if __name__ == "__main__":
    unittest.main()
