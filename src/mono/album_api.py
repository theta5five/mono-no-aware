"""Immich: connecting it, choosing albums, and taking in what their photos show."""
import json

from fastapi import HTTPException, Response
from pydantic import BaseModel, Field

from . import albums, immich, ledger
from .continuity import LIVE
from .db import Conflict, decide, insert, now, one, rows
from .ingest import ingest, reread
from .review import divide_in, hand_split

DAY = r"^\d{4}-\d{2}-\d{2}$"


class Link(BaseModel):
    address: str = Field(min_length=3, max_length=300)
    key: str | None = Field(None, min_length=10, max_length=300, pattern=r"^[\x21-\x7e]+$")      # None: the one that is saved


class Chosen(BaseModel):
    ref: str = Field(pattern=r"^[0-9a-fA-F-]{36}$")


class Hints(BaseModel):
    asset_id: int | None = None
    category: str = Field("", max_length=60)


class Taken(BaseModel):
    """What the user says a stop's photos show. Every figure was in front of them, with the pictures."""
    receipt: int | None = None                  # which photo is what
    pump: int | None = None
    before: int | None = None                   # the same pump a moment earlier, when the car was full
    dash: int | None = None
    again: list[int] = Field([], max_length=20)      # the same picture once more, which needn't come along
    day: str = Field(pattern=DAY)
    asset_id: int | None = None
    amount: int | None = Field(None, gt=0, lt=10**9)
    for_fuel: int | None = Field(None, gt=0, lt=10_000_000)
    back: bool = False
    merchant: str = Field("", max_length=80)
    gallons: float | None = Field(None, gt=0, lt=500)
    other_gallons: float | None = Field(None, gt=0, lt=500)      # of the gallons, what went into something other than the car
    other_category: str | None = Field(None, max_length=60)
    payment: int | None = None                  # which payment the stop goes by
    whole: bool = True
    odometer: float | None = Field(None, gt=0, lt=10_000_000)
    category: str | None = Field(None, max_length=60)


class Ids(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=200)


