"""Copies of the records: made by themselves once a day, thinned out as they age, and a way back to each.

A copy is the whole database, checked and packed, and beside it a note of which added files belong to it. The files are kept
once, under the same name as in the app, since their name follows from their contents and they never change. Where the disk is
the same they take no space (a second name for the same file); on another disk they are copied.

Copies the app or somebody else made another way are listed too, but never cleared without being asked.
"""
import gzip
import json
import os
import re
import shutil
import sqlite3
import threading
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

from .db import MIGRATIONS, Conflict, connect, insert, migrate, one, rows, update

NAME = re.compile(r"^auto-(\d{8})-(\d{6})\.db\.gz$")
LOOSE = re.compile(r"^mono-[\w.-]+\.db$")
DAYS, WEEKS, MONTHS = 7, 5, 12                      # one a day, then one a week, then one a month
EVERY = timedelta(hours=20)                         # about daily, whenever the computer happens to be on
BUSY = threading.Lock()
FILES = "auto-files"                               # not "files", so clearing old ones can never reach the originals, whatever folder is chosen


def _said(conn):
    return {r["key"][7:]: r["value"] for r in rows(conn, "SELECT key, value FROM preference WHERE key LIKE 'backup.%'")}


def _say(conn, key, value):
    old = one(conn, "SELECT id FROM preference WHERE key=?", f"backup.{key}")
    update(conn, "preference", old["id"], value=value) if old else insert(conn, "preference", key=f"backup.{key}", value=value)


def folder(settings, said):
    return Path(said["folder"]) if said.get("folder") else settings.data_dir / "backups"


def _beside(where, relative):
    """Where the copy of an added file is: by its fingerprint, which is its name."""
    name = Path(relative).name
    return where / FILES / name[:2] / name


def _made(name):
    m = NAME.match(name)
    return datetime.strptime(m[1] + m[2], "%Y%m%d%H%M%S") if m else None


def listing(where):
    """[{name, at, size, auto, files, version, note}], the newest first."""
    out = []
    for p in where.glob("*") if where.is_dir() else []:
        auto = _made(p.name)
        if not p.is_file() or not (auto or LOOSE.match(p.name)):
            continue
        about = {}
        if auto:
            try:
                about = json.loads(p.with_name(p.name[:-6] + ".json").read_text())
            except (OSError, ValueError):
                pass
        out.append({"name": p.name, "at": (auto or datetime.fromtimestamp(p.stat().st_mtime)).isoformat(timespec="seconds"), "size": p.stat().st_size, "auto": bool(auto),
                    "files": len(about["files"]) if "files" in about else None, "items": about.get("items"), "version": about.get("version")})
    return sorted(out, key=lambda b: b["at"], reverse=True)


def keep(days, today):
    """Which of these moments are kept: the last of each of the newest days, then of each week, then of each month. The newest always is."""
    days, out = sorted(days, reverse=True), set()
    def last_of(key, most):
        seen = []
        for d in days:
            if key(d) not in seen:
                seen.append(key(d))
                if len(seen) > most:
                    break
                out.add(d)
    last_of(lambda d: d.date(), DAYS)
    last_of(lambda d: d.isocalendar()[:2], WEEKS)
    last_of(lambda d: (d.year, d.month), MONTHS)
    return out


def thin(where, today=None):
    """Clears copies this module made that are no longer kept, and files no copy needs. Returns how many copies went."""
    mine = {_made(p.name): p for p in where.glob("auto-*.db.gz") if _made(p.name)}
    stay, gone = keep(mine, today or date.today()), 0
    for at, p in mine.items():
        if at not in stay:
            p.unlink()
            p.with_name(p.name[:-6] + ".json").unlink(missing_ok=True)
            gone += 1
    needed = set()
    for at in stay:
        try:
            needed |= set(json.loads(mine[at].with_name(mine[at].name[:-6] + ".json").read_text())["files"])
        except (OSError, ValueError, KeyError):
            return gone                             # what this copy needs isn't known, so no file is cleared
    for p in (where / FILES).glob("??/*"):
        if re.fullmatch(r"[0-9a-f]{64}", p.name) and p.name not in needed:
            p.unlink()
    return gone


