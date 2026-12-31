import json
import unittest
from pathlib import Path

import numpy as np

from fau_pic_sim import alignment, app, axes, dhm, geometry, waveguide_find
from fau_pic_sim.params import Params

REAL = Path(__file__).resolve().parents[1] / "params" / "default.json"


def data():
    """The real default values with the MLA switched off (FAU facing the PIC)."""
    d = json.loads(REAL.read_text(encoding="utf-8"))
    d["mla"]["enabled"]["value"] = False
    return d


class FauMode(unittest.TestCase):
    def test_mla_is_hidden_and_the_fau_faces_the_pic(self):
        p = Params(data())
        self.assertFalse(geometry.mla_on(p))
        self.assertAlmostEqual(geometry.fau_face_x(p), 17.64)
        self.assertAlmostEqual(geometry.fau_axis_z(p), -p.value("pic", "core_height_um"))
        self.assertEqual(sorted(app.generate(data(), False, 5000)[1]), ["fau", "pic"])

    def test_fau_has_the_browave_b1_size(self):
        p = Params(data())
        self.assertAlmostEqual(2 * geometry.fau_half_y(p), 3200.0)
        pts = geometry.fau_view_cloud(p, np.random.default_rng(1), False)[0]
        lo, hi = pts.min(0), pts.max(0)
        self.assertAlmostEqual(hi[0] - lo[0], 12000, delta=20)
        self.assertAlmostEqual(hi[2] - lo[2], 2500, delta=5)
        self.assertAlmostEqual(hi[2], 1000, delta=5)

    def test_check_uses_the_2_db_case(self):
        rows = {r["key"]: r["limit"] for r in alignment.limits(Params(data()))["rows"]}
        self.assertEqual((rows["z"], rows["p"], rows["yw"]), (2.36, 0.271, 0.139))

    def test_fibre_cores_are_found(self):
        d = data()
        d["dhm"]["setup"]["value"] = "lens"
        d["dhm"]["lens_magnification"]["value"], d["dhm"]["lens_na"]["value"] = 20, 0.4
        q = dict(x=2.0, y=5.0, z=3.0, p=0.2, r=0.02, yw=0.1)
        r = waveguide_find.find(Params(d), {"fau": q}, part="fau")
        self.assertEqual((r["found"], r["false"]), (r["in_view"], 0))
        self.assertGreaterEqual(r["found"], 3)
        self.assertLess(r["rms_sideways_um"], 0.2)
        self.assertLess(r["rms_height_um"], 1.0)


class MlaBack(unittest.TestCase):
    """CD, 2026-12-29: PIC, MLA and FAU together, with a second MLA on the FAU side."""

    def real(self):
        return json.loads(REAL.read_text(encoding="utf-8"))

    def test_default_shows_all_parts_with_the_second_mla_between(self):
        p = Params(self.real())
        self.assertTrue(geometry.mla_on(p))
        self.assertAlmostEqual(geometry.fau_face_x(p), 3240.0)
        self.assertEqual(sorted(app.generate(self.real(), False, 5000)[1]), ["fau", "mla", "pic"])
        pts, nrm, _ = geometry.mla_cloud(p, np.random.default_rng(1), 0.001, noise=False)
        x = axes.place("mla2", pts, nrm, p)[0][:, 0]
        self.assertGreater(x.min(), 360 + 760 + 999)            # behind the first MLA
        self.assertLess(x.max(), geometry.fau_face_x(p) - 300)  # in front of the fibres

    def test_an_old_saved_setting_does_not_hide_the_mla(self):
        saved = {"mla": {"enabled": {"value": False}}, "fau": {"gap_to_mla_um": {"value": 100}}}
        d = app.merge_saved(self.real(), saved)
        self.assertEqual((d["mla"]["enabled"]["value"], d["fau"]["gap_to_mla_um"]["value"]), (True, 360))


if __name__ == "__main__":
    unittest.main()
