"""Where purchases were made, and photos as witnesses of where the user was."""
import io
from collections import Counter, defaultdict
from pathlib import Path
from typing import Literal

from fastapi import HTTPException, Response
from PIL import Image, ImageOps
from pydantic import BaseModel, Field, model_validator

from . import bought, prefs, shots, timeline, whereabouts
from .db import Conflict, decide, one, rows
from .timeline import metres

SHOWN = ("id", "date", "amount", "merchant", "category", "name", "city", "address", "shop", "how", "how_why", "sure", "why", "by", "lat", "lon", "place", "start", "stop", "app", "account")


class Said(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=2000)
    how: Literal["there", "online", "auto", "none"] | None = None            # None: take back what was said
    lat: float | None = Field(None, ge=-90, le=90)
    lon: float | None = Field(None, ge=-180, le=180)
    name: str = Field("", max_length=80)
    shop: bool = False                                                      # for every payment to this shop

    @model_validator(mode="after")
    def whole(self):
        if (self.lat is None) != (self.lon is None) or (self.lat is not None and self.how != "there"):
            raise ValueError("A position needs both numbers, and only something paid in person has one.")
        return self


class ShotFolder(BaseModel):
    path: str = Field(min_length=1, max_length=1000)


class ShotSaid(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=2000)
    said: bool | None = None


class CameraSaid(BaseModel):
    name: str = Field(min_length=1, max_length=170)
    mine: bool | None = None


def _drop(conn, d, table, row_id):
    d.touch(table, row_id)
    conn.execute(f"DELETE FROM {table} WHERE id=?", (row_id,))


def _write(conn, d, table, column, value, **what):
    old = one(conn, f"SELECT id FROM {table} WHERE {column}=?", value)
    if what.get("how", what.get("mine")) is None:
        if old:
            _drop(conn, d, table, old["id"])
    elif old:
        d.update(table, old["id"], **what)
    else:
        d.insert(table, **{column: value}, **what)


def _photo(p):
    return {k: p[k] for k in ("id", "taken", "lat", "lon", "acc", "camera", "state", "why", "metres", "by", "said")} | {"name": Path(p["path"]).name, "folder": str(Path(p["path"]).parent)}


