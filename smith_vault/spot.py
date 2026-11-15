"""Spot prices from the source you choose.

Built-in sources: MetalCharts (the default), MetalpriceAPI, GoldAPI, a custom
JSON feed you describe, or prices you type in by hand. The server fetches on a
schedule, keeps its own monthly call counter per source so it stops before your
plan's limit, and falls back to the last good prices (or your typed values).
API keys come from the environment (.env) or are saved from the settings screen;
they are never returned by any endpoint.
"""
import ipaddress, json, os, re, socket, time
from urllib.parse import quote, urlparse

import threading

from . import httpc
from .db import conn, get_setting, set_setting

METALS = {"gold": "XAU", "silver": "XAG", "platinum": "XPT", "palladium": "XPD"}
DEFAULTS = {"gold": 4000.0, "silver": 48.0, "platinum": 1600.0, "palladium": 1400.0}
INTERVAL_MIN = int(os.environ.get("SPOT_INTERVAL_MINUTES", "240"))
MIN_MANUAL_GAP_MIN = int(os.environ.get("SPOT_MIN_GAP_MINUTES", "60"))
ATTEMPT_GAP_SEC = 300
LIVE_SEC = 30                       # the free source (no key, no limit) refreshes this often
LIVE_IDS = ("goldapicom",)


def is_live(pid=None):
    return (pid or provider_id()) in LIVE_IDS


LIVE_MIN_SEC, LIVE_MAX_SEC = 30, 86400


def live_sec():
    """How often the free source refreshes, chosen by the owner. 30 seconds at the fastest."""
    try:
        n = int(float(get_setting("spot_live_sec", LIVE_SEC)))
    except (TypeError, ValueError):
        n = LIVE_SEC
    return min(LIVE_MAX_SEC, max(LIVE_MIN_SEC, n))


def interval_sec(pid=None):
    return live_sec() if is_live(pid) else INTERVAL_MIN * 60
MAX_BODY = 1_000_000
GRAM_PER_TOZ = 31.1034768
PRICE_KEYS = ("price", "value", "last", "spot", "usd", "ask", "bid")
ALLOW_PRIVATE = os.environ.get("SPOT_ALLOW_PRIVATE") == "1"

# cap = default monthly call budget (set it to your plan's limit on the settings
# screen); calls = HTTP calls one refresh uses.
PROVIDERS = {
    "metalcharts": {"name": "MetalCharts", "site": "https://metalcharts.org", "env": "METALCHARTS_API_KEY",
                    "cap": int(os.environ.get("SPOT_MONTHLY_CAP", "180")), "calls": 1,
                    "note": "Free plan: 200 calls a month. A visible credit link is required."},
    "metalpriceapi": {"name": "MetalpriceAPI", "site": "https://metalpriceapi.com", "env": "METALPRICEAPI_API_KEY",
                      "cap": 90, "calls": 1,
                      "note": "One call fetches all four metals. Set the budget to your plan's monthly limit."},
    "goldapicom": {"name": "gold-api.com", "site": "https://gold-api.com", "env": None, "cap": 5000, "calls": 4, "nokey": True,
                   "note": "Free. No key or account, and no monthly limit. You choose how often prices refresh, as often as every 30 seconds."},
    "goldapi": {"name": "GoldAPI.io", "site": "https://www.goldapi.io", "env": "GOLDAPI_API_KEY",
                "cap": 96, "calls": 4,
                "note": "Uses four calls per refresh, one per metal. Set the budget to your plan's monthly limit."},
    "custom": {"name": "Custom source", "site": None, "env": None, "cap": 90, "calls": 1,
               "note": "Any JSON price feed you have access to. You say where each metal's price sits in the response."},
    "manual": {"name": "Entered by hand", "site": None, "env": None, "cap": 0, "calls": 0,
               "note": "Nothing is fetched. You type the prices in."},
}
MC_URL = os.environ.get("SPOT_URL", "https://api.metalcharts.org/v1/prices")


class SpotError(Exception):
    pass


# ---------------------------------------------------------------- settings
def provider_id():
    p = get_setting("spot_provider", "metalcharts")
    return p if p in PROVIDERS else "metalcharts"


