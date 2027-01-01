"""Receipts, pumps and odometers from Immich albums. Immich is played by a small server here; every photo, shop and figure is invented."""
import io
import json
import threading
import uuid
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from PIL import Image

from mono import albums, immich
from mono.db import connect, rows

KEY = "k" * 40
RECEIPT = "HILLTOP FUEL\n12 Orchard Way\nMilltown, PA\n03/05/2025 14:58\nREGULAR UNL\n10.000 GAL\nPRICE/GAL 3.459\nFUEL TOTAL $34.59\nTOTAL $34.59\nTHANK YOU"
PUMP = "THIS SALE\n$ 34.59\n10.000\nGALLONS\nPRICE PER GALLON\n3.459"
GROCER = "GREEN BASKET\n03/07/2025\nBREAD 4.00\nCHEESE 8.50\nTAX 0.50\nTOTAL 13.00"


class Fake:
    """Answers like Immich 4.0.1, as far as the app asks."""

    def __init__(self):
        self.albums, self.photos, self.may, self.asked = {}, {}, list(immich.NEEDED), []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def give(self, code, data, kind="application/json"):
                data = data if isinstance(data, bytes) else json.dumps(data).encode()
                self.send_response(code)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def serve(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or "{}")
                fake.asked.append((self.command, self.path))
                if self.headers.get("x-api-key") != KEY:
                    return self.give(401, {})
                path = self.path.partition("?")[0]
                if path == "/api/moved":
                    self.send_response(302)
                    self.send_header("Location", "/api/api-keys/me")
                    return self.end_headers()
                if path == "/api/api-keys/me":
                    return self.give(200, {"permissions": fake.may})
                if path == "/api/albums":
                    return self.give(200, [{"id": i, "albumName": a["name"], "assetCount": len(a["in"])} for i, a in fake.albums.items()])
                if path == "/api/search/metadata":
                    inside = fake.albums[body["filter"]["albumIds"]["any"][0]]["in"]
                    at = int(body.get("cursor") or 0)
                    return self.give(200, {"assets": {"count": 2, "items": [fake.photos[p]["about"] for p in inside[at:at + 2]], "nextCursor": str(at + 2) if at + 2 < len(inside) else None, "nextPage": None}})
                photo = fake.photos.get(path.split("/")[3])
                if not photo:
                    return self.give(404, {})
                what = path.split("/")[4]
                if what == "ocr":
                    lines = photo["text"].splitlines()
                    return self.give(200, [{"text": t, "x1": .1, "x4": .1, "x2": .9, "x3": .9, "y1": n / 30, "y2": n / 30, "y3": (n + .8) / 30, "y4": (n + .8) / 30} for n, t in enumerate(lines)][::-1])
                return self.give(200, photo["file"], "image/jpeg")
            do_GET = do_POST = serve

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.address = f"http://127.0.0.1:{self.server.server_port}"

    def album(self, name):
        ref = str(uuid.uuid4())
        self.albums[ref] = {"name": name, "in": []}
        return ref

    def photo(self, album, text, at, place=(40.0, -75.0), name="IMG.jpg"):
        ref, out, when = str(uuid.uuid4()), io.BytesIO(), datetime.fromisoformat(at)
        Image.new("RGB", (30, 20), (len(self.photos) * 9 % 255, 80, 60)).save(out, "JPEG")
        out.write(ref.encode())                      # no two alike
        about = {"id": ref, "originalFileName": name, "localDateTime": when.isoformat() + ".000Z", "fileCreatedAt": (when + timedelta(hours=5)).replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z"),
                 "isTrashed": False, "exifInfo": {"latitude": place and place[0], "longitude": place and place[1]}}
        self.photos[ref] = {"about": about, "text": text, "file": out.getvalue()}
        self.albums[album]["in"].append(ref)
        return ref


@pytest.fixture
def fake():
    f = Fake()
    yield f
    f.server.shutdown()
    f.server.server_close()


@pytest.fixture
def linked(app, fake):
    r = app.put("/api/immich", json={"address": fake.address, "key": KEY})
    assert r.status_code == 200, r.text
    return app


