"""Years of visits from other trackers: Life Cycle's CSV, Moves' export and Arc's daily GPX files.

The exports are read where they are and never changed. Reading one again replaces what it covers.
Entries inside a longer one, such as sleep inside home, take their part out of it, so no hour counts twice.
"""
import csv
import heapq
import io
import json
import re
import zipfile
from bisect import bisect_left
from datetime import datetime, timezone
from html import unescape
from itertools import islice
from pathlib import Path

from . import timeline
from .db import Conflict, now, one, rows
from .timeline import metres

APPS = {"lifecycle": "Life Cycle", "arc": "Arc", "moves": "Moves"}      # in this order when several know the same moment
LARGEST = 600 * 1024 * 1024
MOST = 60_000                                   # files in a folder
BREAK = 12 * 3600                               # seconds without a point before Arc is taken to have been off
SLIVER = 600                                    # seconds. Shorter gaps aren't filled from another app
MODES = {"walking": "walk", "running": "walk", "cycling": "cycle", "airplane": "fly", "car": "drive", "transport": "drive", "bus": "drive", "train": "drive", "tram": "drive", "underground": "drive", "ferry": "drive", "taxi": "drive", "boat": "drive", "motorcycle": "drive", "cableCar": "drive"}
TRIPS = {"transport": "drive", "commute to work": "drive", "commute to home": "drive", "walk": "walk", "run": "walk", "hiking": "walk", "cycle": "cycle", "flight": "fly"}
POINT = re.compile(r'<trkpt\s+(?:lat="([^"]+)"\s+lon="([^"]+)"|lon="([^"]+)"\s+lat="([^"]+)")\s*>.*?<time>([^<]+)</time>', re.S)
VISIT = re.compile(r'<wpt\s+(?:lat="([^"]+)"\s+lon="([^"]+)"|lon="([^"]+)"\s+lat="([^"]+)")\s*>(.*?)</wpt>', re.S)


