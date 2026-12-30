"""Clean anything that comes from outside (the browser, a backup file) before it is
stored. Unknown fields are dropped, numbers are bounded, text is length-limited, and
pictures must be real stored files. Mirrors sanitizeBackup in static/app.js."""
import math, re, time
from urllib.parse import urlparse

from . import crypto, media

KINDS = ("bullion", "coin", "note", "stock", "crypto")
STOCK_SRC = ("sale", "dividend", "book", "appraisal", "own")
METALS = ("gold", "silver", "platinum", "palladium")
MAX_ID = 2 ** 53
YMD = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def num(v, default=0.0):
    if isinstance(v, bool) or v is None or v == "":
        return default
    try:
        f = float(v)
    except (TypeError, ValueError):
        return default
    return f if math.isfinite(f) else default


def txt(v, n=200):
    return v[:n] if isinstance(v, str) else ""


def ymd(v):
    return v if isinstance(v, str) and YMD.match(v) else ""


def https_url(v):
    v = txt(v, 400)
    u = urlparse(v)
    return v if u.scheme == "https" and u.hostname and not u.username else ""


NUMISTA_PIC = re.compile(r"^https://(?:[a-z0-9-]+\.)*numista\.com/[A-Za-z0-9._~%/?=&+-]{1,300}$")


def numista_url(v):
    """A picture address on numista.com that is safe to place in the page's styles, or ""."""
    return v if isinstance(v, str) and NUMISTA_PIC.fullmatch(v) else ""


def clean_nimg(n):
    """A Numista picture: a stored file, or (when Numista refused the server's download) the
    addresses the browser may load it from itself."""
    if not isinstance(n, dict):
        return None
    if isinstance(n.get("file"), str) and media.NAME_RE.match(n["file"]):
        src = {"file": n["file"]}
    else:
        src = {k: numista_url(n.get(k)) for k in ("url", "thumb") if numista_url(n.get(k))}
        if not src:
            return None
    return {**src, "credit": txt(n.get("credit")), "credit_url": https_url(n.get("credit_url")),
            "lic_name": txt(n.get("lic_name"), 120), "lic_url": https_url(n.get("lic_url")),
            "ts": num(n.get("ts")), **_size(n)}


def _size(n):
    w, h = n.get("w"), n.get("h")
    ok = all(isinstance(v, int) and not isinstance(v, bool) and 0 < v < 30000 for v in (w, h))
    return {"w": w, "h": h} if ok else {}


def clean_nprice(n):
    if not isinstance(n, dict):
        return None
    prices = {}
    for g, v in (n.get("prices") if isinstance(n.get("prices"), dict) else {}).items():
        if g in ("g", "vg", "f", "vf", "xf", "au", "unc") and isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v < 1e9:
            prices[g] = round(float(v), 2)
    unc = n.get("unc")
    unc = round(float(unc), 2) if isinstance(unc, (int, float)) and not isinstance(unc, bool) and 0 <= unc < 1e9 else None
    issue = n.get("issue")
    issue = issue if isinstance(issue, int) and not isinstance(issue, bool) and 0 < issue < 10 ** 9 else None
    out = {"prices": prices, "unc": prices.get("unc", unc), "year": txt(n.get("year"), 4),
           "msg": txt(n.get("msg"), 160), "ts": num(n.get("ts"))}
    if issue:
        out["issue"] = issue
    return out


def clean_cbal(c):
    """The last balance and price the server found for a crypto item."""
    if not isinstance(c, dict):
        return None
    out = {}
    for k, hi in (("amt", 1e9), ("usd", 1e8), ("ts", 1e11), ("pts", 1e11)):
        v = c.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v < hi:
            out[k] = float(v)
    out["msg"] = txt(c.get("msg"), 200)
    per = []
    for p in (c.get("per") if isinstance(c.get("per"), list) else [])[:crypto.MAX_ENTRIES]:
        if isinstance(p, dict) and isinstance(p.get("e"), str):
            e = {"e": txt(p["e"], 120), "b": max(0.0, min(1e9, num(p.get("b"))))}
            if isinstance(p.get("n"), int) and not isinstance(p.get("n"), bool):
                e["n"] = max(0, min(10 ** 6, p["n"]))
            per.append(e)
    out["per"] = per
    kinds = c.get("kinds")
    out["kinds"] = {k: v for k, v in kinds.items() if isinstance(k, str) and len(k) <= 8 and v in crypto.TYPES} \
        if isinstance(kinds, dict) else {}
    return out


