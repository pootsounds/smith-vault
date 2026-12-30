import json, os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from smith_vault import coins, crypto, httpc, market

EVM = "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"
GOOD = {
    "eth": EVM, "avax": EVM, "link": EVM, "usdt": EVM, "usdc": EVM,
    "sol": "9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVL9zYtAWWM", "xrp": "rHb9CJAWyB4rj91VRWn96DkukG4bwdtyTh",
    "doge": "DH5yaieqoZN36fDVciNyRueRGvGLR3mr7L", "bch": "qp3wjpa3tjlj042z2wv7hahsldgwhwy0rq9sywjpyy",
    "ada": "addr1qy2jt0qpqz2z2z9zx5w4xemekkce7yderz53kjue53lpqv90lkfa9sgrfjuz6uvt4uqtrqhl2kj0a9lnr9ndzutx32gqleeckv",
    "dot": "15oF4uVJwmo4TdGW7VfQxNLavjCXviqxT9S1MgbjMNHr6Sp5",
    "xlm": "GAAZI4TCR3TY5OJHCTJC2A4QSY6CJWJH5IAJTGKIN2ER7LBNVKOCCWN7",
}
STAKE = "stake1uxhlmy7jcyp5ewpdwx967q93stl4tf87jle3jek3w9ng4yq3pea8k"
XPUB = "xpub6BosfCnifzxcFwrSzQiqu2DBVTshkCXacvNsWGYJVVhhawA7d4R5WSWGFNbi8Aw6ZRc1brxMyWMzG3DSSSSoekkudhUd9yLb6qx39T9nMdj"
DOT = "0x3a00000001000000010000000000000007ff885007000000" + "00" * 24 + "07ff885007" + "00" * 26 + "80"


class Resp:
    def __init__(self, status, body):
        self.status, self.body = status, (body if isinstance(body, str) else json.dumps(body)).encode()


class Addresses(unittest.TestCase):
    def test_every_coin_has_an_address_check_a_price_and_a_lookup(self):
        self.assertEqual(set(GOOD) | {"btc", "ltc"}, set(crypto.COINS))
        self.assertEqual(set(crypto.KRAKEN), set(crypto.COINS))
        self.assertLessEqual(set(market.COINS), set(crypto.COINS))      # every charted coin can be added

    def test_good_addresses_pass_and_typos_do_not(self):
        for c, a in GOOD.items():
            self.assertEqual(crypto.clean_entry(c, " " + a + " "), a, c)
            if c != "sol":                                             # Solana has no checksum
                bad = a[:20] + ("a" if a[20] != "a" else "c") + a[21:]
                self.assertEqual(crypto.clean_entry(c, bad), "", c)
            self.assertEqual(crypto.clean_entry(c, "../../etc/passwd"), "", c)
            self.assertEqual(crypto.clean_entry(c, ""), "", c)
        self.assertEqual(crypto.clean_entry("bch", "BITCOINCASH:" + GOOD["bch"].upper()), GOOD["bch"])
        self.assertEqual(crypto.clean_entry("eth", EVM.lower()), EVM.lower())       # no checksum to check
        self.assertEqual(crypto.clean_entry("ada", STAKE), STAKE)
        self.assertEqual(crypto.clean_entry("btc", GOOD["doge"]), "")

    def test_keccak(self):
        self.assertEqual(coins.keccak256(b"").hex(), "c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470")

    def test_account_keys_only_where_they_exist(self):
        dgub = crypto.b58check_encode(bytes.fromhex("02facafd") + crypto.b58check_decode(XPUB)[4:])
        self.assertEqual(crypto.clean_entry("doge", dgub), dgub)
        self.assertEqual(crypto.clean_entry("bch", XPUB), XPUB)
        for c, k in (("btc", dgub), ("eth", XPUB), ("ada", XPUB), ("bch", dgub)):
            self.assertEqual(crypto.clean_entry(c, k), "", c)
        self.assertEqual(crypto.scan_xkey("bch", XPUB, lookup=lambda c, a: (0.0, False)), (0.0, 0, "p2pkh"))


