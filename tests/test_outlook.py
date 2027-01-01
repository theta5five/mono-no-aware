"""Prices, sales tax, inflation and retirement. All data is invented."""
from datetime import date

import pytest

from mono import db, forecast, prices, retire
from tests.test_things import csv


@pytest.fixture
def conn(settings, app):
    return db.connect(settings.db_path)


def named(app, word, category):
    app.ok("/api/check", {"ids": [i["id"] for i in app.items() if word in i["merchant"]], "category": category})


def test_a_bill_that_rose_is_shown_and_one_that_always_differs_is_not(app, checking):
    found = [(f"{y}-{m:02}-05", "STREAMCO", f"-{p}") for y, p in ((2024, "10.00"), (2025, "12.00")) for m in range(1, 13)]
    found += [(f"2024-{m:02}-09", "POWERCO", f"-{50 + m * 3}.00") for m in range(1, 13)]
    app.send_file("a.csv", csv(*found), account_id=checking)
    named(app, "STREAMCO", "Streaming video"), named(app, "POWERCO", "Electricity")
    d = app.get("/api/prices").json()
    (t,) = d["things"]
    assert (t["first"], t["last"], t["change"], len(t["steps"])) == (1000, 1200, 20.0, 2)
    assert d["index"] == [{"year": "2025", "own": None, "things": 1, "country": 2.6}]        # one bill says nothing about prices in general


def test_your_own_prices_weigh_by_what_you_spent(conn):
    found = [{"years": {"2025": 100, "2026": up}, "spent": spent} for up, spent in ((110, 1000), (100, 1000), (120, 2000))]
    assert prices.index(conn, found) == [{"year": "2026", "own": 12.5, "things": 3, "country": 3.4}]


def test_the_same_thing_on_two_receipts_is_compared_by_the_piece(app, conn, checking):
    app.send_file("a.csv", csv(("2024-01-05", "SHOP ONE", "-9.00"), ("2025-01-05", "SHOP ONE", "-12.00")), account_id=checking)
    for i, qty, amount in zip(sorted(app.items(), key=lambda i: i["date"]), (2, 3), (-800, -1500)):
        record = conn.execute("SELECT record_id FROM link WHERE item_id=?", (i["id"],)).fetchone()[0]
        conn.execute("UPDATE record SET role='receipt', data=json_set(data,'$.adds_up',json('true')) WHERE id=?", (record,))
        conn.execute("INSERT INTO line (record_id,ordinal,description,quantity,amount) VALUES (?,0,?,?,?)", (record, f"Pale Malt 001{qty}99", qty, amount))
        conn.execute("INSERT INTO line (record_id,ordinal,description,amount) VALUES (?,1,'Sales tax',-70)", (record,))
    d = app.get("/api/prices").json()
    assert [(t["first"], t["last"], t["change"]) for t in d["things"] if t["by"] == "receipt"] == [(400, 500, 25.0)]
    assert [(y["year"], y["read"], y["worked_out"]) for y in d["taxes"]["years"]] == [("2025", 70, 0), ("2024", 70, 0)]


def test_tax_follows_the_place_and_the_day(app, checking):
    app.send_file("a.csv", csv(("2025-03-31", "TOOLS ESCONDIDO 92025", "-107.75"), ("2025-04-01", "TOOLS ESCONDIDO 92025", "-108.75"), ("2025-04-02", "TOOLS ONLINE", "-50.00"), ("2025-04-03", "FOOD ESCONDIDO 92025", "-60.00")), account_id=checking)
    named(app, "TOOLS", "Tools"), named(app, "FOOD", "Groceries")
    t = app.get("/api/prices").json()["taxes"]
    assert {i["date"]: (i["tax"], i["rate"]) for i in t["items"]} == {"2025-03-31": (775, 7.75), "2025-04-01": (875, 8.75)}
    assert t["unknown"] == {"count": 1, "amount": 5000}
    app.ok("/api/prices/choice", {"tax_place": "San Diego"})
    app.ok("/api/findings/dismiss", {"key": f"notax:{t['items'][0]['id']}"})
    t = app.get("/api/prices").json()["taxes"]
    assert {i["date"] for i in t["items"]} == {"2025-03-31", "2025-04-02"} and t["unknown"]["count"] == 0
    app.ok("/api/prices/rates", {"place": "Escondido", "since": "2025-03-01", "rate": 0})
    assert next(i for i in app.get("/api/prices").json()["taxes"]["items"] if i["date"] == "2025-03-31")["tax"] == 0


def test_inflation_is_smoothed_kept_in_bounds_and_can_fall(conn):
    known = prices.inflation(conn)
    assert (known["recent"], known["as_of"], known["anchor"], known["rate"]) == (3.7, "2026-11", 2.5, 3.1)
    now = conn.execute("SELECT value FROM price_index WHERE period='2025-12'").fetchone()[0]
    for jump, low, high in ((1.20, 6.0, 6.0), (1.06, 4.1, 4.4), (.94, -1.9, -1.6)):
        conn.execute("INSERT OR REPLACE INTO price_index (period,value) VALUES ('2026-12',?)", (now * jump,))
        assert low <= prices.inflation(conn)["rate"] <= high


