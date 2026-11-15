import os, shutil, subprocess, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.helpers import Env
from smith_vault import db, spot, update


class LiveSource(unittest.TestCase):
    def setUp(self):
        self.e = Env()

    def tearDown(self):
        self.e.close()

    def test_owner_chooses_how_often_the_free_source_refreshes(self):
        s, r, *_ = self.e.req("PUT", "/api/spot/provider", {"provider": "goldapicom", "live_sec": 300})
        self.assertEqual((s, r["live_sec"]), (200, 300))
        self.assertEqual(spot.interval_sec("goldapicom"), 300)
        self.assertEqual(self.e.req("PUT", "/api/spot/provider", {"provider": "goldapicom", "live_sec": 10})[0], 400)
        self.assertEqual(self.e.req("PUT", "/api/spot/provider", {"provider": "metalcharts", "live_sec": 60})[0], 400)
        self.assertEqual(spot.interval_sec("goldapicom"), 300)            # refused changes leave it alone
        db.set_setting("spot_live_sec", 5)                                 # even a bad stored value is held to 30
        self.assertEqual(spot.interval_sec("goldapicom"), 30)

    def test_free_source_is_30s_and_others_are_not(self):
        self.assertEqual(spot.interval_sec("goldapicom"), 30)
        self.assertGreater(spot.interval_sec("metalcharts"), 600)
        self.assertTrue(spot.is_live("goldapicom"))
        self.assertFalse(spot.is_live("goldapi"))


class Parsers(unittest.TestCase):
    def test_metalcharts(self):
        p = spot.parse({"data": {"XAU": 4000, "XAG": "48.5", "XPT": {"price": 1600}, "XPD": 1400}})
        self.assertEqual(p, {"gold": 4000.0, "silver": 48.5, "platinum": 1600.0, "palladium": 1400.0})
        with self.assertRaises(spot.SpotError):
            spot.parse({"data": {"XAU": 4000}})
        with self.assertRaises(spot.SpotError):
            spot.parse({"data": {"XAU": 0, "XAG": 1, "XPT": 1, "XPD": 1}})

    def test_metalpriceapi_both_shapes(self):
        a = spot.parse_metalpriceapi({"success": True, "rates": {"USDXAU": 4000, "USDXAG": 50, "USDXPT": 1600, "USDXPD": 1500}})
        self.assertEqual(a["gold"], 4000.0)
        b = spot.parse_metalpriceapi({"success": True, "rates": {"XAU": 0.00025, "XAG": 0.02, "XPT": 0.000625, "XPD": 0.001}})
        self.assertEqual((b["gold"], b["silver"]), (4000.0, 50.0))
        with self.assertRaises(spot.SpotError):
            spot.parse_metalpriceapi({"success": False, "error": {"info": "bad key"}})

    def test_custom_paths_units_and_invert(self):
        cfg = {"paths": {"gold": "d.items[0].g", "silver": "d.s", "platinum": "d.p", "palladium": "d.pd"}, "unit": "gram", "invert": False}
        body = {"d": {"items": [{"g": 100}], "s": 1, "p": 50, "pd": 40}}
        out = spot.parse_custom(body, cfg)
        self.assertAlmostEqual(out["gold"], 3110.35, places=2)
        cfg2 = dict(cfg, unit="toz", invert=True)
        body2 = {"d": {"items": [{"g": 0.00025}], "s": 0.02, "p": 0.000625, "pd": 0.001}}
        self.assertEqual(spot.parse_custom(body2, cfg2)["gold"], 4000.0)
        with self.assertRaises(spot.SpotError):
            spot.parse_custom({}, cfg)

    def test_custom_settings_are_validated(self):
        for bad in ({"url": "http://x.example/a"}, {"url": "https://u:p@x.example/a"}, {"unit": "pound"},
                    {"url": "https://x.example/a", "header": "Bad Header"}, {"url": "https://x.example", "paths": {"gold": "a;b"}}):
            with self.assertRaises(ValueError):
                spot._clean_custom(bad)


class Budget(unittest.TestCase):
    def setUp(self):
        self.e = Env()

    def tearDown(self):
        self.e.close()

    def test_refresh_stops_at_the_budget_and_does_not_call_out(self):
        from smith_vault import httpc
        old, httpc.get = httpc.get, lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not call"))
        try:
            spot.configure("metalcharts", key="K", monthly_cap=0)
            r = spot.refresh()
            self.assertFalse(r["refreshed"])
            self.assertIn("budget", r["reason"])
        finally:
            httpc.get = old

    def test_goldapi_uses_four_calls_so_a_small_budget_blocks_it(self):
        spot.configure("goldapi", key="K", monthly_cap=3)
        self.assertFalse(spot.refresh()["refreshed"])


def wr(p, t):
    with open(p, "w") as f:
        f.write(t)


def rd(p):
    with open(p) as f:
        return f.read()


def git(cwd, *a):
    subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True,
                   env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t"))


class Updater(unittest.TestCase):
    def setUp(self):
        self.e = Env("pw")
        self.t = tempfile.mkdtemp()
        self.origin, self.work, self.clone = (os.path.join(self.t, n) for n in ("origin.git", "work", "clone"))
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", self.origin], check=True)
        subprocess.run(["git", "clone", "-q", self.origin, self.work], check=True, capture_output=True)
        wr(os.path.join(self.work, "VERSION"), "1.0.0\n")
        git(self.work, "add", "."); git(self.work, "commit", "-qm", "first"); git(self.work, "push", "-q", "origin", "HEAD:main")
        subprocess.run(["git", "clone", "-q", self.origin, self.clone], check=True, capture_output=True)
        self._root, update.ROOT = update.ROOT, self.clone

    def tearDown(self):
        update.ROOT = self._root
        self.e.close()
        shutil.rmtree(self.t, ignore_errors=True)

    def push_change(self, text="new feature"):
        wr(os.path.join(self.work, "VERSION"), "1.1.0\n")
        git(self.work, "commit", "-qam", text); git(self.work, "push", "-q", "origin", "HEAD:main")

    def test_up_to_date_then_behind_then_applies_after_a_backup(self):
        self.assertEqual(update.check()["behind"], 0)
        self.assertFalse(update.apply()["updated"])
        self.push_change("Add chart")
        c = update.check()
        self.assertEqual((c["behind"], c["changes"]), (1, ["Add chart"]))
        r = update.apply()
        self.assertTrue(r["updated"])
        self.assertTrue(r["backup"].endswith("before-update.db"))
        self.assertEqual(rd(os.path.join(self.clone, "VERSION")).strip(), "1.1.0")
        self.assertEqual(update.check()["behind"], 0)

    def test_hand_edited_files_stop_the_update(self):
        self.push_change()
        wr(os.path.join(self.clone, "VERSION"), "hacked\n")
        with self.assertRaises(update.UpdateError):
            update.apply()

    def test_local_commits_stop_the_update(self):
        wr(os.path.join(self.clone, "x.txt"), "mine")
        git(self.clone, "add", "."); git(self.clone, "commit", "-qm", "mine")
        self.push_change()
        with self.assertRaises(update.UpdateError):
            update.apply()

    def test_api_needs_password_and_reports_status(self):
        s, j, *_ = self.e.req("GET", "/api/update/check", auth=False)
        self.assertEqual(s, 401)
        self.push_change("Fix thing")
        s, j, *_ = self.e.req("GET", "/api/update/check")
        self.assertEqual((s, j["behind"]), (200, 1))


if __name__ == "__main__":
    unittest.main()
