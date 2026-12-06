"""Crypto market watch: price over time for up to three coins the owner picks, from the same price
source picked for crypto wallets (setting crypto_src: CoinGecko, Coinbase, Kraken or Bitstamp).
All four are free and need no key. Answers are cached here so opening the page, polling from several
devices or flipping between time ranges does not run into the free services' rate limits
(CoinGecko's keyless limit is only a handful of calls a minute). A failed fetch keeps the last good
line and says so.
"""
import json, threading, time

from . import crypto, db, httpc

# Coins offered in the market watch. Every one was checked live on all four sources (Dec 2026).
# key: (name, symbol, CoinGecko id, Coinbase product, Kraken pair, Bitstamp pair)
COINS = {
    "btc": ("Bitcoin", "BTC", "bitcoin", "BTC-USD", "XBTUSD", "btcusd"),
    "eth": ("Ethereum", "ETH", "ethereum", "ETH-USD", "ETHUSD", "ethusd"),
    "ltc": ("Litecoin", "LTC", "litecoin", "LTC-USD", "LTCUSD", "ltcusd"),
    "sol": ("Solana", "SOL", "solana", "SOL-USD", "SOLUSD", "solusd"),
    "xrp": ("XRP", "XRP", "ripple", "XRP-USD", "XRPUSD", "xrpusd"),
    "doge": ("Dogecoin", "DOGE", "dogecoin", "DOGE-USD", "XDGUSD", "dogeusd"),
    "ada": ("Cardano", "ADA", "cardano", "ADA-USD", "ADAUSD", "adausd"),
    "avax": ("Avalanche", "AVAX", "avalanche-2", "AVAX-USD", "AVAXUSD", "avaxusd"),
    "link": ("Chainlink", "LINK", "chainlink", "LINK-USD", "LINKUSD", "linkusd"),
    "dot": ("Polkadot", "DOT", "polkadot", "DOT-USD", "DOTUSD", "dotusd"),
    "bch": ("Bitcoin Cash", "BCH", "bitcoin-cash", "BCH-USD", "BCHUSD", "bchusd"),
    "xlm": ("Stellar", "XLM", "stellar", "XLM-USD", "XLMUSD", "xlmusd"),
}
WATCH = ["btc", "eth", "ltc"]          # shown until the owner picks (setting crypto_watch, up to MAX)
MAX = 3
# range key: (seconds shown, seconds an answer is kept, CoinGecko days, Coinbase / Bitstamp step in seconds, Kraken minutes)
RANGES = {
    "1d": (86400, 120, 1, 300, 5),
    "7d": (7 * 86400, 600, 7, 3600, 60),
    "30d": (30 * 86400, 1800, 30, 21600, 240),
    "90d": (90 * 86400, 3600, 90, 86400, 1440),
    "1y": (365 * 86400, 3600, 365, 86400, 1440),
    "5y": (1826 * 86400, 6 * 3600, 1826, 86400, 10080),   # Coinbase daily in 7 answers, Kraken weekly
}
RANGE = "7d"
# CoinGecko's keyless tier only answers up to 365 days back (error 10012, checked Dec 2026), so for longer spans
# the line comes from Kraken's weekly candles and the page says so.
GECKO_MAX_DAYS = 365
BITSTAMP_STEPS = (60, 180, 300, 900, 1800, 3600, 7200, 14400, 21600, 43200, 86400, 259200)
POINTS = 160                           # the line is thinned to about this many points

_cache = {}                            # (src, coin, range) -> {"pts": [...], "ts": when fetched}
_lock = threading.Lock()


def _get(url, params=None, name=""):
    r = httpc.get(url, params=params, timeout=20, max_bytes=1_500_000)
    if r.status == 429:
        raise crypto.CryptoError("%s asked us to slow down. Showing the last prices found." % name)
    if r.status != 200:
        raise crypto.CryptoError("The price service (%s) answered %s." % (name, r.status))
    try:
        return json.loads(r.body)
    except ValueError:
        raise crypto.CryptoError("Unexpected answer from the price service (%s)." % name)


def _pairs(rows):
    """[(seconds, price)] with junk dropped, oldest first, one point per time."""
    out = {}
    for t, p in rows:
        try:
            t, p = int(float(t)), crypto._num(p)
        except (TypeError, ValueError):
            continue
        if p is not None and t > 0:
            out[t] = p
    return sorted(out.items())


def _coingecko(coin, rng, now):
    if RANGES[rng][2] > GECKO_MAX_DAYS:
        return _kraken(coin, rng, now)
    j = _get("https://api.coingecko.com/api/v3/coins/%s/market_chart" % COINS[coin][2],
             {"vs_currency": "usd", "days": RANGES[rng][2]}, "CoinGecko")
    rows = j.get("prices") if isinstance(j, dict) else None
    return _pairs((r[0] / 1000, r[1]) for r in rows or [] if isinstance(r, list) and len(r) >= 2 and isinstance(r[0], (int, float)))