def item(r, taken, now_ms=None, img_fn=media.normalize):
    """One item, or None if it is not usable. `taken` is the set of ids already used."""
    if not isinstance(r, dict) or r.get("kind") not in KINDS or not isinstance(r.get("name"), str) \
            or not r["name"].strip() or (r["kind"] == "bullion" and r.get("metal") not in METALS) \
            or (r["kind"] == "crypto" and r.get("coin") not in crypto.COINS):
        return None
    now_ms = now_ms or int(time.time() * 1000)
    iid = int(num(r.get("id"), 0))
    if not 0 < iid < MAX_ID or iid in taken:
        iid = now_ms
        while iid in taken:
            iid += 1
    taken.add(iid)
    k = r["kind"]
    it = {"id": iid, "added": num(r.get("added"), now_ms), "kind": k, "name": txt(r["name"]).strip(),
          "cost": max(0.0, num(r.get("cost"))), "qty": max(1, int(num(r.get("qty"), 1))),
          "date": ymd(r.get("date")), "dealer": txt(r.get("dealer")), "cert": txt(r.get("cert")),
          "loc": txt(r.get("loc")), "notes": txt(r.get("notes"), 2000)}
    if k == "bullion":
        it.update(metal=r["metal"], purity=min(1.0, max(0.0, num(r.get("purity"), .999))),
                  oz=max(0.0, num(r.get("oz"))), sbuy=max(0.0, num(r.get("sbuy"))))
    elif k == "stock":                                    # private shares: the owner's own price, never looked up
        hist = []
        for h in (r.get("vhist") if isinstance(r.get("vhist"), list) else [])[-60:]:
            if isinstance(h, dict) and ymd(h.get("d")) and 0 <= num(h.get("p"), -1) < 1e9:
                e = {"d": ymd(h["d"]), "p": round(num(h["p"]), 4)}
                if h.get("src") in STOCK_SRC:
                    e["src"] = h["src"]
                hist.append(e)
        divs = []
        for v in (r.get("divs") if isinstance(r.get("divs"), list) else [])[-200:]:
            if isinstance(v, dict) and ymd(v.get("d")) and 0 < num(v.get("ps"), -1) < 1e6 and 0 <= num(v.get("sh"), -1) < 1e9:
                divs.append({"d": ymd(v["d"]), "ps": round(num(v["ps"]), 4), "sh": num(v["sh"])})
        it.update(shares=min(1e9, max(0.0, num(r.get("shares")))), value=min(1e9, max(0.0, num(r.get("value")))),
                  vdate=ymd(r.get("vdate")), vsrc=r.get("vsrc") if r.get("vsrc") in STOCK_SRC else "own", vhist=hist, divs=divs,
                  site=https_url(r.get("site")))
    elif k == "crypto":                                   # public addresses or account keys only; balance looked up by the server
        addrs = []
        for a in (r.get("addrs") if isinstance(r.get("addrs"), list) else [])[:crypto.MAX_ENTRIES]:
            a = crypto.clean_entry(r["coin"], a)
            if a and a not in addrs:
                addrs.append(a)
        it.update(coin=r["coin"], addrs=addrs)
        cb = clean_cbal(r.get("cbal"))
        if cb:
            it["cbal"] = cb
    else:
        it.update(series=txt(r.get("series")), grade=txt(r.get("grade"), 40), value=max(0.0, num(r.get("value"))))
        if k == "coin":
            it.update(ctype=txt(r.get("ctype"), 80), asw=max(0.0, num(r.get("asw"))), year=txt(r.get("year"), 4),
                      mint=txt(r.get("mint"), 2), follow=bool(r.get("follow")))
    s = r.get("sold")
    if isinstance(s, dict) and s.get("price") is not None and not isinstance(s.get("price"), bool) \
            and math.isfinite(num(s.get("price"), float("nan"))):
        it["sold"] = {"date": ymd(s.get("date")) or time.strftime("%Y-%m-%d"), "price": max(0.0, num(s["price"]))}
    img = img_fn(r.get("img")) if r.get("img") else None
    if img:
        it["img"] = img
    nid = int(num(r.get("nid"), 0))
    if 0 < nid < 10 ** 9:
        it["nid"] = nid
        nimg = clean_nimg(r.get("nimg"))
        if nimg:
            it["nimg"] = nimg
        if k != "coin":                                   # the general Year box, used for the Numista price
            y = txt(r.get("year"), 4) or txt(r.get("nyear"), 4)   # nyear: older saves
            if re.fullmatch(r"\d{4}", y):
                it["year"] = y
        if r.get("ngrade") in ("g", "vg", "f", "vf", "xf", "au", "unc"):
            it["ngrade"] = r["ngrade"]
        nman = r.get("nman")
        if isinstance(nman, (int, float)) and not isinstance(nman, bool) and 0 < nman < 1e9:
            it["nman"] = round(float(nman), 2)
        nshape = txt(r.get("nshape"), 30)
        if nshape:
            it["nshape"] = nshape
        nprice = clean_nprice(r.get("nprice"))
        if nprice:
            it["nprice"] = nprice
    return it


