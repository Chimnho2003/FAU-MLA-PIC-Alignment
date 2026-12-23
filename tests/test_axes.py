"""User axes: X up, Y along the row, Z along the light. Right-handed, and no part moves because of the names."""
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from fau_pic_sim import axes, cli, dhm, geometry  # noqa: E402
from fau_pic_sim.params import DEFAULT_PATH, Params  # noqa: E402

FRAMES = ("shared", "per_part")
LIGHT, ROW, UP = np.eye(3)                      # model frame; +LIGHT = from the PIC toward the FAU
Q = {"x": 3.0, "y": -4.0, "z": 5.0, "p": 0.7, "yw": -1.1, "r": 2.3}


def turn(axis, deg):
    """Right-hand rotation about a unit axis (Rodrigues)."""
    a, t = np.asarray(axis, float), np.deg2rad(deg)
    K = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
    return np.eye(3) + np.sin(t) * K + (1 - np.cos(t)) * K @ K


class Axes(unittest.TestCase):
    def test_right_handed_and_directions(self):
        for frame in FRAMES:
            for part in axes.PARTS:
                x, y, z = axes.basis(part, frame)
                np.testing.assert_allclose(np.cross(x, y), z)
                np.testing.assert_allclose(x, UP)
                self.assertEqual(abs(y @ ROW), 1.0)
                into_fau_side = frame == "per_part" and part != "pic"
                np.testing.assert_allclose(z, LIGHT if into_fau_side else -LIGHT)
        self.assertRaises(ValueError, axes.basis, "mla", "typo")

    def test_pose_round_trip(self):
        for frame in FRAMES:
            for part in axes.PARTS:
                back = axes.pose_to_user(axes.pose_to_model(Q, part, frame), part, frame)
                for k, v in Q.items():
                    self.assertAlmostEqual(back[k], v)

    def test_turns_follow_the_right_hand_rule_on_the_user_axes(self):
        """Model matrix of the converted pose = yaw about X, pitch about Y, roll about Z."""
        for frame in FRAMES:
            for part in axes.PARTS:
                x, y, z = axes.basis(part, frame)
                want = turn(x, Q["yw"]) @ turn(y, Q["p"]) @ turn(z, Q["r"])
                m = axes.pose_to_model(Q, part, frame)
                np.testing.assert_allclose(dhm.rot_matrix(m), want, atol=1e-12)

    def test_plus_z_on_the_mla_closes_the_gap(self):
        self.assertLess(axes.pose_to_model(dict(Q, z=1.0), "mla", "shared")["x"], 0)
        self.assertGreater(axes.pose_to_model(dict(Q, z=1.0), "mla", "per_part")["x"], 0)


class Exports(unittest.TestCase):
    def test_exported_points_keep_their_physical_place(self):
        p = Params.load(DEFAULT_PATH)
        for name, make in (("pic", geometry.pic_cloud), ("mla", geometry.mla_cloud), ("fau", geometry.fau_cloud)):
            pts, nrm, _ = make(p, np.random.default_rng(0), 0.0005, noise=False)
            world, wn = axes.place(name, pts, nrm, p)
            for frame in FRAMES:
                u, un = axes.export_cloud(name, pts, nrm, p, frame)
                np.testing.assert_allclose(axes.to_model(u, name, frame), world, atol=1e-9)
                np.testing.assert_allclose(axes.to_model(un, name, frame), wn, atol=1e-12)

    def test_parts_stand_in_order_along_z(self):
        """Shared frame: PIC in front (+Z), then the MLA, then the FAU, gap between PIC and MLA as set."""
        p = Params.load(DEFAULT_PATH)
        z = {}
        for name, make in (("pic", geometry.pic_cloud), ("mla", geometry.mla_cloud), ("fau", geometry.fau_cloud)):
            pts, nrm, _ = make(p, np.random.default_rng(0), 0.0005, noise=False)
            z[name] = axes.export_cloud(name, pts, nrm, p, "shared")[0][:, 2]
        self.assertGreaterEqual(z["pic"].min(), -1e-6)
        self.assertLess(z["mla"].max(), 0)
        self.assertLessEqual(z["fau"].max(), z["mla"].min() + 1e-6)

    def test_mat_file_has_user_axes_and_old_files_still_read(self):
        x, y = np.array([-2.0, 0.0, 3.0]), np.array([1.0, 2.0])
        np.testing.assert_allclose(dhm.mat_grid({"z_um": -x, "y_um": y})[0], x)
        np.testing.assert_allclose(dhm.mat_grid({"x_um": x, "y_um": y})[0], x)

    def test_command_line_files_name_their_axes(self):
        data = json.loads(Path(DEFAULT_PATH).read_text(encoding="utf-8"))
        data["sampling"]["points_per_um2"]["value"] = 0.0005
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "p.json"
            src.write_text(json.dumps(data), encoding="utf-8")
            out, keep = Path(d) / "out", sys.stdout
            sys.stdout = io.StringIO()
            try:
                cli.main(["--params", str(src), "--out", str(out)])
            finally:
                sys.stdout = keep
            self.assertIn("comment axes: X up", (out / "mla.ply").read_text())
            self.assertIn("X up", json.loads((out / "summary.json").read_text())["axes"])


if __name__ == "__main__":
    unittest.main()
