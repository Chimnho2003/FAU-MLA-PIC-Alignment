import json
import unittest

from fau_pic_sim import dhm
from fau_pic_sim.app import merge_saved
from fau_pic_sim.params import Params, DEFAULT_PATH


def _d():
    return Params.load(DEFAULT_PATH).to_dict()


class TestLens(unittest.TestCase):
    def test_lens_values_follow_from_magnification_and_na(self):
        d = _d()
        self.assertIsNone(dhm.lens_setup(Params(d)))                  # lensless by default
        d["dhm"]["setup"]["value"] = "lens"
        o = dhm.lens_setup(Params(d))
        self.assertAlmostEqual(o["dx_um"], 0.345)
        self.assertAlmostEqual(o["dof_um"], 8.35, places=2)
        self.assertAlmostEqual(o["fov_y_um"], 2448 * 0.345)
        out = dhm.simulate(Params(d))
        self.assertEqual(out["sensor_I"].shape, (2448, 2048))
        self.assertAlmostEqual(out["dx_um"], 0.345)
        d["dhm"]["lens_magnification"]["value"], d["dhm"]["lens_na"]["value"] = 20, 0.4
        o = dhm.lens_setup(Params(d))                                 # 20x: half the field, about half the focus depth
        self.assertAlmostEqual(o["fov_y_um"], 2448 * 0.1725)
        self.assertAlmostEqual(o["dof_um"], 4.09, places=2)
        d["dhm"]["lens_na"]["value"] = 1.5
        with self.assertRaises(ValueError):
            dhm.lens_setup(Params(d))

    def test_old_saved_noise_gets_the_new_default_but_a_later_choice_stays(self):
        old, chosen = _d(), _d()
        old["dhm"]["phase_noise_rad"].update(value=0.03, source="... 0.03 is a transfer assumption, adjustable.")
        chosen["dhm"]["phase_noise_rad"]["value"] = 0.03
        self.assertEqual(merge_saved(_d(), old)["dhm"]["phase_noise_rad"]["value"], 0.05)
        self.assertEqual(merge_saved(_d(), chosen)["dhm"]["phase_noise_rad"]["value"], 0.03)


class EveryLensChoice(unittest.TestCase):
    def test_dhm_images_at_the_default_gap(self):
        """What the "DHM images" button does, for each choice; also with the PIC moved far out of the view."""
        away = {"pic": {"x": -900.0, "y": 0.0, "z": 0.0, "p": 0.0, "r": 0.0, "yw": 0.0}}
        for M, NA, pose in ((10, 0.28, None), (20, 0.4, None), (20, 0.4, away)):
            d = _d()
            d["dhm"]["setup"]["value"] = "lens"
            d["dhm"]["lens_magnification"]["value"], d["dhm"]["lens_na"]["value"] = M, NA
            r = dhm.dhm_bundle(Params(d), pose=pose)
            self.assertEqual(len(r["images"]), 3, (M, pose))


if __name__ == "__main__":
    unittest.main()
