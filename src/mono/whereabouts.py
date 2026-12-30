"""Where you were at one moment, by everything that knows: the phone, Arc, Moves, Life Cycle and photos, each on its own.

timeline.py puts one source over the other to account for hours. Here they stay apart, so they can check each other.
Life Cycle only knows names. A name whose place other sources agree on lends that place, and says it is lent.
"""
import json
from bisect import bisect_right
from collections import OrderedDict, defaultdict
from datetime import datetime, timedelta, timezone
from statistics import median

from . import past, timeline
from .db import one, rows
from .timeline import metres

AGREES, APART, FAST = 400, 2000, 280
SAME = 150                          # metres within which stays are at the same place
_kept = OrderedDict()


def day_at(ts, zone=None):
    """The local day there and then, when the source knows its time zone."""
    return (datetime.fromtimestamp(ts, timezone.utc) + timedelta(minutes=zone)).date().isoformat() if zone is not None else datetime.fromtimestamp(ts).date().isoformat()


def _phone(conn):
    head = one(conn, "SELECT MIN(tst) a, MAX(tst) b FROM fix f JOIN phone p ON p.id=f.phone_id WHERE p.counts=1")
    if not head["a"]:
        return []
    out, first, last = [], timeline.day_of(head["a"]), timeline.day_of(head["b"])
    names = {s["id"]: s["name"] for s in timeline.spots(conn)}
    while first <= last:                                        # month by month, as each month is remembered
        until = min(timeline.next_day(first, 30), last)
        for v in timeline.between(conn, first, until):
            if not out or v["start"] >= out[-1]["stop"]:
                out.append({"type": v["type"], "start": v["start"], "stop": v["end"], "lat": v.get("lat"), "lon": v.get("lon"), "path": v.get("path"), "label": names.get(v.get("spot")), "place": None, "zone": None, "metres": v.get("metres")})
        first = timeline.next_day(until)
    return out


