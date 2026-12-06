import os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.helpers import Env
from smith_vault import crypto, db, sanitize

# BIP84 / BIP44 test vectors ("abandon ... about"), account 0
ZPUB = "zpub6rFR7y4Q2AijBEqTUquhVz398htDFrtymD9xYYfG1m4wAcvPhXNfE3EfH1r1ADqtfSdVCToUG868RvUUkgDKf31mGDtKsAYz2oz2AGutZYs"
XPUB44 = "xpub6BosfCnifzxcFwrSzQiqu2DBVTshkCXacvNsWGYJVVhhawA7d4R5WSWGFNbi8Aw6ZRc1brxMyWMzG3DSSSSoekkudhUd9yLb6qx39T9nMdj"
BTC = "bc1qxy2kgdygjrsqtzq2n0yrf2493p83kkfjhx0wlh"
LTC = "ltc1q8xfwxnp8a8yx8ahtlqw7ctajllvac0artfu7vw"
ITEM = {"id": 1700000000101, "kind": "crypto", "name": "Ledger Bitcoin", "coin": "btc", "addrs": [BTC], "cost": 1000,
        "added": 1700000000101}


def addr_at(key, kind, n, i, coin="btc"):
    ch, k = crypto.branch(crypto.parse_xkey(key), n)
    return crypto.address(coin, kind, crypto.child(ch, k, i)[1])


class Derivation(unittest.TestCase):
    def test_bip84_receive_and_change(self):
        self.assertEqual(addr_at(ZPUB, "p2wpkh", 0, 0), "bc1qcr8te4kr609gcawutmrza0j4xv80jy8z306fyu")
        self.assertEqual(addr_at(ZPUB, "p2wpkh", 1, 0), "bc1q8c6fshw2dlwun7ekn9qwf37cu2rn755upcp6el")

    def test_bip44_legacy(self):
        self.assertEqual(addr_at(XPUB44, "p2pkh", 0, 0), "1LqBGSKuX5yYUonjxT5qGfpUsXKYYWeabA")

    def test_bip49_nested_segwit_address(self):
        pub = bytes.fromhex("03a1af804ac108a8a51782198c2d034b28bf90c8803f5a53f76276fa69a4eae77f")
        self.assertEqual(crypto.b58check_encode(bytes([0xc4]) + crypto.hash160(b"\x00\x14" + crypto.hash160(pub))),
                         "2Mww8dCYPUpKHofjgcXcBCEGmniw9CoaiD2")    # BIP49 vector (testnet version byte)

    def test_ripemd160_fallback(self):
        self.assertEqual(crypto._ripemd160_py(b"abc").hex(), "8eb208f7e05d987a9b044a8e98c6b087f15a0bfc")
        self.assertEqual(crypto._ripemd160_py(b"a" * 130).hex(), crypto._ripemd160(b"a" * 130).hex())

    def test_zpub_type_is_known(self):
        self.assertEqual(crypto.parse_xkey(ZPUB)["type"], "p2wpkh")


class Entries(unittest.TestCase):
    def test_addresses_are_checked_per_coin(self):
        self.assertEqual(crypto.clean_entry("btc", " " + BTC.upper() + " "), BTC)
        self.assertEqual(crypto.clean_entry("ltc", LTC), LTC)
        self.assertEqual(crypto.clean_entry("ltc", BTC), "")
        self.assertEqual(crypto.clean_entry("btc", ZPUB), ZPUB)
        self.assertEqual(crypto.clean_entry("btc", ZPUB[:-1] + ("a" if ZPUB[-1] != "a" else "b")), "")  # checksum
        self.assertEqual(crypto.clean_entry("btc", "xprv" + ZPUB[4:]), "")         # never a private key
        self.assertEqual(crypto.clean_entry("btc", "../../etc/passwd"), "")

    def test_sanitizer(self):
        it = sanitize.item(dict(ITEM, addrs=[BTC, BTC, "junk", ZPUB], cbal={"amt": 0.5, "usd": 40000, "msg": "x" * 500,
                                                                             "kinds": {"bad key long": "p2wpkh"}}), set())
        self.assertEqual(it["addrs"], [BTC, ZPUB])
        self.assertEqual((it["cbal"]["amt"], it["cbal"]["usd"], len(it["cbal"]["msg"]), it["cbal"]["kinds"]), (0.5, 40000.0, 200, {}))
        self.assertIsNone(sanitize.item(dict(ITEM, coin="doge"), set()))