@pytest.fixture
def cars(app):
    """A Civic around 45,000 miles and a Truck around 120,000 in March 2025."""
    out = {}
    for name, miles in (("Civic", 40000), ("Truck", 115000)):
        out[name] = app.ok("/api/assets", {"name": name, "kind": "car"})["id"]
        for day, more in (("2024-03-01", 0), ("2025-02-01", 4600), ("2025-06-01", 6500)):
            app.ok(f"/api/cars/{out[name]}/readings", {"at": day, "value": miles + more})
    return out


def use(app, ref, **hints):
    n = app.ok("/api/albums", {"ref": ref})["id"]
    if hints:
        r = app.put(f"/api/albums/{n}", json=hints)
        assert r.status_code == 200, r.text
    return n


def look(app):
    app.ok("/api/albums/look")
    return app.get("/api/albums/waiting").json()["stops"]


def says(stop, ok):
    return " ".join(c["says"] for c in stop["checks"] if c["ok"] is ok)


def bank(app, account, *found):
    app.send_file(f"{found[0][1]}.csv", "Date,Description,Amount\n" + "".join(f"{d},{w},{a}\n" for d, w, a in found), account_id=account)


def test_the_key_stays_out_of_the_records_and_goes_nowhere_else(app, settings, fake):
    bad = app.put("/api/immich", json={"address": fake.address, "key": "wrong-key-123"})
    assert bad.status_code == 409 and "doesn't know this key" in bad.json()["detail"] and not immich.saved(settings)
    fake.may = ["album.read", "asset.read"]
    assert "asset.view" in app.put("/api/immich", json={"address": fake.address, "key": KEY}).json()["detail"]
    fake.may = [*immich.NEEDED, "asset.delete"]
    shown = app.put("/api/immich", json={"address": fake.address, "key": KEY}).json()
    assert shown["extra"] == ["asset.delete"] and KEY not in json.dumps(shown) and KEY not in app.get("/api/immich").text
    kept = settings.data_dir / "immich.json"
    assert kept.stat().st_mode & 0o777 == 0o600 and KEY not in "\n".join(connect(settings.db_path).iterdump())
    assert app.put("/api/immich", json={"address": "http://127.0.0.1:9", "key": None}).status_code == 409      # the saved key isn't tried elsewhere
    for address in ("http://8.8.8.8", "ftp://127.0.0.1", "http://me@127.0.0.1"):
        assert app.put("/api/immich", json={"address": address, "key": KEY}).status_code == 409
    with pytest.raises(immich.Refused):
        immich.Immich(fake.address, KEY)._ask("/moved")                                                         # doesn't follow
    app.delete("/api/immich")
    assert not kept.exists()


def test_albums_are_chosen_and_can_be_added_later(linked, settings, fake):
    first, second = fake.album("Receipts"), fake.album("Ferry tickets")
    for n in range(5):
        fake.photo(first, GROCER.replace("03/07", f"03/{n + 10}"), f"2025-03-{n + 10}T12:00:00")
    assert [a["name"] for a in linked.get("/api/immich/albums").json()] == ["Ferry tickets", "Receipts"]
    n = use(linked, first)
    assert len(look(linked)) == 5 and [a["name"] for a in linked.get("/api/immich/albums").json()] == ["Ferry tickets"]
    fake.albums[second]["in"].append(fake.albums[first]["in"][0])
    use(linked, second, category="Groceries")
    fake.albums[first].update(name="Shop receipts", **{"in": fake.albums[first]["in"][:3]})
    found = look(linked)
    assert len(found) == 3 and found[-1]["albums"] == ["Ferry tickets", "Shop receipts"] and found[-1]["category"] == "Groceries"
    linked.delete(f"/api/albums/{n}")
    assert len(linked.get("/api/albums/waiting").json()["stops"]) == 1
    assert {m for m, p in fake.asked} == {"GET", "POST"} and {p for m, p in fake.asked if m == "POST"} == {"/api/search/metadata"}


