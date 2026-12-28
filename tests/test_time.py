"""Where time goes: positions from OwnTracks, visits, hours, pay periods and money tied to an activity. All data is invented."""
import base64
import json
from datetime import date, datetime, timedelta, timezone

import pytest

from mono import hours, timeline
from mono.api import create_app

from conftest import Client
from test_regular import pay as deposits, paydays, rule, send

HOME, WORK, SHOP = (40.0, -75.0), (40.05, -75.05), (40.02, -75.0)
TODAY = date.today()


def ts(day, clock):
    return int(datetime.fromisoformat(f"{day}T{clock}").timestamp())


def spot(day, clock, at, **more):
    return {"_type": "location", "tid": "me", "tst": ts(day, clock), "lat": at[0], "lon": at[1], "acc": 15, **more}


def login(key):
    return {"Authorization": "Basic " + base64.b64encode(f"me:{key}".encode()).decode(), "X-Mono": ""}


@pytest.fixture
def phone(app):
    return app.ok("/api/time/phones", {"name": "Phone"})["key"]


def report(app, key, *messages):
    for m in messages:
        r = app.post("/api/owntracks", content=json.dumps(m), headers=login(key))
        assert (r.status_code, r.json()) == (200, [])


def activity(app, name="Work", kind="work", **more):
    return app.ok("/api/time/activities", {"name": name, "kind": kind, **more})["id"]


def usual(app, a, first="2020-01-01", **more):
    return app.ok(f"/api/time/activities/{a}/usual", {"weekdays": [0, 1, 2, 3, 4], "start": "08:00", "stop": "16:30", "unpaid": 30, "first": first, **more})["id"]


def place(app, name, at, a):
    return app.ok("/api/time/spots", {"name": name, "lat": at[0], "lon": at[1], "activity_id": a})["id"]


def workday(n=1):
    """A weekday at least n days ago."""
    d = TODAY - timedelta(days=n)
    while d.weekday() > 4:
        d -= timedelta(days=1)
    return d


def commute(d, leave="17:00"):
    """What a phone says that only reports when it moves."""
    back = (datetime.fromisoformat(f"{d}T{leave}") + timedelta(minutes=20)).strftime("%H:%M")
    return [spot(d - timedelta(days=1), "18:00", HOME), spot(d, "07:40", (40.02, -75.02)), spot(d, "08:00", WORK), spot(d, leave, (40.045, -75.045)), spot(d, back, HOME), spot(d, "23:50", HOME)]


def day(app, d):
    return app.get("/api/time/day", params={"day": str(d)}).json()


def one(app, a, d):
    return next(x for x in app.get("/api/time/hours", params={"activity_id": a, "month": str(d)[:7]}).json()["days"] if x["day"] == str(d))


# The phone

def test_a_phones_key_only_adds_positions(settings):
    from dataclasses import replace
    with Client(create_app(replace(settings, password="secret")), headers={"X-Mono": "1", "Authorization": "Basic " + base64.b64encode(b":secret").decode()}) as c:
        key = c.ok("/api/time/phones", {"name": "Phone"})["key"]
        report(c, key, spot(workday(), "12:00", HOME))
        assert c.get("/api/time/phones").json()["phones"][0]["fixes"] == 1
        for path in ("/api/time/phones", "/api/items", "/api/owntracks", "/"):
            assert c.get(path, headers=login(key)).status_code == 401
        assert c.post("/api/time/phones", json={"name": "x"}, headers=login(key)).status_code == 401
        for wrong in ("secret", "", "nope"):                    # not even the app's own password, which a browser would send along by itself
            assert c.post("/api/owntracks", content="{}", headers=login(wrong)).status_code == 401
        assert key not in json.dumps(c.get("/api/time/phones").json())


