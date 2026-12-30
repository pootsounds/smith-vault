"""Smith Vault & Co. Ledger server: standard library only (Python 3.11+).

Serves the app, a small JSON API over SQLite, stored pictures, and optional login.
Run:  python -m smith_vault
"""
import base64, json, mimetypes, os, re, signal, sys, threading, time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import auth, crypto, db, logo, market, media, metals, numista, sanitize, spot, update

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
       "font-src https://fonts.gstatic.com; img-src 'self' data: https://*.numista.com; connect-src 'self' https://*.numista.com; "
       "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
MAX_SYNC, MAX_RESTORE = 8_000_000, 90_000_000
VERSION = update.version()


class HttpError(Exception):
    def __init__(self, status, msg):
        self.status, self.msg = status, msg


PUBLIC = {"/signin.html", "/signin.js", "/brand.js", "/style.css", "/manifest.webmanifest", "/sw.js", "/icon-192.png",
          "/icon-512.png", "/icon-maskable-512.png", "/apple-touch-icon.png", "/icon.svg", "/favicon.ico"}
PUBLIC_API = {("GET", "/api/auth"), ("POST", "/api/login"), ("POST", "/api/setup")}
_fails = {}


def throttle(ip, ok):
    """Slow down repeated wrong guesses from one address."""
    if ok:
        _fails.pop(ip, None)
        return
    n = _fails[ip] = min(_fails.get(ip, 0) + 1, 6)
    time.sleep(n * 0.5)


def cookie_for(h, tok, clear=False):
    c = "%s=%s; Path=/; HttpOnly; SameSite=Strict; Max-Age=%d" % (auth.COOKIE, "" if clear else tok, 0 if clear else auth.SESSION_SECONDS)
    if h.headers.get("X-Forwarded-Proto") == "https":
        c += "; Secure"
    return {"Set-Cookie": c}


def session_token(h):
    try:
        c = SimpleCookie(h.headers.get("Cookie", ""))
        return c[auth.COOKIE].value if auth.COOKIE in c else ""
    except Exception:
        return ""


def api_auth(h, q, body):
    return {"mode": auth.mode(), "signed_in": h.signed_in(), "username": auth.username() if h.signed_in() else "",
            "brand": owner_name()}


def api_login(h, q, body):
    d = json.loads(body)
    if auth.mode() != "password":
        raise HttpError(400, "No password is set up.")
    ok = auth.verify(str(d.get("username", "")), str(d.get("password", "")))
    throttle(h.client_address[0], ok)
    if not ok:
        raise HttpError(401, "That user name or password is not right.")
    return {"ok": True}, cookie_for(h, auth.new_session())


def api_setup(h, q, body):
    if auth.mode() != "setup":
        raise HttpError(403, "Sign-in is already set up.")
    d = json.loads(body)
    if d.get("mode") == "none":
        auth.set_none()
    elif d.get("mode") == "password":
        auth.set_password(d.get("username"), d.get("password"))
    else:
        raise ValueError("Choose a password or no password.")
    return {"ok": True, "mode": auth.mode()}, cookie_for(h, auth.new_session())


def api_auth_change(h, q, body):
    d = json.loads(body)
    if auth.protected():
        ok = auth.verify_password(str(d.get("current", "")))
        throttle(h.client_address[0], ok)
        if not ok:
            raise HttpError(403, "The current password is not right.")
    if d.get("mode") == "none":
        auth.set_none()
    elif d.get("mode") == "password":
        auth.set_password(d.get("username"), d.get("password"))
    else:
        raise ValueError("Choose a password or no password.")
    return {"ok": True, "mode": auth.mode(), "username": auth.username()}, cookie_for(h, auth.new_session())


def api_logout(h, q, body):
    auth.end_session(session_token(h))
    return {"ok": True}, cookie_for(h, "", clear=True)


# ------------------------------------------------------------------ api
NAME_RE = re.compile(r"[^\W\d_](?:[^\W\d_]|[ '.\-]){0,19}")


def owner_name():
    return db.get_setting("owner_name", "") or "Smith"


FOLDS = ("spot", "cmk", "gch")     # main-page sections that can be folded to a one-line summary


