"""Coins beyond Bitcoin and Litecoin: is an address valid, and how much does it hold?

Every check reads public data from a free service that needs no key. Addresses are verified with the
coin's own checksum, so a mistyped one is refused instead of quietly showing someone else's balance
(Solana addresses carry no checksum, so only their length can be checked).
Each lookup returns (balance in coins, ever used) and raises ValueError/KeyError/TypeError on an
answer it does not understand; crypto.addr_stats turns that into a message for the owner.
"""
import base64, hashlib, json, re, threading, time

from . import httpc

TOKENS = {   # ERC-20 contracts on Ethereum: (address, decimals)
    "link": ("0x514910771AF9Ca656af840dff83E8264EcF986CA", 18),
    "usdt": ("0xdAC17F958D2ee523a2206206994597C13D831ec7", 6),
    "usdc": ("0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48", 6),
}
ETH = ("https://ethereum-rpc.publicnode.com", "https://eth.drpc.org")
AVAX = ("https://api.avax.network/ext/bc/C/rpc", "https://avalanche-c-chain-rpc.publicnode.com")
SOL = ("https://solana-rpc.publicnode.com", "https://api.mainnet-beta.solana.com")
DOT = ("https://polkadot-asset-hub-rpc.polkadot.io",)      # DOT balances live on Asset Hub, not the relay chain
XRP = ("https://xrplcluster.com/",)
KOIOS = "https://api.koios.rest/api/v1/"
# storage prefix of System.Account: twox128("System") + twox128("Account")
DOT_ACCOUNT = "0x26aa394eea5630e07c48ae0c9558cef7b99d880ec681799c0cf30e8886371da9"
B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
XRP58 = "rpshnaf39wBUDNEGHJKLM4PQRST7VWXYZ2bcdeCg65jkm8oFqi1tuvAxyz"
B32 = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"


class ServiceError(Exception):
    """The lookup service refused; .status is its answer (429 = too busy)."""
    def __init__(self, status):
        super().__init__("status %s" % status)
        self.status = status


