"""Photos as witnesses of where you were, read in place: only the few details at the start of each file, never the picture.

A position in a photo is a claim. It may come from somebody else's phone, from a picture saved off the internet, or from a
position the phone had remembered from earlier. So each one is held against everything else that is known: the trackers at
that moment, how far you would have had to travel, whose camera it usually is, and the photo's own clocks.
"""
import os
import time
import warnings
from bisect import bisect_left
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PIL import Image

from . import whereabouts
from .db import Conflict, insert, now, one, rows
from .timeline import metres

warnings.filterwarnings("ignore", category=Image.DecompressionBombWarning)        # only the start of the file is read, never the picture
PICTURES = {".jpg", ".jpeg", ".heic", ".heif", ".png", ".tif", ".tiff", ".webp", ".dng"}
AGREES = 400                    # metres within which two sources mean the same place
APART = 2000                    # and beyond which they contradict each other
FAST = 280                      # metres a second. Nobody gets from one place to the other faster than an airliner
STALE = 900                     # seconds between the camera's clock and the position's, after which the position is an old one
ENOUGH = 5                      # photos of one camera that could be checked before it says whose it is
STATES = {"confirmed": "Another source agrees", "likely": "Nothing against it", "open": "Can’t be checked", "elsewhere": "You were somewhere else", "flawed": "The details don’t hold", "yes": "You said so", "no": "You said not"}
USABLE = {"yes", "confirmed", "likely"}


# Reading

def _degrees(values, ref):
    d, m, s = (float(v) for v in values)
    return round((d + m / 60 + s / 3600) * (-1 if str(ref).strip("\0 ") in ("S", "W") else 1), 6)


def _moment(taken, offset, clock, day, lon):
    """(seconds since 1970, by how much that may be off, seconds between the two clocks). A camera writes only local time."""
    if offset:
        try:
            sign, (h, m) = -1 if offset[0] == "-" else 1, offset.strip("+-\0 ").split(":")[:2]
            zone = sign * (int(h) * 60 + int(m))
        except ValueError:
            offset = None
    sun, late = lon / 15 * 60, None                             # minutes from UTC by the sun, good to about two hours
    here = taken.astimezone().utcoffset().total_seconds() / 60          # this computer's zone on that day
    if clock:
        try:
            h, m, s = (float(v) for v in clock)
            at = datetime.strptime(day.strip("\0 "), "%Y:%m:%d") if day else datetime(taken.year, taken.month, taken.day)
            gap = (taken - at).total_seconds() / 60 - (h * 60 + m + s / 60)
            gap = min((gap - 1440, gap, gap + 1440), key=lambda g: abs(g - (zone if offset else sun)))      # older phones leave the day out or write the local one
            near = here if abs(gap - here) <= 15 else round(gap / 30) * 30
            if offset:
                late = abs(gap - zone) * 60
            elif abs(near - sun) <= 150 and (near == here or abs(gap - near) <= 4):
                zone, offset, late = near, "position", abs(gap - near) * 60
            elif abs(gap - sun) < 60 * 24 * 60:                 # an old position, or a clock that is wrong
                late = abs(gap - (here if abs(here - sun) <= 110 else sun)) * 60
        except (ValueError, TypeError):
            pass
    if offset:
        return int((taken - timedelta(minutes=zone)).replace(tzinfo=timezone.utc).timestamp()), 120, late and int(late)
    if abs(here - sun) <= 110:
        return int(taken.timestamp()), 300, late and int(late)
    return int((taken - timedelta(hours=round(sun / 60))).replace(tzinfo=timezone.utc).timestamp()), 5400, late and int(late)