def fold():
    """Folded sections, or None when nobody has folded or opened one yet (the page then keeps its own copy)."""
    f = db.get_json("fold", None)
    return [k for k in FOLDS if k in f] if isinstance(f, list) else None


def settings_info():
    return {"images_policy": numista.images_policy(), "numista": numista.status(), "owner_name": owner_name(),
            "look": db.get_json("look", None), "crypto_sec": crypto.every(), "crypto_src": crypto.source(),
            "crypto_ts": crypto.last_ts(), "crypto_watch": market.watch(), "crypto_range": market.rng(),
            "metal_range": metals.rng(),
            "fold": fold(), "market_coins": [[k, v[0], v[1]] for k, v in market.COINS.items()]}


def api_state(h, q, body):
    return {"rev": db.rev(), "version": VERSION, "items": db.all_items(), "gp": db.get_json("gp", {}),
            "typeImg": db.get_json("typeImg", {}), "spot": spot.latest(), "settings": settings_info(),
            "update": {"enabled": update.enabled()}, "login": auth.protected(),
            "auth": {"mode": auth.mode(), "username": auth.username()}}


UPD = {"behind": 0, "changes": [], "checked": 0}     # filled every 30 minutes by _update_watch


def api_rev(h, q, body):
    return {"rev": db.rev(), "version": VERSION, "spot": spot.latest()["as_of"],
            "update": {"behind": UPD["behind"], "changes": UPD["changes"][:5], "can": update.enabled()}}


_upd_lock = threading.Lock()


def check_updates_now(min_gap=60):
    """Look on GitHub right away (used when the page is opened or refreshed). Checks at most once a
    minute however many pages open, and never two at the same time."""
    if update.is_repo() and time.time() - UPD["checked"] >= min_gap and _upd_lock.acquire(blocking=False):
        try:
            r = update.check()
            UPD.update(behind=r["behind"] if not r["ahead"] else 0, changes=r["changes"], checked=time.time())
        except Exception as e:
            UPD["checked"] = time.time()
            print("update check:", e, file=sys.stderr)
        finally:
            _upd_lock.release()
    return {"behind": UPD["behind"], "changes": UPD["changes"][:5], "can": update.enabled()}


def api_update_status(h, q, body):
    return check_updates_now()


def _update_watch(stop, every=1800):
    """Looks on GitHub for a newer version every 30 minutes. Nothing is installed here;
    the app shows a notice with an Update button only when something new is waiting."""
    while True:
        check_updates_now(min_gap=0)
        if stop.wait(every):
            return


def api_sync(h, q, body):
    d = json.loads(body or b"{}")
    if not isinstance(d, dict):
        raise ValueError("Bad request.")
    ups, dels = d.get("upsert") or [], d.get("delete") or []
    if not isinstance(ups, list) or not isinstance(dels, list) or len(ups) > 2000 or len(dels) > 2000:
        raise ValueError("Bad request.")
    existing = {i["id"]: i for i in db.all_items()}
    taken, clean = set(), []
    for r in ups:
        it = sanitize.item(r, taken)
        if not it:
            raise ValueError("One of the entries is incomplete.")
        old = existing.get(it["id"])
        if old and old.get("nid") == it.get("nid") and old.get("nimg") and \
                (not it.get("nimg") or (old["nimg"].get("file") and not it["nimg"].get("file"))):
            it["nimg"] = old["nimg"]          # the Numista picture is owned by the server
        if old and old.get("nid") == it.get("nid") and old.get("nshape") and not it.get("nshape"):
            it["nshape"] = old["nshape"]
        if old and old.get("nid") == it.get("nid") and old.get("nprice") and not it.get("nprice"):
            it["nprice"] = old["nprice"]
        if it["kind"] == "crypto":           # the balance is owned by the server; new addresses start over
            it.pop("cbal", None)
            if old and old.get("cbal") and old.get("coin") == it["coin"] and old.get("addrs") == it["addrs"]:
                it["cbal"] = old["cbal"]
        clean.append(it)
    ids = [int(x) for x in dels if isinstance(x, int) and not isinstance(x, bool)]
    gp = sanitize.grade_prices(d["gp"]) if "gp" in d else None
    ti = sanitize.type_images(d["typeImg"]) if "typeImg" in d else None
    rev = db.apply_sync(clean, ids, gp, ti)
    if ids or ti is not None:
        media.gc()
    return {"rev": rev, "items": clean, "typeImg": ti}


