"""Waveguide finder: the reference test values of the method, and a full run on the simulated image."""
import copy
import json
import unittest
from pathlib import Path

import numpy as np

from fau_pic_sim import waveguide_find, waveguide_fit
from fau_pic_sim.params import Params

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = json.loads((ROOT / "params" / "default.json").read_text(encoding="utf-8"))


class TestWaveguide(unittest.TestCase):
    def test_reference_profile(self):
        d = np.load(ROOT / "tests" / "data" / "waveguide_testA_profile.npz")   # simulated, 5 waveguides
        profile, px = d["profile"], float(d["px_um"])
        opt = waveguide_fit.Optics(profile.size, px, float(d["lam_um"]), float(d["na"]))
        z0 = waveguide_fit.find_focus(opt, profile, (-150, 150))
        wg = waveguide_fit.detect(opt, opt.refocus(profile, z0), 60)
        p, _ = waveguide_fit.fit(opt, profile, [[x, z0, ph, 3.0] for x, ph in wg])
        np.testing.assert_allclose(p[:, 0], [66, 193, 320, 447, 574], atol=0.1)
        np.testing.assert_allclose(p[:, 1], 30, atol=1.0)                      # one 64 um piece

    def test_find_on_moved_pic_with_lens(self):
        d = copy.deepcopy(DEFAULT)
        d["dhm"]["setup"]["value"] = "lens"
        pose = {"x": 15.0, "y": 40.0, "z": 20.0, "p": 0.0, "r": 0.0, "yw": 1.0}
        r = waveguide_find.find(Params(d), {"pic": pose})
        self.assertEqual(r["found"], r["in_view"])
        self.assertGreaterEqual(r["found"], 6)
        self.assertEqual(r["false"], 0)
        self.assertLess(r["rms_sideways_um"], 0.05)
        self.assertLess(r["rms_height_um"], 1.0)
        self.assertEqual({row["status"] for row in r["table"]}, {"found", "out of view"})


if __name__ == "__main__":
    unittest.main()