def details(path):
    """What one file says, or None without a position, or False when it can't be opened."""
    try:
        with Image.open(path) as image:                         # reads the start of the file only
            exif = image.getexif()
            gps = exif.get_ifd(0x8825)
            if 2 not in gps or 4 not in gps:
                return None
            more = exif.get_ifd(0x8769)
    except Exception:                                           # whatever a broken picture throws
        return False
    try:
        lat, lon = _degrees(gps[2], gps.get(1)), _degrees(gps[4], gps.get(3))
        if not (abs(lat) <= 90 and abs(lon) <= 180) or lat != lat or lon != lon:
            return None
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    clean = lambda v: " ".join(str(v or "").replace("\0", " ").split())[:80]
    make, model = clean(exif.get(271)), clean(exif.get(272))
    out = {"taken": "", "ts": None, "fuzz": None, "late": None, "lat": lat, "lon": lon, "acc": None, "software": clean(exif.get(305)),
           "camera": model if model.lower().startswith(make.lower().split(" ")[0]) or not make else f"{make.split(' ')[0].title()} {model}".strip()}
    try:
        out["acc"] = max(0, min(int(float(gps[31])), 10 ** 7))
    except (KeyError, TypeError, ValueError, ZeroDivisionError, OverflowError):
        pass
    try:
        taken = datetime.strptime(clean(more.get(36867)), "%Y:%m:%d %H:%M:%S")          # not the day the file was changed
        if 1990 < taken.year <= datetime.now().year + 1:
            out["taken"] = taken.isoformat()
            out["ts"], out["fuzz"], out["late"] = _moment(taken, clean(more.get(36881)), gps.get(7), clean(gps.get(29)), lon)
    except (ValueError, OverflowError, OSError):
        pass
    return out


def add_folder(conn, path, data_dir):
    p = Path(path).expanduser()
    if not p.is_absolute() or not p.is_dir():
        raise Conflict("Write the full path of a folder that is there, such as /home/you/Pictures.")
    p = p.resolve()
    if p == data_dir or data_dir in p.parents:
        raise Conflict("That is the app's own folder.")
    for f in rows(conn, "SELECT path FROM shot_folder"):
        if p == Path(f["path"]) or Path(f["path"]) in p.parents:
            raise Conflict(f"Already looked through as part of {f['path']}.")
        if p in Path(f["path"]).parents:
            raise Conflict(f"{f['path']} is inside it. Remove that one first, then add this.")
    return insert(conn, "shot_folder", path=str(p), added_at=now())


def look(conn, folder_id, seconds=8):
    """Goes on where it stopped. {read, placed, left: folders still to go through}"""
    root, started, read, placed, left = one(conn, "SELECT * FROM shot_folder WHERE id=?", folder_id)["path"], time.monotonic(), 0, 0, 0
    if not os.path.isdir(root):
        raise Conflict("That folder can't be reached right now. Nothing was changed.")
    known, there = {r["path"]: r for r in rows(conn, "SELECT * FROM shot_dir WHERE folder_id=?", folder_id)}, set()
    with ThreadPoolExecutor(4) as pool:
        for where, inside, names in os.walk(root):
            inside[:] = sorted(d for d in inside if not d.startswith("."))
            there.add(where)
            old, stamp = known.get(where), os.stat(where).st_mtime
            same = old and old["mtime"] == stamp
            if same and old["upto"] is None:
                continue
            if time.monotonic() - started > seconds:
                left += 1
                continue
            names = sorted(n for n in names if not n.startswith(".") and os.path.splitext(n)[1].lower() in PICTURES)
            files, found, broken = (old["files"], old["placed"], old["broken"]) if same else (0, 0, 0)
            at, upto = bisect_left(names, old["upto"] + "\0") if same else 0, None
            while at < len(names):
                if time.monotonic() - started > seconds:
                    upto, left = names[at - 1] if at else "", left + 1
                    break
                some = [os.path.join(where, n) for n in names[at:at + 400]]
                said = list(pool.map(details, some))
                at += len(some)
                files, broken, read = files + len(some), broken + sum(s is False for s in said), read + len(some)
                good = [(folder_id, p, *(s[k] for k in ("taken", "ts", "fuzz", "late", "lat", "lon", "acc", "camera", "software"))) for p, s in zip(some, said) if s]
                conn.execute("BEGIN IMMEDIATE")
                conn.executemany("INSERT OR IGNORE INTO shot (folder_id,path,taken,ts,fuzz,late,lat,lon,acc,camera,software) VALUES (?,?,?,?,?,?,?,?,?,?,?)", good)
                conn.execute("COMMIT")
                found, placed = found + len(good), placed + len(good)
            conn.execute("INSERT INTO shot_dir (folder_id,path,mtime,upto,files,placed,broken) VALUES (?,?,?,?,?,?,?) ON CONFLICT(path) DO UPDATE SET "
                         "mtime=excluded.mtime, upto=excluded.upto, files=excluded.files, placed=excluded.placed, broken=excluded.broken", (folder_id, where, stamp, upto, files, found, broken))
    if not left:
        conn.executemany("DELETE FROM shot_dir WHERE id=?", [(r["id"],) for p, r in known.items() if p not in there])
        conn.execute("UPDATE shot_folder SET read_at=? WHERE id=?", (now(), folder_id))
    return {"read": read, "placed": placed, "left": left}