def make(settings, conn=None, at=None, clear=True):
    """One copy, now. Refuses to keep one that can't be read back."""
    own = conn is None
    conn = conn or connect(settings.db_path)
    try:
        with BUSY:
            where, at = folder(settings, _said(conn)), at or datetime.now()
            where.mkdir(parents=True, exist_ok=True)
            while (where / f"auto-{at:%Y%m%d-%H%M%S}.db.gz").exists():      # never over another one
                at += timedelta(seconds=1)
            name = f"auto-{at:%Y%m%d-%H%M%S}"
            raw, packed = where / f".{name}.part", where / f".{name}.gz.part"
            try:
                with closing(sqlite3.connect(raw)) as copy:
                    conn.backup(copy)
                    copy.execute("PRAGMA journal_mode=DELETE")
                    if copy.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                        raise Conflict("The copy could not be read back, so it was thrown away. The records themselves may be damaged.")
                    kept = sorted(r[0] for r in copy.execute("SELECT path FROM source WHERE kept=1 AND path!=''"))
                    about = {"version": copy.execute("PRAGMA user_version").fetchone()[0], "items": copy.execute("SELECT COUNT(*) FROM item").fetchone()[0], "files": [Path(p).name for p in kept]}
                missing = 0
                for relative in kept:
                    here, there = settings.data_dir / relative, _beside(where, relative)
                    if there.is_file():
                        continue
                    if not here.is_file():
                        missing += 1
                        continue
                    there.parent.mkdir(parents=True, exist_ok=True)
                    part = there.with_name(there.name + ".part")
                    part.unlink(missing_ok=True)
                    try:
                        os.link(here, part)
                    except OSError:
                        shutil.copyfile(here, part)
                    part.replace(there)
                with open(raw, "rb") as plain, gzip.open(packed, "wb", compresslevel=6) as out:
                    shutil.copyfileobj(plain, out, 1 << 20)
                packed.chmod(0o600)
                (where / f"{name}.json").write_text(json.dumps(about | {"missing": missing}))
                (where / f"{name}.json").chmod(0o600)
                packed.replace(where / f"{name}.db.gz")
            finally:
                raw.unlink(missing_ok=True)
                packed.unlink(missing_ok=True)
            if clear:
                thin(where, at.date())
            _say(conn, "last", at.isoformat(timespec="seconds"))
            _say(conn, "problem", "")
            return {"name": f"{name}.db.gz", "missing": missing, "files": len(kept)}
    finally:
        if own:
            conn.close()


def due(settings, said, moment=None):
    """Whether a copy is wanted now, going by the copies that are there, not by what was noted."""
    if said.get("on") == "0":
        return False
    newest = next((b["at"] for b in listing(folder(settings, said)) if b["auto"]), None)
    return not newest or (moment or datetime.now()) - datetime.fromisoformat(newest) > EVERY


def tend(settings):
    """Called every so often while the app runs. A failure is written down and shown, never swallowed."""
    with closing(connect(settings.db_path)) as conn:
        if not one(conn, "SELECT id FROM item LIMIT 1") and not one(conn, "SELECT id FROM source LIMIT 1"):
            return None                             # nothing to lose yet
        if not due(settings, _said(conn)):
            return None
        try:
            return make(settings, conn)
        except Exception as e:                      # a full disk, a folder that is gone: said on the page
            _say(conn, "problem", f"{date.today()}: {e}"[:300])
            return None


def _find(where, name):
    if not (NAME.match(name) or LOOSE.match(name)) or not (where / name).is_file():
        raise Conflict("That copy isn't there any more.")
    return where / name


def _unfinished(path):
    """Whether changes to this copy are still in a file beside it."""
    wal = path.with_name(path.name + "-wal")
    return wal.is_file() and wal.stat().st_size > 0