def add(app, Db, settings):
    def allowed(conn):
        if not prefs.prefs(conn)["location"]:
            raise Conflict("Reading where photos were taken is switched off in Settings.")

    # Purchases
    @app.get("/api/where")
    def where(how: str = "", sure: str = "", year: str = "", place: str = "", q: str = "", conn=Db):
        items = bought.everything(conn)[0]
        years = sorted({i["date"][:4] for i in items}, reverse=True)
        some = [i for i in items if i["how"] != "none" and (not year or i["date"][:4] == year)]
        counts, sums = Counter(i["how"] or "unknown" for i in some), Counter()
        for i in some:
            sums[i["how"] or "unknown"] -= i["amount"]
        spots = defaultdict(lambda: {"count": 0, "spent": 0, "last": "", "shops": Counter(), "sure": Counter()})
        titles = {}
        for i in some:
            if i["how"] == "there" and (i["lat"] is not None or i["place"]):
                p = spots[_spot(i)]
                p.update(count=p["count"] + 1, spent=p["spent"] - i["amount"], last=max(p["last"], i["date"]), city=i["city"] or p.get("city"), at=i["lat"] is not None)
                p["shops"][titles.setdefault(i["shop"], bought._title(i["name"]))] += 1
                p["sure"][i["sure"]] += 1
        found = [i for i in some if (not how or (i["how"] or "unknown") == how) and (not sure or (i["sure"] or "none") == sure) and (not place or (i["how"] == "there" and _spot(i) == place))
                 and (not q or q.lower() in f"{i['merchant']} {i['place'] or ''} {i['city'] or ''} {i['category']}".lower())]
        return {"years": years, "counts": counts, "sums": sums, "sure": Counter(i["sure"] or "none" for i in some if i["how"] == "there"), "words": {"how": {k or "unknown": v for k, v in bought.HOW.items()}, "sure": {k or "none": v for k, v in bought.SURE.items()}},
                "places": sorted(({**p, "key": k, "shops": [s for s, _ in p["shops"].most_common(3)]} for k, p in spots.items()), key=lambda p: -p["count"])[:60],
                "found": len(found), "items": [{k: i[k] for k in SHOWN} | {"title": bought._title(i["name"])} for i in found[:200]], "sources": list(whereabouts.everything(conn)[0][0])}

    def _spot(i):
        return f"{i['lat']:.3f},{i['lon']:.3f}" if i["lat"] is not None else i["place"] or ""

    @app.get("/api/where/item/{item_id}")
    def one_item(item_id: int, conn=Db):
        items, shops, stops, _ = bought.everything(conn)
        i = next((i for i in items if i["id"] == item_id), None)
        if not i:
            return {"how": "none"}                              # money that came in, or an item that was taken out
        photos, near, seen = whereabouts.everything(conn)[0][1], [], set()
        for s in stops.on(i["days"]):
            p = stops.places[s["at"]] if s["at"] is not None else None
            if (key := (s["at"], s["label"], s["start"] if s["at"] is None else 0)) not in seen:
                seen.add(key)
                near.append({"app": s["app"], "start": s["start"], "stop": s["stop"], "lat": p and round(p["lat"], 6), "lon": p and round(p["lon"], 6), "name": (p and p["name"]) or (s["name"] if s["name"] != "Unknown Place" else None)})
        from_day = {i["days"][0], *([whereabouts.day_at(i["start"])] if i["start"] else [])}
        shown = [p for p in photos.values() if p["id"] > 0 and p["state"] in shots.USABLE and p["taken"][:10] in from_day and (i["lat"] is None or metres((p["lat"], p["lon"]), (i["lat"], i["lon"])) < 1000)]
        home = timeline.spots(conn)
        return {k: i[k] for k in SHOWN} | {"title": bought._title(i["name"]), "days": i["days"], "alike": len(shops[i["shop"]]), "stops": sorted(near, key=lambda s: s["start"])[:15], "photos": [_photo(p) for p in shown[:6]],
                                           "beside": timeline.beside(home, i["lat"], i["lon"]) if i["lat"] is not None else None, "words": {"how": {k or "unknown": v for k, v in bought.HOW.items()}, "sure": {k or "none": v for k, v in bought.SURE.items()}}}

    @app.post("/api/where")
    def say(body: Said, conn=Db):
        items = {i["id"]: i for i in bought.everything(conn)[0]}
        some = [items[n] for n in dict.fromkeys(body.ids) if n in items]
        if not some:
            raise HTTPException(404, "That payment isn't there any more.")
        what = {"how": body.how, "lat": body.lat, "lon": body.lon, "name": body.name.strip()}
        with decide(conn, "place", "Took back where something was paid" if body.how is None else f"Said how {bought._title(some[0]['name'])[:60]} was paid" + (f" and {len(some) - 1} more" if len(some) > 1 else "")) as d:
            for key in dict.fromkeys(i["shop"] for i in some) if body.shop else ():
                _write(conn, d, "shop_place", "shop", key, **what)
            for i in some:
                _write(conn, d, "item_place", "item_id", i["id"], **(what if not body.shop else {"how": None}))
        return {"decision_id": d.id}

    # Photos
    @app.get("/api/photos")
    def photos(state: str = "", camera: str | None = None, start: int = 0, conn=Db):
        (tracks, found, cameras), _ = whereabouts.everything(conn)
        some = [p for p in found.values() if (not state or p["state"] == state) and (camera is None or p["camera"] == camera)]
        some.sort(key=lambda p: p["taken"], reverse=True)
        return {"folders": shots.folders(conn), "states": shots.STATES, "counts": Counter(p["state"] for p in found.values() if camera is None or p["camera"] == camera), "total": len(found), "found": len(some), "photos": [_photo(p) for p in some[max(0, start):max(0, start) + 24]],
                "cameras": sorted(cameras.values(), key=lambda c: -c["photos"])[:40], "usable": sorted(shots.USABLE), "on": prefs.prefs(conn)["location"]}

    @app.get("/api/sources-of-place")
    def compared(conn=Db):
        (tracks, found, cameras), _ = whereabouts.everything(conn)
        return {"pairs": whereabouts.agreement(tracks, found.values(), cameras), "near": shots.AGREES,
                "sources": [{"name": app, "stays": sum(e["type"] == "stay" for e in t["entries"]), "placed": sum(e["lat"] is not None and not e["lent"] for e in t["entries"]), "lent": sum(e["lent"] for e in t["entries"]),
                             "first": whereabouts.day_at(t["entries"][0]["start"]), "last": whereabouts.day_at(t["entries"][-1]["start"])} for app, t in tracks.items()]
                + ([{"name": "Photos", "stays": len(found), "placed": sum(p["state"] in shots.USABLE for p in found.values()), "lent": 0, "first": min((p["taken"][:10] for p in found.values() if p["taken"]), default=None), "last": max((p["taken"][:10] for p in found.values() if p["taken"]), default=None)}] if found else [])}

    @app.post("/api/photos/folders")
    def add_folder(body: ShotFolder, conn=Db):
        allowed(conn)
        return {"id": shots.add_folder(conn, body.path, settings.data_dir)}

    @app.post("/api/photos/folders/{folder_id}/look")
    def look(folder_id: int, conn=Db):
        allowed(conn)
        if not one(conn, "SELECT id FROM shot_folder WHERE id=?", folder_id):
            raise HTTPException(404, "That folder isn't on the list any more.")
        return shots.look(conn, folder_id)

    @app.delete("/api/photos/folders/{folder_id}")
    def drop_folder(folder_id: int, conn=Db):
        conn.execute("DELETE FROM shot_folder WHERE id=?", (folder_id,))
        return {"ok": True}

    @app.post("/api/photos/said")
    def said(body: ShotSaid, conn=Db):
        some = [p for n in dict.fromkeys(body.ids) if (p := one(conn, "SELECT id FROM shot WHERE id=?", n))]
        if not some:
            raise HTTPException(404, "That photo isn't there any more.")
        with decide(conn, "photo", f"Said whether you were there for {len(some)} photo{'s' if len(some) > 1 else ''}") as d:
            for p in some:
                d.update("shot", p["id"], said=None if body.said is None else int(body.said))
        return {"decision_id": d.id}

    @app.post("/api/photos/camera")
    def camera(body: CameraSaid, conn=Db):
        with decide(conn, "camera", f"Said whose camera {body.name[:60]} is" if body.mine is not None else f"Took back whose camera {body.name[:60]} is") as d:
            _write(conn, d, "camera", "name", body.name, mine=None if body.mine is None else int(body.mine))
        return {"decision_id": d.id}

    @app.get("/api/photos/{shot_id}/picture")
    def picture(shot_id: int, big: bool = False, conn=Db):
        p = one(conn, "SELECT path FROM shot WHERE id=?", shot_id)
        try:
            with Image.open(p["path"]) as image:
                turn = image.getexif().get(274, 1)
                image.thumbnail((1600, 1600) if big else (420, 420))
                small = image.convert("RGB")
                small.getexif()[274] = turn
                out = io.BytesIO()
                ImageOps.exif_transpose(small).save(out, "JPEG", quality=80)
        except (TypeError, OSError, ValueError, Image.DecompressionBombError):
            raise HTTPException(404, "The photo isn't where it was.")
        return Response(out.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})
