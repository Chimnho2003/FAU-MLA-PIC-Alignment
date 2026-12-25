"""Per-core position errors: same for the same seed, in every part cloud, and read back in the MLA image."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from fau_pic_sim import axes, dhm, geometry  # noqa: E402
from fau_pic_sim.params import DEFAULT_PATH, Params  # noqa: E402


class Cores(unittest.TestCase):
    def test_errors_are_repeatable_scaled_and_can_be_switched_off(self):
        p = Params.load()
        for part in ("pic", "mla", "fau"):
            a = geometry.core_offsets(p, part)
            np.testing.assert_allclose(a, geometry.core_offsets(p, part))
            self.assertEqual(a.shape, (16, 2))
            p.set_value(part, "core_error_um", value=1.0)
            np.testing.assert_allclose(geometry.core_offsets(p, part), 2 * a)
            p.set_value(part, "core_error_um", value=0.0)
            y, up = geometry.core_yz(p, part)
            np.testing.assert_allclose(np.diff(y), 127.0)
            np.testing.assert_allclose(up, 0.0)

    def test_clouds_carry_the_errors(self):
        p = Params.load()
        y, up = geometry.core_yz(p, "pic")
        pts, _, lab = geometry.pic_cloud(p, np.random.default_rng(0), 0.001, noise=False)
        marks = pts[lab == geometry.LABEL_PIC_CHANNEL]
        np.testing.assert_allclose(marks[:, 1], y)
        np.testing.assert_allclose(marks[:, 2], -p.value("pic", "core_height_um") + up)

    def test_origin_is_core_number_one(self):
        p = Params.load()
        for part in ("pic", "mla"):
            y = geometry.core_yz(p, part)[0]
            self.assertEqual(dhm.part_origin_xy(p, part)[1], y[0] if axes.first_y(2, 1.0) < 0 else y[-1])

    def test_mla_image_shows_the_lens_errors(self):
        d = json.load(open(DEFAULT_PATH, encoding="utf-8"))
        d["mla"]["core_error_um"]["value"] = 1.0
        d["mla"]["plate_height_um"]["value"] = 141.0
        p = Params(d)
        out = dhm.simulate(p)
        path = os.path.join(tempfile.mkdtemp(), "m.mat")
        dhm.export_mat(path, p, out, dhm.reconstruct(p, out))
        got = dhm.mla_lens_centres(path, x_col_um=p.value("mla", "gap_to_pic_um") - 5.0)["centres_um"]
        true = geometry.core_yz(p, "mla")[0]
        self.assertGreaterEqual(len(got), 12)
        for v in got:
            self.assertLess(np.abs(true - v).min(), 0.1)


if __name__ == "__main__":
    unittest.main()
