import json, os, sys, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.helpers import Env
from smith_vault import crypto, httpc, market

NOW = 1796568600
# Real answer shapes, trimmed, recorded live in Dec 2026.
GECKO = {"prices": [[1796482200000, 42952.68356921888], [1796525400000, 44100.5], [1796568370000, 46143.77348810756]],
         "market_caps": [[1796482200000, 8.5e11]], "total_volumes": [[1796482200000, 3.1e10]]}
COINBASE = [[1796565600, 45753.78, 46434.05, 46017.09, 46055.53, 1174.31301366],     # newest first
            [1796562000, 45500.0, 46100.0, 45600.0, 46017.09, 900.1]]
KRAKEN = {"error": [], "result": {"XXBTZUSD": [[1796562000, "45600.0", "46100.0", "45500.0", "46017.4", "45900.0", "300.1", 6000],
                                               [1796565600, "46017.4", "46461.8", "45745.2", "46061.0", "46024.0", "328.22445757", 6829]],
                                  "last": 1796565600}}
BITSTAMP = {"data": {"pair": "BTC/USD", "ohlc": [
    {"timestamp": "1796562000", "open": "45600.00", "high": "46100.00", "low": "45500.00", "close": "46014.83", "volume": "90.1"},
    {"timestamp": "1796565600", "open": "46014.83", "high": "46438.40", "low": "45770.00", "close": "46032.89", "volume": "101.00285891"}]}}


def answer(body, status=200):
    return httpc.Resp(status, json.dumps(body).encode(), "application/json")


class Parsers(unittest.TestCase):
    def run_with(self, body, fn, rng="7d"):
        with mock.patch.object(httpc, "get", return_value=answer(body)) as g:
            return fn("btc", rng, NOW), g

    def test_coingecko(self):
        pts, g = self.run_with(GECKO, market._coingecko)
        self.assertEqual(pts[-1], (1796568370, 46143.77348810756))
        self.assertEqual(len(pts), 3)
        self.assertIn("/coins/bitcoin/market_chart", g.call_args[0][0])

    def test_coinbase_sorts_oldest_first_and_reads_close(self):
        pts, g = self.run_with(COINBASE, market._coinbase)
        self.assertEqual(pts, [(1796562000, 46017.09), (1796565600, 46055.53)])
        self.assertEqual(g.call_count, 1)

    def test_coinbase_year_takes_two_answers(self):
        pts, g = self.run_with(COINBASE, market._coinbase, "1y")
        self.assertEqual(g.call_count, 2)

    def test_kraken_reads_close_whatever_the_pair_is_called(self):
        pts, _ = self.run_with(KRAKEN, market._kraken)
        self.assertEqual(pts[-1], (1796565600, 46061.0))

    def test_kraken_error_is_reported(self):
        with mock.patch.object(httpc, "get", return_value=answer({"error": ["EQuery:Unknown asset pair"], "result": {}})):
            with self.assertRaises(crypto.CryptoError):
                market._kraken("btc", "7d", NOW)

    def test_bitstamp(self):
        pts, g = self.run_with(BITSTAMP, market._bitstamp)
        self.assertEqual(pts[-1], (1796565600, 46032.89))
        self.assertEqual(g.call_args[1]["params"]["limit"], 7 * 24 + 1)

    def test_bitstamp_five_years_widens_the_step_to_fit_one_answer(self):
        _, g = self.run_with(BITSTAMP, market._bitstamp, "5y")
        p = g.call_args[1]["params"]
        self.assertEqual((p["step"], g.call_count), (259200, 1))
        self.assertLessEqual(p["limit"], 1000)
        self.assertGreaterEqual(p["step"] * p["limit"], market.RANGES["5y"][0])

    def test_coinbase_five_years_pages_through_daily_candles(self):
        _, g = self.run_with(COINBASE, market._coinbase, "5y")
        self.assertEqual(g.call_count, 7)
        self.assertEqual(g.call_args[1]["params"]["granularity"], 86400)

    def test_kraken_five_years_uses_weekly_candles(self):
        _, g = self.run_with(KRAKEN, market._kraken, "5y")
        self.assertEqual(g.call_args[1]["params"]["interval"], 10080)

    def test_coingecko_five_years_comes_from_kraken(self):
        # CoinGecko's keyless tier refuses anything past 365 days (error 10012), so the long line is Kraken's
        pts, g = self.run_with(KRAKEN, market._coingecko, "5y")
        self.assertIn("api.kraken.com", g.call_args[0][0])
        self.assertEqual(pts[-1], (1796565600, 46061.0))
        self.assertLessEqual(market.RANGES["1y"][2], market.GECKO_MAX_DAYS)

    def test_rate_limit_is_a_plain_message(self):
        with mock.patch.object(httpc, "get", return_value=answer({"status": {"error_code": 429}}, 429)):
            with self.assertRaisesRegex(crypto.CryptoError, "slow down"):
                market._coingecko("btc", "7d", NOW)

    def test_thin_keeps_first_and_last(self):
        pts = [(i, float(i + 1)) for i in range(1000)]
        t = market.thin(pts)
        self.assertEqual((len(t), t[0], t[-1]), (market.POINTS, pts[0], pts[-1]))

    def test_every_coin_is_known_to_every_source(self):
        for k, v in market.COINS.items():
            self.assertEqual(len(v), 6, k)


