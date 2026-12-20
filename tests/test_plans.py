"""Expecting, planning and looking back. The foundation's rule for all of it: nothing here may change what is known."""
from datetime import date, timedelta

import pytest

from mono import expect, standing
from mono.db import connect

TODAY = date.today()
day = lambda n: (TODAY + timedelta(days=n)).isoformat()


def month(n, d=1):
    y, m = divmod(TODAY.year * 12 + TODAY.month - 1 + n, 12)
    return f"{y}-{m + 1:02}-{d:02}"


def csv(*rows):
    return "Date,Description,Amount\n" + "".join(f"{d[5:7]}/{d[8:]}/{d[:4]},{w},{a}\n" for d, w, a in rows)


def books(app):
    """Everything that counts as knowledge."""
    return app.items(), app.get("/api/accounts").json(), app.get("/api/ledger", params={"level": "category", "start": "2000-01-01"}).json()


def expecting(app, name, amount, every="monthly", first=None, **more):
    return app.ok("/api/expectations", {"name": name, "amount": amount, "every": every, "first": first or month(0, 1), **more})["id"]


@pytest.fixture
def conn(app, settings):
    c = connect(settings.db_path)
    yield c
    c.close()


def test_plans_expectations_and_goals_never_touch_what_is_known(app, checking):
    app.send_file("a.csv", csv((month(-1, 3), "CITY WATER", "-60.00"), (month(-1, 5), "PAYROLL", "900.00")), account_id=checking)
    app.ok(f"/api/accounts/{checking}/estimate", {"amount": 100000, "as_of": month(-1, 20)})
    before = books(app)
    e = expecting(app, "City water", -6000, account_id=checking)
    app.ok(f"/api/expectations/{e}/skip", {"due": month(1, 1), "skip": True})
    app.ok("/api/plan", {"category": "Groceries", "month": month(0)[:7], "amount": 40000, "rolls": True})
    app.ok("/api/goals", {"name": "Trip", "target": 200000, "account_id": checking, "set_aside": 50000, "by": month(5)})
    app.ok("/api/standing/buffer", {"months": 6})
    for path in ("/api/plan", "/api/standing", "/api/ahead", "/api/expectations", "/api/forecast"):
        assert app.get(path).status_code == 200
    assert books(app) == before


# Expecting

def test_an_expected_bill_is_met_by_the_real_one_and_the_difference_is_kept(app, conn, checking):
    e = expecting(app, "City water", -6000, first=day(3), account_id=checking)
    app.send_file("a.csv", csv((day(5), "CITY WATER UTIL", "-65.50"), (day(40), "LATER", "-1.00")), account_id=checking)
    (_, series), = expect.follow(conn, day(8))
    assert (series[0]["state"], series[0]["off"], series[0]["days"], series[0]["predicted"]) == ("met", -550, 2, True)
    assert expect.how_well(series) == {"met": 1, "late": 0, "amount_off": 550, "days_off": 2} and e


def test_not_arrived_and_not_known_are_different(app, conn, checking):
    expecting(app, "City water", -6000, first=day(1), account_id=checking)
    state = lambda: expect.follow(conn, day(20), ahead=0)[0][1][0]["state"]
    assert state() == "no data"
    app.send_file("a.csv", csv((day(15), "CORNER SHOP", "-5.00")), account_id=checking)
    assert state() == "late"


def test_changing_an_expectation_leaves_what_was_said_about_the_past(app, conn):
    e = expecting(app, "Rent", -100000, every="weekly", first=day(1))
    with conn:
        conn.execute("UPDATE prediction SET due=? WHERE due=?", (day(-6), day(1)))          # as if it had been said a week ago
        conn.execute("UPDATE expectation SET first=?, created_at=? WHERE id=?", (day(-6), day(-8) + "T00:00:00+00:00", e))
    body = {"name": "Rent", "amount": -120000, "every": "weekly", "first": day(-6)}
    assert app.put(f"/api/expectations/{e}", json=body).status_code == 200
    (_, series), = expect.follow(conn)
    assert series[0]["amount"] == -100000 and {x["amount"] for x in series if x["state"] == "coming"} == {-120000}
    app.ok(f"/api/decisions/{app.get('/api/decisions').json()[0]['id']}/undo")
    (_, series), = expect.follow(conn)
    assert {x["amount"] for x in series} == {-100000}


def test_one_payment_meets_one_date_and_two_bills_do_not_share_it(app, conn, checking):
    for _ in range(2):
        expecting(app, "Streaming", -1500, first=day(1))
    app.send_file("a.csv", csv((day(1), "STREAMING", "-15.00")), account_id=checking)
    states = [s[0]["state"] for _, s in expect.follow(conn, day(2))]
    assert sorted(states) == ["met", "no data"]