def test_pump_dash_and_receipt_of_one_stop_back_each_other(linked, fake, cars, checking):
    bank(linked, checking, ("03/06/2025", "HILLTOP FUEL MILLTOWN", "-34.59"))
    album = fake.album("Civic")
    use(linked, album, asset_id=cars["Civic"])
    fake.photo(album, "45,120 mi\n72°F\nTRIP 231.4", "2025-03-05T15:01:00")
    fake.photo(album, PUMP, "2025-03-05T14:57:00")
    fake.photo(album, RECEIPT, "2025-03-05T15:03:00")
    (stop,) = look(linked)
    assert (stop["what"], stop["state"], stop["asset_id"], stop["odometer"], stop["gallons"], stop["amount"]) == ("fuel", "good", cars["Civic"], 45120, 10.0, 3459), stop["checks"]
    assert [p["kind"] for p in stop["photos"]] == ["receipt", "pump", "dash"] and stop["payment"]["merchant"].startswith("HILLTOP")
    kinds = {p["kind"]: p["id"] for p in stop["photos"]}
    before = len(linked.items())
    got = linked.ok("/api/albums/take", {**kinds, "day": stop["day"], "asset_id": stop["asset_id"], "amount": stop["amount"], "for_fuel": stop["for_fuel"], "merchant": stop["merchant"], "gallons": stop["gallons"], "odometer": stop["odometer"]})
    car = next(c for c in linked.get("/api/cars").json()["cars"] if c["id"] == cars["Civic"])
    (fill,) = car["fills"]
    assert fill["item"]["id"] == got["item_id"] and fill["source_id"] == got["sources"]["receipt"] and fill["dash_id"] == got["sources"]["dash"]
    assert next(r for r in car["readings"] if r["by"] == "fill")["value"] == 45120
    assert len(linked.items()) == before and not linked.get("/api/albums/waiting").json()["stops"] and not linked.get("/api/cars").json()["photos"]
    assert linked.get(f"/api/sources/{got['sources']['dash']}/file").content == fake.photos[fake.albums[album]["in"][0]]["file"]
    assert linked.delete(f"/api/sources/{got['sources']['dash']}").status_code == 409                          # a fill-up rests on it
    linked.ok(f"/api/decisions/{got['decision_id']}/undo")
    (again,) = linked.get("/api/albums/waiting").json()["stops"]
    assert again["state"] == "good"


def test_an_album_is_never_taken_at_its_word(linked, fake, cars):
    album = fake.album("Civic")
    use(linked, album, asset_id=cars["Civic"])
    fake.photo(album, "ODO 120,050 mi", "2025-03-05T15:01:00")
    fake.photo(album, "ODO 77,000 mi", "2025-03-09T15:01:00")
    fake.photo(album, PUMP, "2025-03-20T15:01:00")
    pump, neither, truck = look(linked)
    assert truck["state"] == "against" and truck["asset_id"] == cars["Truck"] and "the miles are those of Truck" in says(truck, False)
    assert neither["state"] == "against" and "Civic must have had between 44,600 and 46,500" in says(neither, False)
    assert pump["state"] == "look" and "Only the album says" in says(pump, None)


def test_photos_of_different_stops_are_not_put_together(linked, fake, cars):
    album = fake.album("Cars")
    use(linked, album)
    fake.photo(album, RECEIPT, "2025-03-05T15:03:00")
    fake.photo(album, PUMP.replace("34.59", "51.89").replace("10.000", "15.002"), "2025-03-05T15:04:00")      # another amount
    fake.photo(album, "45,120 mi", "2025-03-05T18:00:00")                                                      # hours later
    fake.photo(album, "120,050 mi", "2025-03-05T15:05:00", place=(40.2, -75.0))                                # minutes later, far away
    assert sorted(len(s["photos"]) for s in look(linked)) == [1, 1, 1, 1]


def test_a_car_without_readings_can_not_be_proven(linked, app, fake):
    car = app.ok("/api/assets", {"name": "Scooter", "kind": "car"})["id"]
    album = fake.album("Scooter")
    use(linked, album, asset_id=car)
    fake.photo(album, "ODO 2,345 mi", "2025-03-05T15:01:00")
    (stop,) = look(linked)
    assert stop["state"] == "look" and stop["odometer"] == 2345 and "nothing to check it against" in says(stop, None)
    dash = stop["photos"][0]["id"]
    assert linked.post("/api/albums/take", json={"dash": dash, "day": stop["day"], "asset_id": car}).status_code == 409
    linked.ok("/api/albums/take", {"dash": dash, "day": stop["day"], "asset_id": car, "odometer": 2345})
    assert linked.get("/api/cars").json()["cars"][0]["readings"][0]["value"] == 2345