def api_media(h, q, body):
    ct = (h.headers.get("Content-Type") or "").split(";")[0].strip().lower()
    if not ct.startswith("image/"):
        raise ValueError("Send a picture.")
    return {"url": media.url_for(media.store(body))}


def api_export(h, q, body):
    items = db.all_items()
    for it in items:
        it.pop("nimg", None)
        if it.get("img"):
            u = media.read_as_data_url(it["img"])
            if u:
                it["img"] = u
            else:
                del it["img"]
    ti = {k: media.read_as_data_url(v) for k, v in db.get_json("typeImg", {}).items()}
    return {"app": "smith-vault", "version": 1, "exported": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "items": items, "spot": spot.latest()["prices"], "gp": db.get_json("gp", {}),
            "typeImg": {k: v for k, v in ti.items() if v}}


def api_restore(h, q, body):
    r = sanitize.backup(json.loads(body))
    db.backup_db("before-restore")
    for it in r["items"]:
        n = it.get("nimg")
        if n and n.get("file") and not media.path_for(n["file"]):
            del it["nimg"]           # the picture file is not in a backup; re-check Numista to fetch it again
    rev = db.replace_all(r["items"], r["gp"], r["typeImg"])
    media.gc(grace=0)
    return {"ok": True, "count": len(r["items"]), "skipped": r["skipped"], "rev": rev}


def api_settings_put(h, q, body):
    d = json.loads(body or b"{}")
    if "numista_prices_mode" in d:
        if d["numista_prices_mode"] not in numista.PRICE_MODES:
            raise ValueError("Bad request.")
        db.set_setting("numista_prices_mode", d["numista_prices_mode"])
    if "images_policy" in d:
        if d["images_policy"] not in ("all", "licensed_only", "off"):
            raise ValueError("Pictures must be all, licensed_only, or off.")
        db.set_setting("images_policy", d["images_policy"])
        with db.conn() as c:
            db.bump(c)
    if "owner_name" in d:
        name = str(d["owner_name"]).strip()
        if name and not NAME_RE.fullmatch(name):
            raise ValueError("Use letters, spaces, hyphens or apostrophes, up to 20 characters, starting with a letter.")
        with db.conn() as c:
            if name:
                c.execute("insert or replace into settings values ('owner_name',?)", (name,))
            else:
                c.execute("delete from settings where k='owner_name'")
            db.bump(c)
    if "crypto_sec" in d:
        if isinstance(d["crypto_sec"], bool) or d["crypto_sec"] not in crypto.CHOICES:
            raise ValueError("Pick one of the listed times.")
        with db.conn() as c:
            c.execute("insert or replace into settings values ('crypto_sec',?)", (str(int(d["crypto_sec"])),))
            db.bump(c)
    if "crypto_src" in d:
        if not isinstance(d["crypto_src"], str) or d["crypto_src"] not in crypto.SOURCES:
            raise ValueError("Pick one of the listed price sources.")
        with db.conn() as c:
            c.execute("insert or replace into settings values ('crypto_src',?)", (d["crypto_src"],))
            db.bump(c)
    if "crypto_watch" in d:
        w = d["crypto_watch"]
        if not isinstance(w, list) or len(w) > market.MAX or market.clean_watch(w) != w:
            raise ValueError("Pick up to three of the listed coins.")
        with db.conn() as c:
            c.execute("insert or replace into settings values ('crypto_watch',?)", (json.dumps(w),))
            db.bump(c)
    if "crypto_range" in d:
        if not isinstance(d["crypto_range"], str) or d["crypto_range"] not in market.RANGES:
            raise ValueError("Pick one of the listed time spans.")
        with db.conn() as c:
            c.execute("insert or replace into settings values ('crypto_range',?)", (d["crypto_range"],))
            db.bump(c)
    if "metal_range" in d:
        if not isinstance(d["metal_range"], str) or d["metal_range"] not in metals.RANGES:
            raise ValueError("Pick one of the listed time spans.")
        with db.conn() as c:
            c.execute("insert or replace into settings values ('metal_range',?)", (d["metal_range"],))
            db.bump(c)
    if "fold" in d:
        f = d["fold"]
        if not isinstance(f, list) or len(f) > len(FOLDS) or any(not isinstance(k, str) or k not in FOLDS for k in f) \
                or len(set(f)) != len(f):
            raise ValueError("Bad request.")
        with db.conn() as c:
            c.execute("insert or replace into settings values ('fold',?)", (json.dumps([k for k in FOLDS if k in f]),))
            db.bump(c)
    if "look" in d:
        lk = json.dumps(sanitize.look(d["look"]), separators=(",", ":"))
        with db.conn() as c:
            c.execute("insert or replace into settings values ('look',?)", (lk,))
            db.bump(c)
    if "numista_key" in d:
        numista.set_key(d["numista_key"])
    return settings_info()


