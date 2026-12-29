"""Piles of money, what may cost money one day, and when saving could stop. All figures are invented."""
import json
import shutil
import subprocess
from datetime import date
from pathlib import Path

import pytest

from mono import piles
from mono.plan import month_after

STATIC = Path(__file__).parents[1] / "src/mono/static"
node = pytest.mark.skipif(not shutil.which("node"), reason="needs node")
THIS = date.today().isoformat()[:7]
PLAN = {"model": "moneyguy", "born": "1990-06", "age": 65, "income": 6_000_000, "replace_pct": 80, "takeout": 4, "growth": 7, "inflation": 3, "raises": 3, "accounts": []}


def js(names, file, code):
    return json.loads(subprocess.run(["node", "--input-type=module", "-e", f"import {{ {names} }} from {json.dumps((STATIC / file).as_uri())}; console.log(JSON.stringify({code}))"], capture_output=True, text=True, check=True).stdout)


def spend(app, account):
    """Three full months: 4,000 in, 1,200 rent and 300 for eating out, and 50 of interest on savings."""
    for n in (1, 2, 3):
        m = month_after(THIS, -n)
        for merchant, amount, category in (("Work", 400_000, "Pay"), ("Landlord", -120_000, "Rent"), ("Diner", -30_000, "Eating out")):
            app.ok("/api/items", {"date": f"{m}-05", "merchant": merchant, "amount": amount, "category": category, "account_id": account})


def account(app, name, kind, amount):
    a = app.ok("/api/accounts", {"name": name, "type": kind})["id"]
    app.ok(f"/api/accounts/{a}/estimate", {"as_of": date.today().isoformat(), "amount": amount})
    return a


def pile(d, key):
    return next(p for p in d["piles"] if p["key"] == key)


def test_what_lies_above_a_pile_fills_the_short_ones_first():
    state = {"everyday": {"have": 900, "want": 200}, "emergency": {"have": 300, "want": 500}, "short": {"have": 0, "want": 400}}
    assert piles.moves(state, [(2030, 0)], True) == ([{"from": "everyday", "to": "emergency", "amount": 200}, {"from": "everyday", "to": "short", "amount": 400}, {"from": "everyday", "to": "invest", "amount": 100}], {})
    assert piles.moves(state, [(2030, 50), (2031, 1000)], False)[0][1:] == [{"from": "everyday", "to": "retire", "year": 2030, "amount": 50}, {"from": "everyday", "to": "retire", "year": 2031, "amount": 450}]
    assert piles.moves({"everyday": {"have": 0, "want": 200}, "emergency": {"have": 600, "want": 500}, "short": {"have": 0, "want": 0}}, [], False) == ([{"from": "emergency", "to": "everyday", "amount": 100}], {"everyday": 100})


def test_accounts_fall_into_piles_and_can_be_moved(app):
    everyday, savings = account(app, "Daily", "checking", 500_000), account(app, "Rainy", "savings", 2_000_000)
    stocks = account(app, "Stocks", "investment", 700_000)
    card = app.ok("/api/accounts", {"name": "Card", "type": "credit"})["id"]
    app.ok(f"/api/accounts/{card}/estimate", {"as_of": date.today().isoformat(), "amount": -40_000})
    spend(app, everyday)
    d = app.get("/api/piles").json()
    held = 500_000
    assert (pile(d, "everyday")["have"], d["owed"], pile(d, "emergency")["have"], pile(d, "invest")["have"], pile(d, "retire")["have"]) == (held - 40_000, 40_000, 2_000_000, 700_000, 0)
    assert (pile(d, "everyday")["want"], pile(d, "emergency")["want"]) == (150_000, 360_000)              # a month of all spending, three of the necessary
    assert sum(m["amount"] for m in d["moves"] if m["from"] == "emergency") == 1_640_000 and not d["missing"]
    app.ok("/api/piles/account", {"account_id": stocks, "pile": "retire"}); app.ok("/api/piles/everyday", {"months": 2})
    d = app.get("/api/piles").json()
    assert pile(d, "retire")["have"] == 700_000 and pile(d, "everyday")["want"] == 300_000
    app.ok(f"/api/decisions/{app.get('/api/decisions').json()[1]['id']}/undo")
    assert pile(app.get("/api/piles").json(), "invest")["have"] == 700_000
    assert app.post("/api/piles/account", json={"account_id": card, "pile": "short"}).status_code == 409
    assert app.post("/api/piles/account", json={"account_id": savings, "pile": "boat"}).status_code == 422