def test_repeating_charges_are_offered_and_can_be_declined(app, checking):
    app.send_file("a.csv", csv(*[(month(-n, 4), "CLOUD DRIVE", "-2.99") for n in (4, 3, 2, 1)]), account_id=checking)
    (s,) = app.get("/api/expectations").json()["suggestions"]
    assert (s["every"], s["amount"], s["steady"], s["account_id"]) == ("monthly", -299, True, checking)
    app.ok("/api/findings/dismiss", {"key": s["key"]})
    assert app.get("/api/expectations").json()["suggestions"] == []
    app.ok(f"/api/decisions/{app.get('/api/decisions').json()[0]['id']}/undo")
    expecting(app, s["name"], s["amount"], first=s["first"], origin="pattern")
    d = app.get("/api/expectations").json()
    assert d["suggestions"] == [] and d["expectations"][0]["year"] == 3588


def test_the_forecast_uses_the_expectation_instead_of_its_own_guess(app, checking):
    rows_ = [(month(-n, 4), "CLOUD DRIVE", "-10.00") for n in (4, 3, 2, 1)]
    app.send_file("a.csv", csv(*rows_), account_id=checking)
    fixed = lambda: [m["fixed"] for m in app.get("/api/forecast?months=3").json()["months"][1:]]
    assert fixed() == [-1000] * 3
    expecting(app, "Cloud drive", -2500, first=month(-1, 4), low=-3000, high=-900)
    assert fixed() == [-2500] * 3 and app.get("/api/forecast?months=3").json()["recurring"] == []


def test_day_by_day_shows_the_lowest_point_and_ignores_own_transfers_overall(app, checking):
    app.ok(f"/api/accounts/{checking}/estimate", {"amount": 100000, "as_of": day(0)})
    expecting(app, "Rent", -90000, every="once", first=day(5), account_id=checking, category="Rent")
    expecting(app, "Pay", 120000, every="once", first=day(9), account_id=checking, category="Pay")
    expecting(app, "Card payment", -20000, every="once", first=day(7), account_id=checking, category="Credit card payment")
    d = app.get("/api/ahead?days=30").json()
    a = d["accounts"][0]
    assert (a["lowest"], a["lowest_on"], a["end"]) == (-10000, day(7), 110000)
    assert d["points"][-1]["known"] == 130000


@pytest.mark.parametrize("more", [{"amount": 0}, {"low": -100}, {"low": -100, "high": -50}, {"until": "2000-01-01"}])
def test_odd_expectations_are_refused(app, more):
    assert app.post("/api/expectations", json={"name": "X", "amount": -1000, "every": "monthly", "first": day(1), **more}).status_code == 409


def test_month_ends_stay_month_ends():
    e = {"every": "monthly", "first": "2026-01-31", "until": None}
    assert expect.due_dates(e, "2026-01-01", "2026-04-30") == ["2026-01-31", "2026-02-28", "2026-03-31", "2026-04-30"]


# Planning

def plan(app, **q):
    return app.get("/api/plan", params=q).json()


def test_a_plan_counts_receipt_lines_groups_and_what_is_still_to_come(app, checking):
    app.send_file("a.csv", csv((month(0, 1), "TRADER JOES", "-80.00"), (month(0, 1), "DINER", "-20.00")), account_id=checking)
    shop, diner = (next(i["id"] for i in app.items() if i["merchant"] == n) for n in ("TRADER JOES", "DINER"))
    app.ok("/api/bulk", {"ids": [shop], "set": {"category": "Groceries"}})
    app.ok("/api/bulk", {"ids": [diner], "set": {"category": "Eating out"}})
    for c, a in (("Food", 50000), ("Groceries", 30000)):
        app.ok("/api/plan", {"category": c, "month": month(0)[:7], "amount": a})
    p = plan(app)
    line = {x["category"]: x for x in p["lines"]}
    assert (line["Food"]["spent"], line["Groceries"]["spent"]) == (10000, 8000)
    assert (p["planned"], p["spent"]) == (50000, 10000)                                  # Groceries is inside Food, so it isn't counted twice
    app.ok(f"/api/items/{shop}/parts", {"parts": [{"category": "Groceries", "amount": -5000}, {"category": "Household supplies", "amount": -3000}]})
    line = {x["category"]: x for x in plan(app)["lines"]}
    assert (line["Food"]["spent"], line["Groceries"]["spent"]) == (7000, 5000)