def _int(v, lo=0, hi=10 ** 9):
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise ValueError("Bad request.")
    return v


def api_n_search(h, q, body):
    return numista.search(q.get("q", [""])[0], q.get("category", ["coin"])[0])


def api_n_type(h, q, body):
    raw = q.get("id", [""])[0]
    return numista.bullion_guess(_int(int(raw) if raw.isdigit() and len(raw) < 12 else None, 1))


def api_n_attach(h, q, body):
    d = json.loads(body)
    return numista.attach(_int(d.get("id"), 1, 2 ** 53), _int(d.get("nid"), 1))


def api_n_picture(h, q, body):
    raw = q.get("nid", [""])[0]
    return numista.keep_picture(_int(int(raw) if raw.isdigit() and len(raw) < 10 else None, 1), body)


def api_logo(h, q, body):
    d = json.loads(body)
    try:
        return logo.find(d.get("site"))
    except logo.LogoError as e:
        raise HttpError(400, str(e))


def api_n_prices(h, q, body):
    return numista.refresh_prices()


def api_n_recheck(h, q, body):
    return numista.recheck()


def api_crypto_refresh(h, q, body):
    d = json.loads(body or b"{}")
    only = d.get("id")
    if only is not None:
        only = _int(only, 1, 2 ** 53)
    return crypto.refresh(only)


def api_crypto_market(h, q, body):
    return market.market()


def api_metals_market(h, q, body):
    return metals.market()


def api_spot(h, q, body):
    return spot.latest()


def api_spot_refresh(h, q, body):
    r = spot.refresh(force=True)
    return {**r, **spot.latest()}


def api_spot_manual(h, q, body):
    d = json.loads(body)
    return spot.use_manual({k: v for k, v in d.items() if k in spot.METALS and v is not None})


def api_spot_providers(h, q, body):
    return spot.providers_info()


def api_spot_provider(h, q, body):
    d = json.loads(body)
    return spot.configure(d.get("provider"), d.get("key"), d.get("monthly_cap"), d.get("custom"), d.get("live_sec"))


def api_update_check(h, q, body):
    if not update.enabled():
        raise HttpError(403, "Updating from the app is turned off.")
    return update.check()


def api_update_apply(h, q, body):
    if not update.enabled():
        raise HttpError(403, "Updating from the app is turned off.")
    r = update.apply()
    if r.get("updated"):
        UPD.update(behind=0, changes=[])
        threading.Timer(1.5, lambda: os.kill(os.getpid(), signal.SIGTERM)).start()   # systemd restarts it
    return r


