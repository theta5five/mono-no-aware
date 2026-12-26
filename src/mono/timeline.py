"""From positions a phone reported to visits, trips and what a day was made of.

A phone reports little while it lies still, so silence between two reports counts as staying where it was,
minus the time the way to the next place takes. Long silence stays unknown. Nothing here is stored.
"""
from collections import OrderedDict
from datetime import date, datetime, timedelta
from math import asin, atan2, cos, degrees, radians, sin, sqrt

from .db import one, rows

POOR = 500                  # metres: less exact reports are left out
NEAR = 150                  # metres that still count as the same unnamed place
SILENT = 14 * 3600          # the longest silence between two places that still counts as staying
STILL = 24 * 3600           # and between two reports from the same place
SPEED = 11                  # metres a second, to guess when someone left
_seen = OrderedDict()


def metres(a, b):
    x, y = radians(b[1] - a[1]) * cos(radians((a[0] + b[0]) / 2)), radians(b[0] - a[0])
    if abs(x) < .01 and abs(y) < .01:
        return 6371000 * sqrt(x * x + y * y)
    h = sin(y / 2) ** 2 + cos(radians(a[0])) * cos(radians(b[0])) * sin(radians(b[1] - a[1]) / 2) ** 2
    return 2 * 6371000 * asin(sqrt(min(1, h)))


def stamp(day, clock="00:00"):
    """Local time to seconds. The day's own length, so clock changes come out right."""
    return int(datetime.fromisoformat(f"{day}T{clock}").timestamp())


def next_day(day, n=1):
    return (date.fromisoformat(day) + timedelta(days=n)).isoformat()


def day_of(ts):
    return datetime.fromtimestamp(ts).date().isoformat()


def spots(conn):
    return rows(conn, "SELECT s.*, a.name activity FROM spot s LEFT JOIN activity a ON a.id=s.activity_id ORDER BY s.name COLLATE NOCASE")


def where(places, lat, lon, acc=0):
    """The nearest named place this position lies in. An inexact report may lie a little outside."""
    best = None
    for s in places:
        off = metres((s["lat"], s["lon"]), (lat, lon))
        if off <= s["radius"] + min(acc or 0, 100) and (not best or off < best[0]):
            best = off, s["id"]
    return best and best[1]


def _groups(found, places):
    """Reports in a row from the same place."""
    out = []
    for f in found:
        if (f["acc"] or 0) > POOR:
            continue
        spot, g = where(places, f["lat"], f["lon"], f["acc"]), out[-1] if out else None
        same = g and f["tst"] - g["last"] <= STILL and g["spot"] == spot and (spot or metres((g["lat"], g["lon"]), (f["lat"], f["lon"])) <= NEAR + min(f["acc"] or 0, 100))
        if same:
            g["silence"] = max(g["silence"], f["tst"] - g["last"])
            g["n"] += 1
            if not spot:
                g["lat"] += (f["lat"] - g["lat"]) / g["n"]
                g["lon"] += (f["lon"] - g["lon"]) / g["n"]
            g["last"] = f["tst"]
        else:
            out.append({"spot": spot, "lat": f["lat"], "lon": f["lon"], "first": f["tst"], "last": f["tst"], "n": 1, "silence": 0})
        out[-1].setdefault("points", []).append((f["tst"], f["lat"], f["lon"], f["motion"]))
    # One stray report between two from the same place is noise.
    clean = []
    for n, g in enumerate(out):
        after = out[n + 1] if n + 1 < len(out) else None
        if clean and after and g["spot"] is None and clean[-1]["spot"] and clean[-1]["spot"] == after["spot"] and after["first"] - clean[-1]["last"] <= 1800 and metres((clean[-1]["lat"], clean[-1]["lon"]), (g["lat"], g["lon"])) <= 400:
            continue
        p = clean[-1] if clean else None
        if p and p["spot"] and p["spot"] == g["spot"] and g["first"] - p["last"] <= STILL:
            p["silence"] = max(p["silence"], g["silence"], g["first"] - p["last"])
            p["last"], p["n"], p["points"] = g["last"], p["n"] + g["n"], p["points"] + g["points"]
        else:
            clean.append(g)
    return clean


def _mode(points, length, seconds):
    said = [m for p in points for m in (p[3] or "").split(",") if m in ("automotive", "cycling", "walking", "running", "airplane")]
    if said:
        best = max(set(said), key=said.count)
        return {"automotive": "drive", "cycling": "cycle", "running": "walk", "walking": "walk", "airplane": "fly"}[best]
    return "walk" if seconds and length / seconds < 2.2 else "drive"