def test_strange_messages_never_block_the_phone(app, phone):
    d = workday()
    report(app, phone, spot(d, "12:00", HOME, batt=71), spot(d, "12:00", HOME), {"_type": "status"}, {"_type": "location", "lat": "x"}, [], 5, {"_type": "location", "tst": True, "lat": 1, "lon": 1},
           {"_type": "location", "tst": ts(d, "12:01"), "lat": 95, "lon": 1}, {"_type": "waypoints", "waypoints": [{"desc": "Gym:1", "lat": 40.3, "lon": -75.3, "rad": 80, "tst": 1}, 7]})
    assert app.post("/api/owntracks", content=b"\xff{", headers=login(phone)).json() == []
    assert app.post("/api/owntracks", content=b"", headers=login(phone)).json() == []
    p = app.get("/api/time/phones").json()["phones"][0]
    assert (p["fixes"], p["battery"]) == (1, 71)
    assert [s["name"] for s in app.get("/api/time/spots").json()["spots"]] == ["Gym"]
    report(app, phone, {"_type": "encrypted", "data": "x"})
    assert "encrypted" in app.get("/api/time/phones").json()["phones"][0]["problem"]


def test_nothing_is_kept_when_locations_are_off(app, phone):
    app.ok("/api/prefs", {"location": False})
    report(app, phone, spot(workday(), "12:00", HOME))
    assert app.get("/api/time/phones").json()["phones"][0]["fixes"] == 0


def test_recorder_files_and_forgetting(app, phone):
    d = workday(5)
    text = "\n".join(f"{d}T12:0{n}:00Z\t*                 \t{json.dumps(spot(d, f'12:0{n}', HOME))}" for n in range(4)) + "\nbroken {\n"
    for added in (4, 0):
        r = app.post("/api/time/phones/1/recorder", files={"files": ("2026-12.rec", text)}).json()
        assert r == {"read": 4, "added": added}
    assert app.delete("/api/time/fixes", params={"before": str(d)}).json()["deleted"] == 0
    assert app.delete("/api/time/fixes", params={"before": str(TODAY)}).json()["deleted"] == 4


# Visits

def test_silence_counts_as_staying_and_the_way_is_a_trip(app, phone):
    d, a, h = workday(), activity(app), activity(app, "Home", "home")
    place(app, "Office", WORK, a), place(app, "House", HOME, h)
    report(app, phone, *commute(d))
    segs = day(app, d)["segments"]
    assert [(s["type"], s["name"]) for s in segs] == [("stay", "House"), ("trip", None), ("stay", "Office"), ("trip", None), ("stay", "House")]
    office = segs[2]
    assert office["start"] == ts(d, "08:00") and abs(office["end"] - ts(d, "17:00")) < 300
    assert all(x["end"] == y["start"] for x, y in zip(segs, segs[1:])) and segs[1]["mode"] == "drive"


def test_long_silence_stays_unknown(app, phone):
    d = workday(4)
    report(app, phone, spot(d - timedelta(days=2), "10:00", HOME), spot(d - timedelta(days=2), "11:00", HOME), spot(d, "20:00", WORK), spot(d, "21:00", WORK))
    assert day(app, d - timedelta(days=1))["segments"] == []


def test_places_without_a_name_are_offered_and_guessed(app, phone):
    for n in range(1, 8):
        d = TODAY - timedelta(days=n)
        report(app, phone, *(commute(d) if d.weekday() < 5 else [spot(d, "12:00", HOME)]))
    found = app.get("/api/time/spots").json()["unnamed"]
    assert {f["guess"]: round(f["lat"], 2) for f in found if f["guess"]} == {"home": 40.0, "work": 40.05}
    h = activity(app, "Home", "home")
    place(app, "House", HOME, h)
    work = next(f for f in app.get("/api/time/spots").json()["unnamed"] if f["guess"] == "work")
    assert work["beside"]["name"] == "House" and work["beside"]["way"] == "north-west"


# Hours