def test_what_is_left_rolls_over_and_old_months_keep_their_plan(app, checking):
    app.send_file("a.csv", csv((month(-2, 5), "SHOP", "-70.00"), (month(-1, 5), "SHOP", "-120.00")), account_id=checking)
    app.ok("/api/bulk", {"ids": [i["id"] for i in app.items()], "set": {"category": "Groceries"}})
    app.ok("/api/plan", {"category": "Groceries", "month": month(-2)[:7], "amount": 10000, "rolls": True})
    app.ok("/api/plan", {"category": "Groceries", "month": month(0)[:7], "amount": 15000, "rolls": True})
    now_, then = plan(app)["lines"][0], plan(app, month=month(-1)[:7])["lines"][0]
    assert (then["planned"], then["carried"], then["left"]) == (10000, 3000, 1000)
    assert (now_["planned"], now_["carried"], now_["left"]) == (15000, 1000, 16000)
    app.ok("/api/plan", {"category": "Groceries", "month": month(0)[:7], "amount": None})
    assert plan(app)["lines"] == [] and plan(app, month=month(-1)[:7])["lines"]


def test_a_goal_says_what_it_takes_and_notices_money_promised_twice(app, checking):
    app.ok(f"/api/accounts/{checking}/estimate", {"amount": 100000, "as_of": day(0)})
    for name, aside in (("Car", 70000), ("Trip", 60000)):
        app.ok("/api/goals", {"name": name, "target": 130000, "by": month(4, 15), "account_id": checking, "set_aside": aside})
    car = next(g for g in plan(app)["goals"] if g["name"] == "Car")
    assert (car["short"], car["months"], car["per_month"], car["over"]) == (60000, 4, 15000, 30000)


# Dividing by hand

def test_dividing_by_hand_adds_detail_and_can_be_taken_back(app, checking):
    app.send_file("a.csv", csv((month(-1, 5), "BIG STORE", "-100.00")), account_id=checking)
    (item,) = app.items()
    send = lambda *parts: app.post(f"/api/items/{item['id']}/parts", json={"parts": [{"category": c, "amount": a} for c, a in parts]})
    cats = lambda: {r["category"]: r["total"] for r in app.get("/api/ledger", params={"level": "category", "start": "2000-01-01"}).json()["rows"]}
    assert send(("Groceries", -6000), ("Clothing and shoes", -3000)).status_code == 200
    assert cats() == {"Groceries": -6000, "Clothing and shoes": -3000, "Uncategorised": -1000}
    assert app.items()[0]["amount"] == -10000 and app.items()[0]["documents"] == 1
    assert send(("Groceries", -10000)).status_code == 200 and cats() == {"Groceries": -10000}
    assert send().status_code == 200 and cats() == {"Uncategorised": -10000}
    assert send(("Groceries", -11000)).status_code == send(("Groceries", 100)).status_code == send(("Nope", -100)).status_code == 409


# Looking at the same facts differently

@pytest.fixture
def card(app, checking):
    c = app.ok("/api/accounts", {"name": "Card", "type": "credit"})["id"]
    app.send_file("card.csv", csv((month(-2, 10), "DINER", "-40.00"), (month(-1, 5), "PAYMENT THANK YOU", "40.00")), account_id=c)
    app.send_file("bank.csv", csv((month(-2, 12), "CITY WATER", "-60.00"), (month(-1, 5), "CARD AUTOPAY PAYMENT", "-40.00"), (month(-1, 6), "CAR INSURANCE", "-120.00")), account_id=checking)
    return c


def by_month(app, lens):
    rows_ = app.get("/api/ledger", params={"level": "month", "start": "2000-01-01", "lens": lens}).json()["rows"]
    return {r["month"]: r["out"] for r in rows_}


def test_cash_counts_a_card_when_it_is_paid(app, card):
    assert by_month(app, "exact") == {month(-2)[:7]: 10000, month(-1)[:7]: 12000}
    assert by_month(app, "cash") == {month(-2)[:7]: 6000, month(-1)[:7]: 16000}


def test_spread_shares_an_amount_over_its_months_and_changes_nothing(app, card):
    before = books(app)[0]
    insurance = next(i for i in app.items() if i["merchant"] == "CAR INSURANCE")
    app.ok(f"/api/items/{insurance['id']}/covers", {"months": 7})
    out = by_month(app, "spread")
    assert out[month(-1)[:7]] + out[month(0)[:7]] == 12000 * 2 // 7 + (1 if 12000 * 2 % 7 else 0) or abs(out[month(-1)[:7]] + out[month(0)[:7]] - 12000 * 2 / 7) < 1
    assert by_month(app, "exact")[month(-1)[:7]] == 12000
    strip = lambda items: [{k: v for k, v in i.items() if k != "covers"} for i in items]
    assert strip(books(app)[0]) == strip(before)


def test_yearly_expectations_spread_by_themselves(app, checking):
    app.send_file("a.csv", csv((month(-1, 6), "CAR INSURANCE", "-120.00")), account_id=checking)
    expecting(app, "Car insurance", -12000, every="yearly", first=month(-1, 6))
    assert by_month(app, "spread") == {month(-1)[:7]: 1000, month(0)[:7]: 1000}