def _thin(path, most=60):
    step = max(1, len(path) // most)
    return [[round(a, 5), round(b, 5)] for a, b in [*path[:-1:step], path[-1]]] if path else None


def _entry(kind, start, stop, **more):
    return {"type": kind, "start": int(start), "stop": int(stop), "since": int(start), "label": None, "place": None, "lat": None, "lon": None, "mode": None, "metres": None, "path": None, "zone": None} | more


# Life Cycle

def life_cycle(text):
    """One row per activity. Times come in UTC and as local text, so the zone is known."""
    table, out = csv.reader(io.StringIO(text.lstrip("\ufeff")), skipinitialspace=True), []
    head = [h.strip().upper() for h in next(table, [])]
    if head[:6] != ["START DATE(UTC)", "END DATE(UTC)", "START TIME(LOCAL)", "END TIME(LOCAL)", "DURATION", "NAME"]:
        return None
    clock = lambda t: datetime.strptime(t.strip(), "%Y-%m-%d %H:%M:%S")
    for r in table:
        try:
            start, stop, local = clock(r[0]), clock(r[1]), clock(r[2].strip()[:19])
        except (IndexError, ValueError):
            continue
        name, where = r[5].strip()[:80], ", ".join(x.strip() for x in r[6:max(7, len(r) - 1)]).strip(", ")[:120]
        if stop <= start or not name:
            continue
        mode = TRIPS.get(name.lower())
        out.append(_entry("trip" if mode else "stay", start.replace(tzinfo=timezone.utc).timestamp(), stop.replace(tzinfo=timezone.utc).timestamp(),
                          label=name, place=where or None, mode=mode, zone=round((local - start).total_seconds() / 60)))
    return out


# Moves

def moves(days):
    """The storyline of every day: places, and moves made of one or more ways of getting about."""
    at, out = lambda t: datetime.strptime(t, "%Y%m%dT%H%M%S%z").timestamp(), []
    for day in days if isinstance(days, list) else []:
        for s in day.get("segments") or []:
            try:
                start, stop, p = at(s["startTime"]), at(s["endTime"]), s.get("place") or {}
                where = {"lat": (p.get("location") or {}).get("lat"), "lon": (p.get("location") or {}).get("lon")}
                if s["type"] == "place" and stop > start:
                    out.append(_entry("stay", start, stop, label="Home" if p.get("type") == "home" else (p.get("name") or None), place=p.get("name"), **where))
                for a in s.get("activities") or [] if s["type"] in ("move", "place") else []:
                    if "startTime" not in a or (s["type"] == "place" and not a.get("manual")):
                        continue                                # steps taken while being somewhere aren't a trip
                    a0, a1, mode = at(a["startTime"]), at(a["endTime"]), MODES.get(a["activity"])
                    if a1 <= a0:
                        continue
                    if s["type"] == "place":
                        out.append(_entry("stay", a0, a1, label=a["activity"].replace("_", " ").capitalize(), place=p.get("name"), **where))
                    else:
                        out.append(_entry("trip", a0, a1, mode=mode or "drive", metres=round(a.get("distance") or 0), path=_thin([(t["lat"], t["lon"]) for t in a.get("trackPoints") or []])))
            except (KeyError, ValueError, TypeError):
                continue
    return out


# Arc

def arc(files):
    """Arc saved a day again and again, and no copy holds all of it. So every point of every copy counts once."""
    points, named, seen = {}, {}, set()
    for f in files:
        data = f.read_bytes()
        if (mark := hash(data)) in seen:
            continue
        seen.add(mark)
        text, day = data.decode("utf-8", "replace"), f.name[:10]
        for a, b, c, d, inside in VISIT.findall(text):
            if n := re.search(r"<name>([^<]+)</name>", inside):
                named.setdefault(day, {}).setdefault(unescape(n[1]).strip()[:80], (float(a or d), float(b or c)))
        for part in text.split("<trk>")[1:]:
            kind = re.search(r"<type>([^<]+)", part[:200])
            for a, b, c, d, when in POINT.findall(part):
                if when not in points:
                    points[when] = (a or d, b or c, kind and kind[1])
    found = []
    for when, (lat, lon, kind) in points.items():
        try:
            t = datetime.fromisoformat(when)
            found.append({"tst": int(t.timestamp()), "lat": float(lat), "lon": float(lon), "acc": None, "motion": {"car": "automotive", "taxi": "automotive", "bus": "automotive", "train": "automotive", "airplane": "airplane", "walking": "walking", "running": "running", "cycling": "cycling"}.get(kind), "zone": round(t.utcoffset().total_seconds() / 60) if t.utcoffset() is not None else None, "day": when[:10]})
        except ValueError:
            continue
    found.sort(key=lambda f: f["tst"])
    zones, out, n = {f["tst"]: (f["zone"], f["day"]) for f in found}, [], 0
    if not found:
        return out
    times, runs = [f["tst"] for f in found], [[found[0]]]
    for f in found[1:]:                             # days without a file aren't days spent in one place
        if f["tst"] - runs[-1][-1]["tst"] > BREAK:
            runs.append([])
        runs[-1].append(f)
    for v in (v for run in runs for v in timeline.visits(run, [], run[-1]["tst"])):
        while n + 1 < len(times) and times[n + 1] <= v["start"]:
            n += 1
        zone, day = zones[times[n]]
        if v["type"] == "stay":
            near = min(((metres(at, (v["lat"], v["lon"])), name) for name, at in named.get(day, {}).items()), default=None)
            out.append(_entry("stay", v["start"], v["end"], label=near[1] if near and near[0] <= 200 else None, lat=v["lat"], lon=v["lon"], zone=zone))
        else:
            out.append(_entry("trip", v["start"], v["end"], mode=v["mode"], metres=v["metres"], path=_thin(v["path"]), zone=zone))
    return out


# Finding and keeping

def _zips(data, depth=0):
    """Files of interest in an archive. Moves puts an archive for each format into one."""
    with zipfile.ZipFile(data) as z:
        for i in z.infolist():
            name = i.filename.lower()
            wanted = name.endswith("/storyline.json") and "/full/" in name or name.endswith(".csv") and depth == 0
            if i.file_size > LARGEST:
                continue
            if wanted:
                yield i.filename, z.read(i)
            elif depth == 0 and name.endswith("json.zip") and "geojson" not in name:
                yield from _zips(io.BytesIO(z.read(i)), 1)


def look(path):
    """{app: entries} found at a path: one file, or a folder with everything below it."""
    path = Path(path).expanduser()
    if not path.exists():
        raise Conflict("There's nothing at that path on this computer.")
    try:
        below = [path] if path.is_file() else list(islice(path.rglob("*"), MOST + 1))
    except OSError:
        raise Conflict("That folder can't be read.") from None
    if len(below) > MOST:
        raise Conflict(f"More than {MOST:,} files are in there. Give the folder of the export itself.")
    files = sorted(f for f in below if f.suffix.lower() in (".zip", ".csv", ".gpx", ".json") and f.is_file())
    found, tracks = {}, []
    def take(name, data):
        if name.lower().endswith(".csv") and b"START DATE(UTC)" in data[:200]:
            if got := life_cycle(data.decode("utf-8", "replace")):
                found.setdefault("lifecycle", []).append(got)
        elif name.lower().endswith("storyline.json"):
            try:
                got = moves(json.loads(data))
            except ValueError:
                return
            if got:
                found.setdefault("moves", []).append(got)
    for f in files:
        if f.suffix.lower() == ".gpx":
            if 'creator="Arc App"' in f.open("rb").read(600).decode("utf-8", "replace"):
                tracks.append(f)
        elif f.stat().st_size > LARGEST:
            continue
        elif f.suffix.lower() == ".zip":
            try:
                for name, data in _zips(f):
                    take(name, data)
            except (zipfile.BadZipFile, NotImplementedError, RuntimeError):
                continue
        else:
            with f.open("rb") as r:
                start = r.read(200)
            if b"START DATE(UTC)" in start or f.name.lower() == "storyline.json":
                take(f.name, f.read_bytes())
    if tracks and (got := arc(tracks)):
        found["arc"] = [got]
    return {app: flatten(_newest(sets)) for app, sets in found.items()}


def _newest(sets):
    """Several exports of one app: the one that goes on longest comes first, others add what it doesn't know."""
    out = []
    for some in sorted(sets, key=lambda s: -max(e["stop"] for e in s)):
        known = flatten(out)
        starts = [e["start"] for e in known]
        def new(e):
            n = bisect_left(starts, e["stop"])
            return not n or known[n - 1]["stop"] <= e["start"]
        out += [e for e in some if new(e)]
    return out


def flatten(entries):
    """One thing at a time. The shortest of what goes on at once is the most exact."""
    unique = {(e["start"], e["stop"], e["type"], e["label"]): e for e in entries}
    todo, out, live = sorted(unique.values(), key=lambda e: e["start"]), [], []
    edges, n = sorted({t for e in todo for t in (e["start"], e["stop"])}), 0
    for a, b in zip(edges, edges[1:]):
        while n < len(todo) and todo[n]["start"] <= a:
            heapq.heappush(live, (todo[n]["stop"] - todo[n]["start"], todo[n]["type"] == "stay", n, todo[n]))
            n += 1
        while live and live[0][3]["stop"] <= a:
            heapq.heappop(live)
        if not live:
            continue
        e = live[0][3]
        if out and out[-1]["_of"] is e and out[-1]["stop"] == a:
            out[-1]["stop"] = b
        else:
            out.append(e | {"start": a, "stop": b, "_of": e})
    return [{k: v for k, v in e.items() if k != "_of"} for e in out]


def keep(conn, path, found):
    """Replaces what was read before for the time each app now covers."""
    said = {}
    for app, entries in found.items():
        lo, hi, old = entries[0]["start"], entries[-1]["stop"], one(conn, "SELECT id FROM history WHERE app=?", app)
        if old:
            conn.execute("UPDATE history SET read_from=?, read_at=? WHERE id=?", (str(path), now(), old["id"]))
        history_id = old["id"] if old else conn.execute("INSERT INTO history (app,read_from,read_at) VALUES (?,?,?)", (app, str(path), now())).lastrowid
        conn.execute("DELETE FROM past WHERE history_id=? AND stop>? AND start<?", (history_id, lo, hi))
        conn.executemany("INSERT INTO past (history_id,type,start,stop,since,label,place,lat,lon,mode,metres,path,zone) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         [(history_id, *(json.dumps(v) if k == "path" and v else v for k, v in e.items())) for e in entries])
        said[app] = {"name": APPS[app], "entries": len(entries), "first": timeline.day_of(lo), "last": timeline.day_of(hi - 1)}
    return said


# Using it

def onto(conn, segs, lo, hi, places):
    """Fill what the phone's own reports leave open, one app after the other."""
    known = {(n["app"], n["label"], n["place"]): n["activity_id"] for n in rows(conn, "SELECT * FROM past_name")}
    of = {s["id"]: s for s in places}
    for h in sorted(rows(conn, "SELECT * FROM history WHERE counts=1"), key=lambda h: list(APPS).index(h["app"])):
        gaps, at = [], lo
        for s in segs:
            if s["start"] > at:
                gaps.append((at, s["start"]))
            at = max(at, s["end"])
        if at < hi:
            gaps.append((at, hi))
        first = not segs
        mine, n, new = rows(conn, "SELECT * FROM past WHERE history_id=? AND stop>? AND start<? ORDER BY start", h["id"], lo, hi), 0, []
        for a, b in gaps:
            if not first and b - a < SLIVER:
                continue
            while n and mine[n - 1]["stop"] > a:
                n -= 1
            while n < len(mine) and mine[n]["start"] < b:
                e = mine[n]
                n += 1
                start, end = max(a, e["start"]), min(b, e["stop"])
                if end <= start:
                    continue
                spot = of.get(timeline.where(places, e["lat"], e["lon"])) if e["lat"] is not None else None
                s = {"type": e["type"], "start": start, "end": end, "by": "past", "app": APPS[h["app"]], "began": timeline.day_of(e["since"]), "label": e["label"], "place": e["place"], "zone": e["zone"],
                     "activity_id": known.get((h["app"], e["label"], e["place"] or "")) or known.get((h["app"], e["label"], "")) or (spot and spot["activity_id"]), "name": e["label"] or (spot["name"] if spot else e["place"]), "spot": spot and spot["id"]}
                new.append(s | ({"mode": e["mode"], "metres": e["metres"], "path": json.loads(e["path"]) if e["path"] else []} if e["type"] == "trip" else {"lat": e["lat"], "lon": e["lon"], "silence": 0, "open": False}))
        segs = sorted(segs + new, key=lambda s: s["start"])
    return segs


def names(conn):
    """What the apps call things, most hours first, and the activity each stands for or most likely does."""
    activities = rows(conn, "SELECT id, name, kind FROM activity ORDER BY position, id")
    by_name, kinds = {a["name"].lower(): a["id"] for a in activities}, {}
    for a in activities:
        kinds.setdefault(a["kind"], a["id"])
    out, spread = [], {}
    for r in rows(conn, "SELECT h.app, p.label, p.place, SUM(p.stop-p.start) seconds, MIN(p.start) first, MAX(p.stop) last, n.activity_id FROM past p JOIN history h ON h.id=p.history_id LEFT JOIN past_name n ON n.app=h.app AND n.label=p.label AND n.place=p.place "
                  "WHERE p.label IS NOT NULL AND p.place IS NOT NULL AND p.type='stay' GROUP BY h.app, p.label, p.place ORDER BY seconds DESC"):
        spread.setdefault((r["app"], r["label"]), []).append({"place": r["place"], "seconds": r["seconds"], "activity_id": r["activity_id"], "first": timeline.day_of(r["first"]), "last": timeline.day_of(r["last"])})
    for r in rows(conn, "SELECT h.app, p.label, SUM(p.stop-p.start) seconds, COUNT(DISTINCT p.since) times, MIN(p.start) first, MAX(p.stop) last, MAX(p.type='trip') trip, n.activity_id FROM past p JOIN history h ON h.id=p.history_id "
                  "LEFT JOIN past_name n ON n.app=h.app AND n.label=p.label AND n.place='' WHERE p.label IS NOT NULL GROUP BY h.app, p.label ORDER BY seconds DESC"):
        low = r["label"].lower()
        guess = None if r["trip"] else by_name.get(low) or kinds.get({"home": "home", "sleep": "sleep", "work": "work"}.get(low))
        there = spread.get((r["app"], r["label"]), [])
        out.append(r | {"places": there if len(there) > 1 or any(p["activity_id"] for p in there) else [], "app_name": APPS[r["app"]], "guess": None if r["activity_id"] else guess, "first": timeline.day_of(r["first"]), "last": timeline.day_of(r["last"])})
    return out


def overview(conn):
    out = rows(conn, "SELECT h.*, COUNT(p.id) entries, MIN(p.start) first, MAX(p.stop) last, SUM(p.stop-p.start) seconds FROM history h LEFT JOIN past p ON p.history_id=h.id GROUP BY h.id")
    return {"histories": [h | {"name": APPS[h["app"]], "first": h["first"] and timeline.day_of(h["first"]), "last": h["last"] and timeline.day_of(h["last"])} for h in sorted(out, key=lambda h: list(APPS).index(h["app"]))], "names": names(conn)}