def test_usual_hours_work_without_a_phone(app):
    a = activity(app)
    u, d = usual(app, a, unpaid=30), workday(3)
    assert (one(app, a, d)["count"], one(app, a, d)["how"]) == (480, "usual")
    app.put(f"/api/time/usual/{u}", json={"weekdays": [0, 1, 2, 3, 4], "start": "22:00", "stop": "06:00", "first": "2020-01-01"})
    assert one(app, a, d)["count"] == 480
    assert app.post(f"/api/time/activities/{a}/usual", json={"weekdays": [0], "start": "08:00", "stop": "08:30", "unpaid": 30, "first": "2020-01-01"}).status_code == 409


def test_the_phone_counts_more_than_usual_hours_and_you_more_than_the_phone(app, phone):
    a, d = activity(app), workday(2)
    usual(app, a), place(app, "Office", WORK, a)
    report(app, phone, *commute(d))
    x = one(app, a, d)
    assert x["how"] == "seen" and 505 <= x["count"] <= 515       # nine hours less the break
    app.ok("/api/time/confirm", {"activity_id": a, "days": [str(d)]})
    assert one(app, a, d)["how"] == "said" and one(app, a, d)["count"] == x["count"]
    app.ok("/api/time/say", {"activity_id": a, "day": str(d), "minutes": 60, "note": "At home"})
    assert one(app, a, d)["count"] == x["count"] + 60
    app.ok("/api/time/say", {"activity_id": a, "day": str(d), "minutes": 300, "whole": True})
    assert one(app, a, d)["count"] == 300
    app.ok(f"/api/decisions/{app.get('/api/decisions').json()[0]['id']}/undo")
    assert one(app, a, d)["count"] == x["count"] + 60


def test_near_the_usual_hours_counts_as_them(app, phone):
    a, d = activity(app), workday(2)
    usual(app, a), place(app, "Office", WORK, a)
    report(app, phone, *commute(d, leave="16:40"))
    assert (one(app, a, d)["count"], one(app, a, d)["look"]) == (480, None)


def test_a_day_the_phone_spent_elsewhere_asks(app, phone):
    a, d = activity(app), workday(2)
    usual(app, a), place(app, "Office", WORK, a)
    report(app, phone, spot(d - timedelta(days=1), "20:00", HOME), spot(d, "09:00", HOME), spot(d, "20:00", HOME))
    x = one(app, a, d)
    assert (x["how"], x["count"]) == ("away", 0) and x["look"]
    app.ok("/api/time/say", {"activity_id": a, "day": str(d), "minutes": 480, "whole": True})
    assert (one(app, a, d)["count"], one(app, a, d)["look"]) == (480, None)


def test_holidays_move_off_weekends():
    got = hours.holidays(",".join(hours.HOLIDAYS), "2026-01-01", "2026-12-31")
    assert {got[d] for d in ("2026-01-01", "2026-01-19", "2026-04-03", "2026-05-25", "2026-07-03", "2026-09-07", "2026-11-26", "2026-12-25")} >= {"Good Friday", "Independence Day", "Thanksgiving"}
    assert "2026-07-04" not in got and hours.holidays("newyear", "2027-12-01", "2027-12-31") == {"2027-12-31": "New Year’s Day"}


def test_days_off_paid_or_not(app):
    a, d = activity(app, holidays=["christmas"], holiday_paid=True), workday(3)
    usual(app, a)
    x = next(q for q in app.get("/api/time/hours", params={"activity_id": a, "month": "2025-12"}).json()["days"] if q["day"] == "2025-12-25")
    assert (x["count"], x["paid_off"], x["how"]) == (0, 480, "off")
    app.ok(f"/api/time/activities/{a}/off", {"first": str(d), "last": str(d), "name": "Sick"})
    assert (one(app, a, d)["count"], one(app, a, d)["paid_off"]) == (0, 0)