# Judging

def far(m):
    return f"{m / 1609.344:,.0f} miles" if m >= 16093 else f"{m / 1609.344:.1f} miles" if m >= 800 else f"{round(m * 3.281 / 10) * 10:,} feet"


def judge(conn, tracks):
    """{id: photo with state, why, metres and by}. tracks: whereabouts.tracks()"""
    found = rows(conn, "SELECT * FROM shot")
    here = {(p["taken"], round(p["lat"], 4), round(p["lon"], 4)) for p in found}
    for s in rows(conn, "SELECT id, name, occurred_at, lat, lon FROM source WHERE lat IS NOT NULL AND length(occurred_at)>15 AND kind IN ('photo','receipt','document')"):
        if (s["occurred_at"], round(s["lat"], 4), round(s["lon"], 4)) not in here:          # added as a document: known by minus its number
            found.append({"id": -s["id"], "folder_id": None, "path": s["name"], "taken": s["occurred_at"], "ts": int(datetime.fromisoformat(s["occurred_at"]).timestamp()), "fuzz": 300, "late": None,
                          "lat": s["lat"], "lon": s["lon"], "acc": None, "camera": "", "software": "", "said": None})
    found.sort(key=lambda p: p["ts"] or 0)
    told, seen = {c["name"]: c["mine"] for c in rows(conn, "SELECT name, mine FROM camera")}, defaultdict(lambda: {"agree": 0, "against": 0, "photos": 0, "first": None, "last": None})
    for p in found:
        p["state"], p["why"], p["by"], p["metres"], p["fair"] = None, "", None, None, False
        c = seen[p["camera"]]
        c["photos"] += 1
        if p["taken"]:
            c["first"], c["last"] = min(c["first"] or p["taken"], p["taken"]), max(c["last"] or p["taken"], p["taken"])
        if abs(p["lat"]) < .01 and abs(p["lon"]) < .01:
            p["state"], p["why"] = "flawed", "The position is zero, which phones write when they have none"
        elif p["ts"] is None:
            p["state"], p["why"] = "flawed", "It doesn’t say when it was taken, so it proves nothing about you"
        elif p["late"] and p["late"] > STALE:
            p["state"], p["why"] = "flawed", f"The position is {_long(p['late'])} older than the photo, so it was remembered from before"
        elif p["acc"] and p["acc"] > APART:
            p["state"], p["why"] = "flawed", f"The phone knew its position only to within {far(p['acc'])}"
        if p["state"]:
            continue
        best = whereabouts.compare(tracks, p["ts"], p["lat"], p["lon"], p["fuzz"], p["acc"] or 0)
        if best:
            p["metres"], p["by"], p["fair"] = best["metres"], best["app"], best["gap"] == 0 and not best["lent"]
            if best["says"] == "agrees":
                p["state"], p["why"] = "confirmed", f"{best['app']} had you {'there' if best['metres'] < 60 else far(best['metres']) + ' away'} at that moment"
                c["agree"] += p["fair"]                         # a lent position can't disagree, so it says nothing about the camera
            elif best["says"] == "against":
                p["state"] = "elsewhere"
                p["why"] = f"{best['app']} had you {far(best['metres'])} away at that moment" if best["gap"] == 0 else f"{best['app']} had you {far(best['metres'])} away {_long(best['gap'])} {'before' if best['before'] else 'after'}, and nobody travels that fast"
                c["against"] += 1
    cameras = {}
    for name, c in seen.items():
        checked = c["agree"] + c["against"]
        share = c["agree"] / checked if checked else None
        cameras[name] = {**c, "name": name, "checked": checked, "said": told.get(name), "mine": bool(told[name]) if name in told else None if not name or checked < ENOUGH else True if share >= .7 else False if share <= .3 else None}
    for p in found:
        c = cameras[p["camera"]]
        if p["said"] is not None:
            p["state"], p["why"] = ("yes", "You said you were there") if p["said"] else ("no", "You said you weren’t there")
        elif p["state"] is None:
            if c["mine"]:
                p["state"], p["why"] = "likely", "Taken with your camera" if c["said"] else f"{c['agree']} of the {c['checked']} photos of this camera that could be checked agree with your trackers"
            elif c["mine"] is False:
                p["state"], p["why"] = "elsewhere", "You said this camera isn’t yours" if c["said"] is not None else f"Taken with somebody else’s camera: {c['against']} of its {c['checked']} checked photos were made where you weren’t"
            else:
                p["state"], p["why"] = "open", "It names no camera, as pictures saved from the internet or a message often don’t" if not p["camera"] else "Nothing else says where you were then, and whose camera this is isn’t known"
        elif p["state"] == "confirmed" and c["said"] == 0:
            p["why"] += ", so you were there with whoever took it"
    # Two of your own photos that nobody could have taken one after the other: the one that fits neither neighbour is wrong
    good = [p for p in found if p["state"] == "likely"]
    own = [p for p in found if p["state"] in USABLE]
    at = {p["id"]: n for n, p in enumerate(own)}
    for p in good:
        n = at[p["id"]]
        near = [q for q in (own[n - 1] if n else None, own[n + 1] if n + 1 < len(own) else None) if q and abs(q["ts"] - p["ts"]) < 6 * 3600]
        if len(near) == 2 and all(_too_fast(p, q) for q in near):
            p["state"], p["why"] = "elsewhere", f"Your photos just before and after it were taken {far(min(metres((p['lat'], p['lon']), (q['lat'], q['lon'])) for q in near))} away"
    return {p["id"]: p for p in found}, cameras


def _too_fast(p, q):
    off, span = metres((p["lat"], p["lon"]), (q["lat"], q["lon"])), abs(p["ts"] - q["ts"]) + min(p["fuzz"], 600) + min(q["fuzz"], 600)
    return off > 20000 and off / span > FAST


def _long(seconds):
    m = round(seconds / 60)
    return f"{m} minutes" if m < 90 else f"{round(m / 60)} hours" if m < 2880 else f"{round(m / 1440)} days"


def folders(conn):
    return rows(conn, "SELECT f.*, COALESCE(SUM(d.files),0) files, COALESCE(SUM(d.placed),0) placed, COALESCE(SUM(d.broken),0) broken, SUM(d.upto IS NOT NULL) partly, (SELECT COUNT(*) FROM shot s WHERE s.folder_id=f.id) photos "
                "FROM shot_folder f LEFT JOIN shot_dir d ON d.folder_id=f.id GROUP BY f.id ORDER BY f.path")