def _driven(conn):
    """Trips from GPX files and car logs that carry positions and times."""
    out = []
    for t in rows(conn, "SELECT source_id, started_at, ended_at, distance_m FROM trip WHERE status!='rejected' AND started_at IS NOT NULL AND ended_at IS NOT NULL ORDER BY started_at"):
        path = [[p["lat"], p["lon"]] for p in rows(conn, "SELECT lat, lon FROM point WHERE source_id=? AND at>=? AND at<=? ORDER BY at, id", t["source_id"], t["started_at"], t["ended_at"])]
        start, stop = (int(datetime.fromisoformat(t[k]).timestamp()) for k in ("started_at", "ended_at"))
        if len(path) > 1 and (not out or start >= out[-1]["stop"]):
            out.append({"type": "trip", "start": start, "stop": stop, "lat": None, "lon": None, "path": path[::max(1, len(path) // 200)], "label": None, "place": None, "zone": None, "metres": t["distance_m"]})
    return out


def tracks(conn):
    """{app: [{type, start, stop, lat, lon, path, label, place, zone}]} in order of time, and never two at once within one app."""
    out = {}
    if own := _phone(conn):
        out["Your phone"] = own
    if driven := _driven(conn):
        out["Tracks and car logs"] = driven
    for h in rows(conn, "SELECT * FROM history WHERE counts=1"):
        out[past.APPS[h["app"]]] = rows(conn, "SELECT type, start, stop, lat, lon, path, label, place, zone, metres FROM past WHERE history_id=? ORDER BY start", h["id"])
    for t in out.values():
        for e in t:
            if e["path"] and isinstance(e["path"], str):
                e["path"] = json.loads(e["path"])
            e["lent"] = False
    out = {k: v for k, v in out.items() if v}
    _lend(out)
    return {k: {"entries": v, "starts": [e["start"] for e in v]} for k, v in out.items()}


def _lend(out):
    """Give names without a position the place that sources with one had the user at, when they nearly always agree."""
    placed = sorted((e for t in out.values() for e in t if e["type"] == "stay" and e["lat"] is not None), key=lambda e: e["start"])
    starts, by = [e["start"] for e in placed], defaultdict(list)
    bare = [e for t in out.values() for e in t if e["type"] == "stay" and e["lat"] is None and e["label"]]
    for e in bare:
        n = max(bisect_right(starts, e["start"]) - 3, 0)
        while n < len(placed) and placed[n]["start"] < e["stop"]:
            both = min(placed[n]["stop"], e["stop"]) - max(placed[n]["start"], e["start"])
            if both > .6 * (e["stop"] - e["start"]):
                by[e["label"]].append((placed[n]["lat"], placed[n]["lon"], e["start"]))
            n += 1
    homes = {}
    for label, spots in by.items():
        lat, lon = median(s[0] for s in spots), median(s[1] for s in spots)
        near = [s for s in spots if metres((lat, lon), s[:2]) <= SAME * 2]
        if len(near) >= 5 and len(near) >= .75 * len(spots):
            homes[label] = (lat, lon)
    for e in bare:
        if e["label"] in homes:
            (e["lat"], e["lon"]), e["lent"] = homes[e["label"]], True


def _off(e, lat, lon):
    if e["type"] == "stay":
        return metres((e["lat"], e["lon"]), (lat, lon)) if e["lat"] is not None else None
    if not e["path"]:
        return None
    path = e["path"]
    return min(metres(p, (lat, lon)) for p in path[::max(1, len(path) // 40)] + path[-1:])


def _end(e, last):
    return (e["lat"], e["lon"]) if e["lat"] is not None else e["path"][-1 if last else 0] if e["path"] else None


def compare(tracks, ts, lat, lon, fuzz=0, acc=0, lent=False):
    """The most telling of what each source says about being there then: {says: agrees, against or unclear, app, metres, gap, before}, or None."""
    out = []
    for app, t in tracks.items():
        entries, starts = t["entries"], t["starts"]
        n = bisect_right(starts, ts + fuzz) - 1
        k, over = n, []
        while k >= 0 and k > n - 12 and entries[k]["start"] <= ts + fuzz:
            if entries[k]["stop"] >= ts - fuzz and (off := _off(entries[k], lat, lon)) is not None:
                over.append((off, entries[k]))
            k -= 1
        if over:
            off, e = min(over, key=lambda o: o[0])
            says = "agrees" if off <= AGREES + min(acc, 500) else "against" if off > APART + acc and not e["lent"] else "unclear"
            out.append({"says": says, "app": app, "metres": round(off), "gap": 0, "before": False, "lent": e["lent"]})
            continue
        for e, before in ((entries[n] if n >= 0 else None, True), (entries[n + 1] if n + 1 < len(entries) else None, False)):
            spot = e and not e["lent"] and _end(e, before)
            if not spot:
                continue
            gap, off = max(ts - e["stop"], 0) if before else max(e["start"] - ts, 0), metres(spot, (lat, lon))
            if gap < 12 * 3600 and off > 20000 and off / max(gap + fuzz, 60) > FAST:
                out.append({"says": "against", "app": app, "metres": round(off), "gap": gap, "before": before, "lent": False})
    if not out:
        return None
    order = {"agrees": 0, "against": 1, "unclear": 2}
    return min(out, key=lambda o: (order[o["says"]], o["lent"], o["metres"]))


def stays(tracks, photos=()):
    """Every stay with a position or a name, and every usable photo as a moment: [{app, start, stop, lat, lon, name, day, lent}]"""
    out = [{"app": app, "start": e["start"], "stop": e["stop"], "lat": e["lat"], "lon": e["lon"], "name": e["place"] or e["label"], "label": e["label"], "day": day_at(e["start"], e["zone"]), "lent": e["lent"]}
           for app, t in tracks.items() for e in t["entries"] if e["type"] == "stay"]
    last = None
    for p in photos:                                            # a row of photos from one place is one moment
        if last and p["ts"] - last["stop"] < 3600 and metres((last["lat"], last["lon"]), (p["lat"], p["lon"])) < SAME:
            last["stop"], last["n"] = p["ts"], last["n"] + 1
            continue
        out.append(last := {"app": "Photo", "start": p["ts"], "stop": p["ts"], "lat": p["lat"], "lon": p["lon"], "name": None, "label": None, "day": p["taken"][:10], "lent": False, "shot": p["id"], "n": 1})
    return sorted(out, key=lambda s: s["start"])


def agreement(tracks, photos, cameras):
    """How each pair of sources compares where both know a position: [{a, b, times, near, middle}]"""
    out, apps = [], list(tracks)
    for i, a in enumerate(apps):
        for b in apps[i + 1:]:
            off = []
            for e in tracks[a]["entries"]:
                if e["type"] != "stay" or e["lat"] is None or e["lent"] or e["stop"] - e["start"] < 600:
                    continue
                got = compare({b: tracks[b]}, (e["start"] + e["stop"]) // 2, e["lat"], e["lon"])
                if got and got["gap"] == 0 and not got["lent"]:
                    off.append(got["metres"])
            if off:
                out.append({"a": a, "b": b, "times": len(off), "near": sum(o <= AGREES for o in off), "middle": round(median(off))})
    for a in apps:
        off = [p["metres"] for p in photos if p["by"] == a and p["metres"] is not None and p["fair"] and cameras[p["camera"]]["mine"] is not False]
        if off:
            out.append({"a": "Photos", "b": a, "times": len(off), "near": sum(o <= AGREES for o in off), "middle": round(median(off))})
    return out


def everything(conn):
    """(tracks, photos by id, cameras). Kept until something it rests on changes, as working it out takes a few seconds."""
    from . import shots
    key = (conn.execute("PRAGMA database_list").fetchone()[2] or id(conn), *one(conn, "SELECT (SELECT COUNT(*) FROM past) a, (SELECT COALESCE(SUM(id*counts),0) FROM history) b, (SELECT group_concat(read_at) FROM history) c, (SELECT group_concat(id*2+mine) FROM camera) d, "
                "(SELECT COUNT(said)*1000000+COALESCE(SUM(said*id),0) FROM shot) e, (SELECT group_concat(id*2+counts) FROM phone) k, (SELECT COUNT(*) FROM trip WHERE status='rejected') m, (SELECT group_concat(name||lat||lon||radius) FROM spot) n, (SELECT COUNT(*) FROM shot) f, (SELECT COALESCE(MAX(tst),0)/21600 FROM fix) g, (SELECT COUNT(*) FROM trip) h, (SELECT COUNT(*) FROM source WHERE lat IS NOT NULL) i").values())
    if key not in _kept:
        t = tracks(conn)
        _kept[key] = (t, *shots.judge(conn, t))
        while len(_kept) > 2:
            _kept.popitem(last=False)
    return _kept[key], key