def test_what_you_were_doing_takes_that_part_of_the_day(app, phone):
    d, a, h, hobby = workday(2), activity(app), activity(app, "Home", "home"), activity(app, "Painting", "hobby")
    place(app, "Office", WORK, a), place(app, "House", HOME, h)
    report(app, phone, *commute(d))
    app.ok("/api/time/say", {"activity_id": hobby, "day": str(d), "start": "19:00", "minutes": 90})
    app.ok("/api/time/say", {"activity_id": hobby, "day": str(d), "minutes": 30})
    x = day(app, d)
    assert x["sums"][str(hobby)] == 120 * 60 and abs(sum(x["sums"].values()) - 86400) <= 3600
    before = x["sums"][str(h)]
    sleep = activity(app, "Sleep", "sleep")
    usual(app, sleep, weekdays=list(range(7)), start="23:00", stop="07:00", unpaid=0)
    x = day(app, d)
    assert x["sums"][str(sleep)] == 8 * 3600 and 0 <= x["sums"][str(h)] - (before - 8 * 3600) <= 600      # ten minutes weren't known before
    t = app.get("/api/time/totals", params={"span": "month", "at": str(d)}).json()
    assert t["sums"][str(hobby)] == 120 * 60
    assert "Painting" in app.get("/api/time/hours.csv", params={"first": str(d), "last": str(d)}).text


# Pay

def twice(**more):
    return {"every": "twice", "days": "15,31", "shift": "before", "first": "2025-01-01", "until": None, **more}


def test_pay_periods_follow_the_cut_off_days():
    got = hours.periods(twice(), "10,25", 0, "2026-02-01", "2026-03-31")
    assert [(p["first"], p["last"], p["payday"]) for p in got] == [("2026-01-26", "2026-02-10", "2026-02-13"), ("2026-02-11", "2026-02-25", "2026-02-27"), ("2026-02-26", "2026-03-10", "2026-03-13"), ("2026-03-11", "2026-03-25", "2026-03-31")]
    late = hours.periods(twice(), "31,15", 0, "2026-03-01", "2026-03-31")      # the 15th pays the month before
    assert [(p["first"], p["last"]) for p in late] == [("2026-02-16", "2026-02-28"), ("2026-03-01", "2026-03-15")]
    weekly = hours.periods({"every": "2weeks", "first": "2026-01-09", "until": None, "days": None, "shift": None}, "10,25", 5, "2026-01-09", "2026-01-31")
    assert [(p["first"], p["last"], p["payday"]) for p in weekly] == [("2025-12-22", "2026-01-04", "2026-01-09"), ("2026-01-05", "2026-01-18", "2026-01-23")]


def test_amounts_are_learned_from_earlier_paychecks():
    paid = [(4800, 180000), (5280, 198000), (5760, 216000)] * 2
    assert hours.worth(paid, 5280) == (198000, "same")
    assert hours.worth(paid, 6000) == (225000, "learned")
    assert hours.worth([(u, 200000) for u, _ in paid], 6000) == (200000, "same")      # a salary
    assert hours.worth(paid[:2], 5280) == (None, None)


