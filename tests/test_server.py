import json, os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.helpers import Env, JPG, tiny_png
from smith_vault import httpc, media, numista, sanitize, spot

COIN = {"id": 1700000000001, "kind": "coin", "name": "Peace dollar", "ctype": "Peace dollar", "asw": .7734,
        "year": "1923", "mint": "S", "grade": "MS63", "value": 85, "follow": True, "qty": 2, "cost": 150,
        "added": 1700000000001}
BAR = {"id": 1700000000002, "kind": "bullion", "name": "10 oz bar", "metal": "silver", "purity": .999, "oz": 10,
       "qty": 4, "cost": 1700, "added": 1700000000002}


class Base(unittest.TestCase):
    password = ""

    def setUp(self):
        self.e = Env(self.password)

    def tearDown(self):
        self.e.close()


class Sanitizer(unittest.TestCase):
    def test_bad_items_are_dropped_and_numbers_bounded(self):
        taken = set()
        self.assertIsNone(sanitize.item({"kind": "gem", "name": "x"}, taken))
        self.assertIsNone(sanitize.item({"kind": "bullion", "name": "x", "metal": "iron"}, taken))
        self.assertIsNone(sanitize.item({"kind": "note", "name": "  "}, taken))
        it = sanitize.item({"kind": "bullion", "name": "bar", "metal": "gold", "purity": 7, "oz": -3, "qty": 0,
                            "cost": "abc", "evil": "<x>", "id": 5}, taken)
        self.assertEqual((it["purity"], it["oz"], it["qty"], it["cost"]), (1.0, 0.0, 1, 0.0))
        self.assertNotIn("evil", it)

    def test_duplicate_ids_get_new_ones(self):
        taken = set()
        a = sanitize.item({"kind": "note", "name": "a", "id": 9}, taken)
        b = sanitize.item({"kind": "note", "name": "b", "id": 9}, taken)
        self.assertNotEqual(a["id"], b["id"])

    def test_picture_must_be_a_stored_file(self):
        self.assertIsNone(media.normalize("http://evil.example/x.png"))
        self.assertIsNone(media.normalize("/media/../../etc/passwd"))
        self.assertIsNone(media.normalize("data:image/png;base64,AAAA"))   # not a real image