# Where it stands

def test_month_ends_are_worked_out_both_ways_but_never_past_the_data(app, conn, checking):
    app.send_file("a.csv", csv((month(-2, 10), "SHOP", "-100.00"), (month(-1, 10), "SHOP", "-50.00")), account_id=checking)
    app.ok(f"/api/accounts/{checking}/estimate", {"amount": 50000, "as_of": month(-1, 20)})
    s = standing.overview(conn, months=4)
    got = {d[:7]: v and v["amount"] for d, v in zip(s["days"], s["accounts"][0]["values"])}
    assert got[month(-3)[:7]] is None and got[month(-2)[:7]] == 55000 and got[month(-1)[:7]] == 50000
    assert s["sums"][0]["missing"] == ["Checking"]


def test_spare_money_after_the_buffer_the_card_and_goals(app, checking):
    rows_ = [(month(-n, 5), w, a) for n in (4, 3, 2, 1) for w, a in (("RENTAL OFFICE", "-1000.00"), ("PAYROLL", "3000.00"), ("ARCADE", "-200.00"))]
    app.send_file("a.csv", csv(*rows_), account_id=checking)
    for who, cat in (("RENTAL OFFICE", "Rent"), ("ARCADE", "Games"), ("PAYROLL", "Pay")):
        app.ok("/api/bulk", {"ids": [i["id"] for i in app.items() if i["merchant"] == who], "set": {"category": cat}})
    app.ok(f"/api/accounts/{checking}/estimate", {"amount": 900000, "as_of": day(0)})
    card = app.ok("/api/accounts", {"name": "Card", "type": "credit"})["id"]
    app.ok(f"/api/accounts/{card}/estimate", {"amount": -50000, "as_of": day(0)})
    app.ok("/api/goals", {"name": "Trip", "target": 200000, "account_id": checking, "set_aside": 100000})
    m = app.get("/api/standing").json()["measures"]
    assert (m["necessary"], m["spending"], m["free"]) == (100000, 120000, 180000)
    assert m["spare"] == 900000 - 50000 - 300000 - 100000 and m["lasts_necessary"] == 8.5


def test_things_owned_count_from_the_day_their_worth_was_said(app, checking):
    car = app.ok("/api/assets", {"name": "Car", "kind": "car"})["id"]
    app.ok(f"/api/accounts/{checking}/estimate", {"amount": 10000, "as_of": month(-3, 1)})
    app.ok(f"/api/assets/{car}/value", {"amount": 800000, "as_of": month(-1, 1)})
    sums = app.get("/api/standing?months=4").json()["sums"]
    assert [s["things"] for s in sums][0] == 0 and sums[-1]["total"] == 810000


def test_undo_still_works_for_decisions_made_before_an_upgrade_added_columns(app, conn, checking):
    import json
    d = conn.execute("SELECT id, changes FROM decision ORDER BY id LIMIT 1").fetchone()
    changes = json.loads(d["changes"])
    del changes[0]["after"]["access"]
    with conn:
        conn.execute("UPDATE decision SET changes=? WHERE id=?", (json.dumps(changes), d["id"]))
    app.ok(f"/api/decisions/{d['id']}/undo")
    assert app.get("/api/accounts").json() == []


def test_pay_twice_a_month_is_two_series_and_half_yearly_bills_are_seen(app, checking):
    pay = [(month(-n, d), "PAYROLL ACME", "2300.00") for n in (4, 3, 2, 1) for d in (1, 15)]
    app.send_file("a.csv", csv(*pay, *[(month(-n, 9), "AUTO INSURANCE", "-600.00") for n in (13, 7, 1)]), account_id=checking)
    found = {(s["name"], s["every"], s["first"][8:]): s for s in app.get("/api/expectations").json()["suggestions"]}
    assert set(found) == {("PAYROLL ACME", "monthly", "01"), ("PAYROLL ACME", "monthly", "15"), ("AUTO INSURANCE", "halfyear", "09")}
    expecting(app, "PAYROLL ACME", 230000, first=month(-1, 1))
    left = [s["first"][8:] for s in app.get("/api/expectations").json()["suggestions"] if s["name"] == "PAYROLL ACME"]
    assert left == ["15"]
    assert [m["fixed"] for m in app.get("/api/forecast?months=2").json()["months"][1:2]][0] in (460000, 400000)


def test_after_a_price_change_the_new_price_is_expected(app, checking):
    app.send_file("a.csv", csv(*[(month(-n, 4), "STREAM CO", a) for n, a in ((5, "-15.49"), (4, "-15.49"), (3, "-15.49"), (2, "-17.99"), (1, "-17.99"))]), account_id=checking)
    assert app.get("/api/expectations").json()["suggestions"][0]["amount"] == -1799