def test_hours_become_the_expected_paycheck(app, checking):
    days = paydays(8)
    send(app, checking, *deposits(days[:-1]))
    r = app.ok("/api/regular", rule(days[0]))["id"]
    a = activity(app)
    usual(app, a)
    app.put(f"/api/time/activities/{a}/pay", json={"regular_id": r, "rate": 2500, "keep": 800, "cutoffs": "10,25"})
    s = app.get("/api/time/pay").json()["pay"][0]["schedule"]
    last = next(p for p in s["periods"] if p["payday"] == str(days[-1]))
    assert last["state"] == "owed" and last["amount"] == round(last["units"] / 60 * 2500 * .8)
    assert next(p for p in s["periods"] if p["payday"] == str(days[-2]))["came"]["amount"] == 200000
    done = [p for p in s["periods"] if p["last"] < str(TODAY) and not p["came"] and p["payday"] >= last["payday"]]
    assert last in done and s["owed"] >= s["closed"] == sum(p["amount"] for p in done)     # right after a cut-off two are open
    ahead = {c["due"]: c for c in app.get("/api/expectations").json()["coming"]}
    coming = next(p for p in s["periods"] if p["state"] in ("coming", "open") and p["payday"] in ahead)
    assert ahead[coming["payday"]]["amount"] == coming["amount"] and ahead[coming["payday"]]["worked"]
    d = next(x["day"] for x in last["days"] if x["count"])
    app.ok("/api/time/say", {"activity_id": a, "day": d, "minutes": 0, "whole": True})
    again = next(p for p in app.get("/api/time/pay").json()["pay"][0]["schedule"]["periods"] if p["payday"] == str(days[-1]))
    assert again["amount"] == last["amount"] - 8 * 2500 * .8
    assert app.delete(f"/api/regular/{r}").status_code == 200   # the pay plan stays, without a rule, and undo brings it back
    app.ok(f"/api/decisions/{app.get('/api/decisions').json()[0]['id']}/undo")
    assert app.get("/api/time/pay").json()["pay"][0]["schedule"]


def test_overtime_counts_time_and_a_half():
    week = [{"day": f"2026-03-0{n}", "count": 600, "paid_off": 0} for n in range(2, 7)]
    assert sum(hours._units(week, 40, "2026-03-01").values()) == 3000 + 300
    assert sum(hours._units(week, None, "2026-03-01").values()) == 3000


# Money

def test_self_employment_is_owed_until_income_is_tied_to_it(app, checking):
    d = workday(10)
    send(app, checking, (d, "SAMPLE CLIENT", "150.00"), (d, "PAINT SHOP", "-40.00"), (d, "GROCER", "-12.00"))
    a = activity(app, "Studio", "self")
    assert app.put(f"/api/time/activities/{a}/pay", json={}).status_code == 409
    app.put(f"/api/time/activities/{a}/pay", json={"rate": 5000})
    app.ok("/api/time/say", {"activity_id": a, "day": str(d - timedelta(days=1)), "minutes": 300})
    assert app.get("/api/time/pay").json()["pay"][0]["billed"]["owed"] == 25000
    ids = {i["merchant"]: i["id"] for i in app.items()}
    app.ok("/api/time/tie", {"ids": [ids["SAMPLE CLIENT"], ids["PAINT SHOP"]], "activity_id": a})
    assert app.get("/api/time/pay").json()["owed"] == 10000
    m = app.get(f"/api/time/activities/{a}/money", params={"find": "groc"}).json()
    assert (m["in"], m["out"], [f["merchant"] for f in m["found"]]) == (15000, -4000, ["GROCER"])
    b = app.get(f"/api/items/{ids['PAINT SHOP']}").json()
    assert b["activity"]["name"] == "Studio"
    app.ok("/api/time/tie", {"ids": [ids["PAINT SHOP"]], "activity_id": None})
    assert app.get(f"/api/time/activities/{a}/money").json()["out"] == 0


def test_deleting_an_activity_can_be_undone(app):
    a = activity(app)
    usual(app, a), place(app, "Office", WORK, a)
    app.delete(f"/api/time/activities/{a}")
    assert app.get("/api/time/activities").json()["activities"] == [] and app.get("/api/time/spots").json()["spots"][0]["activity_id"] is None
    app.ok(f"/api/decisions/{app.get('/api/decisions').json()[0]['id']}/undo")
    got = app.get("/api/time/activities").json()["activities"][0]
    assert got["usual"] and got["spots"] == ["Office"]


