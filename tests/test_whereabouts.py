"""Where purchases were made, and photos as witnesses. Every place, name and figure is invented."""
import os
from datetime import date, datetime, timedelta

import pytest
from PIL import Image

from mono import bought, prices, shots, whereabouts
from mono.db import connect, insert, one, rows
from mono.timeline import stamp

HOME, SHOP, CAFE, FAR = (40.0, -75.0), (40.03, -75.02), (40.05, -74.98), (43.0, -71.0)
CITIES = ["Milltown, PA", "Port Alder, PA"]


@pytest.fixture(autouse=True)
def eastern(monkeypatch):
    import time
    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def day(n):
    return (date(2025, 3, 3) + timedelta(days=n)).isoformat()


def history(settings, stops, app="moves", spots=True):
    """stops: [(day, from, to, place, name)]"""
    with connect(settings.db_path) as conn:
        h = one(conn, "SELECT id FROM history WHERE app=?", app)
        h = h["id"] if h else insert(conn, "history", app=app, read_from="x", read_at="2025-01-01")
        for d, a, b, spot, name in stops:
            start, stop = stamp(d, a), stamp(d, b)
            insert(conn, "past", history_id=h, type="stay", start=start, stop=stop, since=start, label=name if app == "lifecycle" else None, place=None if app == "lifecycle" else name, lat=spot and spot[0], lon=spot and spot[1])


def lived(settings, days=40, shop_days=(), cafe_days=()):
    out = []
    for n in range(days):
        out.append((day(n), "00:10", "11:50", HOME, "Home"))
        if n in shop_days:
            out.append((day(n), "12:00", "12:30", SHOP, None))
        if n in cafe_days:
            out.append((day(n), "13:00", "13:40", CAFE, None))
        out.append((day(n), "14:00", "23:50", HOME, "Home"))
    history(settings, out)


def paid(app, account, lines):
    app.send_file(f"bank{len(lines)}{lines[0][1][:5]}.csv", "Date,Description,Amount\n" + "\n".join(f"{d},{who},{much}" for d, who, much in lines), account_id=account)


def by_name(app, **q):
    return {(i["date"], i["merchant"]): i for i in app.get("/api/where", params=q).json()["items"]}


def photo(path, at=HOME, taken="2025-03-05 15:00:00", camera=("Acme", "Acme Phone 3"), offset=None, clock=None, stamped=None, acc=None, size=(40, 30)):
    exif = Image.Exif()
    if camera:
        exif[271], exif[272] = camera
    more = exif.get_ifd(0x8769)
    if taken:
        more[36867] = taken.replace("-", ":")
    if offset:
        more[36881] = offset
    if at:
        gps = exif.get_ifd(0x8825)
        dms = lambda v: (int(abs(v)), int(abs(v) * 60 % 60), abs(v) * 3600 % 60)
        gps[1], gps[2], gps[3], gps[4] = "N" if at[0] >= 0 else "S", dms(at[0]), "E" if at[1] >= 0 else "W", dms(at[1])
        if clock:
            gps[7] = clock
        if stamped:
            gps[29] = stamped
        if acc:
            gps[31] = float(acc)
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, "gray").save(path, exif=exif)
    return path


def look(app, folder):
    f = app.ok("/api/photos/folders", {"path": str(folder)})["id"]
    while (out := app.ok(f"/api/photos/folders/{f}/look"))["left"]:
        pass
    return f


# What the bank's words say

@pytest.mark.parametrize("text, shop, city, address", [
    ("SQ *BEAN HOUSE         MILLTOWN     PA", "SQ *BEAN HOUSE", "Milltown, PA", None),
    ("THE TOOL BARN #6656 MILLTOWN PA", "THE TOOL BARN #6656", "Milltown, PA", None),
    ("THE TOOL BARN #6656MILLTOWN PA", "THE TOOL BARN #6656", "Milltown, PA", None),
    ("BACK CLINIC AND SPORTPORT ALDERPA", "BACK CLINIC AND SPORT", "Port Alder, PA", None),
    ("BACK CLINIC 634 STEVENS AVE PORT ALDER 19075 065 840", "BACK CLINIC", "Port Alder, PA", "634 STEVENS AVE"),
    ("THE TOOL BARN #1053 1475 E VALLEY", "THE TOOL BARN #1053", None, "1475 E VALLEY"),
    ("CORNER SHOP", "CORNER SHOP", None, None),
])
def test_shop_city_and_address_come_apart(text, shop, city, address):
    assert bought.split(text, CITIES) == (shop, city, address)