def test_what_is_planned_within_five_years_is_held_back(app):
    everyday, savings = account(app, "Daily", "checking", 150_000), account(app, "Rainy", "savings", 1_000_000)
    spend(app, everyday)
    car = app.ok("/api/future", {"kind": "car", "name": "Next car", "likely": "plan", "amount": 900_000, "by": month_after(THIS, 20), "data": {"miles": 90000, "a_year": 12000, "last": 110000}})["id"]
    app.ok("/api/future", {"kind": "land", "name": "Land", "likely": "plan", "amount": 5_000_000, "by": month_after(THIS, 90)})
    app.ok("/api/future", {"kind": "wedding", "name": "Wedding", "likely": "maybe", "amount": 2_000_000, "by": month_after(THIS, 12)})
    d = app.get("/api/piles").json()
    assert pile(d, "short")["want"] == 900_000 and d["moves"] == [{"from": "emergency", "to": "short", "amount": 640_000}] and d["missing"] == {"short": 260_000}
    app.ok(f"/api/future/{car}/aside", {"account_id": savings, "set_aside": 250_000})
    d, first = app.get("/api/piles").json(), None
    first = next(f for f in d["ahead"]["things"] if f["id"] == car)
    assert (first["set_aside"], first["in"], first["data"]["miles"], pile(d, "short")["have"], pile(d, "emergency")["have"]) == (250_000, 20, 90000, 250_000, 750_000)
    goal = app.get("/api/plan").json()["goals"][0]
    assert (goal["name"], goal["target"], goal["set_aside"]) == ("Next car", 900_000, 250_000)
    # Changing one changes the other, and removing the goal leaves the plan
    body = {"kind": "car", "name": "Next car", "likely": "plan", "amount": 1_000_000, "by": month_after(THIS, 20)}
    assert app.put(f"/api/future/{car}", json=body).status_code == 200 and app.get("/api/plan").json()["goals"][0]["target"] == 1_000_000
    assert app.delete(f"/api/goals/{goal['id']}").status_code == 200
    assert next(f for f in app.get("/api/piles").json()["ahead"]["things"] if f["id"] == car)["set_aside"] == 0
    app.ok(f"/api/decisions/{app.get('/api/decisions').json()[0]['id']}/undo")
    assert next(f for f in app.get("/api/piles").json()["ahead"]["things"] if f["id"] == car)["set_aside"] == 250_000
    assert app.delete(f"/api/future/{car}").status_code == 200
    for wrong in ({"kind": "yacht"}, {"until": THIS, "by": None}, {"by": "2030-13"}, {"amount": -1}, {"data": {"colour": 1}}):
        assert app.post("/api/future", json=body | wrong).status_code == 422


def test_living_costs_and_the_spare_settings_come_with_retirement(app):
    spend(app, account(app, "Daily", "checking", 150_000))
    assert app.put("/api/retirement", json=PLAN).status_code == 200
    d = app.get("/api/retirement").json()
    three = d["living"]["3"]
    assert (three["each"]["income"], three["necessary"], three["spending"], three["free"], three["by"]) == (400_000, 120_000, 150_000, 250_000, {"Rent": 120_000, "Eating out": 30_000})
    assert d["living"]["12"]["months"] == three["months"] and d["spare"] == {"cushion": 10, "over": 12, "room": True}
    app.ok("/api/retirement/spare", {"cushion": 25, "room": False})
    assert app.get("/api/retirement").json()["spare"] == {"cushion": 25, "over": 12, "room": False}
    assert app.post("/api/retirement/spare", json={"over": 5}).status_code == 422


def test_an_empty_app_has_empty_piles(app):
    d = app.get("/api/piles").json()
    assert not d["ready"] and d["moves"] == [] and all(p["have"] == 0 for p in d["piles"])