# What other trackers recorded
def life(*rows_):
    """Life Cycle's CSV, with local times eight hours behind UTC."""
    out = ["START DATE(UTC), END DATE(UTC), START TIME(LOCAL), END TIME(LOCAL), DURATION, NAME, LOCATION, NOTE", ""]
    for start, stop, name, where in rows_:
        a, b = (datetime.fromisoformat(x) for x in (start, stop))
        utc = [datetime.fromtimestamp(x.timestamp(), timezone.utc).replace(tzinfo=None) for x in (a, b)]
        local = [x - timedelta(hours=8) for x in utc]
        out.append(", ".join([*(f"{x:%Y-%m-%d %H:%M:%S}" for x in utc), *(f"{x:%Y-%m-%d %H:%M:%S} PST" for x in local), str(int((b - a).total_seconds())), name, where, ""]))
    return "\n".join(out) + "\n"


def moved(day_, *segments):
    t = lambda clock: datetime.fromisoformat(f"{day_}T{clock}").astimezone().strftime("%Y%m%dT%H%M%S%z")
    out = []
    for kind, a, b, more in segments:
        s = {"type": kind, "startTime": t(a), "endTime": t(b), "lastUpdate": "20150101T000000Z"}
        if kind == "place":
            s["place"] = {"id": 1, **more}
        else:
            s["activities"] = [{"activity": more, "group": more, "manual": False, "startTime": t(a), "endTime": t(b), "duration": 60.0, "distance": 900.0, "trackPoints": [{"lat": 40.0, "lon": -75.0, "time": t(a)}, {"lat": 40.01, "lon": -75.0, "time": t(b)}]}]
        out.append(s)
    return {"date": str(day_).replace("-", ""), "summary": None, "segments": out}


def moves_zip(path, days_):
    import io
    import zipfile
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w") as z:
        z.writestr("json/full/storyline.json", json.dumps(days_))
        z.writestr("json/daily/storyline/storyline_1.json", json.dumps(days_))
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("moves_export/json.zip", inner.getvalue())
        z.writestr("moves_export/geojson.zip", b"not this one")


def track(day_, *points, name="Home", at=HOME):
    when = lambda clock: datetime.fromisoformat(f"{day_}T{clock}").astimezone().isoformat()
    return f'<?xml version="1.0"?>\n<gpx creator="Arc App" version="1.1"><wpt lat="{at[0]}" lon="{at[1]}"><time>{when("00:00")}</time><name>{name}</name></wpt><trk><type>stationary</type><trkseg>' + "".join(
        f'<trkpt lon="{p[1]}" lat="{p[0]}"><ele>1</ele><time>{when(c)}</time></trkpt>' for c, p in points) + "</trkseg></trk></gpx>"


def past_read(app, path):
    return app.ok("/api/time/history", {"path": str(path)})["read"]


def test_life_cycle_history_counts_each_hour_once_and_names_become_activities(app, tmp_path):
    d = workday(400)
    (tmp_path / "LC_export.csv").write_text(life((f"{d}T00:00", f"{d}T08:00", "Home", "Home"), (f"{d}T01:00", f"{d}T07:00", "Sleep", "Home"), (f"{d}T08:00", f"{d}T08:30", "Commute to work", ""), (f"{d}T08:30", f"{d}T17:00", "Work", "Office, Main Street"), (f"{d}T17:00", f"{d}T23:59", "Gaming", "")))
    before = (tmp_path / "LC_export.csv").read_bytes()
    assert past_read(app, tmp_path)["lifecycle"]["entries"] == 6                    # home, sleep, home again, trip, work, gaming
    assert past_read(app, tmp_path)["lifecycle"]["entries"] == 6 and (tmp_path / "LC_export.csv").read_bytes() == before
    a = activity(app)
    x = day(app, d)
    assert [s["name"] for s in x["segments"]] == ["Home", "Sleep", "Home", "Commute to work", "Work", "Gaming"] and x["segments"][4]["place"] == "Office, Main Street" and x["segments"][4]["app"] == "Life Cycle"
    assert x["sums"]["name:Sleep"] == 6 * 3600 and sum(x["sums"].values()) <= 25 * 3600 and one(app, a, d)["count"] == 0
    seen = {n["label"]: n for n in app.get("/api/time/history").json()["names"]}
    assert seen["Work"]["guess"] == a and seen["Commute to work"]["guess"] is None and seen["Gaming"]["guess"] is None
    app.ok("/api/time/history/names", {"names": [{"app": "lifecycle", "label": "Work", "activity_id": a}, {"app": "lifecycle", "label": "Gaming", "create": True}]})
    hour = one(app, a, d)
    assert (hour["count"], hour["how"], hour["app"]) == (510, "seen", "Life Cycle")
    assert any(q["name"] == "Gaming" for q in app.get("/api/time/activities").json()["activities"])
    app.ok("/api/time/say", {"activity_id": a, "day": str(d), "minutes": 480, "whole": True})
    assert (one(app, a, d)["count"], one(app, a, d)["how"]) == (480, "said")        # the user comes first