def test_the_banks_own_words_and_the_real_day():
    text = "PURCHASE AUTHORIZED ON 12/30 THE TOOL BARN 1068 MILLTOWN PA P00464334123456789 CARD 1234"
    assert bought.bare(text) == "THE TOOL BARN 1068 MILLTOWN PA"
    assert bought.paid_on(text, "2025-01-02") == "2024-12-30"                    # the year before, as it was booked after New Year
    assert bought.paid_on("CORNER SHOP", "2025-01-02") is None and bought.paid_on(text, "2025-06-02") is None
    assert bought.shop_of("GAS CLUB #1080", None) == bought.shop_of("GAS CLUB #01080", "Milltown, PA") != bought.shop_of("GAS CLUB #0452", None)


def test_in_person_online_and_by_itself(app, checking):
    paid(app, checking, [("2025-03-03", "WIDGETS.COM/BILLWA", "-20.00"), ("2025-03-04", "SQ *BEAN HOUSE MILLTOWN PA", "-5.00"), ("2025-03-05", "FARAWAY CATALOG 800-555-0100 OH", "-31.00"),
                         ("2025-03-06", "GYM RECURRING PAYMENT", "-40.00"), ("2025-03-07", "ZELLE TO A FRIEND", "-15.00"), ("2025-03-08", "SOMETHING ODD", "-7.00")])
    got = {k[1]: v["how"] for k, v in by_name(app).items()}
    assert got == {"WIDGETS.COM/BILLWA": "online", "SQ *BEAN HOUSE MILLTOWN PA": "there", "FARAWAY CATALOG 800-555-0100 OH": "online", "GYM RECURRING PAYMENT": "auto", "SOMETHING ODD": None}      # money sent to a person is no purchase


# Where

def test_a_shops_place_is_learned_from_the_stops_on_the_days_you_paid(app, settings):
    card = app.ok("/api/accounts", {"name": "Card", "type": "credit"})["id"]
    lived(settings, shop_days=(2, 9, 16, 23), cafe_days=(1, 2, 5, 8, 12, 20, 26, 30))
    paid(app, card, [(day(n), "THE TOOL BARN #12 MILLTOWN PA", f"-{10 + n}.00") for n in (2, 9, 16, 23, 60)])
    got = by_name(app)
    seen, later = got[(day(9), "THE TOOL BARN #12 MILLTOWN PA")], got[(day(60), "THE TOOL BARN #12 MILLTOWN PA")]
    assert seen["sure"] == "seen" and abs(seen["lat"] - SHOP[0]) < .001 and seen["app"] == "Moves" and datetime.fromtimestamp(seen["start"]).hour == 12
    assert later["sure"] == "usual" and later["start"] is None and abs(later["lat"] - SHOP[0]) < .001           # nothing knew where you were that day
    assert {i["title"] for i in app.get("/api/time/day", params={"day": day(9)}).json()["paid"]} == {"The Tool Barn #12"}


def test_two_shops_never_share_a_place_and_a_late_booking_is_put_on_its_day(app, settings, checking):
    lived(settings, shop_days=(2, 9, 16, 23))
    paid(app, checking, [(day(n + 2), "THE TOOL BARN #12 MILLTOWN PA", f"-{10 + n}.00") for n in (2, 9, 16, 23)] + [(day(n + 2), "SQ *BEAN HOUSE MILLTOWN PA", f"-{n}.50") for n in (9, 16)])
    got = by_name(app)
    assert got[(day(11), "THE TOOL BARN #12 MILLTOWN PA")]["sure"] == "seen" and "before the bank booked it" in got[(day(11), "THE TOOL BARN #12 MILLTOWN PA")]["why"]
    assert got[(day(11), "SQ *BEAN HOUSE MILLTOWN PA")]["sure"] == "city"


def test_a_purchase_far_from_where_you_were_all_day_is_pointed_out(app, settings):
    card = app.ok("/api/accounts", {"name": "Card", "type": "credit"})["id"]
    lived(settings, days=30, shop_days=(2, 9, 16))
    away = [(day(n), "00:10", "23:50", FAR, "Hotel") for n in range(30, 34)]
    history(settings, away)
    paid(app, card, [(day(n), "THE TOOL BARN #12 MILLTOWN PA", f"-{10 + n}.00") for n in (2, 9, 16, 32)])
    got = by_name(app)[(day(32), "THE TOOL BARN #12 MILLTOWN PA")]
    assert got["sure"] == "against" and "miles" in got["why"]