@node
def test_a_later_cost_takes_the_place_of_what_the_same_thing_costs_now():
    things = [{"monthly": 200_000, "amount": 0, "set_aside": 0, "in": 12, "left": 24, "takes": ["Rent"]}, {"monthly": 300_000, "amount": 600_000, "set_aside": 120_000, "in": 24, "left": None, "takes": ["Rent", "Mortgage"]}]
    got = js("asideAt, asideFor, extraAt, home, payment, wornIn", "future.js", f"(t => [extraAt(t, {{Rent: 50000}}, 0), extraAt(t, {{Rent: 50000}}, 12), extraAt(t, {{Rent: 50000}}, 24), extraAt(t, {{Rent: 50000}}, 25), asideFor(t[1]), asideAt(t, 23), asideAt(t, 24), wornIn({{miles: 80000, a_year: 12000, last: 200000}}), wornIn({{miles: 80000, last: 2}}), payment(20000000, 6, 30), payment(1200, 0, 1), home({{price: 40000000, down: 20, rate: 6, years: 30, tax: 1.2, upkeep: 1}})])({json.dumps(things)})")
    assert got[:9] == [0, 150_000, 450_000, 250_000, 20_000, 20_000, 0, 120, None]
    assert got[9] == pytest.approx(119_910, abs=1) and got[10] == 100                          # 200,000 at 6% over 30 years is $1,199.10 a month
    assert got[11] == {"amount": 9_200_000, "monthly": 265_190, "loan": 191_856, "rest": 40_000, "care": 33_333}


@node
def test_from_the_stopping_point_nothing_more_has_to_go_in():
    p = {"value": 9_000_000, "income": 6_000_000, "old": 430, "since": 0, "begun": 1, "age": 65, "saving": 150_000, "replace_pct": 80, "takeout": 4, "other": 0, "growth": 8, "inflation": 3, "raises": 3, "goal": None, "rate": 25, "least": ["match"], "match_pct": 3, "work_plan": "simple", "extra": 0, "ease": None}
    code = f"(p => {{ p.parts = leastParts(p, {{ira: 750000, plans: {{simple: 1700000}}}}); const a = aim(p), x = pace(p.value, a, 3, m => p.saving * 1.03 ** (m / 12)), s = x.split(x.stop), e = x.split(x.ease), z = x.split(0), g = nest(p); return {{ goal: g.goal, reaches: g.reaches, left: a.left, ease: x.ease, stop: x.stop, all: x.reaches, before: s.before.filter(v => v != null).length, s: ['on', 'least', 'none'].map(k => s[k].at(-1)), e: ['on', 'least', 'none'].map(k => e[k].at(-1)), alone: z.none.at(-1), first: s.none.findIndex(v => v != null), today: a.stopAt(0) }} }})({json.dumps(p)})"
    d = js("aim, leastParts, nest, pace", "nest.js", code)
    assert 0 < d["ease"] < d["stop"] < d["left"] and d["first"] == d["stop"] and d["before"] == d["stop"] + 1
    assert d["all"] == pytest.approx(d["reaches"]) == pytest.approx(d["s"][0]) == pytest.approx(d["e"][0])
    # Stopping there just reaches the goal; the minimum on top goes past it. At the earlier point the minimum is what makes it
    assert 1 <= d["s"][2] / d["goal"] < 1.01 and d["s"][0] > d["s"][1] > d["s"][2]
    assert 1 <= d["e"][1] / d["goal"] < 1.01 and d["e"][2] < d["goal"]
    assert d["alone"] == pytest.approx(d["goal"] * 9_000_000 / d["today"], rel=1e-9)


@node
def test_spare_money_shrinks_when_prices_outrun_pay():
    p = {"income": 400_000, "spending": 200_000, "unseen": 10_000, "cushion": 10, "raises": 0, "inflation": 3}
    got = js("sparing", "nest.js", f"(p => [sparing(p)(0), sparing(p)(12), sparing(p, () => 50000)(0), sparing({{...p, spending: 500000}})(0)])({json.dumps(p)})")
    assert got == pytest.approx([190_000, 410_000 - 220_000 * 1.03, 140_000, 10_000])


IDEA = {"start": 600_000, "resale": 0, "ramp": 0, "price": 5000, "cost": 2000, "sales": 100, "fixed": 50_000, "each": .5, "other": 0, "off": 0, "wage": 3000, "match": 3, "mine": 2000, "tax": 20, "years": 3, "want": 10, "inflation": 0}