def test_a_receipt_keeps_what_was_checked_and_its_category(linked, settings, fake, checking):
    bank(linked, checking, ("03/08/2025", "GREEN BASKET 0042", "-13.00"))
    album = fake.album("Business")
    use(linked, album, category="Business supplies" if any(c["name"] == "Business supplies" for c in linked.get("/api/status").json()["categories"]) else "Groceries")
    fake.photo(album, GROCER, "2025-03-07T18:00:00")
    (stop,) = look(linked)
    assert stop["state"] == "good" and stop["what"] == "receipt" and stop["category"]
    got = linked.ok("/api/albums/take", {"receipt": stop["photos"][0]["id"], "day": stop["day"], "amount": 1300, "merchant": "Green Basket", "category": stop["category"]})
    (item,) = linked.items()
    assert item["id"] == got["item_id"] and item["category"] == stop["category"]
    with connect(settings.db_path) as conn:
        assert [l["description"] for l in rows(conn, "SELECT description FROM line ORDER BY ordinal")] == ["BREAD", "CHEESE", "TAX"]      # from what Immich read: the picture itself is blank here
    linked.ok(f"/api/sources/{got['sources']['receipt']}/reread")                                             # nothing can be read from it now, yet what was checked stays
    (item,) = linked.items()
    assert item["amount"] == -1300 and linked.get("/api/receipts").json()["all"]["have"] == 1


def test_left_photos_stay_away_and_come_back_with_undo(linked, fake):
    album = fake.album("Receipts")
    use(linked, album)
    fake.photo(album, GROCER, "2025-03-07T18:00:00")
    (stop,) = look(linked)
    got = linked.ok("/api/albums/leave", {"ids": [stop["photos"][0]["id"]]})
    assert look(linked) == []
    linked.ok(f"/api/decisions/{got['decision_id']}/undo")
    assert len(look(linked)) == 1


def test_without_immich_everything_else_works_and_it_says_so(linked, settings, fake):
    album = fake.album("Receipts")
    use(linked, album)
    fake.photo(album, GROCER, "2025-03-07T18:00:00")
    look(linked)
    fake.server.shutdown()
    fake.server.server_close()
    albums.tend(settings)
    d = linked.get("/api/albums/waiting").json()
    assert len(d["stops"]) == 1 and "doesn't answer" in d["problem"] and linked.get("/api/status").json()["album_photos"] == 1


@pytest.mark.parametrize("text,want", [(PUMP, (10.0, 3.459, 3459)), ("12.345 GAL @ 4.29\n$53.07", (12.345, 4.29, 5307)), ("BREAD 4.00\nCHEESE 8.50\nTOTAL 12.50", None), ("10.000\n3.459\n$35.59", None)])
def test_gallons_price_and_amount_have_to_multiply(text, want):
    assert albums.sale(text) == want


def test_what_an_odometer_can_be():
    seen = [{"at": "2025-01-01", "km": 1000}, {"at": "2025-03-02", "km": 4000}]
    between, later, earlier = (albums.expected(seen, d) for d in ("2025-02-01", "2025-03-12", "2024-12-22"))
    assert (between["low"], between["high"]) == (1000, 4000) and later["low"] == 4000 and 4500 <= later["likely"] < later["high"] and earlier["high"] == 1000 and earlier["low"] == 0
    assert albums.expected([], "2025-01-01") is None


DIAL = "60  80  9:53\nMPH\n40  100\n40  Distance to Empty\n65mi\n20  Trip Average\n25.3MPG  120\n0km/h  0\nODO  140\nP  Outside  67  45,120mi\nPARK\nx1000\nRPM"


