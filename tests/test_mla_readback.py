"""MLA pose read-back from a simulated top view (transmission DHM, lab-free)."""
import json
import os
import tempfile
import unittest

import numpy as np

from fau_pic_sim import dhm
from fau_pic_sim.params import DEFAULT_PATH, Params


def _simulate(dx=0.0, dy=0.0, rot=0.0):
    d = json.load(open(DEFAULT_PATH, encoding="utf-8"))
    d["dhm"]["mla_pose_dx_um"]["value"] = dx
    d["dhm"]["mla_pose_dy_um"]["value"] = dy
    d["dhm"]["mla_pose_rot_deg"]["value"] = rot
    p = Params(d)
    out = dhm.simulate(p)
    rec = dhm.reconstruct(p, out)
    fd, path = tempfile.mkstemp(suffix=".mat")
    os.close(fd)
    dhm.export_mat(path, p, out, rec)
    return path


class MlaReadbackNominal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = _simulate()

    @classmethod
    def tearDownClass(cls):
        os.remove(cls.path)

    def test_back_edge_and_rotation(self):
        r = dhm.mla_readback(self.path)
        self.assertAlmostEqual(r["x_back_edge_um"], 860.0, delta=2.0)
        self.assertLess(abs(r["rotation_deg_from_back_edge"]), 0.1)

    def test_plate_ends(self):
        r = dhm.mla_readback(self.path)
        lo, hi = r["plate_ends_y_um"]
        self.assertAlmostEqual(lo, -1016.0, delta=3.0)
        self.assertAlmostEqual(hi, 1016.0, delta=3.0)

    def test_lens_centres_and_pitch(self):
        c = dhm.mla_lens_centres(self.path, x_col_um=95.6)
        self.assertEqual(c["lens_found"], 16)
        self.assertAlmostEqual(c["pitch_um"], 127.0, delta=0.1)


class MlaReadbackShifted(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = _simulate(dx=6.0, dy=-8.0, rot=0.5)

    @classmethod
    def tearDownClass(cls):
        os.remove(cls.path)

    def test_shift_and_rotation(self):
        r = dhm.mla_readback(self.path)
        self.assertAlmostEqual(r["x_back_edge_um"], 866.0, delta=2.0)
        self.assertAlmostEqual(r["rotation_deg_from_back_edge"], 0.5, delta=0.1)


if __name__ == "__main__":
    unittest.main()
