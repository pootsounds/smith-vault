"""SQLite storage. Items are kept as one JSON document each so the app can add
fields without a migration. The data folder also holds saved API keys, so it is
private to the service user."""
import contextlib, json, os, sqlite3, time


def data_dir():
    return os.environ.get("DATA_DIR") or os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")


def media_dir():
    return os.path.join(data_dir(), "media")


def backup_dir():
    return os.path.join(data_dir(), "backups")


SCHEMA = """
create table if not exists items(id integer primary key, data text not null, updated real);
create table if not exists settings(k text primary key, v text);
create table if not exists sessions(h text primary key, exp real);
create table if not exists type_cache(id integer primary key, ts real, body text);
create table if not exists spot_history(
 ts real primary key, gold real, silver real, platinum real, palladium real, source text);
"""


@contextlib.contextmanager
def conn():
    c = sqlite3.connect(os.path.join(data_dir(), "vault.db"), timeout=15)
    c.row_factory = sqlite3.Row
    try:
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()


def init():
    for d in (data_dir(), media_dir(), backup_dir()):
        os.makedirs(d, exist_ok=True)
    try:
        os.chmod(data_dir(), 0o700)
    except OSError:
        pass
    with conn() as c:
        c.execute("pragma journal_mode=wal")
        c.executescript(SCHEMA)
        c.execute("insert or ignore into settings values('rev','1')")


def get_setting(k, default=None):
    with conn() as c:
        r = c.execute("select v from settings where k=?", (k,)).fetchone()
    return r["v"] if r else default


def set_setting(k, v):
    with conn() as c:
        c.execute("insert or replace into settings values (?,?)", (k, str(v)))


def get_json(k, default):
    try:
        v = json.loads(get_setting(k, "null"))
    except ValueError:
        v = None
    return default if v is None else v


def rev():
    return int(get_setting("rev", 1))


def bump(c):
    c.execute("update settings set v=cast(v as integer)+1 where k='rev'")


def all_items():
    with conn() as c:
        rows = c.execute("select data from items").fetchall()
    out = [json.loads(r["data"]) for r in rows]
    out.sort(key=lambda i: (i.get("added", 0), i["id"]), reverse=True)
    return out


def apply_sync(upserts, deletes, gp=None, type_img=None):
    """One transaction: save changed items, drop removed ones, bump the revision."""
    now = time.time()
    with conn() as c:
        for it in upserts:
            c.execute("insert or replace into items values (?,?,?)", (it["id"], json.dumps(it), now))
        for i in deletes:
            c.execute("delete from items where id=?", (i,))
        if gp is not None:
            c.execute("insert or replace into settings values ('gp',?)", (json.dumps(gp),))
        if type_img is not None:
            c.execute("insert or replace into settings values ('typeImg',?)", (json.dumps(type_img),))
        bump(c)
    return rev()


def replace_all(items, gp, type_img):
    now = time.time()
    with conn() as c:
        c.execute("delete from items")
        for it in items:
            c.execute("insert into items values (?,?,?)", (it["id"], json.dumps(it), now))
        c.execute("insert or replace into settings values ('gp',?)", (json.dumps(gp),))
        c.execute("insert or replace into settings values ('typeImg',?)", (json.dumps(type_img),))
        bump(c)
    return rev()


def update_item(iid, fn):
    """Read-modify-write one item. fn gets the dict and changes it in place."""
    with conn() as c:
        r = c.execute("select data from items where id=?", (iid,)).fetchone()
        if not r:
            return None
        it = json.loads(r["data"])
        fn(it)
        c.execute("update items set data=?, updated=? where id=?", (json.dumps(it), time.time(), iid))
        bump(c)
    return it


def backup_db(tag="manual", keep=14):
    """Consistent copy of the database using SQLite's own backup, newest `keep` kept."""
    os.makedirs(backup_dir(), exist_ok=True)
    name = "vault-%s-%s.db" % (time.strftime("%Y%m%d-%H%M%S"), "".join(ch for ch in tag if ch.isalnum() or ch == "-"))
    dest = os.path.join(backup_dir(), name)
    src = sqlite3.connect(os.path.join(data_dir(), "vault.db"), timeout=15)
    dst = sqlite3.connect(dest)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    try:
        os.chmod(dest, 0o600)
    except OSError:
        pass
    old = sorted(f for f in os.listdir(backup_dir()) if f.startswith("vault-") and f.endswith(".db"))
    for f in old[:-keep]:
        try:
            os.remove(os.path.join(backup_dir(), f))
        except OSError:
            pass
    return dest