def _coinbase(coin, rng, now):
    span, step = RANGES[rng][0], RANGES[rng][3]
    rows, end = [], now
    while end > now - span:                          # at most 300 candles an answer, so a year takes two
        start = max(now - span, end - step * 299)
        j = _get("https://api.exchange.coinbase.com/products/%s/candles" % COINS[coin][3],
                 {"granularity": step, "start": int(start), "end": int(end)}, "Coinbase")
        if not isinstance(j, list):
            raise crypto.CryptoError("Unexpected answer from the price service (Coinbase).")
        rows += [(r[0], r[4]) for r in j if isinstance(r, list) and len(r) >= 5]   # time, low, high, open, close
        end = start
        if start <= now - span:
            break
        time.sleep(0.2)
    return _pairs(rows)


def _kraken(coin, rng, now):
    span, mins = RANGES[rng][0], RANGES[rng][4]
    j = _get("https://api.kraken.com/0/public/OHLC", {"pair": COINS[coin][4], "interval": mins,
                                                       "since": int(now - span - mins * 60)}, "Kraken")
    if j.get("error"):
        raise crypto.CryptoError("The price service (Kraken) said: %s" % str(j["error"][0])[:80])
    res = j.get("result") or {}
    rows = next((v for k, v in res.items() if k != "last" and isinstance(v, list)), [])
    return _pairs((r[0], r[4]) for r in rows if isinstance(r, list) and len(r) >= 5)   # time, open, high, low, close


def _bitstamp(coin, rng, now):
    span = RANGES[rng][0]                            # at most 1000 candles an answer: widen the step to fit
    step = next((s for s in BITSTAMP_STEPS if s >= RANGES[rng][3] and span // s < 1000), BITSTAMP_STEPS[-1])
    j = _get("https://www.bitstamp.net/api/v2/ohlc/%s/" % COINS[coin][5],
             {"step": step, "limit": min(1000, span // step + 1)}, "Bitstamp")
    rows = ((j.get("data") or {}).get("ohlc") if isinstance(j, dict) else None) or []
    return _pairs((r.get("timestamp"), r.get("close")) for r in rows if isinstance(r, dict))


FETCH = {"coingecko": _coingecko, "coinbase": _coinbase, "kraken": _kraken, "bitstamp": _bitstamp}


def thin(pts, n=POINTS):
    """Keep about n evenly spread points, always the first and the last."""
    if len(pts) <= n:
        return pts
    step = (len(pts) - 1) / (n - 1)
    return [pts[round(i * step)] for i in range(n)]


def watch():
    """The coins the owner picked (up to MAX, in their order)."""
    w = db.get_json("crypto_watch", None)
    if not isinstance(w, list):
        return list(WATCH)
    return clean_watch(w)


def clean_watch(w):
    out = []
    for c in w:
        if isinstance(c, str) and c in COINS and c not in out:
            out.append(c)
    return out[:MAX]


def rng():
    r = db.get_setting("crypto_range", RANGE)
    return r if r in RANGES else RANGE


def series(coin, rng_, src=None, fetch=None, now=None):
    """One coin's line for one range: {"pts": [[t, price], ...], "ts", "msg"}. Cached per source and range."""
    src = src if src in crypto.SOURCES else crypto.source()
    now = now or time.time()
    key = (src, coin, rng_)
    keep = RANGES[rng_][1]
    with _lock:
        hit = _cache.get(key)
        # a good answer is kept for the range's time; after a failure, try again a minute later
        if hit and now - hit["chk"] < (60 if hit["msg"] else keep):
            return {"pts": hit["pts"], "ts": hit["ts"], "msg": hit["msg"]}
        try:
            pts = (fetch or FETCH[src])(coin, rng_, now)
            pts = [[t, round(p, 8)] for t, p in pts if t >= now - RANGES[rng_][0] - RANGES[rng_][3]]
            if len(pts) < 2:
                raise crypto.CryptoError("No price history from %s for %s." % (crypto.SOURCES[src]["name"], COINS[coin][0]))
            ent = {"pts": thin(pts), "ts": now, "chk": now, "msg": ""}
        except (crypto.CryptoError, OSError, ValueError, httpc.TooLarge) as e:
            msg = str(e) if isinstance(e, crypto.CryptoError) else "Could not reach %s." % crypto.SOURCES[src]["name"]
            ent = {"pts": hit["pts"] if hit else [], "ts": hit["ts"] if hit else 0, "chk": now, "msg": msg}   # keep the last good line
        _cache[key] = ent
        if len(_cache) > 300:
            for k in sorted(_cache, key=lambda k: _cache[k]["chk"])[:100]:
                _cache.pop(k, None)
        return {"pts": ent["pts"], "ts": ent["ts"], "msg": ent["msg"]}


def market(fetch=None, now=None):
    src, r = crypto.source(), rng()
    coins = []
    for i, c in enumerate(watch()):
        if i and src == "coingecko" and fetch is None and (src, c, r) not in _cache:
            time.sleep(1.0)                             # CoinGecko's keyless limit is tight
        s = series(c, r, src, fetch, now)
        coins.append({"coin": c, "name": COINS[c][0], "sym": COINS[c][1], **s})
    note = ""
    if src == "coingecko" and RANGES[r][2] > GECKO_MAX_DAYS:
        note = "CoinGecko's free prices only go back a year, so this longer line comes from Kraken."
    return {"src": src, "src_name": crypto.SOURCES[src]["name"], "range": r, "coins": coins, "note": note}