class Lookups(unittest.TestCase):
    """Answer shapes recorded live from each free service (Dec 2026)."""
    def setUp(self):
        self.orig, self.calls, self.rules = (httpc.get, httpc.post_json), [], []
        self.gap, coins.DOGE_GAP = coins.DOGE_GAP, 0
        coins._doge_seen.clear()

        def answer(url, data=None):
            self.calls.append((url, data))
            for frag, status, body in self.rules:
                if frag in url:
                    return Resp(status, body)
            return Resp(404, "{}")
        httpc.get = lambda url, **k: answer(url)
        httpc.post_json = lambda url, data, **k: answer(url, data)

    def tearDown(self):
        httpc.get, httpc.post_json = self.orig
        coins.DOGE_GAP = self.gap
        coins._doge_seen.clear()

    def ask(self, coin, *rules):
        self.rules = rules
        return crypto.addr_stats(coin, GOOD[coin])

    def test_balances(self):
        rpc = lambda v: {"jsonrpc": "2.0", "id": 1, "result": v}
        for coin, frag, body, want in (
                ("eth", "ethereum-rpc", rpc("0x532f0e28d710bb60"), 5.994025197623098),
                ("avax", "avax", rpc("0xde0b6b3a7640000"), 1.0),
                ("usdt", "ethereum-rpc", rpc("0x" + "0" * 56 + "15981d38"), 362.290488),
                ("link", "ethereum-rpc", rpc("0x" + "0" * 64), 0.0),
                ("sol", "solana", rpc({"context": {"slot": 1}, "value": 1500000000}), 1.5),
                ("xrp", "xrplcluster", {"result": {"account_data": {"Balance": "56787456714"}}}, 56787.456714),
                ("xlm", "horizon", {"balances": [{"balance": "5.0", "asset_type": "credit_alphanum4"},
                                                 {"balance": "113.9610015", "asset_type": "native"}]}, 113.9610015),
                ("dot", "asset-hub", rpc(DOT), 3.1415926535),
                ("bch", "haskoin", {"confirmed": 619189288, "txs": 89}, 6.19189288),
                ("doge", "blockbook", {"balance": "6223540467666", "txs": 1489}, 62235.40467666),
                ("ada", "account_info", [{"total_balance": "265175937"}], 265.175937)):
            self.assertAlmostEqual(self.ask(coin, (frag, 200, body))[0], want, places=8, msg=coin)

    def test_accounts_that_do_not_exist_yet_are_empty(self):
        self.assertEqual(self.ask("xrp", ("xrpl", 200, {"result": {"error": "actNotFound", "status": "error"}})), (0.0, False))
        self.assertEqual(self.ask("xlm"), (0.0, False))
        self.assertEqual(self.ask("dot", ("polkadot", 200, {"result": None})), (0.0, False))
        self.assertEqual(self.ask("ada", ("koios", 200, "[]")), (0.0, False))

    def test_trouble_is_never_a_zero_balance(self):
        for coin in GOOD:
            for status, body in ((429, ""), (500, ""), (200, "{}"), (200, "<html>"), (200, '{"error":{"code":-1}}'),
                                 (200, '{"result":{"error":"tooBusy"}}')):
                if coin == "ada" and body == "{}":
                    continue
                with self.assertRaises(crypto.CryptoError, msg="%s %s %s" % (coin, status, body)):
                    self.ask(coin, ("https", status, body))

    def test_spare_service_is_used_when_the_first_is_down(self):
        self.assertEqual(self.ask("eth", ("publicnode", 503, ""), ("drpc", 200, {"result": "0xde0b6b3a7640000"}))[0], 1.0)
        self.assertEqual(self.ask("doge", ("blockcypher", 429, ""), ("twnodes", 200, {"balance": "100000000", "txs": 1})), (1.0, True))

    def test_dogecoin_account_key_is_one_call(self):
        self.rules = [("/xpub/dgub", 200, {"balance": "250000000", "usedTokens": 3})]
        self.assertEqual(crypto.scan_xkey("doge", XPUB), (2.5, 3, "p2pkh"))
        self.assertEqual(crypto.scan_xkey("doge", XPUB), (2.5, 3, "p2pkh"))      # kept for a few minutes
        self.assertEqual(len(self.calls), 1)

    def test_one_cardano_wallet_is_counted_once(self):
        self.assertEqual(coins.account("ada", GOOD["ada"]), STAKE)
        n = crypto.balance({"coin": "ada", "addrs": [GOOD["ada"], STAKE]}, lambda c, a: (10.0, True))[0]
        self.assertEqual(n, 10.0)

    def test_wallet_without_a_valid_address_says_so(self):
        with self.assertRaisesRegex(crypto.CryptoError, "paste the address"):
            crypto.balance({"coin": "eth", "addrs": []})


if __name__ == "__main__":
    unittest.main()