def test_what_you_say_wins_holds_for_the_shop_and_can_be_undone(app, settings, checking):
    paid(app, checking, [(day(1), "SOMETHING ODD", "-7.00"), (day(5), "SOMETHING ODD", "-9.00")])
    ids = [i["id"] for i in app.get("/api/where").json()["items"]]
    did = app.ok("/api/where", {"ids": ids[:1], "how": "there", "lat": 40.03, "lon": -75.02, "name": "The odd shop", "shop": True})
    both = app.get("/api/where", params={"place": "40.030,-75.020"}).json()
    assert both["found"] == 2 and {i["sure"] for i in both["items"]} == {"said"} and {i["place"] for i in both["items"]} == {"The odd shop"}
    app.ok("/api/where", {"ids": ids[:1], "how": "online"})                      # one of them was different
    assert app.get("/api/where").json()["counts"] == {"there": 1, "online": 1}
    app.ok("/api/where", {"ids": ids[:1], "how": None})
    app.ok(f"/api/decisions/{app.get('/api/decisions').json()[0]['id']}/undo")
    app.ok(f"/api/decisions/{[d['id'] for d in app.get('/api/decisions').json() if not d['undone_at']][0]}/undo")
    app.ok(f"/api/decisions/{did['decision_id']}/undo")
    assert app.get("/api/where").json()["counts"] == {"unknown": 2}
    assert app.post("/api/where", json={"ids": ids, "how": "online", "lat": 1, "lon": 1}).status_code == 422
    assert app.post("/api/where", json={"ids": [99999], "how": "online"}).status_code == 404


def test_names_without_positions_borrow_one_only_when_sources_nearly_always_agree(app, settings):
    lived(settings, days=20, cafe_days=range(0, 20, 2))
    history(settings, [x for n in range(20) for x in [(day(n), "00:10", "11:50", None, "Home")]] + [(day(n), "13:00", "13:40", None, "Lunch") for n in range(0, 20, 2)], app="lifecycle")
    history(settings, [(day(n), "14:00", "14:30", None, "Errand") for n in range(3)], app="lifecycle")
    with connect(settings.db_path) as conn:
        t = whereabouts.tracks(conn)["Life Cycle"]["entries"]
        lent = {e["label"] for e in t if e["lent"]}
        assert lent == {"Home", "Lunch"} and all(e["lat"] is None for e in t if e["label"] == "Errand")          # three times isn't enough
        only = {"Life Cycle": whereabouts.tracks(conn)["Life Cycle"]}
        at = stamp(day(1), "08:00")
        assert whereabouts.compare(only, at, *HOME)["says"] == "agrees" and whereabouts.compare(only, at, *FAR)["says"] == "unclear"      # never speaks against


# Photos

def test_photos_are_read_where_they_are_and_copies_count_once(app, settings, tmp_path):
    folder = tmp_path.parent / f"{tmp_path.name}-pictures"
    a = photo(folder / "a.jpg")
    photo(folder / "sub/copy.jpg")
    photo(folder / "no-place.jpg", at=None)
    (folder / "broken.jpg").write_bytes(b"not a picture")
    (folder / "notes.txt").write_text("x")
    before = {p: (p.stat().st_mtime, p.read_bytes()) for p in folder.rglob("*") if p.is_file()}
    f = look(app, folder)
    d = app.get("/api/photos").json()
    assert d["folders"][0] | {"read_at": 0, "added_at": 0} == {"id": f, "path": str(folder), "added_at": 0, "read_at": 0, "files": 4, "placed": 2, "broken": 1, "partly": 0, "photos": 1}
    assert app.get("/api/sources").json() == [] and before == {p: (p.stat().st_mtime, p.read_bytes()) for p in before}          # nothing imported, nothing changed
    assert app.ok(f"/api/photos/folders/{f}/look") == {"read": 0, "placed": 0, "left": 0}
    photo(folder / "new.jpg", at=CAFE, taken="2025-03-06 12:00:00")
    os.utime(folder, (1, 1))
    assert app.ok(f"/api/photos/folders/{f}/look")["read"] == 4 and app.get("/api/photos").json()["total"] == 2
    n = app.get("/api/photos").json()["photos"][0]["id"]
    assert app.get(f"/api/photos/{n}/picture").headers["content-type"] == "image/jpeg"
    a.unlink(), (folder / "new.jpg").unlink()
    assert app.get(f"/api/photos/{n}/picture").status_code == 404
    assert app.post("/api/photos/folders", json={"path": str(folder / "sub")}).status_code == 409 and app.post("/api/photos/folders", json={"path": str(settings.data_dir)}).status_code == 409
    app.delete(f"/api/photos/folders/{f}")
    assert app.get("/api/photos").json()["total"] == 0


