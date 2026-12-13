import json, os, sys, time, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.helpers import Env
from smith_vault import db, httpc, metals

NOW = 1796568600
# Real Yahoo Finance chart answer shape for GC=F (range=1mo, interval=60m), trimmed, recorded live in Dec 2026.
# Yahoo leaves a null close for an hour with no trades.
YAHOO = {"chart": {"result": [{
    "meta": {"currency": "USD", "symbol": "GC=F", "exchangeName": "CMX", "instrumentType": "FUTURE",
             "regularMarketPrice": 3743.7, "dataGranularity": "60m", "range": "1mo"},
    "timestamp": [NOW - 10 * 86400, NOW - 7200, NOW - 3600, NOW - 1800],
    "indicators": {"quote": [{"open": [3700.1, 3740.0, 3741.0, None], "high": [3702.0, 3745.0, 3746.0, None],
                              "low": [3699.0, 3739.0, 3740.2, None], "volume": [1200, 900, 800, None],
                              "close": [3701.5, 3742.10009765625, 3743.699951171875, None]}]}}], "error": None}}


def answer(body, status=200):
    return httpc.Resp(status, json.dumps(body).encode(), "application/json")


class Yahoo(unittest.TestCase):
    def test_reads_close_skips_nulls_and_old_points(self):
        with mock.patch.object(httpc, "get", return_value=answer(YAHOO)) as g:
            pts = metals._yahoo("gold", "7d", NOW)
        self.assertEqual(pts, [[NOW - 7200, 3742.1001], [NOW - 3600, 3743.7]])
        self.assertIn("/v8/finance/chart/GC=F", g.call_args[0][0])
        self.assertEqual(g.call_args[1]["params"], {"range": "1mo", "interval": "60m"})

    def test_day_line_is_the_latest_24_hours_of_trading(self):
        # on a Sunday the last trade is Friday's: the day line shows that session instead of nothing
        with mock.patch.object(httpc, "get", return_value=answer(YAHOO)):
            pts = metals._yahoo("gold", "1d", NOW + 2 * 86400)
        self.assertEqual(len(pts), 2)

    def test_errors_are_plain_messages(self):
        for body, status, words in (({}, 429, "slow down"), ({}, 500, "answered 500"), ({"chart": {"result": None}}, 200, "Unexpected")):
            with mock.patch.object(httpc, "get", return_value=answer(body, status)):
                with self.assertRaises(metals.MetalsError) as e:
                    metals._yahoo("silver", "1y", NOW)
            self.assertIn(words, str(e.exception))

    def test_every_metal_has_a_symbol(self):
        self.assertEqual([v[2] for v in metals.METALS.values()], ["GC=F", "SI=F", "PL=F", "PA=F"])


class Market(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        metals._cache.clear()

    def tearDown(self):
        metals._cache.clear()
        self.e.close()

    def store(self, ago, gold, source="goldapicom", now=NOW):
        with db.conn() as c:
            c.execute("insert into spot_history values (?,?,?,?,?,?)", (now - ago, gold, gold / 80, 1000.0, 900.0, source))

    def line(self, metal, rng, now):
        return [[now - 20 * 86400, 1.0], [now - 3600, 2.0], [now, 3.0]]

    def test_week_comes_from_saved_spot_prices(self):
        for h in range(0, 7 * 24, 6):
            self.store(h * 3600, 3700.0 + h)
        self.store(3600, 99999.0, "manual")                      # typed by hand: not part of the line
        self.store(30 * 86400, 1.0)                              # older than the span
        seen = []
        j = metals.market(lambda m, r, n: seen.append(m) or self.line(m, r, n), NOW)
        self.assertEqual(seen, [])
        g = j["metals"][0]
        self.assertEqual((g["metal"], g["src"], g["pts"][-1], g["ts"]), ("gold", "vault", [NOW, 3700.0], NOW))
        self.assertEqual(len(g["pts"]), 28)
        self.assertNotIn(99999.0, [p[1] for p in g["pts"]])
        self.assertIn("saved", j["note"])

    def test_new_vault_falls_back_to_futures(self):
        self.store(3600, 3700.0)
        self.store(0, 3710.0)                                    # an hour of prices does not cover a week
        j = metals.market(self.line, NOW)
        self.assertEqual({m["src"] for m in j["metals"]}, {"yahoo"})
        self.assertIn("not saved enough", j["note"])

    def test_month_and_longer_are_futures(self):
        for h in range(0, 60 * 24, 12):
            self.store(h * 3600, 3700.0)
        with db.conn() as c:
            c.execute("insert or replace into settings values ('metal_range','30d')")
        j = metals.market(self.line, NOW)
        self.assertEqual([m["src"] for m in j["metals"]], ["yahoo"] * 4)
        self.assertEqual(j["metals"][0]["pts"][-1], [NOW, 3.0])
        self.assertIn("futures", j["note"])

    def test_failed_fetch_keeps_the_last_line(self):
        s = metals.series("gold", "1y", self.line, NOW)
        self.assertEqual(s["msg"], "")

        def bad(m, r, n):
            raise OSError("down")
        s = metals.series("gold", "1y", bad, NOW + 4000)
        self.assertEqual((s["pts"][-1], s["msg"]), ([NOW, 3.0], "Could not reach Yahoo Finance."))

    def test_settings_and_endpoint(self):
        s, j, *_ = self.e.req("GET", "/api/state")
        self.assertEqual(j["settings"]["metal_range"], "7d")
        for bad in ({"metal_range": "2y"}, {"metal_range": 7}, {"metal_range": None}):
            self.assertEqual(self.e.req("PUT", "/api/settings", bad)[0], 400, bad)
        s, j, *_ = self.e.req("PUT", "/api/settings", {"metal_range": "5y"})
        self.assertEqual((s, j["metal_range"]), (200, "5y"))
        seen = []
        with mock.patch.object(metals, "_yahoo", lambda m, r, n: seen.append((m, r)) or [[n - 86400, 1.0], [n, 2.0]]):
            s, j, *_ = self.e.req("GET", "/api/metals/market")
        self.assertEqual((s, j["range"]), (200, "5y"))
        self.assertEqual([m["metal"] for m in j["metals"]], ["gold", "silver", "platinum", "palladium"])
        self.assertEqual(seen, [("gold", "5y"), ("silver", "5y"), ("platinum", "5y"), ("palladium", "5y")])


if __name__ == "__main__":
    unittest.main()
