"""Metal price charts under the spot prices: a price line for gold, silver, platinum and palladium over a span the
owner picks (setting metal_range, same spans as the crypto market watch).

Two sources, owner's choice (Dec 2026):
- Day and Week come from the vault's own saved spot prices (spot_history, fetched prices only, never prices typed by
  hand), so the line ends exactly at the price on the cards. Saved prices are thinned to one an hour once a day old.
- Month and longer come from Yahoo Finance's free chart answer for the COMEX futures (GC=F, SI=F, PL=F, PA=F). These
  run a little above spot (checked Dec 2026: gold and silver about 0.3 percent, platinum about 1.7), so the page says
  "futures". Yahoo does not officially support this feed; a failed fetch keeps the last good line and says so.
If the vault has not saved enough prices yet to cover most of a Day or Week span, that span uses Yahoo too.
"""
import json, threading, time

from . import db, httpc

METALS = {   # key: (name, short, Yahoo symbol)
    "gold": ("Gold", "Au", "GC=F"),
    "silver": ("Silver", "Ag", "SI=F"),
    "platinum": ("Platinum", "Pt", "PL=F"),
    "palladium": ("Palladium", "Pd", "PA=F"),
}
# range key: (seconds shown, seconds a Yahoo answer is kept, Yahoo range, Yahoo interval, from saved prices)
RANGES = {
    "1d": (86400, 300, "5d", "5m", True),
    "7d": (7 * 86400, 900, "1mo", "60m", True),
    "30d": (30 * 86400, 1800, "1mo", "60m", False),
    "90d": (90 * 86400, 3600, "3mo", "1d", False),
    "1y": (365 * 86400, 3600, "1y", "1d", False),
    "5y": (1826 * 86400, 6 * 3600, "5y", "1wk", False),
}
RANGE = "7d"
COVER = 0.5          # saved prices are used when they reach back at least this share of the span
POINTS = 160

_cache = {}          # (metal, range) -> {"pts", "ts", "chk", "msg"}
_lock = threading.Lock()


class MetalsError(Exception):
    pass


def rng():
    r = db.get_setting("metal_range", RANGE)
    return r if r in RANGES else RANGE


def thin(pts, n=POINTS):
    if len(pts) <= n:
        return pts
    step = (len(pts) - 1) / (n - 1)
    return [pts[round(i * step)] for i in range(n)]


def saved(rng_, now=None):
    """{metal: [[t, price], ...]} from the vault's own fetched spot prices, or None when they do not cover enough of
    the span yet."""
    now = now or time.time()
    span = RANGES[rng_][0]
    with db.conn() as c:
        rows = c.execute("select ts, gold, silver, platinum, palladium from spot_history "
                         "where source != 'manual' and ts >= ? order by ts", (now - span,)).fetchall()
    if len(rows) < 2 or rows[-1]["ts"] - rows[0]["ts"] < span * COVER:
        return None
    out = {}
    for m in METALS:
        out[m] = thin([[r["ts"], round(r[m], 4)] for r in rows if isinstance(r[m], (int, float)) and r[m] > 0])
    return out


def _yahoo(metal, rng_, now):
    span, _, yr, yi, _ = RANGES[rng_]
    r = httpc.get("https://query1.finance.yahoo.com/v8/finance/chart/" + METALS[metal][2],
                  params={"range": yr, "interval": yi}, timeout=20, max_bytes=1_500_000)
    if r.status == 429:
        raise MetalsError("Yahoo Finance asked us to slow down. Showing the last prices found.")
    if r.status != 200:
        raise MetalsError("The chart service (Yahoo Finance) answered %s." % r.status)
    try:
        res = json.loads(r.body)["chart"]["result"][0]
        ts, close = res.get("timestamp") or [], res["indicators"]["quote"][0].get("close") or []
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        raise MetalsError("Unexpected answer from the chart service (Yahoo Finance).")
    pts = {}
    for t, p in zip(ts, close):
        if isinstance(t, (int, float)) and isinstance(p, (int, float)) and not isinstance(p, bool) and p > 0 and t > 0:
            pts[int(t)] = round(float(p), 4)
    pts = sorted(pts.items())
    if not pts:
        return []
    # the day line shows the latest 24 hours of trading, so on a weekend it is Friday's session, not a flat line
    end = pts[-1][0] if rng_ == "1d" else now
    return [[t, p] for t, p in pts if t >= end - span]


def series(metal, rng_, fetch=None, now=None):
    """One metal's futures line from Yahoo, cached per range: {"pts", "ts", "msg"}."""
    now = now or time.time()
    key = (metal, rng_)
    with _lock:
        hit = _cache.get(key)
        if hit and now - hit["chk"] < (60 if hit["msg"] else RANGES[rng_][1]):
            return {"pts": hit["pts"], "ts": hit["ts"], "msg": hit["msg"]}
        try:
            pts = (fetch or _yahoo)(metal, rng_, now)
            if len(pts) < 2:
                raise MetalsError("No price history from Yahoo Finance for %s." % METALS[metal][0])
            ent = {"pts": thin(pts), "ts": now, "chk": now, "msg": ""}
        except (MetalsError, OSError, ValueError, httpc.TooLarge) as e:
            msg = str(e) if isinstance(e, MetalsError) else "Could not reach Yahoo Finance."
            ent = {"pts": hit["pts"] if hit else [], "ts": hit["ts"] if hit else 0, "chk": now, "msg": msg}
        _cache[key] = ent
        return {"pts": ent["pts"], "ts": ent["ts"], "msg": ent["msg"]}


def market(fetch=None, now=None):
    now = now or time.time()
    r = rng()
    own = saved(r, now) if RANGES[r][4] else None
    metals = []
    for m, (name, short, _) in METALS.items():
        if own is not None and len(own[m]) >= 2:
            pts = own[m]
            metals.append({"metal": m, "name": name, "sym": short, "src": "vault", "pts": pts, "ts": pts[-1][0], "msg": ""})
        else:
            metals.append({"metal": m, "name": name, "sym": short, "src": "yahoo", **series(m, r, fetch, now)})
    fut = any(x["src"] == "yahoo" for x in metals)
    if not fut:
        note = "From the spot prices this vault saved, the same ones on the cards above."
    elif RANGES[r][4]:
        note = ("The vault has not saved enough spot prices for this span yet, so this line is COMEX futures from "
                "Yahoo Finance, which run a little above spot.")
    else:
        note = "Month and longer are COMEX futures prices from Yahoo Finance, which run a little above spot."
    return {"range": r, "metals": metals, "note": note}
