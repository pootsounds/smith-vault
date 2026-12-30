import json, os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.helpers import Env, JPG, tiny_png
from smith_vault import db, httpc, media, numista, sanitize, spot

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

    def test_owner_name_in_logo_manifest_and_sign_in(self):
        self.assertEqual(self.e.req("GET", "/api/state")[1]["settings"]["owner_name"], "Smith")
        s, j, *_ = self.e.req("PUT", "/api/settings", {"owner_name": "  O'Brien-Jones "})
        self.assertEqual((s, j["owner_name"]), (200, "O'Brien-Jones"))
        r0 = self.e.req("GET", "/api/rev")[1]["rev"]
        self.e.req("PUT", "/api/settings", {"owner_name": "Jones"})
        self.assertGreater(self.e.req("GET", "/api/rev")[1]["rev"], r0)          # other devices notice
        self.assertEqual(self.e.req("GET", "/manifest.webmanifest")[1]["name"], "Jones Vault & Co. Ledger")
        self.assertEqual(self.e.req("GET", "/api/auth", auth=False)[1]["brand"], "Jones")
        for bad in ("<script>", "Jones1", "x" * 21, "-Jones", "A&B"):
            self.assertEqual(self.e.req("PUT", "/api/settings", {"owner_name": bad})[0], 400, bad)
        self.assertEqual(self.e.req("GET", "/api/state")[1]["settings"]["owner_name"], "Jones")
        self.assertEqual(self.e.req("PUT", "/api/settings", {"owner_name": ""})[1]["owner_name"], "Smith")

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
        for p in ("/", "/index.html", "/app.js"):
            s, _, _, r = self.e.req("GET", p, auth=False)
            self.assertEqual((s, r.getheader("Location")), (302, "/signin.html"), p)
        for p in ("/api/state", "/media/" + "a" * 32 + ".png"):
            self.assertEqual(self.e.req("GET", p, auth=False)[0], 401, p)
        self.assertEqual(self.e.req("GET", "/api/state")[0], 200)
        self.assertEqual(self.e.req("POST", "/api/sync", {"upsert": []}, auth=False)[0], 401)
        s, _, _, r = self.e.req("GET", "/api/state", headers={"Authorization": "Basic " + __import__("base64").b64encode(b":wrong").decode()}, auth=False)
        self.assertEqual(s, 401)
        self.assertIsNone(r.getheader("WWW-Authenticate"))          # no browser pop-up
        for p in ("/healthz", "/signin.html", "/signin.js", "/style.css", "/manifest.webmanifest"):
            self.assertEqual(self.e.req("GET", p, auth=False)[0], 200, p)


