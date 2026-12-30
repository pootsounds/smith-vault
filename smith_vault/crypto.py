"""Crypto held on a hardware wallet (such as a Ledger), read from the public blockchain.

Only public information is used: receive addresses, or the account's extended public key
(xpub / ypub / zpub / Ltub / Mtub) from which every address the account has used, change
included, is worked out here. Nothing that can spend coins is ever asked for or stored.
Balances come from mempool.space (Bitcoin), litecoinspace.org (Litecoin) and the services in
coins.py (every other coin), prices from the
owner's pick of Kraken (default), CoinGecko, Coinbase or Bitstamp. All are free and need no key.
"""
import hashlib, hmac, json, re, sys, time

from . import coins as more, db, httpc

COINS = {
    "btc": {"name": "Bitcoin", "sym": "BTC", "gecko": "bitcoin", "api": "https://mempool.space/api",
            "hrp": "bc", "p2pkh": 0x00, "p2sh": 0x05,
            "addr": re.compile(r"^(?:bc1[02-9ac-hj-np-z]{11,71}|[13][1-9A-HJ-NP-Za-km-z]{25,34})$")},
    "ltc": {"name": "Litecoin", "sym": "LTC", "gecko": "litecoin", "api": "https://litecoinspace.org/api",
            "hrp": "ltc", "p2pkh": 0x30, "p2sh": 0x32,
            "addr": re.compile(r"^(?:ltc1[02-9ac-hj-np-z]{11,71}|[LM3][1-9A-HJ-NP-Za-km-z]{25,34})$")},
    # looked up by coins.py; the ones with "p2pkh" also take an account key
    "eth": {"name": "Ethereum", "sym": "ETH", "gecko": "ethereum"},
    "sol": {"name": "Solana", "sym": "SOL", "gecko": "solana"},
    "xrp": {"name": "XRP", "sym": "XRP", "gecko": "ripple"},
    "doge": {"name": "Dogecoin", "sym": "DOGE", "gecko": "dogecoin", "p2pkh": 0x1e, "xkeys": ("dgub", "xpub")},
    "ada": {"name": "Cardano", "sym": "ADA", "gecko": "cardano"},
    "avax": {"name": "Avalanche", "sym": "AVAX", "gecko": "avalanche-2"},
    "link": {"name": "Chainlink", "sym": "LINK", "gecko": "chainlink"},
    "dot": {"name": "Polkadot", "sym": "DOT", "gecko": "polkadot"},
    "bch": {"name": "Bitcoin Cash", "sym": "BCH", "gecko": "bitcoin-cash", "p2pkh": 0x00, "xkeys": ("xpub",)},
    "xlm": {"name": "Stellar", "sym": "XLM", "gecko": "stellar"},
    "usdt": {"name": "Tether", "sym": "USDT", "gecko": "tether"},
    "usdc": {"name": "USD Coin", "sym": "USDC", "gecko": "usd-coin"},
}
XKEY_RE = re.compile(r"^(?:xpub|ypub|zpub|Ltub|Mtub|dgub)[1-9A-HJ-NP-Za-km-z]{100,112}$")
# version bytes -> address type the wallet uses (None: work it out from the history)
XVER = {0x0488B21E: None, 0x049D7CB2: "p2sh", 0x04B24746: "p2wpkh", 0x019DA462: None, 0x01B26EF6: "p2sh",
        0x02FACAFD: "p2pkh"}
XKEYS = ("xpub", "ypub", "zpub", "Ltub", "Mtub")      # Bitcoin and Litecoin
TYPES = ("p2wpkh", "p2sh", "p2pkh")      # Ledger Live's default first
GAP, MAX_ADDR, MAX_ENTRIES = 20, 400, 20
EVERY = 1800                             # balances and prices refreshed every 30 minutes unless the owner picks
CHOICES = (30, 60, 120, 300, 900, 1800, 3600)   # another pace (setting crypto_sec); 30 seconds at the fastest
PAUSE = 0.12                             # be polite to the free services


class CryptoError(Exception):
    pass