def test_looking_goes_on_where_it_stopped(app, settings, tmp_path):
    folder = tmp_path.parent / f"{tmp_path.name}-many"
    for n in range(6):
        photo(folder / f"{n % 3}/{n}.jpg", taken=f"2025-03-05 15:0{n}:00")
    f = app.ok("/api/photos/folders", {"path": str(folder)})["id"]
    with connect(settings.db_path) as conn:
        first = shots.look(conn, f, seconds=-1)
        assert first["read"] == 0 and first["left"] and one(conn, "SELECT read_at FROM shot_folder")["read_at"] is None
        assert shots.look(conn, f)["read"] == 6 and shots.look(conn, f)["left"] == 0


@pytest.mark.parametrize("more, late", [
    ({"offset": "-05:00", "clock": (20, 0, 0), "stamped": "2025:03:05"}, 0),            # 15:00 in the east is 20:00 UTC
    ({"clock": (20, 0, 5)}, 5),                                                         # neither zone nor day
    ({"clock": (1, 0, 0), "stamped": "2025:03:05", "taken": "2025-03-05 20:00:00"}, 0),  # the day is the local one, a known habit of older phones
    ({"clock": (13, 10, 0), "stamped": "2025:03:05"}, 6 * 3600 + 3000),                 # the position is hours old
])
def test_the_photos_two_clocks(tmp_path, more, late):
    d = shots.details(photo(tmp_path / "x.jpg", **{"taken": "2025-03-05 15:00:00", **more}))
    assert abs(d["late"] - late) <= 1 and d["ts"] == stamp("2025-03-05", more.get("taken", "0 15:00")[-8:][:5] if "taken" in more else "15:00")


def test_a_photo_from_another_time_zone_is_put_at_the_right_moment(tmp_path):
    d = shots.details(photo(tmp_path / "x.jpg", at=(48.0, 11.0), taken="2025-03-05 15:00:00", clock=(14, 0, 0), stamped="2025:03:05"))
    assert d["ts"] == stamp("2025-03-05", "09:00") and d["late"] == 0
    assert shots.details(photo(tmp_path / "y.jpg", at=(48.0, 11.0), taken="2025-03-05 15:00:00"))["fuzz"] > 3600        # only guessed from the sun


def test_which_photos_count_and_why(app, settings, tmp_path):
    folder = tmp_path.parent / f"{tmp_path.name}-judged"
    lived(settings, days=20)
    mine, theirs = ("Acme", "Acme Phone 3"), ("Other", "Other Cam")
    for n in range(6):
        photo(folder / f"mine{n}.jpg", taken=f"{day(n)} 15:0{n}:00", camera=mine)
        photo(folder / f"theirs{n}.jpg", at=FAR, taken=f"{day(n)} 16:0{n}:00", camera=theirs)
    photo(folder / "later.jpg", at=CAFE, taken="2025-08-01 12:00:00", camera=mine)
    photo(folder / "their-later.jpg", at=FAR, taken="2025-08-03 12:00:00", camera=theirs)
    photo(folder / "saved.jpg", at=FAR, taken="2025-08-05 12:00:00", camera=None)
    photo(folder / "undated.jpg", at=FAR, taken=None, camera=None)
    photo(folder / "zero.jpg", at=(0, 0), taken="2025-08-05 12:00:00", camera=mine)
    photo(folder / "rough.jpg", at=(40.5, -75.2), taken="2025-08-05 13:00:00", camera=mine, acc=30000)
    photo(folder / "old-place.jpg", at=CAFE, taken="2025-08-05 15:00:00", camera=mine, offset="-04:00", clock=(12, 0, 0), stamped="2025:08:05")
    photo(folder / "with-friend.jpg", taken=f"{day(8)} 15:00:00", camera=theirs)
    look(app, folder)
    d = app.get("/api/photos").json()
    got = {p["name"]: p for p in d["photos"]}
    assert {n: got[n]["state"] for n in ("mine0.jpg", "theirs0.jpg", "later.jpg", "their-later.jpg", "saved.jpg", "undated.jpg", "zero.jpg", "rough.jpg", "old-place.jpg", "with-friend.jpg")} == {
        "mine0.jpg": "confirmed", "theirs0.jpg": "elsewhere", "later.jpg": "likely", "their-later.jpg": "elsewhere", "saved.jpg": "open", "undated.jpg": "flawed", "zero.jpg": "flawed", "rough.jpg": "flawed", "old-place.jpg": "flawed", "with-friend.jpg": "confirmed"}
    assert "Moves" in got["mine0.jpg"]["why"] and "miles" in got["theirs0.jpg"]["why"] and "internet" in got["saved.jpg"]["why"] and "7 hours older" in got["old-place.jpg"]["why"]
    assert {c["name"]: c["mine"] for c in d["cameras"] if c["name"]} == {"Acme Phone 3": True, "Other Cam": False}
    app.ok("/api/photos/camera", {"name": "Other Cam", "mine": True})                   # you know better, but a contradiction stays one
    got = {p["name"]: p["state"] for p in app.get("/api/photos").json()["photos"]}
    assert got["their-later.jpg"] == "likely" and got["theirs0.jpg"] == "elsewhere"
    n = next(p["id"] for p in app.get("/api/photos").json()["photos"] if p["name"] == "saved.jpg")
    app.ok("/api/photos/said", {"ids": [n], "said": True})
    assert next(p for p in app.get("/api/photos").json()["photos"] if p["id"] == n)["state"] == "yes"
    app.ok(f"/api/decisions/{app.get('/api/decisions').json()[0]['id']}/undo")
    assert next(p for p in app.get("/api/photos").json()["photos"] if p["id"] == n)["state"] == "open"