class Scan(unittest.TestCase):
    def test_xpub_scan_counts_change_and_stops_at_gap(self):
        funded = {addr_at(ZPUB, "p2wpkh", 0, 0): 0.1, addr_at(ZPUB, "p2wpkh", 0, 3): 0.0,
                  addr_at(ZPUB, "p2wpkh", 1, 1): 0.25}
        asked = []

        def look(coin, a):
            asked.append(a)
            return funded.get(a, 0.0), a in funded
        total, used, kind = crypto.scan_xkey("btc", ZPUB, lookup=look)
        self.assertEqual((round(total, 8), used, kind), (0.35, 3, "p2wpkh"))
        self.assertEqual(len(asked), (4 + 20) + (2 + 20))

    def test_plain_xpub_finds_the_address_type_in_use(self):
        a = addr_at(XPUB44, "p2pkh", 0, 0)
        total, used, kind = crypto.scan_xkey("btc", XPUB44, lookup=lambda c, x: (1.0, True) if x == a else (0.0, False))
        self.assertEqual((total, used, kind), (1.0, 1, "p2pkh"))


class Api(unittest.TestCase):
    def setUp(self):
        self.e = Env()

    def tearDown(self):
        self.e.close()

    def test_refresh_sets_balance_and_sync_keeps_it(self):
        s, j, *_ = self.e.req("POST", "/api/sync", {"upsert": [ITEM]})
        self.assertEqual(s, 200)
        r = crypto.refresh(lookup=lambda c, a: (0.42, True), price_fn=lambda coins: {"btc": 50000.0})
        self.assertEqual(r["updated"], 1)
        it = [i for i in db.all_items() if i["id"] == ITEM["id"]][0]
        self.assertEqual((it["cbal"]["amt"], it["cbal"]["usd"]), (0.42, 50000.0))
        # the browser cannot set the balance itself
        self.e.req("POST", "/api/sync", {"upsert": [dict(ITEM, name="Cold storage", cbal={"amt": 99, "usd": 1})]})
        it = [i for i in db.all_items() if i["id"] == ITEM["id"]][0]
        self.assertEqual((it["name"], it["cbal"]["amt"]), ("Cold storage", 0.42))
        # new addresses start over
        self.e.req("POST", "/api/sync", {"upsert": [dict(ITEM, addrs=[ZPUB])]})
        it = [i for i in db.all_items() if i["id"] == ITEM["id"]][0]
        self.assertNotIn("cbal", it)

    def test_failure_keeps_last_balance_with_message(self):
        self.e.req("POST", "/api/sync", {"upsert": [ITEM]})
        crypto.refresh(lookup=lambda c, a: (0.42, True), price_fn=lambda coins: {"btc": 50000.0})

        def down(c, a):
            raise crypto.CryptoError("Bitcoin lookup service answered 503.")
        r = crypto.refresh(lookup=down, price_fn=lambda coins: {"btc": 51000.0})
        it = [i for i in db.all_items() if i["id"] == ITEM["id"]][0]
        self.assertEqual(r["failed"], 1)
        self.assertEqual((it["cbal"]["amt"], it["cbal"]["usd"]), (0.42, 51000.0))
        self.assertIn("503", it["cbal"]["msg"])

    def test_refresh_endpoint_needs_the_write_header(self):
        s, *_ = self.e.req("POST", "/api/crypto/refresh", {}, sv=False)
        self.assertEqual(s, 403)
        s, j, *_ = self.e.req("POST", "/api/crypto/refresh", {})     # no crypto items: nothing is looked up
        self.assertEqual((s, j["updated"]), (200, 0))

    def test_owner_picks_how_often_crypto_is_checked(self):
        import time
        self.assertEqual(self.e.req("GET", "/api/state")[1]["settings"]["crypto_sec"], 1800)
        rev = self.e.req("GET", "/api/rev")[1]["rev"]
        s, j, *_ = self.e.req("PUT", "/api/settings", {"crypto_sec": 30})
        self.assertEqual((s, j["crypto_sec"]), (200, 30))
        self.assertGreater(self.e.req("GET", "/api/rev")[1]["rev"], rev)      # other devices follow
        self.assertEqual(crypto.every(), 30)
        db.set_setting("crypto_ts", time.time() - 31)
        self.assertTrue(crypto.due())
        db.set_setting("crypto_ts", time.time() - 20)
        self.assertFalse(crypto.due())
        for bad in (0, 10, 45, 86400, "30", True, None):
            self.assertEqual(self.e.req("PUT", "/api/settings", {"crypto_sec": bad})[0], 400, bad)
        self.assertEqual(crypto.every(), 30)
        db.set_setting("crypto_sec", "junk")                                   # a damaged value falls back
        self.assertEqual(crypto.every(), 1800)

    def test_owner_picks_the_price_source(self):
        st = self.e.req("GET", "/api/state")[1]["settings"]
        self.assertEqual(st["crypto_src"], "kraken")                          # default since 1.7.0
        rev = self.e.req("GET", "/api/rev")[1]["rev"]
        s, j, *_ = self.e.req("PUT", "/api/settings", {"crypto_src": "coinbase"})
        self.assertEqual((s, j["crypto_src"]), (200, "coinbase"))
        self.assertGreater(self.e.req("GET", "/api/rev")[1]["rev"], rev)
        for bad in ("binance", "", 1, None, True, ["kraken"]):
            self.assertEqual(self.e.req("PUT", "/api/settings", {"crypto_src": bad})[0], 400, bad)
        self.assertEqual(crypto.source(), "coinbase")
        self.e.req("POST", "/api/sync", {"upsert": [ITEM]})
        crypto.refresh(lookup=lambda c, a: (0.5, True), price_fn=lambda coins: {"btc": 45000.0})
        it = [i for i in db.all_items() if i["id"] == ITEM["id"]][0]
        self.assertEqual((it["cbal"]["usd"], it["cbal"]["psrc"]), (45000.0, "coinbase"))
        db.set_setting("crypto_src", "junk")
        self.assertEqual(crypto.source(), "kraken")