def restore(settings, conn, name):
    """Puts the records back to how a copy has them, after making a copy of how they are now."""
    said = _said(conn)
    where = folder(settings, said)
    path = _find(where, name)
    before = make(settings, conn, clear=False)          # clearing now could take the very copy that is wanted
    with BUSY:
        raw = where / f".restore-{os.getpid()}.part"
        try:
            if name.endswith(".gz"):
                with gzip.open(path, "rb") as packed, open(raw, "wb") as out:
                    shutil.copyfileobj(packed, out, 1 << 20)
            else:
                with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro{'' if _unfinished(path) else '&immutable=1'}", uri=True)) as old, closing(sqlite3.connect(raw)) as out:
                    old.backup(out)
            with closing(sqlite3.connect(raw)) as copy:
                version = copy.execute("PRAGMA user_version").fetchone()[0]
                if copy.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or not version:
                    raise Conflict("That copy is damaged. Nothing was changed.")
                if version > len(MIGRATIONS):
                    raise Conflict("That copy is from a newer version of the app. Nothing was changed.")
                copy.backup(conn)
        except (sqlite3.DatabaseError, OSError, EOFError) as e:
            raise Conflict(f"That copy could not be read ({e}). Your records are as they were in {before['name']}.") from e
        finally:
            raw.unlink(missing_ok=True)
        conn.execute("PRAGMA journal_mode=WAL")
        migrate(conn)
        back, missing = 0, 0
        for r in rows(conn, "SELECT path FROM source WHERE kept=1 AND path!=''"):
            here, there = settings.data_dir / r["path"], _beside(where, r["path"])
            if here.is_file():
                continue
            if not there.is_file():
                missing += 1
                continue
            here.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(there, here)
            back += 1
        for key in ("folder", "on"):                # where copies go is about this computer, not about the records
            _say(conn, key, said.get(key, "" if key == "folder" else "1"))
        _say(conn, "last", datetime.now().isoformat(timespec="seconds"))
        _say(conn, "problem", "")
    return {"before": before["name"], "files_back": back, "files_missing": missing}


def remove(settings, conn, names):
    where = folder(settings, _said(conn))
    paths = [_find(where, n) for n in names]
    newest = next((b["name"] for b in listing(where) if b["auto"]), None)
    if newest in names:
        raise Conflict("The newest copy stays.")
    for p in paths:
        for extra in ("-wal", "-shm"):
            p.with_name(p.name + extra).unlink(missing_ok=True)
        if NAME.match(p.name):
            p.with_name(p.name[:-6] + ".json").unlink(missing_ok=True)
        p.unlink()
    thin(where)
    return len(paths)


def choose(settings, conn, on, path):
    """Where copies go and whether they are made. A folder must be there already, or its parent, so a typing mistake isn't followed."""
    if path:
        p = Path(path).expanduser()
        if not p.is_absolute() or not (p.is_dir() or p.parent.is_dir()):
            raise Conflict("Write the full path of a folder that is there, such as /media/you/disk/records.")
        own = settings.data_dir.resolve()
        if p.resolve() == own or p.resolve() == own / "files" or own / "files" in p.resolve().parents:
            raise Conflict("Choose a folder of its own for the copies, apart from the app's data.")
        try:
            p.mkdir(exist_ok=True)
            (p / ".try").write_text("")
            (p / ".try").unlink()
        except OSError as e:
            raise Conflict(f"The app can't write there: {e.strerror}.") from e
        path = str(p)
    _say(conn, "folder", path or "")
    _say(conn, "on", str(int(on)))


def overview(settings, conn):
    said = _said(conn)
    where = folder(settings, said)
    there = listing(where)
    disk = shutil.disk_usage(where if where.is_dir() else settings.data_dir)
    try:
        same = (where if where.is_dir() else where.parent).stat().st_dev == settings.data_dir.stat().st_dev
    except OSError:
        same = None
    return {"on": said.get("on") != "0", "folder": str(where), "own": bool(said.get("folder")), "problem": said.get("problem") or None, "copies": there, "same_disk": same, "free": disk.free, "total": disk.total,
            "keeps": {"days": DAYS, "weeks": WEEKS, "months": MONTHS}, "loose": sum(b["size"] for b in there if not b["auto"])}


def stale(settings, conn, moment=None):
    """What is wrong with the copies, in words, or None. For the reminders."""
    said = _said(conn)
    if said.get("problem"):
        return f"The last backup failed. {said['problem']}"
    if said.get("on") == "0":
        return None
    newest = next((b["at"] for b in listing(folder(settings, said)) if b["auto"]), None)
    if newest and (moment or datetime.now()) - datetime.fromisoformat(newest) > timedelta(days=4):
        return f"The last backup is from {newest[:10]}"
    return None