# ------------------------------------------------------------------ checking what the owner typed
def clean_entry(coin, s):
    """One address or extended public key, or "" if it is not a valid one for this coin."""
    if coin not in COINS or not isinstance(s, str):
        return ""
    s = s.strip()
    if s[:4].lower() in ("bc1q", "bc1p") or s[:5].lower() == "ltc1q":
        s = s.lower()
    if coin in more.CLEAN and not XKEY_RE.match(s):
        return more.clean(coin, s)
    if "addr" in COINS[coin] and COINS[coin]["addr"].match(s):
        return s
    if XKEY_RE.match(s) and s[:4] in COINS[coin].get("xkeys", XKEYS if "hrp" in COINS[coin] else ()):
        try:
            parse_xkey(s)
        except ValueError:
            return ""
        return s
    return ""


def is_xkey(s):
    return bool(XKEY_RE.match(s or ""))


# ------------------------------------------------------------------ base58 / bech32
B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def _dsha(b):
    return hashlib.sha256(hashlib.sha256(b).digest()).digest()


def b58check_decode(s):
    n = 0
    for ch in s:
        i = B58.find(ch)
        if i < 0:
            raise ValueError("bad character")
        n = n * 58 + i
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big")
    raw = b"\x00" * (len(s) - len(s.lstrip("1"))) + raw
    if len(raw) < 5 or _dsha(raw[:-4])[:4] != raw[-4:]:
        raise ValueError("bad checksum")
    return raw[:-4]


def b58check_encode(b):
    b = b + _dsha(b)[:4]
    n = int.from_bytes(b, "big")
    out = ""
    while n:
        n, r = divmod(n, 58)
        out = B58[r] + out
    return "1" * (len(b) - len(b.lstrip(b"\x00"))) + out


_CS = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"


def _polymod(values):
    g = (0x3b6a57b2, 0x26508e6d, 0x1ea119fa, 0x3d4233dd, 0x2a1462b3)
    chk = 1
    for v in values:
        b = chk >> 25
        chk = (chk & 0x1ffffff) << 5 ^ v
        for i in range(5):
            chk ^= g[i] if (b >> i) & 1 else 0
    return chk


def bech32_encode(hrp, witver, prog):
    acc = bits = 0
    data = [witver]
    for x in prog:
        acc = (acc << 8) | x
        bits += 8
        while bits >= 5:
            bits -= 5
            data.append((acc >> bits) & 31)
    if bits:
        data.append((acc << (5 - bits)) & 31)
    hx = [ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp]
    pm = _polymod(hx + data + [0] * 6) ^ 1
    return hrp + "1" + "".join(_CS[d] for d in data + [(pm >> 5 * (5 - i)) & 31 for i in range(6)])


# ------------------------------------------------------------------ hashing
def _ripemd160(b):
    try:
        return hashlib.new("ripemd160", b).digest()
    except ValueError:            # some OpenSSL builds leave it out
        return _ripemd160_py(b)