def grade_prices(d):
    out = {}
    if isinstance(d, dict):
        for t, row in list(d.items())[:200]:
            if isinstance(t, str) and isinstance(row, dict) and len(t) <= 80:
                clean = {}
                for g, v in list(row.items())[:60]:
                    f = num(v, -1.0)
                    if isinstance(g, str) and len(g) <= 12 and f >= 0:
                        clean[g] = f
                out[t] = clean
    return out


def type_images(d, img_fn=media.normalize):
    out = {}
    if isinstance(d, dict):
        for k, v in list(d.items())[:2000]:
            u = img_fn(v) if isinstance(k, str) and len(k) <= 200 else None
            if u:
                out[k] = u
    return out


ART_STYLES = ("mark", "side", "corner", "medal", "fade", "off")
LOGO_TONES = ("tone", "gray", "orig")


def look(d):
    """Appearance choices shared by every device: colors (p), font set (s), number font (n),
    card image style (art) and company logo tone (l). Indexes are checked again in the browser
    against its own lists. Raises ValueError on anything else."""
    if not isinstance(d, dict):
        raise ValueError("Bad appearance choice.")
    out = {}
    for k in ("p", "s", "n"):
        v = d.get(k)
        if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 50:
            raise ValueError("Bad appearance choice.")
        out[k] = v
    if d.get("art") not in ART_STYLES or d.get("l") not in LOGO_TONES:
        raise ValueError("Bad appearance choice.")
    out["art"], out["l"] = d["art"], d["l"]
    # automatic light/dark: on/off plus the daytime and night profile, kept by name (the browser checks
    # the names against its own list). Older looks have no "auto" and stay as they are.
    a = d.get("auto")
    if a is not None:
        if not isinstance(a, dict) or not isinstance(a.get("on"), bool):
            raise ValueError("Bad appearance choice.")
        for k in ("day", "night"):
            v = a.get(k)
            if not isinstance(v, str) or not 0 < len(v) <= 40 or not all(c.isalnum() or c in " -'" for c in v):
                raise ValueError("Bad appearance choice.")
        out["auto"] = {"on": a["on"], "day": a["day"], "night": a["night"]}
    return out


def backup(d):
    """A whole backup file. Raises ValueError with a message the person can read."""
    if not isinstance(d, dict) or not isinstance(d.get("items"), list):
        raise ValueError("This is not a Smith Vault backup file.")
    if len(d["items"]) > 20000:
        raise ValueError("That backup has too many entries.")
    taken, items, skipped = set(), [], 0
    for r in d["items"]:
        it = item(r, taken)
        if it:
            items.append(it)
        else:
            skipped += 1
    return {"items": items, "gp": grade_prices(d.get("gp")), "typeImg": type_images(d.get("typeImg")),
            "skipped": skipped}
