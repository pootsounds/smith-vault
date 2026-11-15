"""Finds a company's logo from its own website, for private stock.

Only https, only public addresses (checked on every hop, including redirects, which are
followed by hand at most four times), size caps, and only JPEG, PNG or WebP pictures are kept
(a PNG inside a .ico file is taken out; SVG is never stored). The picture is saved in
data/media like any other picture."""
import html.parser, ipaddress, os, re, socket
from urllib.parse import urljoin, urlparse

from . import httpc, media

ALLOW_PRIVATE = os.environ.get("SPOT_ALLOW_PRIVATE") == "1"
HOST_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
UA = {"User-Agent": "Mozilla/5.0 (compatible; smith-vault logo finder)", "Accept": "text/html,image/*;q=0.9,*/*;q=0.5"}


class LogoError(Exception):
    pass


def site_url(v):
    """'fcbank.com', 'www.fcbank.com/about' or 'https://fcbank.com' -> 'https://fcbank.com/...' or LogoError."""
    v = str(v or "").strip()
    if not v or len(v) > 300:
        raise LogoError("Enter the company's website, like fcbank.com.")
    if "://" not in v:
        v = "https://" + v
    u = urlparse(v)
    host = (u.hostname or "").lower()
    if u.scheme not in ("http", "https") or not HOST_RE.match(host) or u.username or u.password or (u.port not in (None, 443)):
        raise LogoError("That does not look like a website address.")
    return "https://" + host + (u.path or "/") + ("?" + u.query if u.query else "")


def _public(host):
    if ALLOW_PRIVATE:
        return
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError:
        raise LogoError("Could not find that website.")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if not ip.is_global:
            raise LogoError("That website points to a private network, so it is not allowed.")


def fetch(url, max_bytes):
    """GET with redirects followed by hand, each hop https and public. Returns (final_url, Resp)."""
    for _ in range(5):
        u = urlparse(url)
        if u.scheme != "https" or not u.hostname or (u.port not in (None, 443)):
            raise LogoError("The website sent us somewhere that is not a secure (https) address.")
        _public(u.hostname)
        try:
            r = httpc.get(url, headers=UA, timeout=12, max_bytes=max_bytes)
        except httpc.TooLarge:
            raise LogoError("The website sent more than expected.")
        except (OSError, ValueError):
            raise LogoError("Could not reach that website.")
        if r.status in (301, 302, 303, 307, 308) and r.location:
            url = urljoin(url, r.location)
            continue
        return url, r
    raise LogoError("The website kept redirecting.")


class _Links(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.found = []                 # (score, href)

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "link" and a.get("href"):
            rel = a.get("rel", "").lower()
            if "icon" not in rel:
                return
            if a.get("type", "").lower() == "image/svg+xml" or a["href"].lower().split("?")[0].endswith(".svg") or "mask-icon" in rel:
                return
            m = re.search(r"(\d+)x(\d+)", a.get("sizes", ""))
            size = int(m.group(1)) if m else (180 if "apple-touch" in rel else 32)
            self.found.append((size + (1000 if "apple-touch" in rel else 0), a["href"]))


def png_from_ico(b):
    """The largest PNG stored inside a .ico file, or None (older .ico files hold bitmaps, which we skip)."""
    if b[:4] != b"\x00\x00\x01\x00":
        return None
    n = int.from_bytes(b[4:6], "little")
    best = None
    for k in range(min(n, 32)):
        e = b[6 + 16 * k:22 + 16 * k]
        if len(e) < 16:
            break
        size, off = int.from_bytes(e[8:12], "little"), int.from_bytes(e[12:16], "little")
        part = b[off:off + size]
        if part[:8] == b"\x89PNG\r\n\x1a\n" and (best is None or len(part) > len(best)):
            best = part
    return best


def _picture(url):
    try:
        _, r = fetch(url, 3_000_000)
    except LogoError:
        return None
    if r.status != 200:
        return None
    b = r.body
    if not media.sniff(b):
        b = png_from_ico(b)
    if not b or not media.sniff(b):
        return None
    wh = media.dimensions(b) or (0, 0)
    return b, wh


def find(site):
    """Returns {"img": "/media/...", "w", "h", "site"} or raises LogoError."""
    start = site_url(site)
    final, page = fetch(start, 1_500_000)
    cands = []
    if page.status == 200 and "html" in (page.ctype or "").lower():
        p = _Links()
        try:
            p.feed(page.body.decode("utf-8", "replace")[:1_500_000])
        except Exception:
            pass
        cands = [urljoin(final, h) for _, h in sorted(p.found, key=lambda x: -x[0])]
    root = "https://" + urlparse(final).hostname + "/"
    cands += [root + "apple-touch-icon.png", root + "favicon.ico"]
    best = None
    seen = set()
    for c in cands[:8]:
        if c in seen or not c.startswith("https://"):
            continue
        seen.add(c)
        got = _picture(c)
        if not got:
            continue
        if best is None or got[1][0] > best[1][0]:
            best = got
        if got[1][0] >= 120:
            break
    if not best:
        raise LogoError("No usable logo was found on that website. You can add your own picture instead.")
    name = media.store(best[0])
    return {"img": media.url_for(name), "w": best[1][0], "h": best[1][1], "site": start}