ROUTES = {
    ("GET", "/api/state"): (api_state, 0), ("GET", "/api/rev"): (api_rev, 0),
    ("POST", "/api/sync"): (api_sync, MAX_SYNC), ("POST", "/api/media"): (api_media, media.MAX_BYTES),
    ("GET", "/api/export"): (api_export, 0), ("POST", "/api/restore"): (api_restore, MAX_RESTORE),
    ("PUT", "/api/settings"): (api_settings_put, 20_000),
    ("GET", "/api/numista/search"): (api_n_search, 0), ("GET", "/api/numista/type"): (api_n_type, 0), ("POST", "/api/numista/attach"): (api_n_attach, 20_000), ("POST", "/api/numista/picture"): (api_n_picture, media.MAX_BYTES), ("POST", "/api/logo"): (api_logo, 2_000),
    ("POST", "/api/numista/recheck"): (api_n_recheck, 0), ("POST", "/api/numista/prices"): (api_n_prices, 0),
    ("POST", "/api/crypto/refresh"): (api_crypto_refresh, 2_000), ("GET", "/api/crypto/market"): (api_crypto_market, 0),
    ("GET", "/api/metals/market"): (api_metals_market, 0),
    ("GET", "/api/spot"): (api_spot, 0), ("POST", "/api/spot/refresh"): (api_spot_refresh, 0),
    ("PUT", "/api/spot/manual"): (api_spot_manual, 20_000), ("GET", "/api/spot/providers"): (api_spot_providers, 0),
    ("PUT", "/api/spot/provider"): (api_spot_provider, 50_000),
    ("GET", "/api/auth"): (api_auth, 0), ("POST", "/api/login"): (api_login, 5_000),
    ("POST", "/api/setup"): (api_setup, 5_000), ("POST", "/api/auth/change"): (api_auth_change, 5_000),
    ("POST", "/api/logout"): (api_logout, 0),
    ("GET", "/api/update/check"): (api_update_check, 0), ("GET", "/api/update/status"): (api_update_status, 0), ("POST", "/api/update/apply"): (api_update_apply, 0),
}

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 60
    server_version = "SmithVault"
    sys_version = ""

    def log_message(self, fmt, *a):
        if os.environ.get("VAULT_LOG"):
            sys.stderr.write("%s %s\n" % (self.address_string(), fmt % a))

    # ---- output
    def _send(self, status, body, ctype, extra=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", CSP)
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        if status >= 400:
            self.send_header("Connection", "close")
            self.close_connection = True
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status, obj, extra=None):
        h = {"Cache-Control": "no-store"}
        h.update(extra or {})
        self._send(status, json.dumps(obj).encode(), "application/json; charset=utf-8", h)

    # ---- checks
    def signed_in(self):
        """Who is allowed in: nobody asked for a password, a valid session cookie, or (for scripts)
        HTTP Basic with the password."""
        if auth.mode() == "none":
            return True
        if auth.valid_session(session_token(self)):
            return True
        h = self.headers.get("Authorization", "")
        if auth.protected() and h.lower().startswith("basic "):
            try:
                user, _, pw = base64.b64decode(h[6:], validate=True).decode("utf-8").partition(":")
            except (ValueError, UnicodeDecodeError):
                return False
            ok = auth.verify(user, pw)
            throttle(self.client_address[0], ok)
            return ok
        return False

    def _same_origin(self):
        o = self.headers.get("Origin")
        return not o or urlparse(o).netloc == self.headers.get("Host")

    # ---- dispatch
    def _handle(self):
        u = urlparse(self.path)
        path = u.path
        try:
            if path == "/healthz":
                return self._send(200, b"ok", "text/plain")
            if path not in PUBLIC and (self.command, path) not in PUBLIC_API and not self.signed_in():
                if path.startswith("/api/") or path.startswith("/media/"):
                    raise HttpError(401, "Sign in required.")
                return self._send(302, b"", "text/plain", {"Location": "/signin.html"})
            if self.command in ("GET", "HEAD"):
                if path.startswith("/api/"):
                    return self._api(path, u.query)
                if path.startswith("/media/"):
                    return self._media(path[7:])
                return self._static(path)
            if not path.startswith("/api/"):
                raise HttpError(404, "Not found")
            if self.headers.get("X-SV") != "1" or not self._same_origin():
                raise HttpError(403, "Request not allowed.")
            return self._api(path, u.query)
        except HttpError as e:
            self._json(e.status, {"error": e.msg})
        except (ValueError, TypeError, KeyError, AttributeError) as e:
            self._json(400, {"error": str(e) if isinstance(e, ValueError) else "Bad request."})
        except (spot.SpotError, numista.NumistaError, update.UpdateError, crypto.CryptoError) as e:
            self._json(503, {"error": str(e)})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            import traceback
            traceback.print_exc()
            self._json(500, {"error": "Something went wrong on the server."})

    do_GET = do_POST = do_PUT = do_HEAD = _handle

    def _api(self, path, query):
        route = ROUTES.get((self.command if self.command != "HEAD" else "GET", path))
        if not route:
            raise HttpError(404, "Not found")
        fn, limit = route
        body = b""
        if limit:
            n = self.headers.get("Content-Length")
            if n is None or not n.isdigit():
                raise HttpError(411, "Length required")
            if int(n) > limit:
                raise HttpError(413, "That is too large.")
            body = self.rfile.read(int(n))
        elif self.command == "POST" and self.headers.get("Content-Length", "0") != "0":
            raise HttpError(400, "Unexpected body.")
        res = fn(self, parse_qs(query), body)
        obj, extra = res if isinstance(res, tuple) else (res, None)
        self._json(200, obj, extra)

    def _media(self, name):
        p = media.path_for(name)
        if not p:
            raise HttpError(404, "Not found")
        with open(p, "rb") as f:
            data = f.read()
        self._send(200, data, media.CTYPES[os.path.splitext(p)[1]],
                   {"Cache-Control": "private, max-age=31536000, immutable"})

    def _static(self, path):
        name = "index.html" if path in ("/", "") else path.lstrip("/")
        if name == "sw.js":
            src = open(os.path.join(STATIC, "sw.js"), encoding="utf-8").read()
            return self._send(200, ('const VERSION = %s;\n' % json.dumps(VERSION) + src).encode(),
                              "text/javascript; charset=utf-8", {"Cache-Control": "no-cache"})
        if "/" in name or "\\" in name or name.startswith(".") or name not in os.listdir(STATIC):
            raise HttpError(404, "Not found")
        with open(os.path.join(STATIC, name), "rb") as f:
            data = f.read()
        if name == "manifest.webmanifest":      # the installed app carries the owner's name too
            m = json.loads(data)
            m["name"], m["short_name"] = owner_name() + " Vault & Co. Ledger", owner_name() + " Vault"
            data = json.dumps(m).encode()
        ctype = "application/manifest+json" if name.endswith(".webmanifest") else \
            (mimetypes.guess_type(name)[0] or "application/octet-stream")
        if ctype.startswith("text/") or ctype.endswith("javascript"):
            ctype += "; charset=utf-8"
        self._send(200, data, ctype, {"Cache-Control": "no-cache"})


