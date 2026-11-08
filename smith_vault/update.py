"""Update from GitHub. The install is a git clone, so updating is: back up the database,
fetch, fast-forward, restart. It never discards local changes: if the clone has been
edited by hand, the update stops and says so.

Command line:  python -m smith_vault.update [--check]
"""
import os, subprocess, sys

from . import db

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class UpdateError(Exception):
    pass


def _git(*args, timeout=90):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_SSH_COMMAND=os.environ.get(
        "GIT_SSH_COMMAND", "ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new"))
    try:
        p = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=timeout, env=env)
    except FileNotFoundError:
        raise UpdateError("git is not installed on this server.")
    except subprocess.TimeoutExpired:
        raise UpdateError("GitHub did not answer in time.")
    if p.returncode != 0:
        raise UpdateError((p.stderr or p.stdout or "git failed").strip().splitlines()[-1][:300])
    return p.stdout.strip()


def is_repo():
    return os.path.isdir(os.path.join(ROOT, ".git"))


def version():
    v = "0"
    try:
        with open(os.path.join(ROOT, "VERSION"), encoding="utf-8") as f:
            v = f.read().strip() or "0"
    except OSError:
        pass
    if is_repo():
        try:
            v += "+" + _git("rev-parse", "--short", "HEAD", timeout=10)
        except UpdateError:
            pass
    return v


def enabled():
    """The in-app button is only offered when a login is set and this is a git clone."""
    return is_repo() and bool(os.environ.get("VAULT_PASSWORD")) and os.environ.get("VAULT_ALLOW_UPDATE", "1") != "0"


def check():
    if not is_repo():
        raise UpdateError("This install is not a git clone, so it cannot update itself.")
    _git("fetch", "--quiet", "origin")
    up = _git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    behind = int(_git("rev-list", "--count", "HEAD.." + up))
    ahead = int(_git("rev-list", "--count", up + "..HEAD"))
    out = {"behind": behind, "ahead": ahead, "current": version(), "changes": []}
    if behind:
        out["changes"] = _git("log", "--format=%s", "-n", "10", "HEAD.." + up).splitlines()
    return out


def apply():
    info = check()
    if info["ahead"]:
        raise UpdateError("This server has changes of its own that GitHub does not, so it will not update itself.")
    if not info["behind"]:
        return {"updated": False, **info}
    if _git("status", "--porcelain", "--untracked-files=no"):
        raise UpdateError("Files in the install folder were edited by hand, so the update was stopped.")
    db.init()
    backup = db.backup_db("before-update")
    _git("merge", "--ff-only", "@{u}")
    return {"updated": True, "backup": os.path.basename(backup), "version": version(), "changes": info["changes"]}


if __name__ == "__main__":
    try:
        r = check() if "--check" in sys.argv else apply()
    except UpdateError as e:
        print("Update stopped:", e)
        sys.exit(1)
    print(r)
