"""The screen in a real (hidden) browser. Needs Playwright; skipped without it, except where it is required."""
import json
import os
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

from fau_pic_sim import app

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    if os.environ.get("REQUIRE_SCREEN_TESTS"):
        raise
    sync_playwright = None


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class Screen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.td = tempfile.TemporaryDirectory()
        cls.old = app.USER_PATH, app.RUNTIME_DIR
        app.USER_PATH, app.RUNTIME_DIR = Path(cls.td.name) / "user.json", Path(cls.td.name)
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.server.shutdown()
        cls.server.server_close()
        app.USER_PATH, app.RUNTIME_DIR = cls.old
        cls.td.cleanup()

    def setUp(self):
        self.page = self.browser.new_page(viewport={"width": 1500, "height": 900})
        self.errors = []
        self.page.on("pageerror", lambda e: self.errors.append(str(e)))
        self.page.goto(f"http://127.0.0.1:{self.server.server_address[1]}/")
        self.page.wait_for_function("() => chk && chk.rows.length && clouds")

    def tearDown(self):
        self.page.close()
        self.assertEqual(self.errors, [])

    def settle(self):
        self.page.wait_for_timeout(900)
        self.page.wait_for_function("() => !chkBusy")

    def limit(self, axis):
        return self.page.inner_text(f"#lim-{axis}")

    def type_value(self, form, label, value):
        if self.page.is_hidden("#side"):
            self.page.click("#btn-settings")
        box = self.page.locator(f"#{form} label.row", has_text=label).locator("input")
        box.evaluate("(e, v) => { e.value = v; e.dispatchEvent(new Event('input')); }", str(value))
        self.settle()

    def test_limits_follow_the_part_values(self):
        self.assertEqual((self.limit("p"), self.limit("r")), ("\u00b10.24", "\u00b10.043"))
        self.type_value("form-mla", "Lens focal length", 700)
        self.assertEqual(self.limit("p"), "\u00b10.12")
        self.type_value("form-pic", "Waveguide count", 8)
        self.type_value("form-mla", "Lens count", 8)
        self.assertEqual(self.limit("r"), "\u00b10.093")
        self.type_value("form-pic", "Channel pitch", 254)
        self.type_value("form-mla", "Lens pitch (", 254)
        self.assertEqual(self.limit("r"), "\u00b10.046")
        used = self.page.inner_text("#limused")
        for text in ("700 um", "Channels 8", "254 um"):
            self.assertIn(text, used)

    def test_display_switch_does_not_change_the_check(self):
        self.page.evaluate("() => { picLocked = false; POSE.pic = { ...zeroPose(), p: 1 }; showPose(); }")
        self.settle()
        before = self.page.evaluate("() => chk.pose")
        self.page.evaluate("() => { $('lay-exag').click(); showPose(); }")
        self.settle()
        self.assertEqual(self.page.evaluate("() => chk.pose"), before)

    def test_confirm_does_not_tick_the_fau(self):
        self.page.click("#tools [data-part=fau]")
        self.page.fill("#pose-x", "500")
        self.page.click("#pose-ok")
        self.settle()
        self.assertNotIn("done", self.page.get_attribute(".step[data-step=fau]", "class"))
        self.assertIn("Not checked", self.page.inner_text("#st-fau"))

    def test_find_cores_out_of_view_reports_nothing(self):
        self.page.evaluate("() => { picLocked = false; POSE.pic = { ...zeroPose(), y: 5000 }; showPose(); }")
        self.page.click("#findwg")
        self.page.wait_for_function("() => !$('findwg').disabled", timeout=600000)
        text = self.page.inner_text("#wgbody")
        self.assertIn("No clear waveguide in the camera image", text)
        self.assertNotIn("false detection", text)
        self.assertNotIn("done", self.page.get_attribute(".step[data-step=find]", "class"))

    def test_bad_value_is_explained(self):
        self.type_value("form-pic", "Channel pitch", 0)
        text = "PIC: Channel pitch (um): must be above 0"
        self.assertIn(text, self.page.inner_text("#status"))
        self.assertIn(text, self.page.inner_text("#axisnote"))
        self.assertNotIn("done", self.page.get_attribute(".step[data-step=mla]", "class"))


if __name__ == "__main__":
    unittest.main()