def test_nobody_travels_faster_than_an_airliner(app, settings, tmp_path):
    folder = tmp_path.parent / f"{tmp_path.name}-fast"
    history(settings, [("2025-03-05", "08:00", "12:00", HOME, None)])
    photo(folder / "a.jpg", at=(-33.0, 151.0), taken="2025-03-06 05:00:00", offset="+11:00")             # an hour after the stop ends, on the other side of the world
    photo(folder / "b.jpg", at=FAR, taken="2025-03-05 18:00:00")                                         # six hours later is possible
    look(app, folder)
    got = {p["name"]: p for p in app.get("/api/photos").json()["photos"]}
    assert got["a.jpg"]["state"] == "elsewhere" and "nobody travels that fast" in got["a.jpg"]["why"] and got["b.jpg"]["state"] == "open"


def test_only_photos_that_hold_up_say_where_you_paid(app, settings, tmp_path):
    card = app.ok("/api/accounts", {"name": "Card", "type": "credit"})["id"]
    folder = tmp_path.parent / f"{tmp_path.name}-witness"
    lived(settings, days=12)
    for n in range(6):
        photo(folder / f"mine{n}.jpg", taken=f"{day(n)} 15:0{n}:00")
    for n in (40, 47, 54):
        photo(folder / f"shop{n}.jpg", at=SHOP, taken=f"{day(n)} 12:10:00")
        photo(folder / f"saved{n}.jpg", at=FAR, taken=f"{day(n)} 12:20:00", camera=None)
    look(app, folder)
    paid(app, card, [(day(n), "THE TOOL BARN #12 MILLTOWN PA", f"-{n}.00") for n in (40, 47, 54)])
    got = by_name(app)[(day(47), "THE TOOL BARN #12 MILLTOWN PA")]
    assert got["sure"] == "seen" and got["app"] == "Photo" and abs(got["lat"] - SHOP[0]) < .001
    x = app.get(f"/api/where/item/{got['id']}").json()
    assert [p["name"] for p in x["photos"]] == ["shop47.jpg"]


def test_the_shops_city_finds_the_sales_tax_rate(app, settings, checking):
    paid(app, checking, [("2025-03-03", "THE TOOL BARN #12 MILLTOWN PA", "-10.80"), ("2025-03-09", "THE TOOL BARN #12 1475 E VALLEY", "-21.60")])
    for i in app.items():
        app.ok("/api/confirm", {"ids": [i["id"]], "fields": {"category": "Tools"}})
    r = app.post("/api/prices/rates", json={"place": "Milltown", "since": "2020-01-01", "rate": 8})
    assert r.status_code == 200, r.text
    with connect(settings.db_path) as conn:
        assert [(i["place"], i["tax"], i["by"]) for i in prices.taxes(conn)["items"]] == [("Milltown", 160, "shop"), ("Milltown", 80, "name")]