def test_the_forecast_moves_everyday_spending_for_one_year_only(app, conn, checking):
    found = [(f"2025-{m:02}-{d:02}", f"SHOP {w}", f"-{40 + m * 7 % 50 + d}.00") for m in range(1, 13) for d, w in ((3, "ALPHA"), (11, "BRAVO"), (13, "CHARLIE"), (22, "DELTA")) if (m + d) % 3]
    app.send_file("a.csv", csv(*found), account_id=checking)
    named(app, "SHOP", "Groceries")
    look = lambda rate: forecast.project(conn, 24, today=date(2025, 12, 31), inflation=rate)["months"]
    flat, up, down = look(0), look(10), look(-2)
    assert all(m["dearer"] == 0 for m in flat)
    rise = [u["usual"] / f["usual"] for u, f in zip(up[1:], flat[1:])]
    assert 1.03 < rise[0] < 1.07 and rise[10] < rise[11] == rise[-1] < 1.16
    assert down[6]["usual"] > flat[6]["usual"]
    app.ok("/api/prices/choice", {"inflation": "off"})
    assert app.get("/api/forecast").json()["prices"]["rate"] == 0
    app.ok("/api/prices/choice", {"inflation": "2.5"})
    assert app.get("/api/forecast").json()["prices"]["rate"] == 2.5
    assert app.post("/api/prices/choice", json={"inflation": "lots"}).status_code == 422


def someone(age, **more):
    return {"born": f"{2026 - age}-12", "goal": None, "other": 0, "set_on": "2026-12-01", **{k: v for k, v in retire.MODELS["moneyguy"].items() if k in ("age", "replace_pct", "takeout", "growth", "inflation", "raises")}, **more}


@pytest.mark.parametrize("age, published", [(20, 6), (25, 10), (30, 17), (34, 24), (35, 27)])
def test_the_money_guy_model_gives_the_savings_rates_the_show_publishes(age, published):
    assert abs(retire.ask_for(someone(age), 0, 10_000_000, "2026-12-01")["share"] - published) <= 1


@pytest.mark.parametrize("age, published", [(25, 15), (30, 18)])
def test_the_fidelity_model_gives_its_published_rates(age, published):
    m = {k: v for k, v in retire.MODELS["fidelity"].items() if k in ("age", "replace_pct", "takeout", "growth", "inflation", "raises")}
    assert abs(retire.ask_for(someone(age) | m, 0, 10_000_000, "2026-12-01")["share"] - published) <= 1
    assert m["replace_pct"] / m["takeout"] == 10        # ten times income


def test_what_is_needed_really_reaches_the_goal():
    plan, value, income = someone(36, growth=7), 5_000_000, 8_000_000
    left, r, up = 29 * 12, retire.monthly(7), retire.monthly(3)
    goal, need = retire.target(plan, income, "2026-12-01"), retire.ask_for(plan, value, income, "2026-12-01")
    assert abs(goal - income * 1.03 ** 29 * 20) < 100
    for first, rise in ((need["even"], 0), (need["rising"], up)):
        v, pay = value, first
        for _ in range(left):
            v, pay = v * (1 + r) + pay, pay * (1 + rise)
        assert abs(v / goal - 1) < 1e-5
    assert retire.needed(1000, 1000, 12, 0) == 0 and retire.needed(1000, 2000, 0, r) is None
    assert retire.needed(0, 1200, 12, .01, .01) == pytest.approx(1200 / 12 / 1.01 ** 11)
    helped = retire.target(someone(36, other=100_000), income, "2026-12-01")
    assert helped == pytest.approx(goal - 100_000 * 12 * 1.03 ** 29 / .04, rel=1e-6)
    assert [retire.mark(retire.MODELS["moneyguy"]["marks"], a) for a in (15, 30, 35, 40, 70)] == [None, 1, 2, 3, 20]


PLAN = {"model": "moneyguy", "born": "1990-01", "age": 65, "income": 8_000_000, "replace_pct": 80, "takeout": 4, "growth": 7, "inflation": 3, "raises": 3}


def test_a_fall_asks_for_more_each_month_and_a_gain_for_less(app, conn, checking):
    a = app.ok("/api/accounts", {"name": "IRA", "type": "investment"})["id"]
    for on, amount in (("2026-01-31", 10_000_000), ("2026-02-28", 9_000_000), ("2026-03-31", 9_800_000)):
        conn.execute("INSERT INTO balance (account_id,as_of,amount,basis,created_at) VALUES (?,?,?,'manual','x')", (a, on, amount))
    app.send_file("a.csv", csv(("2026-02-10", "FUND CO", "-500.00")), account_id=checking)
    named(app, "FUND", "Retirement contribution")
    assert app.put("/api/retirement", json=PLAN).status_code == 200
    d = retire.overview(conn, "2026-04-01")
    gain, fall = d["checks"]
    assert fall["put_in"] == 50000 and fall["off"] < 0 and fall["need"]["rising"] > fall["would"]["rising"]
    assert gain["off"] > 0 and gain["need"]["rising"] < gain["would"]["rising"]
    assert d["value"] == 9_800_000 and d["need"]["even"] > d["need"]["rising"] > 0
    assert abs(d["path"][-1]["planned"] - d["goal"]) < d["goal"] * .01
    assert app.put("/api/retirement", json=PLAN | {"born": "1950-01"}).status_code == 409
    assert app.delete("/api/retirement").status_code == 200 and app.get("/api/retirement").json()["plan"] is None


def test_the_goal_follows_income(app, conn, checking):
    app.send_file("a.csv", csv(*((f"2026-{m:02}-15", "EMPLOYER", "4000.00") for m in range(1, 13))), account_id=checking)
    named(app, "EMPLOYER", "Pay")
    look = lambda **more: (app.put("/api/retirement", json=PLAN | more), retire.overview(conn, "2027-01-02"))[1]
    a, b, c, own = look(), look(income=12_000_000), look(income=None), look(goal=50_000_000)
    assert b["goal"] == pytest.approx(a["goal"] * 1.5, rel=.001) and b["need"]["share"] == a["need"]["share"]
    assert c["income"] == c["came"] == 4_800_000
    assert own["goal"] == pytest.approx(50_000_000, rel=.01)
    assert look(unseen=30_000)["saving"] == a["saving"] + 30_000