def test_moves_exports_add_up_and_a_phone_or_life_cycle_comes_before_them(app, tmp_path):
    d, e = workday(500), workday(520)
    old = [moved(e, ("place", "09:00", "11:00", {"type": "foursquare", "name": "Cafe", "location": {"lat": 40.3, "lon": -75.0}})), moved(d, ("place", "00:00", "09:00", {"type": "home", "name": "Old name", "location": {"lat": HOME[0], "lon": HOME[1]}}))]
    new = [moved(d, ("place", "00:00", "09:00", {"type": "home", "name": "My home", "location": {"lat": HOME[0], "lon": HOME[1]}}), ("move", "09:00", "09:20", "cycling"), ("off", "09:20", "10:00", "walking"), ("place", "10:00", "18:00", {"type": "unknown", "location": {"lat": WORK[0], "lon": WORK[1]}}))]
    moves_zip(tmp_path / "moves_export-6.zip", old)
    moves_zip(tmp_path / "moves_export-7.zip", new)
    (tmp_path / "broken.zip").write_bytes(b"PK no")
    assert past_read(app, tmp_path)["moves"]["entries"] == 4                        # a day only the older one has is kept
    x = day(app, d)["segments"]
    assert [(s["type"], s["name"]) for s in x] == [("stay", "Home"), ("trip", None), ("stay", None)] and x[0]["place"] == "My home" and x[1]["mode"] == "cycle" and len(x[1]["path"]) == 2
    a = activity(app)
    place(app, "Office", WORK, a)                                                 # naming a place names old visits too
    assert day(app, d)["segments"][2]["activity"] == "Work" and one(app, a, d)["count"] == 480
    (tmp_path / "lc.csv").write_text(life((f"{d}T12:00", f"{d}T13:00", "Lunch", "")))
    past_read(app, tmp_path / "lc.csv")
    assert [(s["name"], s["end"] - s["start"]) for s in day(app, d)["segments"]][2:] == [("Office", 7200), ("Lunch", 3600), ("Office", 18000)]
    h = {x["app"]: x for x in app.get("/api/time/history").json()["histories"]}
    app.patch(f"/api/time/history/{h['lifecycle']['id']}", json={"counts": False})
    assert len(day(app, d)["segments"]) == 3
    assert app.delete(f"/api/time/history/{h['moves']['id']}").status_code == 200 and not day(app, d)["segments"]


def test_what_a_phone_reported_comes_before_history(app, phone, tmp_path):
    d = workday(3)
    report(app, phone, *commute(d))
    was = [(s["start"], s["end"]) for s in day(app, d)["segments"]]
    (tmp_path / "lc.csv").write_text(life((f"{d}T00:00", f"{d}T23:59", "Beach", "")))
    past_read(app, tmp_path)
    got = day(app, d)["segments"]
    assert [(s["start"], s["end"]) for s in got if s["by"] == "phone"] == was and sum(s["end"] - s["start"] for s in got) <= 86400


