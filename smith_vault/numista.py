"""Numista API client. Each install uses its own key (NUMISTA_API_KEY or saved in settings).

A coin's picture is downloaded once, stored on disk, and recorded on the item with the
credit and license Numista returned, so it can be shown with attribution, re-checked,
or hidden later. Field names other than the license ones are from Numista's public
documentation and have not been checked against a live response: verify on first use.
"""
import json, os, re, time
from urllib.parse import quote, urlparse

from . import db, httpc, media

BASE = "https://api.numista.com/v3"
TTL = 30 * 86400
LIMIT = 2000


class NumistaError(Exception):
    pass


def key():
    return os.environ.get("NUMISTA_API_KEY") or db.get_setting("numista_key", "") or ""


def set_key(k):
    k = str(k).strip()
    if len(k) > 200 or re.search(r"[\r\n\x00\s]", k):
        raise ValueError("That key does not look valid.")
    db.set_setting("numista_key", k)


def _qkey():
    return "numista_requests_" + time.strftime("%Y%m", time.gmtime())


def requests_this_month():
    return int(db.get_setting(_qkey(), 0))


def images_policy():
    p = db.get_setting("images_policy", "all")
    return p if p in ("all", "licensed_only", "off") else "all"


def _get(path, **params):
    k = key()
    if not k:
        raise NumistaError("Add your Numista API key in Data and security first.")
    if requests_this_month() >= LIMIT:
        raise NumistaError("This month's 2,000 Numista requests are used up.")
    db.set_setting(_qkey(), requests_this_month() + 1)
    try:
        r = httpc.get(BASE + path, headers={"Numista-API-Key": k}, params=params, max_bytes=2_000_000)
    except Exception as e:
        raise NumistaError("Could not reach Numista (%s)." % type(e).__name__)
    if r.status in (401, 403):
        raise NumistaError("Numista rejected the API key.")
    if r.status == 429:
        raise NumistaError("Numista's request limit was reached.")
    if r.status == 404:
        raise NumistaError("Numista has no item with that number.")
    if r.status >= 400:
        raise NumistaError("Numista returned an error (HTTP %d)." % r.status)
    try:
        return json.loads(r.body.decode("utf-8"))
    except ValueError:
        raise NumistaError("Numista did not return JSON.")


def _years(t):
    a, b = t.get("min_year"), t.get("max_year")
    return str(a) if a == b or not b else "%s-%s" % (a, b)


def search(q, category="coin"):
    q = str(q).strip()[:100]
    if len(q) < 2:
        raise NumistaError("Type at least two letters to search.")
    if category not in ("coin", "banknote", "exonumia"):
        category = "coin"
    data = _get("/types", q=q, lang="en", category=category, count=20)
    return [{"id": t["id"], "n_number": "N#%s" % t["id"], "title": t.get("title"),
             "issuer": (t.get("issuer") or {}).get("name"), "years": _years(t),
             "thumbnail": t.get("obverse_thumbnail")} for t in data.get("types", []) if isinstance(t.get("id"), int)]


def get_type(tid, force=False):
    with db.conn() as c:
        row = c.execute("select ts, body from type_cache where id=?", (tid,)).fetchone()
    if row and not force and time.time() - row["ts"] < TTL:
        return json.loads(row["body"])
    t = _get("/types/%d" % tid, lang="en")
    with db.conn() as c:
        c.execute("insert or replace into type_cache values (?,?,?)", (tid, time.time(), json.dumps(t)))
    return t


def obverse_info(t):
    o = t.get("obverse") or {}
    return {"url": o.get("picture") or o.get("thumbnail"), "thumb": o.get("thumbnail"),
            "credit": o.get("picture_copyright"), "credit_url": o.get("picture_copyright_url"),
            "lic_name": o.get("picture_license_name"), "lic_url": o.get("picture_license_url")}