def add(app, Db, settings, real_day):
    def known(conn, table, row_id):
        found = one(conn, f"SELECT * FROM {table} WHERE id=?", row_id)
        if not found:
            raise HTTPException(404, "That isn't here any more.")
        return found

    # The connection
    @app.get("/api/immich")
    def shown(conn=Db):
        return albums.connected(conn, settings)

    @app.put("/api/immich")
    def connect(body: Link, conn=Db):
        address, had = immich.clean(body.address), immich.saved(settings)
        if not body.key and not (had and had["address"] == address):        # a saved key goes only to where it was given for
            raise Conflict("Enter the key too.")
        key = body.key or had["key"]
        may = immich.Immich(address, key).may()
        if "all" not in may and (lacks := [p for p in immich.NEEDED if p not in may]):
            raise Conflict(f"This key may not {' or '.join(immich.NEEDED[p] for p in lacks)}. In Immich, give it {', '.join(lacks)}.")
        immich.save(settings, address, key)
        albums.note(conn, "extra", ",".join(sorted(may - set(immich.NEEDED))))
        albums.note(conn, "problem", "")
        return albums.connected(conn, settings)

    @app.delete("/api/immich")
    def disconnect(conn=Db):
        """Forgets the address and the key. What was taken in stays, and so does the list of albums."""
        immich.forget(settings)
        for key in ("extra", "problem"):
            albums.note(conn, key, "")
        return {"ok": True}

    @app.get("/api/immich/albums")
    def offered(conn=Db):
        mine = {a["ref"] for a in rows(conn, "SELECT ref FROM album")}
        return sorted((a for a in immich.connect(settings).albums() if a["ref"] not in mine), key=lambda a: a["name"].lower())

    # The albums
    @app.post("/api/albums")
    def add_album(body: Chosen, conn=Db):
        found = next((a for a in immich.connect(settings).albums() if a["ref"] == body.ref), None)
        if not found:
            raise HTTPException(404, "Immich has no such album.")
        if one(conn, "SELECT id FROM album WHERE ref=?", body.ref):
            raise Conflict("That album is on the list already.")
        return {"id": insert(conn, "album", ref=found["ref"], name=found["name"], added_at=now())}

    @app.put("/api/albums/{album_id}")
    def hint(album_id: int, body: Hints, conn=Db):
        known(conn, "album", album_id)
        if body.asset_id and known(conn, "asset", body.asset_id)["kind"] != "car":
            raise Conflict("Only a car can be told by its odometer.")
        if body.category and not one(conn, "SELECT id FROM category WHERE name=?", body.category):
            raise Conflict("That category is gone.")
        conn.execute("UPDATE album SET asset_id=?, category=? WHERE id=?", (body.asset_id, body.category, album_id))
        return {"ok": True}

    @app.delete("/api/albums/{album_id}")
    def drop(album_id: int, conn=Db):
        """Off the list. Immich keeps the album, and what was taken in stays."""
        conn.execute("DELETE FROM album WHERE id=?", (album_id,))
        albums.tidy(conn)
        return {"ok": True}

    @app.post("/api/albums/look")
    def look(fresh: bool = True, conn=Db):
        return albums.look(conn, settings, fresh=fresh)

    @app.get("/api/albums/waiting")
    def waiting(conn=Db):
        return albums.overview(conn, settings)

    @app.get("/api/albums/photos/{snap_id}/picture")
    def picture(snap_id: int, big: bool = False, conn=Db):
        data, kind = immich.connect(settings).picture(known(conn, "snap", snap_id)["ref"], big)
        if kind not in ("image/jpeg", "image/webp", "image/png"):
            raise HTTPException(404, "No picture of it.")
        return Response(data, media_type=kind, headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"})

    # What becomes of a photo
    @app.post("/api/albums/take")
    def take(body: Taken, conn=Db):
        parts = {k: getattr(body, k) for k in ("receipt", "pump", "before", "dash") if getattr(body, k)}
        if not parts or len(set(parts.values())) < len(parts):
            raise Conflict("Say what each photo shows first.")
        snaps, day = {k: known(conn, "snap", i) for k, i in parts.items()}, real_day(body.day)
        if any(s["source_id"] for s in snaps.values()):
            raise Conflict("One of these photos was taken in already.")
        car = known(conn, "asset", body.asset_id) if body.asset_id else None
        if car and car["kind"] != "car":
            raise Conflict("Choose a car.")
        if body.category and not one(conn, "SELECT id FROM category WHERE name=?", body.category):
            raise Conflict("That category is gone.")
        if "receipt" in parts and not (body.amount and body.merchant.strip()):
            raise Conflict("A receipt needs its shop and its total.")
        if "receipt" not in parts and not car:
            raise Conflict("Choose the car this belongs to.")
        if "pump" in parts and not body.gallons:
            raise Conflict("Write the gallons the pump shows.")
        if car and "receipt" not in parts and not body.gallons and not body.odometer:
            raise Conflict("Write the miles on the dash.")
        if car and "dash" in parts and not body.odometer:
            raise Conflict("Write the miles on the dash, or say that photo is something else.")
        split = None
        if body.other_gallons:
            if not (car and body.gallons and body.amount) or body.back:
                raise Conflict("Write the car, the amount and all the gallons, to take a part of them out.")
            if body.other_gallons >= body.gallons:
                raise Conflict("That is as much as all the gallons. Write only what didn't go into the car.")
            if not body.other_category or not one(conn, "SELECT id FROM category WHERE name=?", body.other_category):
                raise Conflict("Say what the rest counts as.")
            split = round((body.for_fuel or body.amount) * body.other_gallons / body.gallons)
            if not split:
                raise Conflict("That part is too small to cost anything.")
            paid = one(conn, f"SELECT i.* FROM item i WHERE i.id=? AND i.amount=? AND {LIVE}", body.payment, -body.amount)
            if not paid and "receipt" not in parts:
                raise Conflict("A part can only be taken out once the payment is here. Add its statement first, or take it in as it is.")
            if paid and hand_split(conn, paid["id"]):
                raise Conflict("You divided that payment already. Take that away first.")
        server, ids = immich.connect(settings), {}
        files = {k: server.original(s["ref"], settings.max_upload_mb * 2**20) for k, s in snaps.items()}      # all of them first, so nothing is left half done when one can't be had
        for k, s in snaps.items():
            said = {"date": day, "amount": body.amount if body.back else -body.amount, "merchant": body.merchant.strip()} if k == "receipt" else None
            got = ingest(conn, settings, s["name"], files[k], photo_text=bool(said), said=said, other_text=s["text"] if said else None)
            if "source_id" not in got:
                raise Conflict(got["message"])
            ids[k] = got["source_id"]
            if said and got["duplicate"]:           # it was here already, so what was checked now goes for it
                conn.execute("DELETE FROM correction WHERE source_id=? AND json_extract(data,'$.receipt')", (ids[k],))
                insert(conn, "correction", source_id=ids[k], data=json.dumps({"receipt": True, **said}), at=now())
                reread(conn, settings, ids[k])
        item = one(conn, "SELECT i.* FROM record r JOIN link l ON l.record_id=r.id JOIN item i ON i.id=l.item_id WHERE r.source_id=? AND l.status!='rejected' AND i.status IN ('confirmed','unconfirmed') ORDER BY r.id LIMIT 1", ids["receipt"]) if "receipt" in ids else None
        if split:
            item = item or paid
            if not item or item["amount"] != -body.amount or hand_split(conn, item["id"]):
                raise Conflict("The payment couldn't be divided. Its amount is another, or you divided it already.")
        unit = ledger.KM[car["distance_unit"]] if car else 1
        with decide(conn, "add", f"Took in {len(ids)} photo{'s' if len(ids) > 1 else ''} from Immich: {body.merchant.strip() or (car and car['name'])}") as d:
            main = ids.get("receipt") or ids.get("pump")
            if car and body.gallons:
                d.insert("fill", asset_id=car["id"], at=day, gallons=round(body.gallons - (body.other_gallons or 0), 3), amount=(body.for_fuel or body.amount) - split if split else body.for_fuel or body.amount, whole=int(body.whole), odometer_km=body.odometer and body.odometer * unit,
                         item_id=item and item["id"], source_id=main or ids.get("dash"), dash_id=ids.get("dash"), created_at=now())
            elif car and body.odometer:
                d.insert("reading", asset_id=car["id"], source_id=ids.get("dash") or main, at=day, metric="odometer_km", value=body.odometer * unit, status="confirmed")
            for k, i in ids.items():
                if not one(conn, "SELECT id FROM dismissal WHERE key=?", f"carphoto:{i}"):
                    d.insert("dismissal", key=f"carphoto:{i}", at=now())
                d.update("snap", snaps[k]["id"], source_id=i)
            for i in {i for i in body.again if i not in parts.values()}:
                if not known(conn, "snap", i)["source_id"]:
                    d.update("snap", i, said="no")
            if item:
                changes = {"asset_id": car["id"]} if car and item["asset_id"] is None else {}
                if body.category and body.category != item["category"]:
                    changes |= {"category": body.category, "basis": _by_user(item["basis"])}
                if changes:
                    d.update("item", item["id"], **changes)
            if split:
                divide_in(conn, d, item, [{"description": f"Gas for {car['name']}, {body.gallons - body.other_gallons:.3f} gallons", "amount": split - (body.for_fuel or body.amount), "category": "Fuel"},
                                          {"description": f"Gas, {body.other_gallons:.3f} gallons not for {car['name']}", "amount": -split, "category": body.other_category}])
        return {"decision_id": d.id, "item_id": item and item["id"], "sources": ids}

    @app.post("/api/albums/leave")
    def leave(body: Ids, conn=Db):
        """Not for this app. The photo stays in Immich and in its album."""
        for i in body.ids:
            known(conn, "snap", i)
        with decide(conn, "remove", f"Left {len(body.ids)} photo{'s' if len(body.ids) > 1 else ''} in Immich") as d:
            for i in dict.fromkeys(body.ids):
                d.update("snap", i, said="no")
        return {"decision_id": d.id}


def _by_user(basis):
    return json.dumps({k: v for k, v in json.loads(basis or "{}").items() if k not in ("rule", "why")} | {"category": "user"})