def visits(found, places, now):
    """[{type: stay or trip, start, end, ...}] in order. What isn't in it isn't known."""
    groups, out = _groups(found, places), []
    for n, g in enumerate(groups):
        after = groups[n + 1] if n + 1 < len(groups) else None
        g["end"], g["open"] = g["last"], False
        if after and after["first"] - g["last"] <= SILENT:
            way = metres(g["points"][-1][1:3], after["points"][0][1:3]) / SPEED
            g["end"] = max(g["last"], int(after["first"] - way))
        elif not after and now - g["last"] <= SILENT:
            g["end"], g["open"] = max(now, g["last"]), True
        g["silence"] = max(g["silence"], g["end"] - g["last"])
        long = g["end"] - g["first"]
        g["stay"] = long >= 300 if g["spot"] else long >= (600 if g["n"] > 1 else 1200)
    before, moving = None, []
    for g in [*groups, None]:
        if g and not g["stay"]:
            moving += g["points"]
            continue
        _trip(out, before, moving, g)
        if g:
            out.append({"type": "stay", "start": g["first"], "end": g["end"], "spot": g["spot"], "lat": g["lat"], "lon": g["lon"], "silence": g["silence"], "open": g["open"]})
        before, moving = g, []
    return out


def _trip(out, before, moving, after):
    """The way between two stays. Either may be missing, and long silence breaks it off."""
    path = list(moving)
    if before and (path or after) and (path[0] if path else after["points"][0])[0] - before["end"] <= SILENT:
        path.insert(0, (before["end"], *before["points"][-1][1:3], None))
    if after and path and after["first"] - path[-1][0] <= SILENT:
        path.append((after["first"], *after["points"][0][1:3], None))
    if len(path) < 2 or path[-1][0] - path[0][0] < 60:
        return
    length, seconds, step = sum(metres(a[1:3], b[1:3]) for a, b in zip(path, path[1:])), path[-1][0] - path[0][0], max(1, len(path) // 200)
    out.append({"type": "trip", "start": path[0][0], "end": path[-1][0], "metres": round(length), "mode": _mode(moving, length, seconds), "path": [[p[1], p[2]] for p in path[::step]]})


def between(conn, first, last, now=None):
    """Stays and trips from the first day to the last, both counted."""
    now = now or int(datetime.now().timestamp())
    start, end = stamp(next_day(first, -2)), stamp(next_day(last, 2))
    places, head = spots(conn), one(conn, "SELECT COUNT(*) n, MAX(f.id) m, MIN(f.tst) a, SUM(p.counts*p.id) c FROM fix f JOIN phone p ON p.id=f.phone_id")
    if not head["n"]:
        return []
    file = conn.execute("PRAGMA database_list").fetchone()[2] or id(conn)
    key = (file, *head.values(), tuple((s["id"], s["lat"], s["lon"], s["radius"]) for s in places), start, end, now // 60)
    if key not in _seen:
        found = rows(conn, "SELECT f.tst, f.lat, f.lon, f.acc, f.motion FROM fix f JOIN phone p ON p.id=f.phone_id WHERE p.counts=1 AND f.tst>=? AND f.tst<? ORDER BY f.tst", start, min(end, now + 60))
        ends_now = end > now
        _seen[key] = visits(found, places, now if ends_now else end)
        while len(_seen) > 90:
            _seen.popitem(last=False)
    lo, hi = stamp(first), stamp(next_day(last))
    return [dict(v) for v in _seen[key] if v["end"] > lo and v["start"] < hi]


def paint(under, over):
    """Lay one stretch of time over what is already there."""
    out = []
    for s in under:
        if s["end"] <= over["start"] or s["start"] >= over["end"]:
            out.append(s)
            continue
        if s["start"] < over["start"]:
            out.append(s | {"end": over["start"]})
        if s["end"] > over["end"]:
            out.append(s | {"start": over["end"]})
    return sorted(out + [over], key=lambda s: s["start"])


def fill(under, new):
    """Only where nothing is known yet."""
    at, out = new["start"], []
    for s in sorted(under, key=lambda s: s["start"]):
        if s["end"] <= at or s["start"] >= new["end"]:
            continue
        if s["start"] > at:
            out.append(new | {"start": at, "end": s["start"]})
        at = max(at, s["end"])
    if at < new["end"]:
        out.append(new | {"start": at})
    return sorted(under + out, key=lambda s: s["start"])


def segments(conn, first, last, now=None):
    """What each moment was: what the user said, then where the phone was, then the usual hours."""
    from . import hours, past
    now = now or int(datetime.now().timestamp())
    if next_day(first, 45) < last:                              # month by month, so ten years stay quick
        half = next_day(first, 30)
        return segments(conn, first, half, now) + segments(conn, next_day(half), last, now)
    lo, hi = stamp(first), stamp(next_day(last))
    places = {s["id"]: s for s in spots(conn)}
    kinds = {a["id"]: a for a in rows(conn, "SELECT * FROM activity")}
    segs = []
    for v in between(conn, first, last, now):
        s = places.get(v.get("spot"))
        segs.append(v | {"by": "phone", "activity_id": s and s["activity_id"], "name": s["name"] if s else None, "began": day_of(v["start"])})
    segs = past.onto(conn, segs, stamp(next_day(first, -1)), min(hi, now), list(places.values()))
    plans, off = hours.usuals(conn), hours.offs(conn, first, last)
    said = rows(conn, "SELECT * FROM stretch WHERE day>=? AND day<=?", next_day(first, -1), last)
    whole = {(x["activity_id"], x["day"]) for x in said if x["whole"]}
    day = next_day(first, -1)
    while day <= last:
        for p in hours.on(plans, day):
            a = kinds[p["activity_id"]]
            start, end = hours.window(p, day)
            end = min(end, now)
            if end <= start:
                continue
            if a["kind"] == "sleep":                            # sleep at home, or anywhere when nothing says otherwise
                if any(s["activity_id"] == a["id"] and s["end"] > start and s["start"] < end for s in segs):
                    continue                                    # another app measured it
                new = {"type": "usual", "start": start, "end": end, "by": "usual", "activity_id": a["id"], "name": None, "began": day}
                for s in [s for s in segs if s["type"] == "stay" and s["end"] > start and s["start"] < end and kinds.get(s["activity_id"], {}).get("kind") in ("home", None)]:
                    segs = paint(segs, new | {"start": max(start, s["start"]), "end": min(end, s["end"])})
                segs = fill(segs, new)
            elif (a["id"], day) not in off and (a["id"], day) not in whole:
                segs = fill(segs, {"type": "usual", "start": start, "end": end, "by": "usual", "activity_id": a["id"], "name": None, "began": day})
        day = next_day(day)
    for x in said:
        if x["start"]:
            start = stamp(x["day"], x["start"])
            segs = paint(segs, {"type": "said", "start": start, "end": start + x["minutes"] * 60, "by": "you", "activity_id": x["activity_id"], "name": x["note"] or None, "began": x["day"], "stretch_id": x["id"]})
    return [s | {"start": max(s["start"], lo), "end": min(s["end"], hi)} for s in segs if s["end"] > lo and s["start"] < hi and s["end"] > s["start"]]


def direction(a, b):
    """'2.3 km north-east of Home', without asking any map."""
    turn = degrees(atan2((b[1] - a[1]) * cos(radians(a[0])), b[0] - a[0])) % 360
    return ("north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west")[int((turn + 22.5) // 45) % 8]


def beside(places, lat, lon):
    if not places:
        return None
    s = min(places, key=lambda s: metres((s["lat"], s["lon"]), (lat, lon)))
    return {"name": s["name"], "metres": round(metres((s["lat"], s["lon"]), (lat, lon))), "way": direction((s["lat"], s["lon"]), (lat, lon))}


def unnamed(conn, today=None, days=60):
    """Places the user keeps going to that have no name yet, with a guess where the hours give one away."""
    today, places, found = today or date.today().isoformat(), spots(conn), []
    for v in between(conn, next_day(today, -days), today):
        if v["type"] != "stay" or v["spot"]:
            continue
        g = next((g for g in found if metres((g["lat"], g["lon"]), (v["lat"], v["lon"])) <= NEAR * 1.3), None)
        if not g:
            found.append(g := {"lat": v["lat"], "lon": v["lon"], "visits": 0, "minutes": 0, "night": 0, "desk": 0, "last": ""})
        g["visits"] += 1
        g["minutes"] += (v["end"] - v["start"]) // 60
        g["last"] = max(g["last"], day_of(v["start"]))
        for t in range(v["start"], v["end"], 1800):
            at = datetime.fromtimestamp(t)
            g["night"] += at.hour < 5
            g["desk"] += at.weekday() < 5 and 9 <= at.hour < 16
    kinds = {s["activity_id"] for s in places}
    named = {r["kind"] for r in rows(conn, "SELECT kind, id FROM activity") if r["id"] in kinds}
    found = sorted((g for g in found if g["visits"] > 1 or g["minutes"] >= 30), key=lambda g: -g["minutes"])[:25]
    for guess, sign in (("home", "night"), ("work", "desk")):
        best = max(found, key=lambda g: g[sign], default=None)
        if guess not in named and best and best[sign] >= 8 and "guess" not in best:
            best["guess"] = guess
    return [{**{k: v for k, v in g.items() if k not in ("night", "desk")}, "guess": g.get("guess"), "beside": beside(places, g["lat"], g["lon"])} for g in found]
