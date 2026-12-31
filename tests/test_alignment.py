"""Alignment check: limits follow the part values, the relative pose is in true scale, bad values are refused."""
import json
import math
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from fau_pic_sim import alignment, app
from fau_pic_sim.params import DEFAULT_PATH, InputError, Params


def _params(**changes):
    d = json.loads(DEFAULT_PATH.read_text(encoding="utf-8"))
    for key, value in changes.items():
        section, name = key.split("__")
        d[section][name]["value"] = value
    return Params(d)


def _limits(**changes):
    return {r["key"]: r["limit"] for r in alignment.limits(_params(**changes))["rows"]}


class Limits(unittest.TestCase):
    def test_default_values_give_the_agreed_limits(self):
        self.assertEqual(_limits(), {"z": 22.0, "xy": 1.44, "p": 0.24, "yw": 0.24, "r": 0.043})

    def test_focal_length_changes_pitch_and_yaw_only(self):
        a = _limits(mla__lens_focal_length_1550_um=700)
        self.assertEqual((a["p"], a["yw"], a["xy"], a["r"]), (0.12, 0.12, 1.44, 0.043))

    def test_pitch_and_channel_count_change_roll(self):
        both = _limits(pic__channel_pitch_um=254, mla__lens_pitch_um=254)
        self.assertEqual(both["r"], 0.022)
        fewer = _limits(pic__waveguide_count=8, mla__lens_count=8)
        self.assertEqual(fewer["r"], 0.093)

    def test_a_single_channel_has_no_roll_limit(self):
        self.assertNotIn("r", _limits(pic__waveguide_count=1, mla__lens_count=1))

    def test_different_pitch_is_said(self):
        out = alignment.limits(_params(pic__channel_pitch_um=250))
        self.assertIn("differ", " ".join(out["warnings"]))
        self.assertEqual({r["key"]: r["limit"] for r in out["rows"]}["r"], 0.022)

    def test_the_used_values_are_listed(self):
        used = dict(alignment.limits(_params(pic__waveguide_count=12))["used"])
        self.assertEqual((used["Channels"], used["Lens focal length"]), ("12", "350 um"))


class RelativePose(unittest.TestCase):
    def test_pic_not_moved_gives_the_own_pose(self):
        q = alignment.relative_pose(_params(), {"mla": {"x": 2.0, "r": 0.1}})
        self.assertEqual((q["x"], q["r"], q["y"]), (2.0, 0.1, 0.0))

    def test_tilted_pic_uses_the_true_distance(self):
        """PIC pitched 1 deg: the lens, 350 um in front of the facet, is off by 350 sin(1 deg) in X."""
        q = alignment.relative_pose(_params(), {"pic": {"p": 1.0}})
        self.assertAlmostEqual(abs(q["x"]), 350 * math.sin(math.radians(1.0)), delta=0.01)
        self.assertAlmostEqual(abs(q["p"]), 1.0, places=6)

    def test_moving_both_parts_together_changes_nothing(self):
        q = alignment.relative_pose(_params(), {"pic": {"x": 5.0, "y": -3.0}, "mla": {"x": 5.0, "y": 3.0}})
        # PIC Y points the other way from MLA Y (project axes), PIC X the same way
        self.assertAlmostEqual(q["x"], 0.0, places=9)
        self.assertAlmostEqual(q["y"], 0.0, places=9)

    def test_states(self):
        out = alignment.check(_params(), {"mla": {"x": 1.3, "z": 5.0, "r": 0.05}})
        states = {r["key"]: r["state"] for r in out["rows"]}
        self.assertEqual((states["xy"], states["z"], states["r"]), ("NEAR", "OK", "OUT"))
        self.assertFalse(out["inside"])


class BadValues(unittest.TestCase):
    def test_refused_with_a_plain_message(self):
        for change, text in (({"wavelength_nm": 0}, "Wavelength (nm): must be above 0"),
                             ({"pic__waveguide_count": None}, "PIC: Waveguide count: value is missing"),
                             ({"mla__gap_to_pic_um": -100}, "MLA: Gap to pic (um): must be 0 or more"),
                             ({"pic__channel_pitch_um": 0}, "PIC: Channel pitch (um): must be above 0")):
            d = json.loads(DEFAULT_PATH.read_text(encoding="utf-8"))
            for key, value in change.items():
                if "__" in key:
                    s, n = key.split("__")
                    d[s][n]["value"] = value
                else:
                    d[key]["value"] = value
            with self.assertRaises(InputError) as e:
                Params(d).validate()
            self.assertEqual(str(e.exception), text)

    def test_defaults_and_presets_pass(self):
        _params().validate()
        for path in (app.ROOT / "params" / "presets").glob("*.json"):
            d = json.loads(DEFAULT_PATH.read_text(encoding="utf-8"))
            for section, values in json.loads(path.read_text(encoding="utf-8")).items():
                if isinstance(values, dict):
                    for k, v in values.items():
                        d[section][k]["value"] = v
            Params(d).validate()

    def test_the_server_answers_with_the_message(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            d = json.loads(DEFAULT_PATH.read_text(encoding="utf-8"))
            d["wavelength_nm"]["value"] = 0
            url = f"http://127.0.0.1:{server.server_address[1]}/api/dhm"
            with self.assertRaises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(url, data=json.dumps({"params": d}).encode(), timeout=30)
            self.assertEqual(e.exception.code, 400)
            self.assertEqual(json.loads(e.exception.read())["error"], "Wavelength (nm): must be above 0")
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