def _ripemd160_py(msg):
    # plain-Python RIPEMD-160 (public domain algorithm), used only if OpenSSL lacks it
    r1 = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 7, 4, 13, 1, 10, 6, 15, 3, 12, 0, 9, 5, 2, 14, 11, 8,
          3, 10, 14, 4, 9, 15, 8, 1, 2, 7, 0, 6, 13, 11, 5, 12, 1, 9, 11, 10, 0, 8, 12, 4, 13, 3, 7, 15, 14, 5, 6, 2,
          4, 0, 5, 9, 7, 12, 2, 10, 14, 1, 3, 8, 11, 6, 15, 13]
    r2 = [5, 14, 7, 0, 9, 2, 11, 4, 13, 6, 15, 8, 1, 10, 3, 12, 6, 11, 3, 7, 0, 13, 5, 10, 14, 15, 8, 12, 4, 9, 1, 2,
          15, 5, 1, 3, 7, 14, 6, 9, 11, 8, 12, 2, 10, 0, 4, 13, 8, 6, 4, 1, 3, 11, 15, 0, 5, 12, 2, 13, 9, 7, 10, 14,
          12, 15, 10, 4, 1, 5, 8, 7, 6, 2, 13, 14, 0, 3, 9, 11]
    s1 = [11, 14, 15, 12, 5, 8, 7, 9, 11, 13, 14, 15, 6, 7, 9, 8, 7, 6, 8, 13, 11, 9, 7, 15, 7, 12, 15, 9, 11, 7, 13, 12,
          11, 13, 6, 7, 14, 9, 13, 15, 14, 8, 13, 6, 5, 12, 7, 5, 11, 12, 14, 15, 14, 15, 9, 8, 9, 14, 5, 6, 8, 6, 5, 12,
          9, 15, 5, 11, 6, 8, 13, 12, 5, 12, 13, 14, 11, 8, 5, 6]
    s2 = [8, 9, 9, 11, 13, 15, 15, 5, 7, 7, 8, 11, 14, 14, 12, 6, 9, 13, 15, 7, 12, 8, 9, 11, 7, 7, 12, 7, 6, 15, 13, 11,
          9, 7, 15, 11, 8, 6, 6, 14, 12, 13, 5, 14, 13, 13, 7, 5, 15, 5, 8, 11, 14, 14, 6, 14, 6, 9, 12, 9, 12, 5, 15, 8,
          8, 5, 12, 9, 12, 5, 14, 6, 8, 13, 6, 5, 15, 13, 11, 11]
    k1 = [0, 0x5A827999, 0x6ED9EBA1, 0x8F1BBCDC, 0xA953FD4E]
    k2 = [0x50A28BE6, 0x5C4DD124, 0x6D703EF3, 0x7A6D76E9, 0]
    M = 0xffffffff

    def f(j, x, y, z):
        return [x ^ y ^ z, (x & y) | (~x & z), (x | ~y) ^ z, (x & z) | (y & ~z), x ^ (y | ~z)][j // 16] & M

    def rol(x, n):
        return ((x << n) | (x >> (32 - n))) & M

    h = [0x67452301, 0xEFCDAB89, 0x98BADCFE, 0x10325476, 0xC3D2E1F0]
    ml = len(msg) * 8
    msg = msg + b"\x80" + b"\x00" * ((55 - len(msg)) % 64) + ml.to_bytes(8, "little")
    for o in range(0, len(msg), 64):
        X = [int.from_bytes(msg[o + 4 * i:o + 4 * i + 4], "little") for i in range(16)]
        a1, b1, c1, d1, e1 = h
        a2, b2, c2, d2, e2 = h
        for j in range(80):
            t = (rol((a1 + f(j, b1, c1, d1) + X[r1[j]] + k1[j // 16]) & M, s1[j]) + e1) & M
            a1, e1, d1, c1, b1 = e1, d1, rol(c1, 10), b1, t
            t = (rol((a2 + f(79 - j, b2, c2, d2) + X[r2[j]] + k2[j // 16]) & M, s2[j]) + e2) & M
            a2, e2, d2, c2, b2 = e2, d2, rol(c2, 10), b2, t
        t = (h[1] + c1 + d2) & M
        h[1], h[2], h[3], h[4], h[0] = (h[2] + d1 + e2) & M, (h[3] + e1 + a2) & M, (h[4] + a1 + b2) & M, (h[0] + b1 + c2) & M, t
    return b"".join(x.to_bytes(4, "little") for x in h)


def hash160(b):
    return _ripemd160(hashlib.sha256(b).digest())


# ------------------------------------------------------------------ secp256k1, public derivation only
P = 2 ** 256 - 2 ** 32 - 977
N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
G = (0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798,
     0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8)


def _add(a, b):
    if a is None:
        return b
    if b is None:
        return a
    if a[0] == b[0] and (a[1] + b[1]) % P == 0:
        return None
    if a == b:
        m = 3 * a[0] * a[0] * pow(2 * a[1], -1, P) % P
    else:
        m = (b[1] - a[1]) * pow(b[0] - a[0], -1, P) % P
    x = (m * m - a[0] - b[0]) % P
    return x, (m * (a[0] - x) - a[1]) % P


def _mul(k, pt=G):
    r = None
    while k:
        if k & 1:
            r = _add(r, pt)
        pt = _add(pt, pt)
        k >>= 1
    return r


def _decompress(b):
    if len(b) != 33 or b[0] not in (2, 3):
        raise ValueError("not a public key")
    x = int.from_bytes(b[1:], "big")
    if x >= P:
        raise ValueError("not a public key")
    y = pow((x * x * x + 7) % P, (P + 1) // 4, P)
    if (y * y - (x * x * x + 7)) % P:
        raise ValueError("not a public key")
    if y & 1 != b[0] & 1:
        y = P - y
    return x, y


def _compress(pt):
    return bytes([2 + (pt[1] & 1)]) + pt[0].to_bytes(32, "big")


def parse_xkey(s):
    raw = b58check_decode(s)
    if len(raw) != 78:
        raise ValueError("wrong length")
    ver = int.from_bytes(raw[:4], "big")
    if ver not in XVER:
        raise ValueError("unknown key type")
    key = raw[45:78]
    _decompress(key)
    return {"type": XVER[ver], "chain": raw[13:45], "key": key}


def child(chain, key, i):
    """Non-hardened child public key (BIP32 CKDpub)."""
    I = hmac.new(chain, key + i.to_bytes(4, "big"), hashlib.sha512).digest()
    t = int.from_bytes(I[:32], "big")
    if t >= N:
        raise ValueError("invalid child")
    pt = _add(_mul(t), _decompress(key))
    if pt is None:
        raise ValueError("invalid child")
    return I[32:], _compress(pt)


def address(coin, kind, pub):
    c, h = COINS[coin], hash160(pub)
    if kind == "p2wpkh":
        return bech32_encode(c["hrp"], 0, h)
    if kind == "p2sh":
        return b58check_encode(bytes([c["p2sh"]]) + hash160(b"\x00\x14" + h))
    return b58check_encode(bytes([c["p2pkh"]]) + h)


def branch(xk, n):
    """Chain and key of the receive (n=0) or change (n=1) branch."""
    return child(xk["chain"], xk["key"], n)


# ------------------------------------------------------------------ looking things up
def _ask(coin, fn, *args):
    """Runs a coins.py lookup and puts what went wrong in plain words."""
    try:
        return fn(*args)
    except more.ServiceError as e:
        if e.status == 429:
            raise CryptoError(COINS[coin]["name"] + " lookup service is busy. It will try again later.")
        raise CryptoError("%s lookup service answered %s." % (COINS[coin]["name"], e.status))
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, StopIteration, httpc.TooLarge):
        raise CryptoError("Unexpected answer from the %s lookup service." % COINS[coin]["name"])


def addr_stats(coin, a):
    """(balance in coins, ever used) for one address, confirmed transactions only."""
    if coin in more.CLEAN:
        return _ask(coin, more.stats, coin, a)
    r = httpc.get(COINS[coin]["api"] + "/address/" + a, timeout=20, max_bytes=100_000)
    if r.status == 429:
        raise CryptoError(COINS[coin]["name"] + " lookup service is busy. It will try again later.")
    if r.status != 200:
        raise CryptoError("%s lookup service answered %s." % (COINS[coin]["name"], r.status))
    try:
        j = json.loads(r.body)
        cs = j["chain_stats"]
        sats = int(cs["funded_txo_sum"]) - int(cs["spent_txo_sum"])
        used = int(cs["tx_count"]) > 0 or int(j.get("mempool_stats", {}).get("tx_count", 0)) > 0
    except (ValueError, KeyError, TypeError):
        raise CryptoError("Unexpected answer from the %s lookup service." % COINS[coin]["name"])
    return sats / 1e8, used


def scan_xkey(coin, s, kind=None, lookup=None):
    """Walks the account's receive and change addresses until 20 in a row are unused.
    Returns (balance, used address count, address type)."""
    lookup = lookup or addr_stats
    xk = parse_xkey(s)
    if "hrp" not in COINS[coin]:                 # Dogecoin and Bitcoin Cash have one address type
        kind = "p2pkh"
    if coin == "doge" and lookup is addr_stats:
        dgub = b58check_encode(bytes.fromhex("02facafd") + b58check_decode(s)[4:])     # same key, Dogecoin's own prefix
        bal, used = _ask(coin, more.doge_account, dgub)
        return bal, used, "p2pkh"
    kinds = [kind] if kind in TYPES else ([xk["type"]] if xk["type"] else list(TYPES))
    for k in kinds:
        total, used_n, checked = 0.0, 0, 0
        for n in (0, 1):
            ch, key = branch(xk, n)
            gap = i = 0
            while gap < GAP and checked < MAX_ADDR:
                bal, used = lookup(coin, address(coin, k, child(ch, key, i)[1]))
                checked += 1
                total += bal
                if used:
                    used_n += 1
                    gap = 0
                else:
                    gap += 1
                i += 1
                time.sleep(PAUSE if lookup is addr_stats else 0)
            if n == 0 and used_n == 0 and len(kinds) > 1:
                break               # nothing on this address type; try the next one
        if used_n or len(kinds) == 1 or k == kinds[-1]:
            return total, used_n, k
    return 0.0, 0, kinds[0]


# Where the US dollar price per coin comes from (setting crypto_src). All free, no key.
SOURCES = {
    "kraken": {"name": "Kraken", "note": "Recommended: every coin, 5 years of history"},
    "coingecko": {"name": "CoinGecko", "note": "Average across many exchanges, tight free limits"},
    "coinbase": {"name": "Coinbase", "note": "Coinbase spot price"},
    "bitstamp": {"name": "Bitstamp", "note": "Last trade on Bitstamp"},
}
# Kraken is the default (Dec 2026 checks): one call prices both wallet coins, it lists all 12 market-watch
# coins, gives 5 years of history in one answer, and took 12 quick calls in a row without refusing.
# CoinGecko's keyless tier refused after 5 quick calls and stops at one year; Bitstamp's Dogecoin starts in 2022.
SOURCE = "kraken"
KRAKEN = {"btc": ("XBTUSD", "XXBTZUSD"), "ltc": ("LTCUSD", "XLTCZUSD"),
          "eth": ("ETHUSD", "XETHZUSD"),
          "sol": ("SOLUSD", "SOLUSD"),
          "xrp": ("XRPUSD", "XXRPZUSD"),
          "doge": ("XDGUSD", "XDGUSD"),
          "ada": ("ADAUSD", "ADAUSD"),
          "avax": ("AVAXUSD", "AVAXUSD"),
          "link": ("LINKUSD", "LINKUSD"),
          "dot": ("DOTUSD", "DOTUSD"),
          "bch": ("BCHUSD", "BCHUSD"),
          "xlm": ("XLMUSD", "XXLMZUSD"),
          "usdt": ("USDTUSD", "USDTZUSD"),
          "usdc": ("USDCUSD", "USDCUSD")}


def _num(v):
    try:
        v = float(v) if isinstance(v, str) else v
    except ValueError:
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v < 1e8:
        return float(v)
    return None


def _json(name, r):
    if r.status != 200:
        raise CryptoError("The price service (%s) answered %s." % (name, r.status))
    try:
        return json.loads(r.body)
    except ValueError:
        raise CryptoError("Unexpected answer from the price service (%s)." % name)


def _get(url, params=None):
    return httpc.get(url, params=params, timeout=20, max_bytes=50_000)


def _coingecko(coins):
    j = _json("CoinGecko", _get("https://api.coingecko.com/api/v3/simple/price",
                                {"ids": ",".join(sorted({COINS[c]["gecko"] for c in coins})), "vs_currencies": "usd"}))
    return {c: _num((j.get(COINS[c]["gecko"]) or {}).get("usd")) for c in coins}


def _coinbase(coins):
    out = {}
    for c in coins:
        j = _json("Coinbase", _get("https://api.coinbase.com/v2/prices/%s-USD/spot" % COINS[c]["sym"]))
        out[c] = _num((j.get("data") or {}).get("amount"))
    return out


def _kraken(coins):
    j = _json("Kraken", _get("https://api.kraken.com/0/public/Ticker",
                             {"pair": ",".join(KRAKEN[c][0] for c in sorted(coins))}))
    if j.get("error"):
        raise CryptoError("The price service (Kraken) said: %s" % str(j["error"][0])[:80])
    res = j.get("result") or {}
    out = {}
    for c in coins:
        t = res.get(KRAKEN[c][1]) or res.get(KRAKEN[c][0]) or {}
        last = t.get("c")
        out[c] = _num(last[0]) if isinstance(last, list) and last else None
    return out


def _bitstamp(coins):
    out = {}
    for c in coins:
        j = _json("Bitstamp", _get("https://www.bitstamp.net/api/v2/ticker/%susd/" % c))
        out[c] = _num(j.get("last"))
    return out


FETCH = {"coingecko": _coingecko, "coinbase": _coinbase, "kraken": _kraken, "bitstamp": _bitstamp}


def source():
    """The owner's chosen price source (one of SOURCES)."""
    s = db.get_setting("crypto_src", SOURCE)
    return s if s in SOURCES else SOURCE


def prices(coins, src=None):
    coins = sorted({c for c in coins if c in COINS})
    if not coins:
        return {}
    src = src if src in SOURCES else source()
    got = FETCH[src](coins)
    return {c: v for c, v in got.items() if v is not None}


def balance(it, lookup=None):
    """Balance of one crypto item: (coins, notes per entry, address type found for each key)."""
    lookup = lookup or addr_stats
    coin, total, per = it["coin"], 0.0, []
    kinds = dict((it.get("cbal") or {}).get("kinds") or {})
    if not it.get("addrs"):                      # a mistyped address is refused when saving
        raise CryptoError("No valid address saved. Open this wallet and paste the address again.")
    seen = set()
    for e in it["addrs"]:
        if coin in more.CLEAN and not is_xkey(e):
            acct = more.account(coin, e)
            if acct in seen:
                continue
            seen.add(acct)
        if is_xkey(e):
            b, used, k = scan_xkey(coin, e, kinds.get(e[-8:]), lookup)
            kinds[e[-8:]] = k
            per.append({"e": e[:8] + "…" + e[-6:], "b": round(b, 8), "n": used})
        else:
            b, _ = lookup(coin, e)
            if lookup is addr_stats:
                time.sleep(PAUSE)
            per.append({"e": e, "b": round(b, 8)})
        total += b
    return round(total, 8), per, kinds


def refresh(only=None, lookup=None, price_fn=None):
    """Fetch prices, then balances for every crypto item (or just `only`). A failure keeps the last
    good numbers and leaves a short message on the item."""
    items = [i for i in db.all_items() if i.get("kind") == "crypto" and (only is None or i["id"] == only)]
    db.set_setting("crypto_ts", time.time())
    if not items:
        return {"updated": 0, "failed": 0, "msg": ""}
    msg, px, src = "", {}, source()
    try:
        px = (price_fn or prices)({i["coin"] for i in items})
    except (CryptoError, OSError, ValueError) as e:
        msg = str(e) if isinstance(e, CryptoError) else "Could not reach the price service (%s)." % SOURCES[src]["name"]
    done = failed = 0
    for i in items:
        old = i.get("cbal") or {}
        new = dict(old)
        if i["coin"] in px:
            new.update(usd=px[i["coin"]], pts=time.time(), psrc=src)
        try:
            amt, per, kinds = balance(i, lookup)
            new.update(amt=amt, per=per, kinds=kinds, ts=time.time(), msg=msg)
            done += 1
        except (CryptoError, OSError, ValueError) as e:
            new["msg"] = str(e) if isinstance(e, CryptoError) else "Could not reach the %s lookup service." % COINS[i["coin"]]["name"]
            failed += 1
            print("crypto balance:", e, file=sys.stderr)
        db.update_item(i["id"], lambda it, n=new, a=i.get("addrs"): it.__setitem__("cbal", n) if it.get("addrs") == a else None)
    db.set_setting("crypto_ts", time.time())      # the next check counts from when this one finished
    return {"updated": done, "failed": failed, "msg": msg}


def every():
    """Seconds between automatic checks, as chosen by the owner (one of CHOICES)."""
    try:
        n = int(float(db.get_setting("crypto_sec", EVERY)))
    except (TypeError, ValueError):
        n = EVERY
    return n if n in CHOICES else EVERY


def last_ts():
    try:
        return float(db.get_setting("crypto_ts", 0) or 0)
    except (TypeError, ValueError):
        return 0.0


def due():
    return time.time() - last_ts() >= every()
