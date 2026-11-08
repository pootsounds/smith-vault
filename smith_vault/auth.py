"""Sign-in. The owner picks a user name and password on first use (or chooses no password).
Passwords are stored only as salted PBKDF2 hashes. A password in VAULT_PASSWORD (.env) is the
fallback until the owner sets their own, and never overrides it. Signed-in browsers hold a random
session token; only its hash is stored."""
import hashlib, hmac, os, re, secrets, time

from . import db

ITER = 600_000
SESSION_SECONDS = 30 * 86400
COOKIE = "sv_session"


def _hash(pw, salt):
    return hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, ITER)


def env_password():
    return os.environ.get("VAULT_PASSWORD") or ""


def mode():
    """'password', 'none' (the owner turned the password off), or 'setup' (not chosen yet)."""
    if db.get_setting("auth_user") and db.get_setting("auth_hash"):
        return "password"
    if db.get_setting("auth_mode") == "none":
        return "none"
    return "password" if env_password() else "setup"


def protected():
    return mode() == "password"


def username():
    return db.get_setting("auth_user", "")


def verify_password(pw):
    stored = db.get_setting("auth_hash")
    if stored:
        salt, h = stored.split("$")
        return hmac.compare_digest(_hash(pw, bytes.fromhex(salt)).hex(), h)
    ep = env_password()
    return bool(ep) and hmac.compare_digest(pw.encode("utf-8"), ep.encode("utf-8"))


def verify(user, pw):
    if not verify_password(pw):
        return False
    if db.get_setting("auth_hash"):      # with the owner's own login the user name must match too
        return hmac.compare_digest((user or "").strip().lower().encode("utf-8"), username().lower().encode("utf-8"))
    return True


def set_password(user, pw):
    user, pw = (user or "").strip(), pw or ""
    if not isinstance(pw, str) or not isinstance(user, str):
        raise ValueError("Enter a user name and password.")
    if not 1 <= len(user) <= 60 or re.search(r"[\x00-\x1f\x7f:]", user):
        raise ValueError("The user name must be 1 to 60 characters and cannot contain a colon.")
    if not 8 <= len(pw) <= 200:
        raise ValueError("The password must be at least 8 characters.")
    salt = secrets.token_bytes(16)
    with db.conn() as c:
        c.execute("insert or replace into settings values ('auth_user',?)", (user,))
        c.execute("insert or replace into settings values ('auth_hash',?)", (salt.hex() + "$" + _hash(pw, salt).hex(),))
        c.execute("delete from settings where k='auth_mode'")
        c.execute("delete from sessions")


def set_none():
    with db.conn() as c:
        c.execute("delete from settings where k in ('auth_user','auth_hash')")
        c.execute("insert or replace into settings values ('auth_mode','none')")
        c.execute("delete from sessions")


def _th(tok):
    return hashlib.sha256(tok.encode()).hexdigest()


def new_session():
    tok = secrets.token_urlsafe(32)
    now = time.time()
    with db.conn() as c:
        c.execute("delete from sessions where exp < ?", (now,))
        c.execute("insert into sessions values (?,?)", (_th(tok), now + SESSION_SECONDS))
    return tok


def valid_session(tok):
    if not tok:
        return False
    with db.conn() as c:
        r = c.execute("select exp from sessions where h=?", (_th(tok),)).fetchone()
    return bool(r and r["exp"] > time.time())


def end_session(tok):
    if tok:
        with db.conn() as c:
            c.execute("delete from sessions where h=?", (_th(tok),))