class Api(Base):
    def test_empty_state_then_sync_roundtrip(self):
        s, j, *_ = self.e.req("GET", "/api/state")
        self.assertEqual((s, j["items"]), (200, []))
        r0 = j["rev"]
        s, j, *_ = self.e.req("POST", "/api/sync", {"upsert": [COIN, BAR], "gp": {"Peace dollar": {"MS63": 85}}})
        self.assertEqual(s, 200)
        self.assertGreater(j["rev"], r0)
        s, j, *_ = self.e.req("GET", "/api/state")
        self.assertEqual({i["id"] for i in j["items"]}, {COIN["id"], BAR["id"]})
        self.assertEqual(j["gp"]["Peace dollar"]["MS63"], 85.0)
        s, j2, *_ = self.e.req("POST", "/api/sync", {"delete": [BAR["id"]]})
        s, j, *_ = self.e.req("GET", "/api/state")
        self.assertEqual([i["id"] for i in j["items"]], [COIN["id"]])

    def test_requires_header_and_same_origin_for_writes(self):
        s, *_ = self.e.req("POST", "/api/sync", {"upsert": []}, sv=False)
        self.assertEqual(s, 403)
        s, *_ = self.e.req("POST", "/api/sync", {"upsert": []}, headers={"Origin": "http://evil.example"})
        self.assertEqual(s, 403)

    def test_bad_input_is_a_400_not_a_crash(self):
        for body in ({"upsert": [{"kind": "x", "name": "y"}]}, {"upsert": "no"}, {"delete": 5}):
            s, j, *_ = self.e.req("POST", "/api/sync", body)
            self.assertEqual(s, 400, body)
        s, *_ = self.e.req("POST", "/api/sync", raw=b"not json", headers={"Content-Type": "application/json"})
        self.assertEqual(s, 400)
        s, *_ = self.e.req("GET", "/api/nope")
        self.assertEqual(s, 404)

    def test_oversize_body_refused(self):
        try:
            s, *_ = self.e.req("POST", "/api/sync", raw=b"x" * 8_100_000)
            self.assertEqual(s, 413)
        except (BrokenPipeError, ConnectionResetError):
            pass        # the server hung up before reading the body, which is the point
        self.assertEqual(self.e.req("GET", "/healthz")[0], 200)

    def test_media_upload_serve_and_cleanup(self):
        png = tiny_png()
        s, j, *_ = self.e.req("POST", "/api/media", raw=png, headers={"Content-Type": "image/png"})
        self.assertEqual(s, 200)
        url = j["url"]
        s, _, body, r = self.e.req("GET", url)
        self.assertEqual((s, body, r.getheader("Content-Type")), (200, png, "image/png"))
        self.assertEqual(r.getheader("X-Content-Type-Options"), "nosniff")
        s, j, *_ = self.e.req("POST", "/api/media", raw=b"<script>alert(1)</script>", headers={"Content-Type": "image/png"})
        self.assertEqual(s, 400)
        s, j, *_ = self.e.req("POST", "/api/media", raw=png, headers={"Content-Type": "text/html"})
        self.assertEqual(s, 400)
        # an item that uses it keeps it; once nothing uses it, cleanup removes it
        self.e.req("POST", "/api/sync", {"upsert": [dict(COIN, img=url)]})
        self.assertEqual(media.gc(grace=0), 0)
        self.e.req("POST", "/api/sync", {"delete": [COIN["id"]]})
        self.assertEqual(self.e.req("GET", url)[0] in (200, 404), True)
        media.gc(grace=0)
        self.assertEqual(self.e.req("GET", url)[0], 404)

    def test_paths_cannot_escape(self):
        for p in ("/media/../vault.db", "/media/%2e%2e/vault.db", "/..%2fserver.py", "/server.py", "/%2e%2e/VERSION",
                  "/media/x.png"):
            s, *_ = self.e.req("GET", p)
            self.assertEqual(s, 404, p)

    def test_export_restore_roundtrip_keeps_pictures(self):
        s, j, *_ = self.e.req("POST", "/api/media", raw=tiny_png(), headers={"Content-Type": "image/png"})
        self.e.req("POST", "/api/sync", {"upsert": [dict(COIN, img=j["url"]), BAR], "typeImg": {"c|Peace dollar": j["url"]}})
        s, exp, *_ = self.e.req("GET", "/api/export")
        self.assertTrue(exp["items"][1]["img"].startswith("data:image/png;base64,") or exp["items"][0].get("img", "").startswith("data:"))
        s, j, *_ = self.e.req("POST", "/api/restore", exp)
        self.assertEqual((s, j["count"], j["skipped"]), (200, 2, 0))
        s, st, *_ = self.e.req("GET", "/api/state")
        withimg = [i for i in st["items"] if i.get("img")]
        self.assertEqual(len(withimg), 1)
        self.assertEqual(self.e.req("GET", withimg[0]["img"])[0], 200)
        self.assertTrue(os.listdir(os.path.join(self.e.tmp, "backups")))      # a backup was taken first

    def test_restore_rejects_junk(self):
        s, j, *_ = self.e.req("POST", "/api/restore", {"hello": 1})
        self.assertEqual(s, 400)
        self.assertIn("backup", j["error"])

    def test_numista_picture_is_kept_when_a_stale_client_saves(self):
        nimg = {"file": "numista-5-obv.jpg", "credit": "A", "credit_url": "", "lic_name": "CC", "lic_url": "", "ts": 1}
        media.store_named("numista-5-obv.jpg", JPG)
        self.e.req("POST", "/api/sync", {"upsert": [dict(COIN, nid=5, nimg=nimg)]})
        self.e.req("POST", "/api/sync", {"upsert": [dict(COIN, nid=5, qty=9)]})
        s, st, *_ = self.e.req("GET", "/api/state")
        self.assertEqual((st["items"][0]["qty"], st["items"][0]["nimg"]["file"]), (9, "numista-5-obv.jpg"))

    def test_update_is_off_without_a_password(self):
        s, j, *_ = self.e.req("GET", "/api/update/check")
        self.assertEqual(s, 403)

    def test_healthz_and_headers(self):
        s, _, body, r = self.e.req("GET", "/healthz")
        self.assertEqual((s, body), (200, b"ok"))
        s, _, body, r = self.e.req("GET", "/api/state")
        self.assertIn("frame-ancestors 'none'", r.getheader("Content-Security-Policy"))


