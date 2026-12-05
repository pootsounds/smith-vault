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


if __name__ == "__main__":
    unittest.main()
