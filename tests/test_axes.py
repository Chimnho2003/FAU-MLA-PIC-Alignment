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

FRAMES = axes.FRAMES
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
                to_mla = frame == "to_mla" or part == "pic"
                np.testing.assert_allclose(z, LIGHT if to_mla else -LIGHT)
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

    def test_plus_z_on_the_mla(self):
        """Opens the gap when Z goes from the PIC to the MLA, closes it otherwise."""
        self.assertGreater(axes.pose_to_model(dict(Q, z=1.0), "mla", "to_mla")["x"], 0)
        self.assertLess(axes.pose_to_model(dict(Q, z=1.0), "mla", "pic_only")["x"], 0)

    def test_number_one_is_at_the_lowest_global_y(self):
        ends = np.array([[0.0, -952.5, 0.0], [0.0, 952.5, 0.0]])
        for frame in FRAMES:
            first = axes.first_y(16, 127.0, frame)
            low = ends[np.argmin(axes.to_user(ends, "global", frame)[:, 1])]
            self.assertEqual(first, low[1])


class Exports(unittest.TestCase):
    def test_exported_points_keep_their_physical_place(self):
        p = Params.load(DEFAULT_PATH)
        for name, make in (("pic", geometry.pic_cloud), ("mla", geometry.mla_cloud), ("fau", geometry.fau_cloud)):
            pts, nrm, _ = make(p, np.random.default_rng(0), 0.0005, noise=False)
            world, wn = axes.place(name, pts, nrm, p)
            for frame in FRAMES:
                u, un = axes.export_cloud(name, pts, nrm, p, frame)
                np.testing.assert_allclose(axes.to_model(u, "global", frame), world, atol=1e-9)
                np.testing.assert_allclose(axes.to_model(un, "global", frame), wn, atol=1e-12)

    def test_parts_stand_in_order_along_z(self):
        """PIC, then the MLA, then the FAU along global Z, or the other way round."""
        p = Params.load(DEFAULT_PATH)
        for frame, sign in (("to_mla", 1), ("pic_only", -1)):
            z = {}
            for name, make in (("pic", geometry.pic_cloud), ("mla", geometry.mla_cloud), ("fau", geometry.fau_cloud)):
                pts, nrm, _ = make(p, np.random.default_rng(0), 0.0005, noise=False)
                z[name] = sign * axes.export_cloud(name, pts, nrm, p, frame)[0][:, 2]
            self.assertLessEqual(z["pic"].max(), 1e-6)
            self.assertGreater(z["mla"].min(), 0)
            self.assertGreaterEqual(z["fau"].min(), z["mla"].max() - 1e-6)

    def test_mat_grid_reads_every_generation_of_files(self):
        x, y = np.array([-2.0, 0.0, 3.0]), np.array([1.0, 2.0])
        for m in ({"x_um": x, "y_um": y}, {"z_um": -x, "y_um": y},
                  {"z_um": x, "y_um": -y, "axis_signs": np.array([[-1.0, 1.0]])}):
            got = dhm.mat_grid(m)
            np.testing.assert_allclose(got[0], x)
            np.testing.assert_allclose(got[1], y)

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