def get_key(pid):
    env = PROVIDERS[pid].get("env")
    return (os.environ.get(env) if env else None) or get_setting("spot_key_" + pid, "") or ""


def cap(pid):
    try:
        return max(0, int(get_setting("spot_cap_" + pid, PROVIDERS[pid]["cap"])))
    except (TypeError, ValueError):
        return PROVIDERS[pid]["cap"]


def custom():
    try:
        c = json.loads(get_setting("spot_custom", "{}"))
    except ValueError:
        c = {}
    c = c if isinstance(c, dict) else {}
    paths = c.get("paths") if isinstance(c.get("paths"), dict) else {}
    return {"url": c.get("url", ""), "header": c.get("header", ""), "header_value": c.get("header_value", ""),
            "paths": {m: paths.get(m, "") for m in METALS}, "unit": c.get("unit", "toz"),
            "invert": bool(c.get("invert"))}


def configured(pid=None):
    pid = pid or provider_id()
    if pid == "manual":
        return False
    if PROVIDERS[pid].get("nokey"):
        return True
    if pid == "custom":
        c = custom()
        needs_key = "{key}" in (c["url"] + c["header_value"])
        return bool(c["url"]) and all(c["paths"].values()) and (bool(get_key("custom")) or not needs_key)
    return bool(get_key(pid))


def _month_key(pid):
    return f"spot_calls_{pid}_" + time.strftime("%Y%m", time.gmtime())


def calls_used(pid=None):
    return int(get_setting(_month_key(pid or provider_id()), 0))


def _bump(pid):
    set_setting(_month_key(pid), calls_used(pid) + 1)


def configure(pid, key=None, monthly_cap=None, custom_cfg=None, live=None):
    """Choose the source and save its settings. A key of None leaves the saved key alone;
    an empty string clears it."""
    if pid not in PROVIDERS:
        raise ValueError("Unknown spot price source.")
    if key is not None:
        key = str(key).strip()
        if pid == "manual" or PROVIDERS[pid].get("nokey"):
            raise ValueError("This source does not use a key.")
        if len(key) > 300 or re.search(r"[\r\n\x00]", key):
            raise ValueError("That key does not look valid.")
        set_setting("spot_key_" + pid, key)
    if monthly_cap is not None:
        n = int(monthly_cap)
        if not 0 <= n <= 100000:
            raise ValueError("The monthly budget must be between 0 and 100000.")
        set_setting("spot_cap_" + pid, n)
    if live is not None:
        if not is_live(pid):
            raise ValueError("Only the free source has a refresh time to choose.")
        try:
            n = int(live)
        except (TypeError, ValueError):
            raise ValueError("Choose how often prices refresh.")
        if not LIVE_MIN_SEC <= n <= LIVE_MAX_SEC:
            raise ValueError("Prices can refresh every 30 seconds at the fastest, and at least once a day.")
        set_setting("spot_live_sec", n)
    if custom_cfg is not None:
        if pid != "custom":
            raise ValueError("Custom settings only apply to the custom source.")
        set_setting("spot_custom", json.dumps(_clean_custom(custom_cfg)))
    set_setting("spot_provider", pid)
    set_setting("spot_last_attempt", 0)   # let the new source fetch right away
    return providers_info()


_PATH = re.compile(r"^[\w\-. \[\]]{1,100}$")
_HEADER = re.compile(r"^[A-Za-z0-9\-]{1,40}$")


def _clean_custom(c):
    if not isinstance(c, dict):
        raise ValueError("Custom settings are missing.")
    url = str(c.get("url", "")).strip()
    if url:
        u = urlparse(url.replace("{key}", "KEY"))
        if len(url) > 500 or u.scheme != "https" or not u.hostname or u.username or u.password:
            raise ValueError("The web address must start with https:// and cannot contain a username or password.")
    header = str(c.get("header", "")).strip()
    hval = str(c.get("header_value", "")).strip()
    if header and not _HEADER.match(header):
        raise ValueError("The header name can only use letters, numbers, and dashes.")
    if len(hval) > 300 or re.search(r"[\r\n\x00]", hval):
        raise ValueError("The header value does not look valid.")
    src = c.get("paths") if isinstance(c.get("paths"), dict) else {}
    paths = {}
    for m in METALS:
        v = str(src.get(m, "")).strip()
        if v and not _PATH.match(v):
            raise ValueError(f"The path for {m} has characters that are not allowed.")
        paths[m] = v
    unit = c.get("unit", "toz")
    if unit not in ("toz", "gram", "kg"):
        raise ValueError("Unit must be toz, gram, or kg.")
    return {"url": url, "header": header, "header_value": hval, "paths": paths, "unit": unit,
            "invert": bool(c.get("invert"))}