def segments(amount, gallons):
    """A display with digits of separate bars, as on a pump."""
    from PIL import ImageDraw
    bars = {"0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "4": "fgbc", "5": "afgcd", "6": "afgedc", "7": "abc", "8": "abcdefg", "9": "abcdfg"}
    image = Image.new("RGB", (1000, 620), "#d8d4e0")
    draw = ImageDraw.Draw(image)
    for text, x, y, w, h in ((amount, 330, 60, 110, 220), (gallons, 370, 350, 75, 150)):
        for ch in text:
            t, g = w // 6, 5
            if ch == ".":
                draw.rectangle((x - w * .28, y + h - t, x - w * .28 + t, y + h), fill="#15151c")
                continue
            m = y + h // 2
            at = {"a": (x + g, y, x + w - g, y + t), "g": (x + g, m - t // 2, x + w - g, m + t // 2), "d": (x + g, y + h - t, x + w - g, y + h), "f": (x, y + g, x + t, m - g), "b": (x + w - t, y + g, x + w, m - g), "e": (x, m + g, x + t, y + h - g), "c": (x + w - t, m + g, x + w, y + h - g)}
            for bar in bars[ch]:
                draw.rectangle(at[bar], fill="#15151c")
            x += int(w * 1.45)
    out = io.BytesIO()
    image.save(out, "JPEG")
    return out.getvalue()


def test_the_odometer_is_told_from_the_speed_scale():
    assert albums.far(DIAL)[0] == [45120]
    assert albums.far("ODO 140\nRPM")[0] == [] and albums.shows({"text": DIAL, "taken": "2025-03-05T21:00:00"})["kind"] == "dash"


def test_a_pump_whose_amount_was_missed_goes_by_the_payment(linked, fake, cars, checking):
    bank(linked, checking, ("03/05/2025", "HILLTOP FUEL", "-34.59"), ("03/12/2025", "HILLTOP FUEL", "-40.00"), ("03/12/2025", "ROADSIDE FUEL", "-41.00"), ("03/20/2025", "HILLTOP FUEL", "-38.00"))
    linked.ok("/api/check", {"ids": [i["id"] for i in linked.items()], "category": "Fuel"})
    album = fake.album("Civic")
    use(linked, album, asset_id=cars["Civic"])
    for day, text in (("05", "This Sale\n10.000\nGallons"), ("12", "This Sale\n10.100\nGallons"), ("20", "Gallons"), ("28", "This Sale\n9500\nGallons")):
        fake.photo(album, text, f"2025-03-{day}T15:00:00")
        fake.photo(album, DIAL.replace("45,120", f"45,{day}0"), f"2025-03-{day}T14:58:00")
    alone, unread, two, one = look(linked)
    assert (one["state"], one["amount"], one["gallons"], one["odometer"]) == ("good", 3459, 10.0, 45050) and "only gas payment that fits" in says(one, True)
    assert two["state"] == "look" and two["amount"] is None                                                    # either of two payments
    assert unread["state"] == "look" and (unread["amount"], unread["gallons"]) == (3800, None) and "gallons couldn’t be read" in says(unread, None)
    assert (alone["state"], alone["amount"], alone["gallons"]) == ("look", None, 9.5) and "without their point" in says(alone, None)


def test_bar_digits_are_made_out_and_held_against_payments(linked, settings, fake, cars, checking):
    from mono import display
    picture = segments("48.45", "9.392")
    made_out = display.numbers(picture)
    if not made_out:
        pytest.skip("Tesseract isn't here")
    assert "4845" in made_out
    bank(linked, checking, ("03/05/2025", "HILLTOP FUEL", "-48.45"), ("03/05/2025", "ROADSIDE FUEL", "-50.00"))
    linked.ok("/api/check", {"ids": [i["id"] for i in linked.items()], "category": "Fuel"})
    album = fake.album("Civic")
    use(linked, album)
    fake.photos[fake.photo(album, "This Sale\n9.392\nGallons", "2025-03-05T15:00:00")]["file"] = picture
    (stop,) = look(linked)
    assert stop["amount"] == 4845 and "was made out on the pump, and paid to HILLTOP" in says(stop, True)


def test_the_same_dash_twice_counts_once(linked, fake, cars):
    album = fake.album("Civic")
    use(linked, album)
    for _ in range(2):
        fake.photo(album, "ODO\n45,120mi", "2025-03-05T15:00:00")
    (stop,) = look(linked)
    assert [p["kind"] for p in stop["photos"]] == ["dash", "again"] and stop["state"] == "good"
    first, twin = (p["id"] for p in stop["photos"])
    linked.ok("/api/albums/take", {"dash": first, "again": [twin], "day": stop["day"], "asset_id": stop["asset_id"], "odometer": 45120})
    assert look(linked) == []


def test_a_receipt_without_a_total_does_not_take_the_savings_for_it(linked, fake, checking):
    text = "Plum Strings\n12 Orchard Way\nMilltown PA\nINVOICE 1234\n03/05/20251:26p\nViolin rosin\nR1  20.00  12.00\nDisc 8.00\nBow\nB7  90.00  50.00\nDisc 40.00\n* Total Discount Savings Of 48.00"
    album = fake.album("Receipts")
    use(linked, album)
    fake.photo(album, text, "2025-03-05T14:00:00")
    (stop,) = look(linked)
    assert (stop["what"], stop["day"], stop["merchant"], stop["amount"]) == ("receipt", "2025-03-05", "Plum Strings", None) and "62.00" in says(stop, None)
    bank(linked, checking, ("03/06/2025", "PLUM STRINGS MILLTOWN", "-66.65"))
    (stop,) = look(linked)
    assert stop["amount"] == 6665 and stop["payment"]


CAN = [("This Sale\n8.000\nGallons", "15:00"), ("This Sale\n10.000\nGallons", "15:01")]


def fill_with_can(app, fake, cars, checking, paid=True):
    if paid:
        bank(app, checking, ("03/05/2025", "HILLTOP FUEL", "-34.59"))
        app.ok("/api/check", {"ids": [i["id"] for i in app.items()], "category": "Fuel"})
    album = fake.album("Civic")
    use(app, album, asset_id=cars["Civic"])
    fake.photo(album, "ODO\n45,120mi", "2025-03-05T14:58:00")
    for text, at in CAN:
        fake.photo(album, text, f"2025-03-05T{at}:00")
    (stop,) = look(app)
    return stop


def taken(stop, **more):
    return {p["kind"]: p["id"] for p in stop["photos"]} | {"day": stop["day"], "asset_id": stop["asset_id"], "gallons": stop["gallons"], "amount": stop["amount"], "odometer": stop["odometer"], "payment": stop["payment"] and stop["payment"]["id"]} | more


def test_gas_for_a_can_is_taken_out_of_the_cars(linked, fake, cars, checking):
    stop = fill_with_can(linked, fake, cars, checking)
    assert sorted(p["kind"] for p in stop["photos"]) == ["before", "dash", "pump"] and stop["rest"] == {"gallons": 2.0, "amount": 692} and stop["state"] == "look" and "went into a can" in says(stop, None)
    assert linked.post("/api/albums/take", json=taken(stop, other_gallons=2.0)).status_code == 409                                     # what is it then?
    assert linked.post("/api/albums/take", json=taken(stop, other_gallons=10.0, other_category="Garden and yard")).status_code == 409
    done = linked.ok("/api/albums/take", taken(stop, other_gallons=2.0, other_category="Garden and yard"))
    by = {r["category"]: r["total"] for r in linked.get("/api/ledger?level=category&start=2025-03-01&end=2025-03-31").json()["rows"]}
    assert by == {"Fuel": -2767, "Garden and yard": -692}
    assert linked.get("/api/reminders").status_code == 200                                     # what the user typed is no statement to look for
    civic = next(c for c in linked.get("/api/cars").json()["cars"] if c["name"] == "Civic")
    assert [(f["gallons"], f["amount"], bool(f["item"])) for f in civic["fills"]] == [(8.0, 2767, True)] and civic["sums"] == {"Fuel": 2767} and not civic["alone"]["count"]
    linked.ok(f"/api/decisions/{done['decision_id']}/undo")
    by = {r["category"]: r["total"] for r in linked.get("/api/ledger?level=category&start=2025-03-01&end=2025-03-31").json()["rows"]}
    assert by == {"Fuel": -3459} and len(look(linked)) == 1


def test_a_can_waits_for_the_payment_but_the_fill_up_need_not(linked, fake, cars, checking):
    stop = fill_with_can(linked, fake, cars, checking, paid=False)
    refused = linked.post("/api/albums/take", json=taken(stop, amount=3459, other_gallons=2.0, other_category="Garden and yard"))
    assert refused.status_code == 409 and "payment is here" in refused.json()["detail"]
    linked.ok("/api/albums/take", taken(stop, amount=3459))


def test_the_same_pump_twice_is_no_can(linked, fake, cars):
    album = fake.album("Civic")
    use(linked, album)
    for minute in ("00", "01"):
        fake.photo(album, "This Sale\n10.000\nGallons", f"2025-03-05T15:{minute}:00")
    fake.photo(album, "This Sale\n12.000\nGallons", "2025-03-05T15:30:00")                       # too late to be the same sale
    later, one = look(linked)
    assert {len(later["photos"]), len(one["photos"])} == {1, 2} and not later["rest"] and not one["rest"]
    assert "again" in [p["kind"] for s in (later, one) for p in s["photos"]]


def test_a_receipt_photographed_later_joins_its_fill_up(linked, fake, cars, checking):
    bank(linked, checking, ("03/05/2025", "HILLTOP FUEL", "-34.59"))
    album = fake.album("Civic")
    use(linked, album, asset_id=cars["Civic"])
    fake.photo(album, "ODO\n45,120mi", "2025-03-05T14:58:00")
    fake.photo(album, "This Sale\n10.000\nGallons", "2025-03-05T15:00:00")
    fake.photo(album, RECEIPT, "2025-03-05T17:30:00", place=(40.3, -75.0))
    fake.photo(album, RECEIPT, "2025-03-05T17:31:00", place=(40.3, -75.0))
    (stop,) = look(linked)
    assert sorted(p["kind"] for p in stop["photos"]) == ["again", "dash", "pump", "receipt"] and stop["state"] == "good" and "photographed apart" in says(stop, True)


def test_one_payment_for_two_stops_is_said(linked, fake, cars, checking):
    bank(linked, checking, ("03/05/2025", "HILLTOP FUEL", "-34.59"))
    linked.ok("/api/check", {"ids": [i["id"] for i in linked.items()], "category": "Fuel"})
    album = fake.album("Civic")
    use(linked, album, asset_id=cars["Civic"])
    for hour, gallons in (("09", "10.000"), ("15", "9.000")):
        fake.photo(album, f"This Sale\n{gallons}\nGallons", f"2025-03-05T{hour}:00:00")
        fake.photo(album, "ODO\n45,120mi", f"2025-03-05T{hour}:01:00")
    both = look(linked)
    assert [s["state"] for s in both] == ["look", "look"] and all("same payment" in says(s, None) for s in both)


def test_a_receipt_on_its_side_is_turned(linked, fake, checking):
    import shutil
    from PIL import ImageDraw, ImageFont
    if not shutil.which("tesseract"):
        pytest.skip("Tesseract isn't here")
    page = Image.new("RGB", (900, 1300), "#f4f2ec")
    ImageDraw.Draw(page).multiline_text((60, 60), RECEIPT, fill="#222222", font=ImageFont.load_default(60), spacing=40)
    dark = Image.new("RGB", (2400, 1800), "#0c0c0c")
    dark.paste(page.rotate(90, expand=True), (500, 400))
    out = io.BytesIO()
    dark.save(out, "JPEG", quality=92)
    album = fake.album("Receipts")
    use(linked, album)
    for file in (out.getvalue(), None):
        ref = fake.photo(album, "62:60\n#\ndund  1", "2025-03-05T15:00:00" if file else "2025-03-09T15:00:00")
        if file:
            fake.photos[ref]["file"] = file
    other, receipt = look(linked)
    assert (receipt["what"], receipt["amount"], receipt["day"]) == ("fuel", 3459, "2025-03-05") and other["what"] == "unclear"


def test_a_photo_without_a_place_goes_by_its_clock(linked, fake, cars):
    album = fake.album("Civic")
    use(linked, album)
    fake.photo(album, "ODO\n45,120mi", "2025-03-05T15:00:00")
    alone = fake.photo(album, "ODO\n45,120mi", "2025-03-05T15:00:06", place=None)
    fake.photos[alone]["about"]["fileCreatedAt"] = "2025-03-05T15:00:06Z"                           # five hours off
    (stop,) = look(linked)
    assert len(stop["photos"]) == 2