class Series(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        market._cache.clear()

    def tearDown(self):
        market._cache.clear()
        self.e.close()

    def line(self, *a):
        return [(NOW - 7200, 100.0), (NOW - 3600, 110.0), (NOW, 120.0)]

    def test_cached_then_kept_when_the_source_fails(self):
        calls = []
        ok = lambda c, r, n: calls.append(1) or self.line()
        s = market.series("btc", "7d", "kraken", ok, NOW)
        self.assertEqual((s["pts"][-1], s["msg"]), ([NOW, 120.0], ""))
        market.series("btc", "7d", "kraken", ok, NOW + 60)            # still fresh: no new fetch
        self.assertEqual(len(calls), 1)

        def bad(c, r, n):
            raise crypto.CryptoError("Kraken asked us to slow down. Showing the last prices found.")
        s = market.series("btc", "7d", "kraken", bad, NOW + 700)      # stale: tries, fails, keeps the line
        self.assertEqual((s["pts"][-1], s["ts"]), ([NOW, 120.0], NOW))
        self.assertIn("slow down", s["msg"])
        s = market.series("btc", "7d", "kraken", ok, NOW + 730)       # waits a minute after a failure
        self.assertIn("slow down", s["msg"])
        s = market.series("btc", "7d", "kraken", ok, NOW + 770)
        self.assertEqual(s["msg"], "")

    def test_no_history_says_so(self):
        s = market.series("eth", "1d", "bitstamp", lambda c, r, n: [], NOW)
        self.assertEqual(s["pts"], [])
        self.assertIn("No price history", s["msg"])

    def test_old_points_are_dropped(self):
        s = market.series("btc", "1d", "kraken", lambda c, r, n: [(NOW - 5 * 86400, 1.0)] + self.line(), NOW)
        self.assertEqual(len(s["pts"]), 3)

    def test_fold_setting(self):
        s, j, *_ = self.e.req("GET", "/api/state")
        self.assertIsNone(j["settings"]["fold"])          # nothing chosen yet: the page keeps its own copy
        for bad in ({"fold": "spot"}, {"fold": ["spot", "spot"]}, {"fold": ["holdings"]}, {"fold": [1]},
                    {"fold": ["spot", "cmk", "gch", "x"]}):
            self.assertEqual(self.e.req("PUT", "/api/settings", bad)[0], 400, bad)
        s, j, *_ = self.e.req("PUT", "/api/settings", {"fold": ["gch", "spot"]})
        self.assertEqual((s, j["fold"]), (200, ["spot", "gch"]))
        self.assertEqual(self.e.req("PUT", "/api/settings", {"fold": []})[1]["fold"], [])

    def test_settings_and_endpoint(self):
        s, j, *_ = self.e.req("GET", "/api/state")
        self.assertEqual((j["settings"]["crypto_watch"], j["settings"]["crypto_range"]), (["btc", "eth", "ltc"], "7d"))
        self.assertTrue(any(c[0] == "doge" for c in j["settings"]["market_coins"]))
        for bad in ({"crypto_watch": ["btc", "eth", "ltc", "sol"]}, {"crypto_watch": ["btc", "btc"]}, {"crypto_watch": "btc"},
                    {"crypto_watch": ["../x"]}, {"crypto_range": "2y"}, {"crypto_range": 7}):
            self.assertEqual(self.e.req("PUT", "/api/settings", bad)[0], 400, bad)
        s, j, *_ = self.e.req("PUT", "/api/settings", {"crypto_watch": ["sol", "btc"], "crypto_range": "1y", "crypto_src": "bitstamp"})
        self.assertEqual((s, j["crypto_watch"], j["crypto_range"]), (200, ["sol", "btc"], "1y"))
        seen = []
        with mock.patch.dict(market.FETCH, {"bitstamp": lambda c, r, n: seen.append((c, r)) or [(n - 86400, 1.0), (n, 2.0)]}):
            s, j, *_ = self.e.req("GET", "/api/crypto/market")
        self.assertEqual(s, 200)
        self.assertEqual((j["src"], j["range"], [c["coin"] for c in j["coins"]]), ("bitstamp", "1y", ["sol", "btc"]))
        self.assertEqual(seen, [("sol", "1y"), ("btc", "1y")])
        self.assertEqual(j["coins"][0]["name"], "Solana")
        s, j, *_ = self.e.req("PUT", "/api/settings", {"crypto_watch": []})
        self.assertEqual((s, j["crypto_watch"]), (200, []))
        self.assertEqual(self.e.req("GET", "/api/crypto/market")[1]["coins"], [])


if __name__ == "__main__":
    unittest.main()
