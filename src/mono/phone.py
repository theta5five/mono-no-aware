"""What OwnTracks on a phone sends. Each phone has its own key, which can only add positions and read nothing."""
import hashlib
import json
import time

from .db import insert, now, one, rows, update
from .prefs import prefs

LIMIT = 1_000_000                               # bytes. A picture sent with a point of interest stays below it


def hashed(key):
    return hashlib.sha256(key.encode()).hexdigest()


def known(conn, key):
    return one(conn, "SELECT * FROM phone WHERE key_hash=?", hashed(key)) if key else None


def _number(value, lo, hi):
    return value if type(value) in (int, float) and lo <= value <= hi else None


def position(m):
    """A position in a message, or None. Entering or leaving a region carries one too."""
    lat, lon, tst = _number(m.get("lat"), -90, 90), _number(m.get("lon"), -180, 180), _number(m.get("tst"), 1_000_000_000, time.time() + 86400)
    if m.get("_type") not in ("location", "transition") or lat is None or lon is None or tst is None or (lat == 0 and lon == 0):
        return None
    motion = m.get("motionactivities")
    acc = _number(m.get("acc"), 0, 10 ** 7)
    return {"tst": int(tst), "lat": lat, "lon": lon, "acc": None if acc is None else int(acc), "motion": ",".join(str(x)[:12] for x in motion[:4]) if isinstance(motion, list) else None}


def _region(conn, m):
    """A region set on the phone becomes a named place, unless there is one already."""
    from .timeline import metres
    lat, lon, name = _number(m.get("lat"), -90, 90), _number(m.get("lon"), -180, 180), str(m.get("desc") or "").split(":")[0].strip()[:80]
    rad = _number(m.get("rad"), 1, 5000)
    if lat is None or lon is None or not name or not rad:
        return 0
    if any(s["name"].lower() == name.lower() or metres((s["lat"], s["lon"]), (lat, lon)) < 50 for s in rows(conn, "SELECT * FROM spot")):
        return 0
    insert(conn, "spot", name=name, lat=lat, lon=lon, radius=int(max(50, rad)), origin="owntracks")
    return 1


def take(conn, phone, text):
    """Keep what one message says. Returns how many positions were new. Unknown kinds are let go, so the phone's queue never gets stuck."""
    if not text.strip() or not prefs(conn)["location"]:
        return 0
    try:
        m = json.loads(text)
    except ValueError:
        return 0
    added, battery, problem = 0, phone["battery"], None
    for x in (m if isinstance(m, list) else [m])[:5000]:
        if not isinstance(x, dict):
            continue
        if x.get("_type") == "encrypted":
            problem = "It sends encrypted messages. Clear the encryption key in OwnTracks; the connection itself is already protected."
        elif x.get("_type") == "waypoint":
            _region(conn, x)
        elif x.get("_type") == "waypoints":
            for w in [w for w in x.get("waypoints") or [] if isinstance(w, dict)][:200]:
                _region(conn, w)
        elif p := position(x):
            added += conn.execute("INSERT OR IGNORE INTO fix (phone_id,tst,lat,lon,acc,motion) VALUES (?,?,?,?,?,?)", (phone["id"], *p.values())).rowcount
            battery = _number(x.get("batt"), 0, 100) or battery
    update(conn, "phone", phone["id"], last_at=now(), battery=battery, problem=problem)
    return added


def recorder(conn, phone, text):
    """The .rec files of an OwnTracks Recorder: a time, a kind and the message on each line."""
    added = lines = 0
    for line in text.splitlines():
        at = line.find("{")
        if at < 0:
            continue
        try:
            p = position(json.loads(line[at:]))
        except (ValueError, AttributeError):
            continue
        if p:
            lines += 1
            added += conn.execute("INSERT OR IGNORE INTO fix (phone_id,tst,lat,lon,acc,motion) VALUES (?,?,?,?,?,?)", (phone["id"], *p.values())).rowcount
    return lines, added
