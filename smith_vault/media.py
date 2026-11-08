"""Pictures live on disk, not in the database. Files are validated by their first
bytes (never by the name or type the browser claims) and named by content hash."""
import base64, hashlib, os, re, time

from . import db

MAX_BYTES = 8_000_000
NAME_RE = re.compile(r"^(?:[0-9a-f]{32}|numista-\d{1,9}-obv)\.(?:jpg|png|webp)$")
URL_RE = re.compile(r"^/media/((?:[0-9a-f]{32}|numista-\d{1,9}-obv)\.(?:jpg|png|webp))$")
DATA_URL_RE = re.compile(r"^data:image/(?:jpeg|png|webp|gif);base64,([A-Za-z0-9+/=]+)$")
CTYPES = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}


def sniff(b):
    if b[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
        return ".webp"
    return None


def dimensions(b):
    """(width, height) of a JPEG, PNG or WebP read from its header, or None."""
    try:
        if b[:8] == b"\x89PNG\r\n\x1a\n":
            return int.from_bytes(b[16:20], "big"), int.from_bytes(b[20:24], "big")
        if b[:3] == b"\xff\xd8\xff":
            i = 2
            while i + 9 < len(b):
                if b[i] != 0xFF:
                    i += 1
                    continue
                m = b[i + 1]
                if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7 or m == 0xFF:
                    i += 1 if m == 0xFF else 2
                    continue
                n = int.from_bytes(b[i + 2:i + 4], "big")
                if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC):
                    return int.from_bytes(b[i + 7:i + 9], "big"), int.from_bytes(b[i + 5:i + 7], "big")
                i += 2 + n
        if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
            k = b[12:16]
            if k == b"VP8 ":
                return int.from_bytes(b[26:28], "little") & 0x3FFF, int.from_bytes(b[28:30], "little") & 0x3FFF
            if k == b"VP8L":
                v = int.from_bytes(b[21:25], "little")
                return (v & 0x3FFF) + 1, ((v >> 14) & 0x3FFF) + 1
            if k == b"VP8X":
                return int.from_bytes(b[24:27], "little") + 1, int.from_bytes(b[27:30], "little") + 1
    except Exception:
        pass
    return None


def store(b):
    if not b or len(b) > MAX_BYTES:
        raise ValueError("Pictures must be under 8 MB.")
    ext = sniff(b)
    if not ext:
        raise ValueError("Use a JPEG, PNG, or WebP picture.")
    name = hashlib.sha256(b).hexdigest()[:32] + ext
    p = os.path.join(db.media_dir(), name)
    if not os.path.exists(p):
        tmp = p + ".tmp"
        with open(tmp, "wb") as f:
            f.write(b)
        os.replace(tmp, p)
    return name


def store_named(name, b):
    """Numista pictures use a fixed name per catalogue type so they are shared."""
    if not NAME_RE.match(name) or not sniff(b) or len(b) > MAX_BYTES:
        raise ValueError("Not a usable picture.")
    p = os.path.join(db.media_dir(), name)
    with open(p + ".tmp", "wb") as f:
        f.write(b)
    os.replace(p + ".tmp", p)


def url_for(name):
    return "/media/" + name


def from_data_url(s):
    """Turn an embedded picture (from a backup) into a stored file; None if unusable."""
    m = DATA_URL_RE.match(s) if isinstance(s, str) and len(s) < 12_000_000 else None
    if not m:
        return None
    try:
        return url_for(store(base64.b64decode(m.group(1), validate=True)))
    except ValueError:
        return None


def normalize(v):
    """Accept an existing /media/ url or a data URL; return a clean /media/ url or None."""
    if isinstance(v, str) and URL_RE.match(v):
        return v
    return from_data_url(v)


def path_for(name):
    if not NAME_RE.match(name):
        return None
    p = os.path.join(db.media_dir(), name)
    return p if os.path.isfile(p) else None


def read_as_data_url(url):
    m = URL_RE.match(url or "")
    p = path_for(m.group(1)) if m else None
    if not p:
        return None
    with open(p, "rb") as f:
        ext = os.path.splitext(p)[1]
        return "data:%s;base64,%s" % (CTYPES[ext], base64.b64encode(f.read()).decode())


def referenced():
    used = set()
    for it in db.all_items():
        for v in (it.get("img"), (it.get("nimg") or {}).get("file")):
            if isinstance(v, str):
                m = URL_RE.match(v) or URL_RE.match(url_for(v))
                if m:
                    used.add(m.group(1))
    for v in db.get_json("typeImg", {}).values():
        m = URL_RE.match(v) if isinstance(v, str) else None
        if m:
            used.add(m.group(1))
    return used


def gc(grace=3600):
    """Delete pictures nothing points to. Recent files are kept: an upload comes
    just before the item that uses it is saved."""
    used, removed, now = referenced(), 0, time.time()
    for f in os.listdir(db.media_dir()):
        p = os.path.join(db.media_dir(), f)
        if f in used or not os.path.isfile(p):
            continue
        if f.endswith(".tmp") or now - os.path.getmtime(p) > grace:
            try:
                os.remove(p)
                removed += 1
            except OSError:
                pass
    return removed
