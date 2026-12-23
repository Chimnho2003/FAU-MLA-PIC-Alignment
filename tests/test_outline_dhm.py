"""Plate and chip outline in y must match the real geometry within one pixel, untilted and tilted."""
import json
import unittest

import numpy as np

from fau_pic_sim import dhm
from fau_pic_sim.params import DEFAULT_PATH, Params

PIX = 1.1  # DHM pixel (um)


def _params():
    return Params(json.load(open(DEFAULT_PATH, encoding="utf-8")))


def _q(p=0.0, r=0.0):
    return {"x": 0.0, "y": 0.0, "z": 0.0, "p": p, "yw": 0.0, "r": r}


def _y_edge(contrast, ys):
    """Largest |y| where the object's complex contrast |field - 1| is above half its maximum.
    Complex contrast, not OPD: a partly covered edge pixel has a wrapped OPD (angle / k)."""
    thr = 0.5 * np.max(contrast)
    idx = np.nonzero(contrast > thr)[0]
    return float(np.max(np.abs(ys[idx])))


class OutlineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = _params()

    def test_mla_plate_outline_y(self):
        p = self.p
        ys = np.arange(-1300.0, 1300.0, PIX)
        Gp, thk = p.value("mla", "gap_to_pic_um"), p.value("mla", "substrate_thickness_um")
        X = np.full_like(ys, Gp + thk / 2)                # column through the plate, away from the lenses
        X2, Y2 = np.meshgrid(X, ys, indexing="xy")
        expect = dhm._mla_half_y(p)
        k = 2 * np.pi / (p.value("wavelength_nm") / 1000.0)
        for q in (_q(), _q(p=0.5), _q(r=0.5)):
            opd, amp = dhm.ray_opd(p, "mla", X2, Y2, q, dz_um=0.5, return_amp=True)
            contrast = np.abs(amp * np.exp(1j * k * opd) - 1.0)
            edge = _y_edge(contrast[:, 0], ys)
            # rolled plate: the outermost corner leans out by half the height * sin(roll)
            lean = p.value("mla", "plate_height_um") / 2 * np.sin(np.radians(q["r"]))
            self.assertLessEqual(abs(edge - expect - lean), PIX, f"plate edge {edge} vs {expect} + {lean} at {q}")

    def test_pic_chip_outline_y(self):
        p = self.p
        ys = np.arange(-1300.0, 1300.0, PIX)
        X2, Y2 = np.meshgrid(np.full_like(ys, -50.0), ys, indexing="xy")
        p = _params(); p.set_value("pic", "chip_width_um", value=2072.0)   # both chip edges inside the scan
        expect = dhm._pic_half_y(p)
        depth = p.value("pic", "chip_thickness_um") + p.value("pic", "core_height_um") + p.value("pic", "waveguide_height_um") / 2
        for q in (_q(), _q(p=0.5), _q(r=0.5)):
            opd = dhm.ray_opd(p, "pic", X2, Y2, q, dz_um=0.5)
            edge = _y_edge(opd[:, 0], ys)
            # half of the thickness is crossed where the side face is at mid depth (pivot at the core height)
            lean = (depth / 2 - p.value("pic", "core_height_um")) * np.sin(np.radians(q["r"]))
            self.assertLessEqual(abs(edge - expect - lean), PIX, f"chip edge {edge} vs {expect} + {lean} at {q}")


if __name__ == "__main__":
    unittest.main()


class ViewerOriginTest(unittest.TestCase):
    """Viewer X, Y, yaw (about the lens-1 origin) -> DHM pose -> read-back origin must give back X, Y, and rot = -yaw."""

    def test_viewer_xy_yaw_round_trip(self):
        p = _params()
        O = dhm.part_origin_xy(p, "mla")
        for q in (dict(x=5.0, y=-3.0, yw=0.5), dict(x=-12.0, y=8.0, yw=-0.8), dict(x=0.0, y=0.0, yw=0.3)):
            dx, dy, rot = dhm.dhm_pose_from_viewer(dict(q, z=0, p=0, r=0), O)
            ox, oy = dhm.mla_origin_displacement(p, dx, dy, rot)
            self.assertAlmostEqual(ox, q["x"], places=9)
            self.assertAlmostEqual(oy, q["y"], places=9)
            self.assertAlmostEqual(rot, -q["yw"], places=12)