def providers_info():
    """Everything the settings screen needs. Keys are reported as saved or not, never returned."""
    cur = provider_id()
    out = []
    for pid, p in PROVIDERS.items():
        out.append({"id": pid, "name": p["name"], "site": p["site"], "note": p["note"],
                    "needs_key": pid != "manual" and not p.get("nokey"),
                    "key_saved": bool(get_key(pid)) if pid != "manual" and not p.get("nokey") else False,
                    "key_from_env": bool(p.get("env") and os.environ.get(p["env"])),
                    "configured": configured(pid), "selected": pid == cur, "live": is_live(pid),
                    "budget": {"used": calls_used(pid), "cap": cap(pid), "default_cap": p["cap"],
                               "calls_per_refresh": p["calls"]}})
    return {"selected": cur, "providers": out, "custom": custom(), "live_sec": live_sec()}


# ---------------------------------------------------------------- parsing
def _num(v):
    """Accept a plain number or a small object that holds one."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v.replace(",", ""))
        except ValueError:
            return None
    if isinstance(v, dict):
        for k in PRICE_KEYS:
            if k in v and _num(v[k]) is not None:
                return _num(v[k])
    return None


def parse(body):
    """MetalCharts: USD per troy ounce for each metal."""
    data = body.get("data", body) if isinstance(body, dict) else {}
    out = {}
    for metal, code in METALS.items():
        n = _num(data.get(code))
        if n is None or n <= 0:
            raise SpotError(f"Provider response has no usable price for {metal}.")
        out[metal] = round(n, 2)
    return out


def parse_metalpriceapi(body):
    """Rates are units of metal per 1 USD; USDXAU style keys are USD per unit when present."""
    if not isinstance(body, dict) or body.get("success") is False:
        info = ""
        err = body.get("error") if isinstance(body, dict) else None
        if isinstance(err, dict) and isinstance(err.get("info"), str):
            info = " " + err["info"][:150]
        raise SpotError("MetalpriceAPI did not return prices." + info)
    rates = body.get("rates") if isinstance(body.get("rates"), dict) else {}
    out = {}
    for metal, code in METALS.items():
        v = _num(rates.get("USD" + code))
        if v is None or v <= 0:
            per_usd = _num(rates.get(code))
            v = 1 / per_usd if per_usd and per_usd > 0 else None
        if v is None or v <= 0:
            raise SpotError(f"MetalpriceAPI response has no usable price for {metal}.")
        out[metal] = round(v, 2)
    return out


def _dig(obj, path):
    """Follow a path like data.rates.XAU or items[0].price."""
    for part in re.findall(r"[^.\[\]]+", path):
        if isinstance(obj, list):
            try:
                obj = obj[int(part)]
            except (ValueError, IndexError):
                return None
        elif isinstance(obj, dict):
            if part not in obj:
                return None
            obj = obj[part]
        else:
            return None
    return obj


def parse_custom(body, cfg):
    """Turn a custom feed into USD per troy ounce. 'invert' means the feed gives units of
    metal per dollar; 'unit' says whether the price is per ounce, gram, or kilogram."""
    factor = {"toz": 1.0, "gram": GRAM_PER_TOZ, "kg": GRAM_PER_TOZ * 1000}[cfg["unit"]]
    out = {}
    for metal, path in cfg["paths"].items():
        n = _num(_dig(body, path))
        if n is None or n <= 0:
            raise SpotError(f"No usable number found for {metal} at \"{path}\" in the response.")
        usd_per_unit = 1 / n if cfg["invert"] else n
        out[metal] = round(usd_per_unit * factor, 2)
    return out


# ---------------------------------------------------------------- fetching
def _assert_public(host):
    if ALLOW_PRIVATE:
        return
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError:
        raise SpotError("Could not look up that web address.")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if not ip.is_global:
            raise SpotError("That address points to a private network, so it is not allowed. "
                            "Set SPOT_ALLOW_PRIVATE=1 in .env if it is your own service.")


def _get(pid, url, headers=None, params=None, check_host=False):
    """One HTTP call, counted against the budget. Errors never include the URL or key."""
    if check_host:
        _assert_public(urlparse(url).hostname)
    _bump(pid)
    try:
        r = httpc.get(url, headers=headers, params=params, timeout=20, max_bytes=MAX_BODY)
    except httpc.TooLarge:
        raise SpotError("The price source's response was too large.")
    except Exception as e:
        raise SpotError(f"Could not reach the price source ({type(e).__name__}).")
    if r.status in (401, 403):
        raise SpotError("The price source rejected the API key.")
    if r.status == 429:
        raise SpotError("The price source's limit was reached.")
    if 300 <= r.status < 400:
        raise SpotError("The price source redirected the request, which is not followed.")
    if r.status >= 400:
        raise SpotError(f"The price source returned an error (HTTP {r.status}).")
    try:
        return json.loads(r.body.decode("utf-8"))
    except ValueError:
        raise SpotError("The price source did not return JSON.")


def _fetch(pid):
    key = get_key(pid)
    if pid == "metalcharts":
        return parse(_get(pid, MC_URL, {"Authorization": f"Bearer {key}"}))
    if pid == "metalpriceapi":
        body = _get(pid, "https://api.metalpriceapi.com/v1/latest",
                    params={"api_key": key, "base": "USD", "currencies": ",".join(METALS.values())})
        return parse_metalpriceapi(body)
    if pid == "goldapi":
        out = {}
        for metal, code in METALS.items():
            body = _get(pid, f"https://www.goldapi.io/api/{code}/USD",
                        {"x-access-token": key, "Accept": "application/json"})
            n = _num(body.get("price")) if isinstance(body, dict) else None
            if n is None or n <= 0:
                raise SpotError(f"GoldAPI response has no usable price for {metal}.")
            out[metal] = round(n, 2)
        return out
    if pid == "goldapicom":
        out = {}
        for metal, code in METALS.items():
            body = _get(pid, "https://api.gold-api.com/price/" + code)
            n = _num(body.get("price")) if isinstance(body, dict) else None
            if n is None or n <= 0:
                raise SpotError(f"gold-api.com response has no usable price for {metal}.")
            out[metal] = round(n, 2)
        return out
    if pid == "custom":
        c = custom()
        url = c["url"].replace("{key}", quote(key, safe=""))
        headers = {c["header"]: c["header_value"].replace("{key}", key)} if c["header"] else {}
        return parse_custom(_get(pid, url, headers, check_host=True), c)
    raise SpotError("Prices are set to be entered by hand.")


def _redact(msg, pid):
    secret = get_key(pid)
    if secret:
        msg = msg.replace(secret, "***").replace(quote(secret, safe=""), "***")
    return msg


# ---------------------------------------------------------------- history
def _store(prices, source):
    with conn() as c:
        c.execute("insert or replace into spot_history values (?,?,?,?,?,?)",
                  (time.time(), prices["gold"], prices["silver"], prices["platinum"],
                   prices["palladium"], source))


def _last(fetched_only=False):
    q = "select * from spot_history " + ("where source != 'manual' " if fetched_only else "")
    with conn() as c:
        return c.execute(q + "order by ts desc limit 1").fetchone()


def manual():
    try:
        m = json.loads(get_setting("spot_manual", "{}"))
    except ValueError:
        m = {}
    return {k: float(m.get(k, DEFAULTS[k])) for k in METALS}


def set_manual(prices):
    clean = {}
    for k in METALS:
        if k in prices:
            v = float(prices[k])
            if v <= 0:
                raise ValueError(f"{k} must be above zero")
            clean[k] = v
    set_setting("spot_manual", json.dumps({**manual(), **clean}))
    return manual()


def _last_attempt():
    return float(get_setting("spot_last_attempt", 0))


LOCK = threading.Lock()


def refresh(force=False):
    with LOCK:
        return _refresh(force)


def _refresh(force=False):
    """Fetch and store new prices. Skips (and says why) instead of burning quota."""
    pid = provider_id()
    P = PROVIDERS[pid]
    if pid == "manual":
        raise SpotError("Prices are set to be entered by hand. Choose a price source to fetch them.")
    last = _last(fetched_only=True)
    gap_min = 0 if is_live(pid) else MIN_MANUAL_GAP_MIN
    if last and not force and last["source"] == pid and (time.time() - last["ts"]) < gap_min * 60:
        return {"refreshed": False, "reason": "Prices were updated less than an hour ago."}
    if not is_live(pid) and calls_used(pid) + P["calls"] > cap(pid):
        return {"refreshed": False, "reason": f"The monthly budget of {cap(pid)} calls for {P['name']} is used up."}
    if not configured(pid):
        raise SpotError(f"Add your {P['name']} details in settings, or choose another price source.")
    if time.time() - _last_attempt() < (live_sec() - 5 if is_live(pid) else ATTEMPT_GAP_SEC):
        return {"refreshed": False, "reason": "A fetch was just attempted. Wait a few minutes."}
    set_setting("spot_last_attempt", time.time())
    try:
        prices = _fetch(pid)
    except SpotError as e:
        raise SpotError(_redact(str(e), pid))
    except Exception as e:
        raise SpotError(_redact(f"Price request failed ({type(e).__name__}).", pid))
    _store(prices, pid)
    return {"refreshed": True}


def due():
    """Time for a scheduled fetch. A failed attempt counts, so errors back off
    for a full interval instead of using up the monthly budget."""
    last = _last(fetched_only=True)
    newest = max(last["ts"] if last else 0, _last_attempt())
    return (time.time() - newest) >= interval_sec()


def _credit(source):
    if source == "metalcharts":
        return {"text": "Metal prices by MetalCharts", "url": "https://metalcharts.org"}
    p = PROVIDERS.get(source)
    if p and p["site"]:
        return {"text": "Prices from " + p["name"], "url": p["site"]}
    return None


def latest():
    pid = provider_id()
    last = _last()
    if last:
        prices = {k: last[k] for k in METALS}
        source, ts = last["source"], last["ts"]
    else:
        prices, source, ts = manual(), "manual", None
    age = None if ts is None else round((time.time() - ts) / 60)
    return {"prices": prices, "source": source, "as_of": ts, "age_minutes": age,
            "stale": age is not None and pid != "manual" and age > (max(10, live_sec() * 3 / 60) if is_live(pid) else INTERVAL_MIN * 3),
            "provider": {"id": pid, "name": PROVIDERS[pid]["name"]},
            "provider_configured": configured(pid), "credit": _credit(source),
            "budget": {"used": calls_used(pid), "cap": cap(pid)}, "manual_prices": manual()}


def use_manual(prices):
    """Typing a price by hand wins until the next scheduled fetch replaces it."""
    base = latest()["prices"]          # keep the other metals at their current values
    merged = set_manual({**base, **prices})
    _store(merged, "manual")
    return latest()


def thin_live():
    """Prices fetched every 30 seconds pile up: keep one per hour once a day old."""
    cut = time.time() - 86400
    with conn() as c:
        c.execute("delete from spot_history where source in (%s) and ts < ? and ts not in "
                  "(select min(ts) from spot_history where source in (%s) and ts < ? "
                  "group by cast(ts/3600 as int))" % ((",".join("?" * len(LIVE_IDS)),) * 2),
                  (*LIVE_IDS, cut, *LIVE_IDS, cut))


def history(days=30):
    since = time.time() - days * 86400
    with conn() as c:
        rows = c.execute("select ts, gold, silver, platinum, palladium, source from spot_history "
                         "where ts >= ? order by ts", (since,)).fetchall()
    return [dict(r) for r in rows]