class Resp:
    def __init__(self, status, body):
        self.status, self.body = status, body.encode()


class PriceSources(unittest.TestCase):
    """Answer shapes recorded live from each free service (Dec 2026)."""
    ANSWERS = {
        "api.coingecko.com": '{"bitcoin":{"usd":45976.0},"litecoin":{"usd":33.15}}',
        "api.coinbase.com/v2/prices/BTC": '{"data":{"amount":"45976.005","base":"BTC","currency":"USD"}}',
        "api.coinbase.com/v2/prices/LTC": '{"data":{"amount":"33.148","base":"LTC","currency":"USD"}}',
        "api.kraken.com": '{"error":[],"result":{"XLTCZUSD":{"a":["33.17000","11","11.000"],"c":["33.15000","7.25"]},'
                          '"XXBTZUSD":{"a":["45910.1","1","1.000"],"c":["45903.50000","0.01"]}}}',
        "bitstamp.net/api/v2/ticker/btcusd": '{"timestamp":"1796566752","last":"45903.58","bid":"45900.00"}',
        "bitstamp.net/api/v2/ticker/ltcusd": '{"timestamp":"1796566754","last":"33.148","bid":"33.166"}',
    }

    def setUp(self):
        from smith_vault import httpc
        self.httpc, self.orig, self.urls = httpc, httpc.get, []

        def fake(url, params=None, **k):
            self.urls.append(url)
            for frag, body in self.ANSWERS.items():
                if frag in url:
                    return Resp(200, body)
            return Resp(404, "{}")
        httpc.get = fake

    def tearDown(self):
        self.httpc.get = self.orig

    def test_each_source_reads_its_answer(self):
        want = {"coingecko": (45976.0, 33.15), "coinbase": (45976.005, 33.148),
                "kraken": (45903.5, 33.15), "bitstamp": (45903.58, 33.148)}
        for src, (b, l) in want.items():
            self.assertEqual(crypto.prices({"btc", "ltc"}, src), {"btc": b, "ltc": l}, src)
        self.assertEqual(set(crypto.SOURCES), set(want))

    def test_errors_name_the_source(self):
        self.ANSWERS = {"api.kraken.com": '{"error":["EQuery:Unknown asset pair"]}'}
        with self.assertRaisesRegex(crypto.CryptoError, "Kraken"):
            crypto.prices({"btc"}, "kraken")
        self.ANSWERS = {}
        with self.assertRaisesRegex(crypto.CryptoError, "Coinbase.*404"):
            crypto.prices({"btc"}, "coinbase")


if __name__ == "__main__":
    unittest.main()
