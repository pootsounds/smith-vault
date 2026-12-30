"""Small outbound HTTPS client on the standard library. Never follows redirects,
only speaks https, and caps the size of what it reads."""
import json, urllib.error, urllib.parse, urllib.request


class TooLarge(Exception):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


_opener = urllib.request.build_opener(_NoRedirect)


class Resp:
    def __init__(self, status, body, ctype, location=""):
        self.status, self.body, self.ctype, self.location = status, body, ctype, location


def post_json(url, data, timeout=20, max_bytes=1_000_000):
    """POST with a JSON body, for read-only lookups on services that only answer POST."""
    return get(url, {"Content-Type": "application/json"}, None, timeout, max_bytes, json.dumps(data).encode())


def get(url, headers=None, params=None, timeout=20, max_bytes=1_000_000, data=None):
    if not url.startswith("https://"):
        raise ValueError("Only https addresses are allowed.")
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, data=data, headers={"User-Agent": "smith-vault", **(headers or {})})
    try:
        r = _opener.open(req, timeout=timeout)
    except urllib.error.HTTPError as e:   # 3xx (not followed), 4xx, 5xx still carry a status
        r = e
    with r:
        body = r.read(max_bytes + 1)
        ctype = r.headers.get("Content-Type", "")
        location = r.headers.get("Location", "") or ""
        status = getattr(r, "status", None) or r.getcode()
    if len(body) > max_bytes:
        raise TooLarge()
    return Resp(status, body, ctype, location)