def test_every_copy_of_an_arc_day_adds_its_points_and_missing_days_stay_unknown(app, tmp_path):
    d, later = workday(600), workday(590)
    (tmp_path / f"{d}.gpx").write_text(track(d, ("08:00", HOME), ("09:00", HOME), ("10:00", HOME)))
    (tmp_path / f"{d} 2.gpx").write_text(track(d, ("10:00", HOME), ("11:00", HOME), ("12:00", HOME)))
    (tmp_path / f"{d} 3.gpx").write_text((tmp_path / f"{d} 2.gpx").read_text())
    (tmp_path / f"{later}.gpx").write_text(track(later, ("08:00", HOME), ("09:00", HOME)))
    (tmp_path / "other.gpx").write_text(track(d, ("13:00", WORK), ("15:00", WORK)).replace("Arc App", "Something"))
    assert past_read(app, tmp_path)["arc"]["entries"] == 2
    s, = day(app, d)["segments"]
    assert (s["name"], s["end"] - s["start"]) == ("Home", 4 * 3600)
    assert not day(app, d + timedelta(days=2))["segments"]


def test_a_place_without_an_export_says_so_and_nothing_is_kept_when_locations_are_off(app, tmp_path):
    assert app.post("/api/time/history", json={"path": str(tmp_path)}).status_code == 409
    assert app.post("/api/time/history", json={"path": str(tmp_path / "nothing")}).status_code == 409
    assert app.get("/api/time/history").json() == {"histories": [], "names": []}


def test_names_can_be_undone_and_go_with_their_activity(app, tmp_path):
    d = workday(300)
    (tmp_path / "lc.csv").write_text(life((f"{d}T08:00", f"{d}T17:00", "Work", "")))
    past_read(app, tmp_path)
    a = activity(app)
    app.ok("/api/time/history/names", {"names": [{"app": "lifecycle", "label": "Work", "activity_id": a}]})
    assert one(app, a, d)["count"] == 540
    assert app.delete(f"/api/time/activities/{a}").status_code == 200
    assert day(app, d)["segments"][0]["activity"] is None


def test_one_name_can_stand_for_two_jobs_by_place(app, tmp_path):
    d, e = workday(300), workday(310)
    (tmp_path / "lc.csv").write_text(life((f"{d}T08:00", f"{d}T17:00", "Work", "First Street"), (f"{e}T08:00", f"{e}T12:00", "Work", "Second Street")))
    past_read(app, tmp_path)
    a, b = activity(app), activity(app, "Second job")
    app.ok("/api/time/history/names", {"names": [{"app": "lifecycle", "label": "Work", "activity_id": a}, {"app": "lifecycle", "label": "Work", "place": "Second Street", "activity_id": b}]})
    assert [one(app, x, y)["count"] for x, y in ((a, d), (a, e), (b, d), (b, e))] == [540, 0, 0, 240]
    n, = app.get("/api/time/history").json()["names"]
    assert n["activity_id"] == a and {p["place"]: p["activity_id"] for p in n["places"]} == {"First Street": None, "Second Street": b}


def test_old_stubs_say_nothing_about_what_is_left_of_pay_now(app, settings):
    from mono.db import connect
    stub = "Paycheck stub\nPay date: {on}\nGross pay   1,000.00\nFederal withholding   {tax}\nNet pay   {net}\n"
    app.send_file("old.txt", stub.format(on="2024-01-15", tax="400.00", net="600.00"))
    with connect(settings.db_path) as conn:
        assert hours._keep(conn, None, "2024-03-01") == 600 and hours._keep(conn, None, "2026-06-01") is None
    app.send_file("new.txt", stub.format(on="2026-05-15", tax="200.00", net="800.00"))
    with connect(settings.db_path) as conn:
        assert hours._keep(conn, None, "2026-06-01") == 800