@node
def test_a_business_worked_out_by_hand():
    d = js("month, venture, flows, worth", "venture.js", f"(p => ({{ v: venture(p), off: month({{...p, off: 6}}), loss: month({{...p, sales: 10}}), at: venture({{...p, start: venture(p).most, }}).rate, slow: flows({{...p, ramp: 4}}).slice(0, 7), back: venture({{...p, resale: 50, start: venture({{...p, resale: 50}}).most}}).rate }}))({json.dumps(IDEA)})")
    u, self_tax = d["v"]["usual"], 250_000 * .9235 * .153
    assert (u["income"], u["costs"], u["profit"], u["hours"], u["lost"]) == (500_000, 250_000, 250_000, 50, 0)
    assert u["tax"] == pytest.approx(self_tax + (250_000 - self_tax / 2) * .2) and u["net"] == pytest.approx(250_000 - u["tax"]) and u["hourly"] == pytest.approx(u["net"] / 50)
    # Six hours a week off work: 26 a month at $30, less 20% and 7.65%, with the 3% match lost too
    assert d["off"]["lost"] == pytest.approx(26 * 3000 * (1 - .2 - .0765 + .03)) and d["off"]["time"] == pytest.approx(24 * 2000)
    assert d["loss"]["profit"] == -20_000 and d["loss"]["tax"] == 0
    assert d["v"]["back"] == 4 and d["v"]["deepest"] == 600_000                       # about $1,650 a month against $6,000
    assert d["at"] == pytest.approx(10, abs=1e-6) and d["back"] == pytest.approx(10, abs=1e-6)       # paying the most still brings just the return asked for
    assert d["slow"][1] == -50_000 and d["slow"][1] < d["slow"][2] < d["slow"][4] < d["slow"][5] == pytest.approx(d["slow"][6]) == pytest.approx(u["net"])


@node
def test_each_bar_is_just_cleared_by_what_it_says_is_needed():
    d = js("bars", "venture.js", f"(p => [bars(p), bars(p).map(b => bars({{...p, sales: b.sales * 1.0001}}).find(x => x.key === b.key).met), bars(p).map(b => bars({{...p, sales: b.sales * .99}}).find(x => x.key === b.key).met), bars({{...p, price: 1500}}), bars({{...p, sales: 0}})])({json.dumps(IDEA | {'off': 5})})")
    need = {b["key"]: b for b in d[0]}
    assert need["costs"]["sales"] == pytest.approx(50_000 / 3000) and need["costs"]["price"] == pytest.approx(2500)
    assert need["costs"]["sales"] < need["even"]["sales"] < need["money"]["sales"] < need["time"]["sales"] and all(d[1]) and not any(d[2])
    assert all(b["sales"] is None and b["price"] > 2000 for b in d[3]) and all(b["price"] is None and b["sales"] > 0 for b in d[4])


def test_an_idea_is_kept_with_what_is_ahead_and_never_counts_its_gains(app):
    everyday = account(app, "Daily", "checking", 1_000_000)
    spend(app, everyday)
    assert app.get("/api/ventures").json()["wage"] is None
    app.put("/api/retirement", json=PLAN)
    d = app.get("/api/ventures").json()
    assert (d["wage"], d["wage_by"], d["growth"], d["ideas"]) == (round(6_000_000 / 2080), "income", 7, []) and d["idle"] == 1_000_000 - 150_000 - 360_000 and d["free"] == 250_000
    body = {"kind": "business", "name": "Honey", "likely": "plan", "amount": 200_000, "monthly": 0, "by": month_after(THIS, 6), "data": IDEA}
    made = app.ok("/api/future", body)["id"]
    d = app.get("/api/ventures").json()
    assert d["ideas"][0]["id"] == made and d["ideas"][0]["data"] == IDEA and d["idle"] == 290_000 and d["planned"] == []
    assert pile(app.get("/api/piles").json(), "short")["want"] == 200_000


@node
def test_the_return_when_nothing_is_put_in_or_it_never_comes_back():
    assert js("yearly", "venture.js", "[Number.isNaN(yearly([0, 5, 5])), yearly([-100, 10, 10]), yearly([-1, 1000]) === Infinity, Math.round(yearly([-100, ...Array(11).fill(0), 110]) * 1000) / 1000]") == [True, None, True, 10]