def _num(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return round(v, 2) if v >= 0 else None


GRADES = ("g", "vg", "f", "vf", "xf", "au", "unc")      # Numista's own condition scale
PRICE_MODES = ("auto", "manual")
DAY = 86400
RESERVE = 60                                              # requests kept free for manual lookups


def grade_prices(tid, year, mint="", issue=None):
    """Numista's prices (USD) for every condition of the issue of this year (and mint, if given).
    Returns a dict to store on the item. Never raises for 'no price': the reason is kept so
    the app can show it. Response shapes are from Numista's documentation. With a known
    issue number only the price request is made."""
    now = time.time()
    m = re.search(r"\b(1[6-9]\d\d|20\d\d)\b", str(year or ""))
    year = m.group(1) if m else ""
    if not year:
        return {"prices": {}, "unc": None, "msg": "Add a year to get its Numista price.", "ts": now}
    note = ""
    if not issue:
        data = _get("/types/%d/issues" % tid, lang="en")
        rows = data if isinstance(data, list) else (data.get("issues") if isinstance(data, dict) else None) or []
        rows = [r for r in rows if isinstance(r, dict) and isinstance(r.get("id"), int)
                and str(r.get("gregorian_year") or r.get("year") or "") == year]
        if not rows:
            return {"prices": {}, "unc": None, "year": year, "msg": "Numista lists no %s issue of this coin." % year, "ts": now}
        mint = str(mint or "").strip().upper()
        pick = next((r for r in rows if mint and str(r.get("mint_letter") or "").upper() == mint), None)
        if pick is None:
            pick = rows[0]
            if mint or len(rows) > 1:
                note = "Used the first %s issue Numista lists; mint marks may differ." % year
        issue = pick["id"]
    data = _get("/types/%d/issues/%d/prices" % (tid, issue), currency="USD", lang="en")
    if not isinstance(data, dict) or str(data.get("currency") or "USD").upper() != "USD":
        return {"prices": {}, "unc": None, "year": year, "issue": issue, "msg": "Numista gave no price in dollars.", "ts": now}
    prices = {}
    for x in data.get("prices") or []:
        g = str(x.get("grade") or "").lower() if isinstance(x, dict) else ""
        v = _num(x.get("price")) if g in GRADES else None
        if v is not None:
            prices[g] = v
    if not prices:
        return {"prices": {}, "unc": None, "year": year, "issue": issue, "msg": "Numista has no prices for %s." % year, "ts": now}
    return {"prices": prices, "unc": prices.get("unc"), "year": year, "issue": issue, "msg": note, "ts": now}


def download(url, tid):
    """Pictures are only fetched from numista.com itself, over https, with no redirects."""
    u = urlparse(url or "")
    host = (u.hostname or "").lower()
    if u.scheme != "https" or not (host == "numista.com" or host.endswith(".numista.com")):
        raise NumistaError("Numista gave a picture address that is not allowed.")
    try:
        r = httpc.get(url, timeout=30, max_bytes=media.MAX_BYTES)
    except Exception:
        raise NumistaError("The Numista picture could not be downloaded.")
    ext = media.sniff(r.body) if r.status == 200 else None
    if not ext:
        raise NumistaError("The Numista picture was not a usable image.")
    name = "numista-%d-obv%s" % (tid, ext)
    media.store_named(name, r.body)
    return name


def _size_of(fn):
    try:
        with open(os.path.join(db.media_dir(), fn), "rb") as f:
            return media.dimensions(f.read(65536))
    except OSError:
        return None


def backfill_sizes():
    """Pictures saved before sizes were kept get theirs (used to tell bars from rounds)."""
    for i in db.all_items():
        n = i.get("nimg")
        if n and not n.get("w"):
            wh = _size_of(n.get("file", ""))
            if wh:
                db.update_item(i["id"], lambda it, wh=wh: it["nimg"].update(w=wh[0], h=wh[1]))


def _saved(tid):
    """The picture of this type already on disk, if any."""
    return next((n for n in ("numista-%d-obv%s" % (tid, e) for e in media.CTYPES) if media.path_for(n)), None)


def _nimg(info, fn=None):
    """The picture record for an item: the stored file, or else the addresses for the browser."""
    from . import sanitize
    wh = (_size_of(fn) if fn else None) or (None, None)
    src = {"file": fn} if fn else {k: quote(info[k], safe=":/?=&%+~") for k in ("url", "thumb") if isinstance(info[k], str)}
    return sanitize.clean_nimg({**src, "credit": info["credit"], "credit_url": info["credit_url"],
                                "lic_name": info["lic_name"], "lic_url": info["lic_url"], "ts": time.time(),
                                "w": wh[0], "h": wh[1]})


def keep_picture(tid, body):
    """A Numista picture the owner's browser loaded (the server's own download is refused) is stored
    here, for every item of that type, with its credit and license unchanged. The first copy wins."""
    if images_policy() == "off":
        raise ValueError("Numista pictures are turned off.")
    todo = [i["id"] for i in db.all_items() if i.get("nid") == tid and i.get("nimg") and not i["nimg"].get("file")]
    fn = _saved(tid)
    if not fn:
        if not todo:
            raise ValueError("No entry is waiting for that picture.")
        ext = media.sniff(body)
        if not ext or not media.dimensions(body):
            raise ValueError("Use a JPEG, PNG, or WebP picture.")
        fn = "numista-%d-obv%s" % (tid, ext)
        media.store_named(fn, body)
    wh = _size_of(fn)

    def apply(it):
        n = it.get("nimg")
        if it.get("nid") != tid or not n or n.get("file"):
            return
        for k in ("url", "thumb", "w", "h"):
            n.pop(k, None)
        n["file"] = fn
        if wh:
            n.update(w=wh[0], h=wh[1])
    for iid in todo:
        db.update_item(iid, apply)
    return {"items": {str(i["id"]): i["nimg"] for i in db.all_items() if i.get("nid") == tid and i.get("nimg")}}


def link_missing():
    """Items linked to Numista whose picture was refused before 1.16.0 get its address, read from
    the details already stored here (no Numista request is made)."""
    if images_policy() == "off":
        return
    for i in db.all_items():
        if not i.get("nid") or i.get("nimg"):
            continue
        with db.conn() as c:
            row = c.execute("select body from type_cache where id=?", (i["nid"],)).fetchone()
        t = json.loads(row["body"]) if row else None
        n = _nimg(obverse_info(t), _saved(i["nid"])) if isinstance(t, dict) else None
        if n:
            db.update_item(i["id"], lambda it, n=n: it.__setitem__("nimg", n))


def bullion_guess(tid):
    """Metal, fine ounces and purity read from a Numista type, to prefill the form.
    Only what can be read with confidence is returned."""
    t = get_type(tid)
    if not isinstance(t, dict) or not t.get("title"):
        raise NumistaError("Numista has no item with that number.")
    comp = ((t.get("composition") or {}).get("text") or "").lower()
    out = {"title": t.get("title")}
    for m in ("gold", "silver", "platinum", "palladium"):
        if m in comp:
            out["metal"] = m
            break
    mt = re.search(r"\.(\d{3,4})\b", comp) or re.search(r"\b(\d{2,3}(?:\.\d+)?)\s*%", comp)
    if mt:
        v = float(mt.group(1)) / (100 if "%" in mt.group(0) else 10 ** len(mt.group(1)))
        if 0.3 <= v <= 1:
            out["purity"] = round(v, 4)
    out["comp"] = comp[:80]
    for k in ("min_year", "max_year"):
        if isinstance(t.get(k), int) and not isinstance(t.get(k), bool):
            out[k] = t[k]
    v = t.get("value")
    out["face"] = str(v.get("text") if isinstance(v, dict) else "")[:40]
    w = t.get("weight")
    if isinstance(w, (int, float)) and not isinstance(w, bool) and 0 < w < 40000:
        out["weight_g"] = w
        out["oz"] = round(w / 31.1035, 3)
    return out


def attach(item_id, tid, force=False):
    """Record the Numista link on an item and save its obverse picture with credit and
    license. Returns the updated item."""
    if not isinstance(tid, int) or not 0 < tid < 10 ** 9:
        raise NumistaError("That is not a valid Numista number.")
    t = get_type(tid, force)
    info = obverse_info(t)
    fn = None
    if info["url"] and images_policy() != "off":
        try:
            fn = download(info["url"], tid)
        except NumistaError:                 # refused (Cloudflare check since Dec 2026): keep the saved copy, or let
            fn = _saved(tid)                 # the browser load it; the link and price are saved either way
    nimg = _nimg(info, fn) if info["url"] and images_policy() != "off" else None

    price = None
    cur = next((i for i in db.all_items() if i["id"] == item_id), None)
    if cur:
        try:
            price = grade_prices(tid, cur.get("year") or cur.get("nyear"), cur.get("mint") if cur.get("kind") == "coin" else "")
        except NumistaError as e:
            price = {"prices": {}, "unc": None, "msg": str(e), "ts": time.time()}

    shape = str(t.get("shape") or "").strip()[:30] if isinstance(t, dict) else ""

    def apply(it):
        it["nid"] = tid
        if shape:
            it["nshape"] = shape
        else:
            it.pop("nshape", None)
        if price:
            it["nprice"] = price
        if nimg:
            it["nimg"] = nimg
        else:
            it.pop("nimg", None)
    it = db.update_item(item_id, apply)
    if it is None:
        raise NumistaError("That item no longer exists.")
    return it


def recheck(limit=25):
    """Look up credit and license again for items with a Numista link, oldest check first."""
    todo = [i for i in db.all_items() if i.get("nid")]
    todo.sort(key=lambda i: (i.get("nimg") or {}).get("ts", 0))
    changed = []
    for i in todo[:limit]:
        before = (i.get("nimg") or {}).get("lic_name")
        after_item = attach(i["id"], i["nid"], True)
        after = (after_item.get("nimg") or {}).get("lic_name")
        if before != after:
            changed.append({"id": i["id"], "was": before, "now": after})
    return {"checked": min(limit, len(todo)), "license_changed": changed}


def prices_mode():
    m = db.get_setting("numista_prices_mode", "auto")
    return m if m in PRICE_MODES else "auto"


def refresh_prices():
    """Fetch Numista prices again for every linked item. Items with the owner's own price are
    skipped. Stops early rather than spend the last of the month's requests."""
    done = skipped = failed = 0
    msg = ""
    for i in db.all_items():
        if not i.get("nid"):
            continue
        if (i.get("nman") or 0) > 0:
            skipped += 1
            continue
        if requests_this_month() >= LIMIT - RESERVE:
            msg = "Stopped to keep some of this month's Numista requests free."
            break
        old = i.get("nprice") or {}
        year = i.get("year") or i.get("nyear")
        same = old.get("issue") and str(old.get("year")) == str(year)
        try:
            price = grade_prices(i["nid"], year, i.get("mint") if i.get("kind") == "coin" else "",
                                 old.get("issue") if same else None)
        except NumistaError as e:
            msg = str(e)
            failed += 1
            if "key" in msg or "limit" in msg or "reach" in msg:
                break
            continue
        db.update_item(i["id"], lambda it, p=price: it.__setitem__("nprice", p))
        done += 1
    db.set_setting("numista_prices_ts", time.time())
    return {"updated": done, "skipped": skipped, "failed": failed, "msg": msg}


def prices_due():
    return bool(key()) and prices_mode() == "auto" and time.time() - float(db.get_setting("numista_prices_ts", 0)) >= DAY


def status():
    return {"configured": bool(key()), "key_from_env": bool(os.environ.get("NUMISTA_API_KEY")),
            "used": requests_this_month(), "limit": LIMIT, "images_policy": images_policy(),
            "prices_mode": prices_mode(), "prices_ts": float(db.get_setting("numista_prices_ts", 0))}