class Login(Base):
    password = "correct horse"

    def test_everything_needs_the_password(self):
        for p in ("/", "/api/state", "/media/" + "a" * 32 + ".png", "/manifest.webmanifest"):
            self.assertEqual(self.e.req("GET", p, auth=False)[0], 401, p)
        self.assertEqual(self.e.req("GET", "/api/state")[0], 200)
        self.assertEqual(self.e.req("POST", "/api/sync", {"upsert": []}, auth=False)[0], 401)
        s, _, _, r = self.e.req("GET", "/api/state", headers={"Authorization": "Basic " + __import__("base64").b64encode(b":wrong").decode()}, auth=False)
        self.assertEqual(s, 401)
        self.assertEqual(self.e.req("GET", "/healthz", auth=False)[0], 200)


class SpotApi(Base):
    def setUp(self):
        super().setUp()
        self._get = httpc.get
        self.calls = []
        spot.ATTEMPT_GAP_SEC = 0

        def fake(url, headers=None, params=None, timeout=20, max_bytes=1_000_000):
            self.calls.append((url, headers, params))
            body = json.dumps({"data": {"XAU": 4100.5, "XAG": 52.25, "XPT": 1650, "XPD": 1500}}).encode()
            return httpc.Resp(200, body, "application/json")
        httpc.get = fake

    def tearDown(self):
        httpc.get = self._get
        super().tearDown()

    def test_choose_provider_save_key_fetch_and_budget(self):
        s, j, *_ = self.e.req("PUT", "/api/spot/provider", {"provider": "metalcharts", "key": "SECRETKEY123", "monthly_cap": 3})
        self.assertEqual(s, 200)
        self.assertNotIn("SECRETKEY123", json.dumps(j))
        s, j, *_ = self.e.req("POST", "/api/spot/refresh")
        self.assertEqual(s, 200, j)
        self.assertEqual(j["prices"]["gold"], 4100.5)
        self.assertEqual(self.calls[0][1]["Authorization"], "Bearer SECRETKEY123")
        s, st, *_ = self.e.req("GET", "/api/state")
        self.assertEqual(st["spot"]["prices"]["silver"], 52.25)
        self.assertNotIn("SECRETKEY123", json.dumps(st))

    def test_manual_prices_and_validation(self):
        s, j, *_ = self.e.req("PUT", "/api/spot/manual", {"gold": 4321})
        self.assertEqual((s, j["prices"]["gold"]), (200, 4321))
        s, j, *_ = self.e.req("PUT", "/api/spot/manual", {"gold": -1})
        self.assertEqual(s, 400)
        s, j, *_ = self.e.req("PUT", "/api/spot/provider", {"provider": "nonsense"})
        self.assertEqual(s, 400)

    def test_custom_feed_refuses_private_addresses(self):
        cfg = {"url": "https://127.0.0.1/x", "paths": {m: "a" for m in spot.METALS}, "unit": "toz"}
        s, j, *_ = self.e.req("PUT", "/api/spot/provider", {"provider": "custom", "custom": cfg})
        self.assertEqual(s, 200)
        s, j, *_ = self.e.req("POST", "/api/spot/refresh")
        self.assertEqual(s, 503)
        self.assertIn("private", j["error"])
        self.assertEqual(self.calls, [])

    def test_error_text_never_contains_the_key(self):
        def boom(*a, **k):
            raise RuntimeError("cannot reach https://x/?api_key=SECRETKEY999")
        httpc.get = boom
        self.e.req("PUT", "/api/spot/provider", {"provider": "metalpriceapi", "key": "SECRETKEY999"})
        s, j, *_ = self.e.req("POST", "/api/spot/refresh")
        self.assertEqual(s, 503)
        self.assertNotIn("SECRETKEY999", json.dumps(j))