# ------------------------------------------------------------------ encodings and checksums
def b58decode(s):
    n = 0
    for ch in s:
        n = n * 58 + B58.index(ch)
    return b"\0" * (len(s) - len(s.lstrip("1"))) + n.to_bytes((n.bit_length() + 7) // 8, "big")


def b58check(s):
    raw = b58decode(s)
    if len(raw) < 5 or hashlib.sha256(hashlib.sha256(raw[:-4]).digest()).digest()[:4] != raw[-4:]:
        raise ValueError("bad checksum")
    return raw[:-4]


def _bech32_polymod(values):
    chk = 1
    for v in values:
        top = chk >> 25
        chk = (chk & 0x1ffffff) << 5 ^ v
        for i, g in enumerate((0x3b6a57b2, 0x26508e6d, 0x1ea119fa, 0x3d4233dd, 0x2a1462b3)):
            chk ^= g if (top >> i) & 1 else 0
    return chk


def _expand(hrp):
    return [ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp]


def bech32_decode(s):
    """(prefix, bytes) of a plain bech32 string of any length, as Cardano uses."""
    hrp, _, rest = s.rpartition("1")
    d = [B32.index(c) for c in rest]
    if not hrp or len(d) < 7 or _bech32_polymod(_expand(hrp) + d) != 1:
        raise ValueError("bad checksum")
    n = 0
    for v in d[:-6]:
        n = n << 5 | v
    bits = 5 * (len(d) - 6)
    return hrp, (n >> bits % 8).to_bytes(bits // 8, "big")


def bech32_encode(hrp, b):
    pad = -len(b) * 8 % 5
    n, count = int.from_bytes(b, "big") << pad, (len(b) * 8 + pad) // 5
    d = [n >> 5 * (count - 1 - i) & 31 for i in range(count)]
    pm = _bech32_polymod(_expand(hrp) + d + [0] * 6) ^ 1
    return hrp + "1" + "".join(B32[v] for v in d + [pm >> 5 * (5 - i) & 31 for i in range(6)])


def cashaddr_ok(s):
    """Bitcoin Cash address without its bitcoincash: prefix."""
    c = 1
    for v in [ord(x) & 31 for x in "bitcoincash"] + [0] + [B32.index(x) for x in s]:
        top = c >> 35
        c = (c & 0x07ffffffff) << 5 ^ v
        for i, g in enumerate((0x98f2bc8e61, 0x79b76d99e2, 0xf33e5fb3c4, 0xae2eabe2a8, 0x1e4f43e470)):
            c ^= g if (top >> i) & 1 else 0
    return c == 1


def keccak256(msg):
    """Ethereum's hash (Keccak before the SHA-3 padding change, so hashlib does not have it)."""
    M = (1 << 64) - 1

    def rol(x, n):
        n %= 64
        return (x << n | x >> (64 - n)) & M
    pad = 136 - len(msg) % 136
    msg += b"\x81" if pad == 1 else b"\x01" + b"\0" * (pad - 2) + b"\x80"
    A = [[0] * 5 for _ in range(5)]
    for o in range(0, len(msg), 136):
        for i in range(17):
            A[i % 5][i // 5] ^= int.from_bytes(msg[o + 8 * i:o + 8 * i + 8], "little")
        R = 1
        for _ in range(24):
            C = [A[x][0] ^ A[x][1] ^ A[x][2] ^ A[x][3] ^ A[x][4] for x in range(5)]
            D = [C[x - 1] ^ rol(C[(x + 1) % 5], 1) for x in range(5)]
            A = [[A[x][y] ^ D[x] for y in range(5)] for x in range(5)]
            x, y, cur = 1, 0, A[1][0]
            for t in range(24):
                x, y = y, (2 * x + 3 * y) % 5
                cur, A[x][y] = A[x][y], rol(cur, (t + 1) * (t + 2) // 2)
            A = [[A[x][y] ^ (~A[(x + 1) % 5][y] & A[(x + 2) % 5][y] & M) for y in range(5)] for x in range(5)]
            for j in range(7):
                R = (R << 1 ^ (R >> 7) * 0x71) % 256
                if R & 2:
                    A[0][0] ^= 1 << ((1 << j) - 1)
    return b"".join(A[i][0].to_bytes(8, "little") for i in range(4))


def _crc16(b):
    c = 0
    for x in b:
        c ^= x << 8
        for _ in range(8):
            c = (c << 1 ^ (0x1021 if c & 0x8000 else 0)) & 0xffff
    return c


# ------------------------------------------------------------------ is this a valid address?
def _evm(s):
    if not re.fullmatch(r"0x[0-9a-fA-F]{40}", s):
        return ""
    h = s[2:]
    if h not in (h.lower(), h.upper()):                    # mixed case carries a checksum (EIP-55)
        k = keccak256(h.lower().encode()).hex()
        if any(c != (c.upper() if int(k[i], 16) > 7 else c.lower()) for i, c in enumerate(h)):
            return ""
    return s


def _doge(s):
    return s if len(b58check(s)) == 21 and b58check(s)[0] in (0x1e, 0x16) else ""


def _bch(s):
    if re.match(r"(?i)(bitcoincash:)?[qp][0-9a-z]{41}$", s):
        s = s.lower().split(":")[-1]
        return s if cashaddr_ok(s) else ""
    raw = b58check(s)                                       # the old style still works
    return s if len(raw) == 21 and raw[0] in (0, 5) else ""


def _sol(s):
    return s if len(b58decode(s)) == 32 else ""


def _xrp(s):
    raw = b58check("".join(B58[XRP58.index(c)] for c in s))
    return s if len(raw) == 21 and raw[0] == 0 else ""


def _xlm(s):
    if not re.fullmatch(r"G[A-Z2-7]{55}", s):
        return ""
    raw = base64.b32decode(s)
    return s if _crc16(raw[:33]) == int.from_bytes(raw[33:], "little") else ""


def _ada(s):
    s = s.lower()
    hrp, raw = bech32_decode(s)
    if hrp == "stake":
        return s if len(raw) == 29 and raw[0] >> 4 in (14, 15) and raw[0] & 15 == 1 else ""
    return s if hrp == "addr" and len(raw) in (29, 57) and raw[0] >> 4 < 8 and raw[0] & 15 == 1 else ""


def _dot_key(s):
    raw = b58decode(s)
    if len(raw) != 35 or raw[0] not in (0, 42) or hashlib.blake2b(b"SS58PRE" + raw[:33]).digest()[:2] != raw[33:]:
        raise ValueError("bad checksum")
    return raw[1:33]


def _dot(s):
    return s if _dot_key(s) else ""


CLEAN = {"eth": _evm, "avax": _evm, "link": _evm, "usdt": _evm, "usdc": _evm, "doge": _doge, "bch": _bch,
         "sol": _sol, "xrp": _xrp, "xlm": _xlm, "ada": _ada, "dot": _dot}


def clean(coin, s):
    if len(s) > 130:
        return ""
    try:
        return CLEAN[coin](s)
    except ValueError:
        return ""


def account(coin, s):
    """What an entry really stands for, so two addresses of one Cardano wallet are not counted twice."""
    if coin == "ada" and s.startswith("addr"):
        raw = bech32_decode(s)[1]
        if raw[0] >> 4 in (0, 1):                          # carries the wallet's own staking key
            return bech32_encode("stake", b"\xe1" + raw[29:])
        if raw[0] >> 4 in (2, 3):
            return bech32_encode("stake", b"\xf1" + raw[29:])
    return s.lower() if s.startswith("0x") else s


# ------------------------------------------------------------------ balances
def _json(r):
    if r.status != 200:
        raise ServiceError(r.status)
    return json.loads(r.body)


def _post(urls, data):
    """The first service that answers; the others are spares."""
    for i, u in enumerate(urls):
        try:
            j = _json(httpc.post_json(u, data, timeout=20, max_bytes=200_000))
            if j.get("error"):
                raise ValueError("lookup service error: %s" % str(j["error"])[:120])
            return j["result"]
        except (ServiceError, OSError, ValueError, KeyError):
            if i == len(urls) - 1:
                raise


def _rpc(urls, method, params):
    return _post(urls, {"jsonrpc": "2.0", "id": 1, "method": method, "params": params})


def _get(url):
    return _json(httpc.get(url, timeout=20, max_bytes=500_000))


# Dogecoin's free services are tight (Dec 2026: Blockbook about one call a minute, BlockCypher 100 an hour),
# so answers are kept for a few minutes and Blockbook calls are spaced out, whatever pace the owner picked.
DOGE_KEEP, DOGE_GAP = 300, 65
_doge_seen, _doge_lock, _doge_last = {}, threading.Lock(), [0.0]


def _doge_kept(key, fetch):
    with _doge_lock:
        hit = _doge_seen.get(key)
        if hit and time.time() - hit[0] < DOGE_KEEP:
            return hit[1]
        got = fetch()
        _doge_seen[key] = (time.time(), got)
        return got


def _blockbook(path):
    time.sleep(max(0.0, min(DOGE_GAP, _doge_last[0] + DOGE_GAP - time.time())))
    try:
        return _get("https://doge-blockbook.twnodes.com/api/v2/%s?details=basic" % path)
    finally:
        _doge_last[0] = time.time()


def doge_account(key):
    """(balance, used addresses) of a whole Dogecoin account in one call: the service refuses the 40 or
    more quick lookups an address by address walk needs, so it gets the account's public key itself."""
    def fetch():
        j = _blockbook("xpub/" + key)
        return int(j["balance"]) / 1e8, int(j.get("usedTokens") or 0)
    return _doge_kept(key, fetch)


def _doge_address(a):
    try:
        j = _get("https://api.blockcypher.com/v1/doge/main/addrs/%s/balance" % a)
        return int(j["balance"]) / 1e8, int(j["n_tx"]) > 0
    except (ServiceError, OSError, ValueError, KeyError):
        j = _blockbook("address/" + a)
        return int(j["balance"]) / 1e8, int(j["txs"]) > 0


def stats(coin, a):
    if coin in ("eth", "avax"):
        n = int(_rpc(ETH if coin == "eth" else AVAX, "eth_getBalance", [a, "latest"]), 16) / 1e18
    elif coin in TOKENS:
        contract, dec = TOKENS[coin]
        n = int(_rpc(ETH, "eth_call", [{"to": contract, "data": "0x70a08231" + "0" * 24 + a[2:].lower()}, "latest"]), 16) / 10 ** dec
    elif coin == "sol":
        n = int(_rpc(SOL, "getBalance", [a])["value"]) / 1e9
    elif coin == "xrp":
        r = _post(XRP, {"method": "account_info", "params": [{"account": a, "ledger_index": "validated"}]})
        if r.get("error") == "actNotFound":
            return 0.0, False
        n = int(r["account_data"]["Balance"]) / 1e6
    elif coin == "xlm":
        try:
            j = _get("https://horizon.stellar.org/accounts/" + a)
        except ServiceError as e:
            if e.status == 404:                            # not opened yet
                return 0.0, False
            raise
        n = float(next(b["balance"] for b in j["balances"] if b["asset_type"] == "native"))
    elif coin == "dot":
        k = _dot_key(a)
        r = _rpc(DOT, "state_getStorage", [DOT_ACCOUNT + hashlib.blake2b(k, digest_size=16).hexdigest() + k.hex()])
        if r is None:
            return 0.0, False
        b = bytes.fromhex(r[2:])                           # four 32-bit counters, then free and reserved
        if len(b) < 48:
            raise ValueError("short account record")
        n = (int.from_bytes(b[16:32], "little") + int.from_bytes(b[32:48], "little")) / 1e10
    elif coin == "ada":
        st = account(coin, a)
        if st.startswith("stake"):                         # the whole wallet, staking rewards included
            r = _json(httpc.post_json(KOIOS + "account_info", {"_stake_addresses": [st]}))
            if r:
                return int(r[0]["total_balance"]) / 1e6, True
        if a.startswith("stake"):
            return 0.0, False
        r = _json(httpc.post_json(KOIOS + "address_info", {"_addresses": [a]}, max_bytes=5_000_000))
        return (int(r[0]["balance"]) / 1e6, True) if r else (0.0, False)
    elif coin == "bch":
        j = _get("https://api.haskoin.com/bch/address/%s/balance" % (a if a[0] in "13" else "bitcoincash:" + a))
        return int(j["confirmed"]) / 1e8, int(j["txs"]) > 0
    elif coin == "doge":
        return _doge_kept(a, lambda: _doge_address(a))
    else:
        raise ValueError("unknown coin")
    return n, n > 0