class SignIn(Base):
    """First-run setup, own user name and password, cookies, changing and turning off."""

    def setUp(self):
        self.e = Env(setup=True)

    def test_first_run_then_login_logout(self):
        s, j, *_ = self.e.req("GET", "/api/auth")
        self.assertEqual((j["mode"], j["signed_in"]), ("setup", False))
        self.assertEqual(self.e.req("GET", "/api/state")[0], 401)
        self.assertEqual(self.e.req("GET", "/")[0], 302)
        s, j, *_ = self.e.req("POST", "/api/setup", {"mode": "password", "username": "Brandon", "password": "short"})
        self.assertEqual(s, 400)
        s, j, _, r = self.e.req("POST", "/api/setup", {"mode": "password", "username": "Brandon", "password": "a long password"})
        self.assertEqual(s, 200)
        sc = r.getheader("Set-Cookie")
        self.assertIn("HttpOnly", sc); self.assertIn("SameSite=Strict", sc)
        self.assertEqual(self.e.req("GET", "/api/state")[0], 200)                 # signed in by the setup
        self.assertEqual(self.e.req("POST", "/api/setup", {"mode": "none"})[0], 403)   # cannot be redone by a visitor
        self.e.req("POST", "/api/logout")
        self.assertEqual(self.e.req("GET", "/api/state")[0], 401)
        s, j, *_ = self.e.req("POST", "/api/login", {"username": "brandon", "password": "wrong password"})
        self.assertEqual(s, 401)
        s, j, *_ = self.e.req("POST", "/api/login", {"username": "other", "password": "a long password"})
        self.assertEqual(s, 401)
        s, j, *_ = self.e.req("POST", "/api/login", {"username": "BRANDON", "password": "a long password"})
        self.assertEqual(s, 200)                                                 # user name is not case sensitive
        self.assertEqual(self.e.req("GET", "/api/state")[0], 200)
        from smith_vault import db
        self.assertNotIn("a long password", json.dumps(db.get_setting("auth_hash")))   # only a hash is kept

    def test_choose_no_password(self):
        s, j, *_ = self.e.req("POST", "/api/setup", {"mode": "none"})
        self.assertEqual((s, j["mode"]), (200, "none"))
        self.e.cookie = None
        self.assertEqual(self.e.req("GET", "/api/state")[0], 200)
        self.assertEqual(self.e.req("GET", "/")[0], 200)

    def test_change_needs_current_password_and_signs_other_devices_out(self):
        self.e.req("POST", "/api/setup", {"mode": "password", "username": "a", "password": "first password"})
        other = self.e.cookie
        s, j, *_ = self.e.req("POST", "/api/auth/change", {"mode": "password", "username": "b", "password": "second password", "current": "nope nope"})
        self.assertEqual(s, 403)
        s, j, *_ = self.e.req("POST", "/api/auth/change", {"mode": "password", "username": "b", "password": "second password", "current": "first password"})
        self.assertEqual((s, j["username"]), (200, "b"))
        mine, self.e.cookie = self.e.cookie, other
        self.assertEqual(self.e.req("GET", "/api/state")[0], 401)               # the old session was ended
        self.e.cookie = mine
        self.assertEqual(self.e.req("GET", "/api/state")[0], 200)
        self.e.cookie = None
        self.assertEqual(self.e.req("POST", "/api/login", {"username": "b", "password": "second password"})[0], 200)

    def test_turn_password_off_and_back_on(self):
        self.e.req("POST", "/api/setup", {"mode": "password", "username": "a", "password": "first password"})
        self.assertEqual(self.e.req("POST", "/api/auth/change", {"mode": "none", "current": "bad bad bad"})[0], 403)
        self.assertEqual(self.e.req("POST", "/api/auth/change", {"mode": "none", "current": "first password"})[0], 200)
        self.e.cookie = None
        self.assertEqual(self.e.req("GET", "/api/state")[0], 200)
        s, j, *_ = self.e.req("POST", "/api/auth/change", {"mode": "password", "username": "z", "password": "third password"})
        self.assertEqual(s, 200)                                                # nothing to confirm when none is set
        self.e.cookie = None
        self.assertEqual(self.e.req("GET", "/api/state")[0], 401)

    def test_own_login_overrides_the_env_password(self):
        self.e.req("POST", "/api/setup", {"mode": "password", "username": "a", "password": "mine mine mine"})
        os.environ["VAULT_PASSWORD"] = "env password"
        try:
            self.e.cookie = None
            self.assertEqual(self.e.req("POST", "/api/login", {"username": "a", "password": "env password"})[0], 401)
            self.assertEqual(self.e.req("POST", "/api/login", {"username": "a", "password": "mine mine mine"})[0], 200)
        finally:
            os.environ.pop("VAULT_PASSWORD", None)

    def test_env_password_means_no_first_run_setup(self):
        os.environ["VAULT_PASSWORD"] = "env password"
        try:
            self.assertEqual(self.e.req("GET", "/api/auth")[1]["mode"], "password")
            self.assertEqual(self.e.req("POST", "/api/setup", {"mode": "none"})[0], 403)
            self.assertEqual(self.e.req("POST", "/api/login", {"username": "anything", "password": "env password"})[0], 200)
        finally:
            os.environ.pop("VAULT_PASSWORD", None)

    def test_login_needs_the_csrf_header(self):
        self.e.req("POST", "/api/setup", {"mode": "password", "username": "a", "password": "first password"})
        self.assertEqual(self.e.req("POST", "/api/login", {"username": "a", "password": "first password"}, sv=False)[0], 403)

    def test_update_button_only_when_a_password_is_required(self):
        self.e.req("POST", "/api/setup", {"mode": "none"})
        self.assertEqual(self.e.req("GET", "/api/state")[1]["update"]["enabled"], False)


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

    def test_free_source_needs_no_key(self):
        prices = {"XAU": 4100.25, "XAG": 52.5, "XPT": 1650.0, "XPD": 1500.0}

        def fake(url, headers=None, params=None, timeout=20, max_bytes=1_000_000):
            self.calls.append(url)
            return httpc.Resp(200, json.dumps({"symbol": url[-3:], "price": prices[url[-3:]], "currency": "USD"}).encode(), "")
        httpc.get = fake
        s, j, *_ = self.e.req("PUT", "/api/spot/provider", {"provider": "goldapicom"})
        self.assertEqual(s, 200)
        row = [p for p in j["providers"] if p["id"] == "goldapicom"][0]
        self.assertEqual((row["needs_key"], row["configured"]), (False, True))
        s, j, *_ = self.e.req("POST", "/api/spot/refresh")
        self.assertEqual((s, j["prices"]["gold"], j["prices"]["palladium"]), (200, 4100.25, 1500.0))
        self.assertEqual(sorted(u[-3:] for u in self.calls), ["XAG", "XAU", "XPD", "XPT"])
        self.assertTrue(all(u.startswith("https://api.gold-api.com/price/") for u in self.calls))
        self.assertEqual(self.e.req("PUT", "/api/spot/provider", {"provider": "goldapicom", "key": "abc"})[0], 400)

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
            if url.endswith("/types/5/issues"):
                return httpc.Resp(200, json.dumps([{"id": 11, "year": 1922, "mint_letter": ""},
                                  {"id": 12, "year": 1923, "gregorian_year": 1923, "mint_letter": "D"},
                                  {"id": 13, "year": 1923, "gregorian_year": 1923, "mint_letter": "S"}]).encode(), "")
            if "/issues/" in url and url.endswith("/prices"):
                self.priced = url
                return httpc.Resp(200, json.dumps({"currency": "USD", "prices": [
                    {"grade": "f", "price": 30}, {"grade": "unc", "price": 123.456}]}).encode(), "")
            if url.endswith("/types/404"):
                return httpc.Resp(404, b"{}", "")
            if "/types/5" in url:
                return httpc.Resp(200, json.dumps({"title": "Peace dollar", "shape": "Rectangular", "obverse": {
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
        self.assertEqual(st["settings"]["numista"]["used"], 4)
        self.assertEqual(it["nshape"], "Rectangular")                    # shape as Numista states it
        self.assertTrue(self.priced.endswith("/issues/13/prices"))      # 1923, mint S
        self.assertEqual((it["nprice"]["unc"], it["nprice"]["year"]), (123.46, "1923"))
        # an optional separate year wins, and a year Numista does not list is explained
        c2 = dict(COIN, id=COIN["id"] + 5, nid=5, year="1930")
        self.e.req("POST", "/api/sync", {"upsert": [c2]})
        s, it2, *_ = self.e.req("POST", "/api/numista/attach", {"id": c2["id"], "nid": 5})
        self.assertIsNone(it2["nprice"]["unc"])
        self.assertIn("1930", it2["nprice"]["msg"])
        # a year typed with extra text (1923-S) is still understood
        c3 = dict(COIN, id=COIN["id"] + 6, nid=5, year="1923-S")
        self.e.req("POST", "/api/sync", {"upsert": [c3]})
        s, it3, *_ = self.e.req("POST", "/api/numista/attach", {"id": c3["id"], "nid": 5})
        self.assertEqual(it3["nprice"]["unc"], 123.46)
        # a stale client save does not wipe the stored price
        self.e.req("POST", "/api/sync", {"upsert": [dict(COIN, nid=5, qty=3)]})
        s, st, *_ = self.e.req("GET", "/api/state")
        self.assertEqual(next(x for x in st["items"] if x["id"] == COIN["id"])["nprice"]["unc"], 123.46)
        self.assertNotIn("NKEY", json.dumps(st))

    def test_refused_picture_keeps_price_and_gives_the_browser_the_address(self):
        self.e.req("PUT", "/api/settings", {"numista_key": "NKEY"})
        for f in os.listdir(db.media_dir()):
            if f.startswith("numista-5-"):
                os.remove(os.path.join(db.media_dir(), f))
        fake = httpc.get
        refuse = lambda url, *a, **k: httpc.Resp(403, b"<html>checking</html>", "text/html") \
            if url.startswith("https://en.numista.com/") else fake(url, *a, **k)
        httpc.get = refuse
        c = dict(COIN, id=COIN["id"] + 40, nid=5)
        self.e.req("POST", "/api/sync", {"upsert": [c]})
        s, it, *_ = self.e.req("POST", "/api/numista/attach", {"id": c["id"], "nid": 5})
        self.assertEqual(s, 200, it)
        self.assertEqual(it["nimg"]["url"], "https://en.numista.com/catalogue/photos/x.jpg")
        self.assertNotIn("file", it["nimg"])
        self.assertEqual((it["nimg"]["credit"], it["nprice"]["unc"]), ("Someone", 123.46))
        # an item left without a picture by an older version is linked at start, with no request
        db.update_item(c["id"], lambda x: x.pop("nimg"))
        self.urls.clear()
        numista.link_missing()
        got = next(x for x in db.all_items() if x["id"] == c["id"])
        self.assertEqual((got["nimg"]["url"], self.urls), (it["nimg"]["url"], []))
        # once a copy is on disk, a later refusal keeps it
        httpc.get = fake
        s, it, *_ = self.e.req("POST", "/api/numista/attach", {"id": c["id"], "nid": 5})
        self.assertIn("file", it["nimg"])
        httpc.get = refuse
        s, it, *_ = self.e.req("POST", "/api/numista/attach", {"id": c["id"], "nid": 5})
        self.assertIn("file", it["nimg"])
        # only plain numista.com addresses survive
        for bad in ("http://en.numista.com/x.jpg", "https://numista.com.evil.net/x.jpg", "https://evilnumista.com/x.jpg",
                    "https://en.numista.com/x');y", "https://a@en.numista.com/x.jpg", "https://en.numista.com/x.jpg\n", 5):
            self.assertIsNone(sanitize.clean_nimg({"url": bad}), bad)

    def test_browser_copy_of_a_refused_picture_is_kept_with_its_credit(self):
        for f in os.listdir(db.media_dir()):
            if f.startswith("numista-77-"):
                os.remove(os.path.join(db.media_dir(), f))
        far = {"url": "https://en.numista.com/a.jpg", "thumb": "https://en.numista.com/b.jpg", "credit": "Someone", "lic_name": "CC"}
        c, d = dict(COIN, id=COIN["id"] + 70, nid=77, nimg=far), dict(COIN, id=COIN["id"] + 71, nid=77, nimg=far)
        self.e.req("POST", "/api/sync", {"upsert": [c, d]})
        self.assertRaises(ValueError, numista.keep_picture, 77, b"<html>checking</html>")
        self.assertRaises(ValueError, numista.keep_picture, 78, tiny_png())       # nothing is waiting for it
        r = numista.keep_picture(77, tiny_png())
        self.assertEqual(set(r["items"]), {str(c["id"]), str(d["id"])})
        n = r["items"][str(c["id"])]
        self.assertEqual((n["file"], n["credit"], n["lic_name"]), ("numista-77-obv.png", "Someone", "CC"))
        self.assertNotIn("url", n)
        self.assertEqual(self.e.req("GET", "/media/" + n["file"])[0], 200)
        # another device that still has the old address does not undo it
        self.e.req("POST", "/api/sync", {"upsert": [dict(c, qty=4)]})
        got = next(x for x in db.all_items() if x["id"] == c["id"])
        self.assertEqual((got["qty"], got["nimg"]["file"]), (4, "numista-77-obv.png"))

    def test_type_endpoint_takes_the_number_from_the_url(self):
        self.e.req("PUT", "/api/settings", {"numista_key": "NKEY"})
        s, g, *_ = self.e.req("GET", "/api/numista/type?id=5")
        self.assertEqual(s, 200)
        self.assertIn("title", g)
        self.assertEqual(self.e.req("GET", "/api/numista/type?id=abc")[0], 400)

    def test_condition_prices_own_price_and_daily_refresh(self):
        self.e.req("PUT", "/api/settings", {"numista_key": "NKEY"})
        a = dict(COIN, id=COIN["id"] + 20, nid=5, ngrade="f")
        b = dict(COIN, id=COIN["id"] + 21, nid=5, nman=7.5)
        self.e.req("POST", "/api/sync", {"upsert": [a, b]})
        s, ia, *_ = self.e.req("POST", "/api/numista/attach", {"id": a["id"], "nid": 5})
        self.assertEqual(ia["ngrade"], "f")                              # the chosen condition is kept
        self.assertEqual(ia["nprice"]["prices"], {"f": 30.0, "unc": 123.46})
        self.assertEqual(ia["nprice"]["issue"], 13)
        self.urls.clear()
        s, r, *_ = self.e.req("POST", "/api/numista/prices")
        self.assertEqual(s, 200)
        self.assertGreaterEqual(r["updated"], 1)
        self.assertEqual(r["skipped"], 1)                                # the item with its own price
        self.assertEqual([u for u in self.urls if u.endswith("/issues")], [])   # the known issue is reused
        s, st, *_ = self.e.req("GET", "/api/state")
        it_b = next(x for x in st["items"] if x["id"] == b["id"])
        self.assertEqual(it_b["nman"], 7.5)
        # the daily switch
        self.assertEqual(self.e.req("PUT", "/api/settings", {"numista_prices_mode": "weekly"})[0], 400)
        s, st2, *_ = self.e.req("PUT", "/api/settings", {"numista_prices_mode": "manual"})
        self.assertEqual(st2["numista"]["prices_mode"], "manual")
        self.assertFalse(numista.prices_due())
        self.e.req("PUT", "/api/settings", {"numista_prices_mode": "auto"})
        db.set_setting("numista_prices_ts", 0)
        self.assertTrue(numista.prices_due())

    def test_picture_sizes_are_read_from_the_file_header(self):
        import struct
        png = b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", 300, 120) + b"\x08\x02\x00\x00\x00"
        self.assertEqual(media.dimensions(png), (300, 120))
        sof = b"\xff\xc0" + struct.pack(">HBHHB", 17, 8, 200, 400, 3) + b"\x00" * 9
        jpg = b"\xff\xd8\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00" + b"\x00" * 9 + sof
        self.assertEqual(media.dimensions(jpg), (400, 200))
        self.assertIsNone(media.dimensions(b"not a picture"))
        ok = sanitize.clean_nimg({"file": "numista-5-obv.jpg", "w": 400, "h": 200})
        self.assertEqual((ok["w"], ok["h"]), (400, 200))
        self.assertNotIn("w", sanitize.clean_nimg({"file": "numista-5-obv.jpg", "w": -1, "h": "x"}))

    def test_private_stock_is_kept_and_cleaned(self):
        st = {"id": 1700000009999, "kind": "stock", "name": "First Community Bank", "shares": 120, "value": 42.5,
              "vdate": "2026-06-30", "vsrc": "book", "cost": 3000,
              "vhist": [{"d": "2025-06-30", "p": 40}, {"d": "bad", "p": 1}, {"d": "2024-06-30", "p": -3}, "x"]}
        self.assertEqual(self.e.req("POST", "/api/sync", {"upsert": [st]})[0], 200)
        s, state, *_ = self.e.req("GET", "/api/state")
        it = next(x for x in state["items"] if x["id"] == st["id"])
        self.assertEqual((it["kind"], it["shares"], it["value"], it["vdate"], it["vsrc"]), ("stock", 120, 42.5, "2026-06-30", "book"))
        self.assertEqual(it["vhist"], [{"d": "2025-06-30", "p": 40}])
        st2 = dict(st, vhist=[{"d": "2025-06-30", "p": 40, "src": "dividend"}, {"d": "2025-09-30", "p": 41, "src": "gossip"}],
                   divs=[{"d": "2026-03-31", "ps": 0.35, "sh": 120}, {"d": "2026-03-31", "ps": -1, "sh": 120}, {"d": "x", "ps": 1, "sh": 1}])
        self.e.req("POST", "/api/sync", {"upsert": [st2]})
        s, state, *_ = self.e.req("GET", "/api/state")
        it = next(x for x in state["items"] if x["id"] == st["id"])
        self.assertEqual(it["vhist"], [{"d": "2025-06-30", "p": 40, "src": "dividend"}, {"d": "2025-09-30", "p": 41}])
        self.assertEqual(it["divs"], [{"d": "2026-03-31", "ps": 0.35, "sh": 120}])
        bad = sanitize.item(dict(st, vsrc="rumor", shares=-5, value="x"), set())
        self.assertEqual((bad["vsrc"], bad["shares"], bad["value"]), ("own", 0, 0))

    def test_unknown_numista_number_says_so(self):
        self.e.req("PUT", "/api/settings", {"numista_key": "NKEY"})
        s, g, *_ = self.e.req("GET", "/api/numista/type?id=404")
        self.assertNotEqual(s, 200)
        self.assertIn("no item with that number", json.dumps(g))

    def test_bullion_guess_reads_metal_purity_and_ounces(self):
        old = numista.get_type
        try:
            numista.get_type = lambda tid: {"title": "Eagle", "composition": {"text": "Silver (.999)"}, "weight": 31.103}
            g = numista.bullion_guess(7)
            self.assertEqual((g["metal"], g["purity"], g["oz"]), ("silver", 0.999, 1.0))
            numista.get_type = lambda tid: {"title": "x", "composition": {"text": "Alloy"}, "weight": "x"}
            self.assertNotIn("metal", numista.bullion_guess(7))
        finally:
            numista.get_type = old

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

    def test_appearance_is_shared(self):
        self.assertIsNone(self.e.req("GET", "/api/state")[1]["settings"]["look"])
        r0 = self.e.req("GET", "/api/rev")[1]["rev"]
        look = {"p": 3, "s": 1, "n": 2, "art": "mark", "l": "gray"}
        s, j, *_ = self.e.req("PUT", "/api/settings", {"look": dict(look, extra="x")})
        self.assertEqual((s, j["look"]), (200, look))
        self.assertGreater(self.e.req("GET", "/api/rev")[1]["rev"], r0)     # other devices pick it up
        self.assertEqual(self.e.req("GET", "/api/state")[1]["settings"]["look"], look)
        for bad in ({"p": -1, "s": 0, "n": 0, "art": "mark", "l": "tone"}, {"p": True, "s": 0, "n": 0, "art": "mark", "l": "tone"},
                    {"p": 0, "s": 0, "n": 0, "art": "<x>", "l": "tone"}, {"p": 0, "s": 0, "n": 0, "art": "mark", "l": "pink"},
                    {"p": "1", "s": 0, "n": 0, "art": "mark", "l": "tone"}, "mark", None):
            self.assertEqual(self.e.req("PUT", "/api/settings", {"look": bad})[0], 400, bad)
        self.assertEqual(self.e.req("GET", "/api/state")[1]["settings"]["look"], look)

    def test_auto_light_dark_is_shared(self):
        auto = {"on": True, "day": "Daylight ledger", "night": "Midnight banker"}
        look = {"p": 0, "s": 0, "n": 0, "art": "mark", "l": "tone", "auto": dict(auto, lat=40.1)}
        s, j, *_ = self.e.req("PUT", "/api/settings", {"look": look})
        self.assertEqual((s, j["look"]["auto"]), (200, auto))     # nothing but on/day/night is kept (no location)
        base = {"p": 0, "s": 0, "n": 0, "art": "mark", "l": "tone"}
        for bad in ({"on": "yes", "day": "a", "night": "b"}, {"on": True, "day": "", "night": "b"},
                    {"on": True, "day": "<script>", "night": "b"}, {"on": True, "day": "a" * 41, "night": "b"},
                    {"on": True, "day": "a"}, [], "on"):
            self.assertEqual(self.e.req("PUT", "/api/settings", {"look": dict(base, auto=bad)})[0], 400, bad)
        self.assertEqual(self.e.req("GET", "/api/state")[1]["settings"]["look"]["auto"], auto)

    def test_bad_settings(self):
        self.assertEqual(self.e.req("PUT", "/api/settings", {"images_policy": "bogus"})[0], 400)
        self.assertEqual(self.e.req("PUT", "/api/settings", {"numista_key": "a b"})[0], 400)


if __name__ == "__main__":
    unittest.main()


class UpdateNotice(Base):
    def test_watcher_reports_a_waiting_update_through_rev(self):
        import threading
        from smith_vault import server, update
        old_check, old_repo = update.check, update.is_repo
        try:
            update.is_repo = lambda: True
            update.check = lambda: {"behind": 2, "ahead": 0, "current": "x", "changes": ["New stock cards", "Fix a typo"]}
            stop = threading.Event()
            stop.set()                                        # run one check, then stop
            server._update_watch(stop, every=0)
            s, r, *_ = self.e.req("GET", "/api/rev")
            self.assertEqual(r["update"]["behind"], 2)
            self.assertEqual(r["update"]["changes"][0], "New stock cards")
            # a server with changes of its own is not offered an update
            update.check = lambda: {"behind": 3, "ahead": 1, "current": "x", "changes": ["a"]}
            server._update_watch(stop, every=0)
            self.assertEqual(self.e.req("GET", "/api/rev")[1]["update"]["behind"], 0)
            # opening or refreshing the page checks right away, but at most once a minute
            calls = []
            update.check = lambda: calls.append(1) or {"behind": 1, "ahead": 0, "current": "x", "changes": ["Fresh"]}
            server.UPD["checked"] = 0
            s, r, *_ = self.e.req("GET", "/api/update/status")
            self.assertEqual((s, r["behind"], r["changes"]), (200, 1, ["Fresh"]))
            self.e.req("GET", "/api/update/status")
            self.assertEqual(len(calls), 1)
            # a failed check (no network) leaves the notice as it was and does not crash
            update.check = lambda: (_ for _ in ()).throw(update.UpdateError("offline"))
            server._update_watch(stop, every=0)
        finally:
            update.check, update.is_repo = old_check, old_repo
            server.UPD.update(behind=0, changes=[])