class NumistaApi(Base):
    def setUp(self):
        super().setUp()
        self._get = httpc.get
        self.urls = []

        def fake(url, headers=None, params=None, timeout=20, max_bytes=1_000_000):
            self.urls.append(url)
            if url.startswith("https://api.numista.com/v3/types?"):
                pass
            if url.endswith("/types") and params:
                return httpc.Resp(200, json.dumps({"types": [{"id": 5, "title": "Peace dollar", "issuer": {"name": "USA"},
                                  "min_year": 1921, "max_year": 1935}]}).encode(), "")
            if "/types/5" in url:
                return httpc.Resp(200, json.dumps({"title": "Peace dollar", "obverse": {
                    "picture": "https://en.numista.com/catalogue/photos/x.jpg", "picture_copyright": "Someone",
                    "picture_license_name": "CC BY-SA 3.0", "picture_license_url": "https://creativecommons.org/licenses/by-sa/3.0/"}}).encode(), "")
            if url.startswith("https://en.numista.com/"):
                return httpc.Resp(200, JPG, "image/jpeg")
            raise AssertionError("unexpected " + url)
        httpc.get = fake

    def tearDown(self):
        httpc.get = self._get
        super().tearDown()

    def test_needs_key_then_search_and_attach_keep_credit(self):
        s, j, *_ = self.e.req("GET", "/api/numista/search?q=peace")
        self.assertEqual(s, 503)
        self.e.req("PUT", "/api/settings", {"numista_key": "NKEY"})
        s, j, *_ = self.e.req("GET", "/api/numista/search?q=peace")
        self.assertEqual((s, j[0]["n_number"], j[0]["years"]), (200, "N#5", "1921-1935"))
        self.e.req("POST", "/api/sync", {"upsert": [COIN]})
        s, it, *_ = self.e.req("POST", "/api/numista/attach", {"id": COIN["id"], "nid": 5})
        self.assertEqual(s, 200, it)
        self.assertEqual((it["nid"], it["nimg"]["lic_name"], it["nimg"]["credit"]), (5, "CC BY-SA 3.0", "Someone"))
        self.assertEqual(self.e.req("GET", "/media/" + it["nimg"]["file"])[0], 200)
        s, st, *_ = self.e.req("GET", "/api/state")
        self.assertEqual(st["settings"]["numista"]["used"], 2)
        self.assertNotIn("NKEY", json.dumps(st))

    def test_images_policy_off_downloads_nothing(self):
        self.e.req("PUT", "/api/settings", {"numista_key": "NKEY", "images_policy": "off"})
        self.e.req("POST", "/api/sync", {"upsert": [COIN]})
        s, it, *_ = self.e.req("POST", "/api/numista/attach", {"id": COIN["id"], "nid": 5})
        self.assertEqual((s, it["nid"], "nimg" in it), (200, 5, False))
        self.assertFalse(any("photos" in u for u in self.urls))

    def test_picture_hosts_are_limited_to_numista(self):
        with self.assertRaises(numista.NumistaError):
            numista.download("https://evil.example/x.jpg", 5)
        with self.assertRaises(numista.NumistaError):
            numista.download("http://en.numista.com/x.jpg", 5)

    def test_bad_settings(self):
        self.assertEqual(self.e.req("PUT", "/api/settings", {"images_policy": "bogus"})[0], 400)
        self.assertEqual(self.e.req("PUT", "/api/settings", {"numista_key": "a b"})[0], 400)


if __name__ == "__main__":
    unittest.main()