def _background(stop):
    last_gc = 0
    while not stop.wait(10):        # cheap checks; a new pace chosen in the app takes effect within seconds
        try:
            if spot.configured() and spot.due():
                spot.refresh()
        except Exception as e:      # keep going; due() backs off after a failure
            print("spot refresh failed:", e, file=sys.stderr)
        try:
            if numista.prices_due():
                numista.refresh_prices()
        except Exception as e:
            print("numista price refresh failed:", e, file=sys.stderr)
            db.set_setting("numista_prices_ts", time.time())
        try:
            if crypto.due():
                crypto.refresh()
        except Exception as e:
            print("crypto refresh failed:", e, file=sys.stderr)
            db.set_setting("crypto_ts", time.time())
        if time.time() - last_gc > 86400:
            last_gc = time.time()
            try:
                spot.thin_live()
                media.gc()
            except Exception as e:
                print("picture cleanup failed:", e, file=sys.stderr)


def make_server(host="127.0.0.1", port=0):
    db.init()
    try:
        numista.backfill_sizes()
    except Exception as e:
        print("picture sizes:", e, file=sys.stderr)
    try:
        numista.link_missing()
    except Exception as e:
        print("picture links:", e, file=sys.stderr)
    return ThreadingHTTPServer((host, port), Handler)


def main():
    host, port = os.environ.get("VAULT_HOST", "0.0.0.0"), int(os.environ.get("VAULT_PORT", "8000"))
    srv = make_server(host, port)
    stop = threading.Event()
    threading.Thread(target=_background, args=(stop,), daemon=True).start()
    threading.Thread(target=_update_watch, args=(stop,), daemon=True).start()
    m = auth.mode()
    if m == "setup":
        print("Open the app in a browser to choose a user name and password.", file=sys.stderr)
    elif m == "none":
        print("NOTE: no password is required. Keep this on a private network.", file=sys.stderr)
    signal.signal(signal.SIGTERM, lambda *a: threading.Thread(target=srv.shutdown).start())
    print("Smith Vault %s listening on %s:%d" % (VERSION, host, port), file=sys.stderr)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        srv.server_close()


if __name__ == "__main__":
    main()
