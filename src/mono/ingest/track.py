"""GPX location tracks."""
from datetime import datetime
from math import asin, cos, radians, sin, sqrt

from defusedxml import ElementTree

from .base import Parsed, parse_time


def metres(a, b):
    la1, lo1, la2, lo2 = map(radians, (*a, *b))
    h = sin((la2 - la1) / 2) ** 2 + cos(la1) * cos(la2) * sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371000 * asin(sqrt(h))


def read_gpx(text) -> Parsed:
    root = ElementTree.fromstring(text.encode())
    out = Parsed("track", text="")
    for seg in (e for e in root.iter() if e.tag.endswith("trkseg")):
        pts = []
        for p in (e for e in seg if e.tag.endswith("trkpt")):
            at = next((parse_time(c.text) for c in p if c.tag.endswith("time")), None)
            pts.append((at, float(p.get("lat")), float(p.get("lon"))))
        if not pts:
            continue
        out.points += pts
        times = [p[0] for p in pts if p[0]]
        out.trips.append({"started_at": min(times, default=None), "ended_at": max(times, default=None),
                          "distance_m": sum(metres(a[1:], b[1:]) for a, b in zip(pts, pts[1:])),
                          "data": {"samples": len(pts)}})
    out.occurred_at = out.trips[0]["started_at"] if out.trips else None
    if not out.trips:
        out.status, out.note = "unread", "No track segments found in this GPX file."
    return out
