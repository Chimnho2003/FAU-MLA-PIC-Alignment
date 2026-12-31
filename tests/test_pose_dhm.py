"""Shared 6-DOF pose: viewer map and DHM grid map must agree; unsupported parts are reported."""
import json
import unittest

import numpy as np

from fau_pic_sim import alignment, dhm
from fau_pic_sim.params import DEFAULT_PATH, Params


def _params(overrides=None):
    with open(DEFAULT_PATH, encoding="utf-8") as fh:
        d = json.load(fh)
    return Params(d)


class ViewerDhmMap(unittest.TestCase):
    def test_viewer_inverse_matches_grid_map(self):
        rng = np.random.default_rng(11)
        piv = (480.0, 0.0)
        q = {"x": 6.0, "y": -8.0, "z": 3.0, "p": 0.0, "yw": 0.5, "r": 0.0}
        dx, dy, rot = dhm.dhm_pose_from_viewer(q, piv)
        a = np.deg2rad(q["yw"])
        R = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
        P = rng.uniform(-900, 900, size=(20, 2))
        viewer = (R @ (P - piv).T).T + np.array(piv) + np.array([q["x"], q["y"]])
        back = dhm._pose_map(viewer[:, 0], viewer[:, 1], dx, dy, rot)
        np.testing.assert_allclose(np.stack(back, axis=1), P, atol=1e-9)

    def test_notes(self):
        zero = {"x": 0, "y": 0, "z": 0, "p": 0, "yw": 0, "r": 0}
        p = _params()                                                       # default MLA height, 2000 um
        text = " ".join(dhm.pose_notes(None, p))
        self.assertIn("almost invisible", text)
        self.assertIn("16.5 um below the sensor", text)
        n = " ".join(dhm.pose_notes({"mla": dict(zero, z=5.0), "fau": dict(zero, x=1.0)}, p))
        self.assertIn("11.5 um below the sensor", n)
        self.assertIn("FAU", n)
        self.assertNotIn("tilt smears", n)
        self.assertIn("MLA tilt smears its edge over 17.5 um", " ".join(dhm.pose_notes({"mla": dict(zero, r=0.5)}, p)))
        p.set_value("mla", "plate_height_um", value=1001.0)
        self.assertNotIn("almost invisible", " ".join(dhm.pose_notes(None, p)))

    def test_alignment_check_uses_app_axes(self):
        """CD, round 32: the 1 dB limits of the lens relay, each with its source."""
        check = alignment.limits(_params())
        rows = {r["key"]: r["limit"] for r in check["rows"]}
        self.assertEqual(rows, {"z": 22.0, "xy": 1.44, "p": 0.24, "yw": 0.24, "r": 0.043})
        self.assertTrue(all(r["from"] for r in check["rows"]))


class ObjectWithPose(unittest.TestCase):
    def test_mla_pose_equals_param_pose(self):
        q = {"x": 6.0, "y": -8.0, "z": 0.0, "p": 0.0, "yw": 0.5, "r": 0.0}
        p = _params()
        x, y, opd_pose, _, _ = dhm.object_opd(p, pixel_um=5.0, include_mla=True,
                                              pose={"mla": q})
        dx, dy, rot = dhm.dhm_pose_from_viewer(q, dhm.part_origin_xy(p, "mla"))
        d = json.load(open(DEFAULT_PATH, encoding="utf-8"))
        d["dhm"]["mla_pose_dx_um"]["value"] = dx
        d["dhm"]["mla_pose_dy_um"]["value"] = dy
        d["dhm"]["mla_pose_rot_deg"]["value"] = rot
        _, _, opd_param, _, _ = dhm.object_opd(Params(d), pixel_um=5.0, include_mla=True)
        np.testing.assert_allclose(opd_pose, opd_param, atol=1e-9)


if __name__ == "__main__":
    unittest.main()
