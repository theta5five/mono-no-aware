"""Receipts of shops, which purchases should have one, and everything bought. All shops' numbers and figures are invented."""
import json
import shutil
import subprocess
from datetime import date, timedelta
from pathlib import Path

import pytest
from test_accounts_in_one_file import make_pdf

from mono.coverage import stretches
from mono.db import connect
from mono.ingest import shops
from mono.ingest.mint import _investing
from mono.ingest.paper import read_receipt
from mono.receipts import _looked

TILL = """1 EXAMPLE PKWY. SAMPLETOWN CA. 90000
STORE MGR A PERSON 5550000000
9001      00051     12345       {day} 09:15 AM
SELF CHECKOUT
000000000001 ANGLE VLV <A>
     1/2"X3/8" ANGLE VALVE
     2@10.00                              20.00
000000000002 TAPE ROLL <A>                 5.00
     BLUE TAPE 2 IN.
MAX REFUND VALUE $22.50
     Instant Vol Savings                  -2.00
SUBTOTAL                                  23.00
SALES TAX                                  1.84
TOTAL                                    $24.84
XXXXXXXXXXXX1111 VISA
                                      USD$ 24.84
PO/JOB NAME: garden gate
RETURN POLICY DEFINITIONS
"""
BACK = """1 EXAMPLE PKWY. SAMPLETOWN CA. 90000
9001      00018     54321       06/09/26 10:15 AM
REFUND-CUSTOMER COPY
* ORIG REC: 9001 051 12345 06/01/26 TA *
000000000002 TAPE ROLL <A>                -5.00
SUBTOTAL                                  -5.00
SALES TAX                                 -0.40
TOTAL                                    -$5.40
XXXXXXXXXXXX1111 VISA
"""
CARD = "Date,Description,Amount\n{rows}"


def test_a_till_receipt_is_read_with_quantities_savings_and_tax():
    c = shops.read(TILL.format(day="06/01/26")).claims[0]
    assert (c.date, c.amount, c.merchant) == ("2026-06-01", -2484, "The Home Depot")
    assert [(n["description"], n["quantity"], n["amount"]) for n in c.lines] == [
        ('1/2"X3/8" ANGLE VALVE', 2.0, -2000), ("BLUE TAPE 2 IN.", None, -500), ("Instant Vol Savings, BLUE TAPE 2 IN.", None, 200), ("Sales tax", None, -184)]
    assert c.extra["adds_up"] and c.extra["card"] == "1111" and c.extra["job"] == "garden gate" and c.extra["order"] == "9001 00051 12345"


def test_money_back_is_money_in():
    c = shops.read(BACK).claims[0]
    assert (c.amount, c.lines[0]["amount"], c.extra["refund_of"], c.extra["adds_up"]) == (540, 500, "9001 00051 12345", True)
    c = read_receipt("CORNER SHOP\n06/09/2026\nREFUND\nLamp -20.00\nTotal -20.00\n").claims[0]
    assert (c.amount, c.lines[0]["amount"]) == (2000, 2000)


def test_the_general_reader_skips_the_address_and_reads_price_times_quantity():
    c = read_receipt("12 Example Street\nCORNER SHOP\n06/09/2026\nGarden hose\n2 @ 3.50   7.00\nTotal 7.00\n").claims[0]
    assert c.merchant == "CORNER SHOP" and c.lines == [{"description": "Garden hose", "quantity": 2.0, "amount": -700}] and c.extra["adds_up"]


def test_an_online_checkout_without_a_date_uses_the_day_it_was_saved():
    text = "Order 7001\nThank you!\nYour order is confirmed\nShow order summary $85.00\nending with 1111 - $85.00\n"
    r = shops.read(text, "(1) Thank you - Samplebows - Checkout.pdf", "2026-05-04")
    assert (r.claims[0].date, r.claims[0].amount, r.claims[0].merchant, r.claims[0].extra["order"]) == ("2026-05-04", -8500, "Samplebows", "7001")
    assert shops.read(text, "x.pdf", None) is None


@pytest.fixture
def card(app):
    return app.ok("/api/accounts", {"name": "My card", "type": "credit", "last4": "1111"})["id"]


def test_a_receipt_joins_its_payment_and_the_card_tells_two_apart(app, card):
    other = app.ok("/api/accounts", {"name": "Other card", "type": "credit", "last4": "2222"})["id"]
    app.send_file("o.csv", CARD.format(rows="06/01/2026,THE HOME DEPOT #9001,-24.84\n"), account_id=other)
    app.send_file("c.csv", CARD.format(rows="06/03/2026,THE HOME DEPOT #9001,-24.84\n"), account_id=card)
    app.send_file("r.pdf", make_pdf([TILL.format(day="06/01/26")]))
    mine = [i for i in app.items() if i["receipt"] == "full"]
    assert [(i["account_id"], i["amount"]) for i in mine] == [(card, -2484)] and len(app.items()) == 2
    page = app.get(f"/api/items/{mine[0]['id']}").json()["receipt"]
    assert page["state"] == "full" and page["job"] == "garden gate"


def test_two_orders_of_the_same_amount_are_two_purchases(app, card):
    app.send_file("a.pdf", make_pdf([TILL.format(day="06/01/26")]))
    app.send_file("b.pdf", make_pdf([TILL.format(day="06/01/26").replace("12345", "12346")]))
    app.send_file("c.pdf", make_pdf([TILL.format(day="06/01/26") + "Copy\n"]))                  # the first one again
    assert sorted(i["documents"] for i in app.items()) == [1, 2]


def test_what_should_have_a_receipt_and_what_not(app, card):
    day = (date.today() - timedelta(days=5)).strftime("%m/%d/%Y")
    app.send_file("c.csv", CARD.format(rows=f"{day},THE HOME DEPOT #9001,-50.00\n{day},NETFLIX.COM,-15.00\n{day},REFUND FROM SHOP,9.00\n01/05/2020,THE HOME DEPOT #9001,-10.00\n"), account_id=card)
    d = app.get("/api/receipts").json()
    assert [i["amount"] for i in d["recent"]] == [-5000] and [g["count"] for g in d["older"]] == [1]
    assert (d["all"]["wanted"], d["all"]["have"], d["all"]["none"]) == (2, 0, 1) and app.get("/api/status").json()["receipts"] == 1
    item = d["recent"][0]
    say = lambda **k: app.ok("/api/receipts/choice", [k])
    say(about="item", key=str(item["id"]), wants=False)
    assert not app.get("/api/receipts").json()["recent"]
    app.ok(f"/api/decisions/{app.get('/api/decisions').json()[0]['id']}/undo")
    assert app.get("/api/receipts").json()["recent"]
    say(about="category", key="Home improvement", wants=False)
    assert app.get("/api/receipts").json()["all"]["wanted"] == 0
    say(about="shop", key="home depot", wants=True)                        # the narrower answer goes first
    assert app.get("/api/receipts").json()["all"]["wanted"] == 2
    say(about="shop", key="home depot", wants=None)
    say(about="category", key="Home improvement", wants=None)
    app.ok("/api/receipts/least", {"least": 2000})
    assert app.get("/api/receipts").json()["all"]["wanted"] == 1
    assert app.post("/api/receipts/choice", json=[{"about": "category", "key": "Nope", "wants": True}]).status_code == 404


def test_a_receipt_without_a_payment_says_why(app, card):
    app.send_file("r.pdf", make_pdf([TILL.format(day="06/01/26")]))
    (alone,) = app.get("/api/receipts").json()["alone"]
    assert "ending in 1111, My card" in alone["why"] and "No statement for those days" in alone["why"]
    app.send_file("c.csv", CARD.format(rows="06/03/2026,THE HOME DEPOT #9001,-24.84\n"), account_id=card)
    assert app.get("/api/receipts").json()["alone"] == [] and len(app.items()) == 1


@pytest.mark.parametrize("day, says", [
    ("2025-10-11", "the first one here starts on 2025-10-22"), ("2025-10-21", "the first one here starts on 2025-10-22"), ("2025-10-22", "no payment of this amount is on it"),
    ("2025-11-19", "no payment of this amount is on it"), ("2025-12-20", "may be on the next one"), ("2026-02-01", "No statement for those days is here yet.")])
def test_an_opening_balance_is_no_statement_for_the_days_before_it(day, says):
    assert says in _looked([("2025-10-22", "2025-11-21"), ("2025-11-22", "2025-12-21")], day)


def test_the_days_a_statement_covers_start_after_its_opening_balance(app, settings, card):
    app.send_file("c.csv", CARD.format(rows="10/18/2025,BOOKED LATE,-5.00\n11/03/2025,THE HOME DEPOT #9001,-24.84\n"), account_id=card)
    with connect(settings.db_path) as conn:
        assert stretches(conn, card) == [("2025-10-18", "2025-11-03")]                          # an export: its first to its last row
        source = conn.execute("SELECT id FROM source").fetchone()[0]
        for day, amount in (("2025-10-21", -30000), ("2025-11-21", -12000)):
            conn.execute("INSERT INTO balance(account_id, source_id, as_of, amount, status, basis, created_at) VALUES(?,?,?,?,'unconfirmed','statement','2026-01-01')", (card, source, day, amount))
        assert stretches(conn, card) == [("2025-10-22", "2025-11-21")]


def test_everything_bought_adds_up_to_what_was_paid(app, card):
    app.send_file("c.csv", CARD.format(rows="06/03/2026,THE HOME DEPOT #9001,-24.84\n06/04/2026,THE HOME DEPOT #9001,-30.00\n06/05/2026,NETFLIX.COM,-15.00\n"), account_id=card)
    app.send_file("r.pdf", make_pdf([TILL.format(day="06/01/26")]))
    look = lambda **k: app.get("/api/purchases", params=k).json()
    d = look()
    assert (d["count"], d["listed"], d["total"], d["listed_total"], d["tax"]) == (4, 3, -5484, -2484, -184)
    assert look(show="all")["total"] == -6984 and look(show="missing")["count"] == 1 and look(show="listed", find="tape")["count"] == 2
    assert look(find="garden gate")["count"] == 3 and look(start="2025-01-01", end="2025-12-31")["count"] == 0


@pytest.mark.parametrize("category, words, amount, means", [
    ("Investments", "SAMPLE FD CL F 3 SOLICITED PROSPECTUS ENCLOSED", -5000, "buy"), ("Investment Transfer", "EQUITY INCOME FD CL F SOLICITED", 5000, "sell"),
    ("Investments", "SAMPLE FD CL F 3 CASH DIV ON 12.5 AT DAILY ACCRUAL RATE", 50, "income"), ("Investments", "SAMPLE FD LONG CAP GN 12 AT $ .5 PER SHARE", 600, "income"),
    ("Investments", "SAMPLE FD FROM LONG TERM CAP GAIN AT $ 50 PER SHARE", -600, "buy"), ("Investments", "Part of Electronic tfr from SAMPLE WORKS RCPT # 1", 700, "deposit"),
    ("Investments", "1.5  SAMPLE BALANCED FD CL EDP", -300, "buy"), ("Investments", "STANDARD BANK DEPOSIT @ $1.0000", -300, "buy"), ("Investments", "STANDARD BANK DEPOSIT @ $1.0000", 300, "sell"),
    ("Financial", "MGMTFEE TO ADVISOR", -300, "fee"), ("Paycheck", "SALARY DEFERRAL", 300, "deposit"), ("Investments", "2017 CONTRIBUTION", 300, "deposit"), ("Investments", "SOMETHING NEW", 300, "other")])
def test_mints_rows_inside_an_investment_account(category, words, amount, means):
    assert _investing(category, words, amount) == means


# Saving steps

def _pay(app, account):
    first = date.today().replace(day=1)
    out = []
    for k in range(1, 5):
        d = first
        for _ in range(k):
            d = (d - timedelta(days=1)).replace(day=1)
        out += [f"{d:%m/%d/%Y},PAYROLL SAMPLE WORKS,4000.00", f"{d:%m}/03/{d:%Y},APARTMENTS RENT,-1000.00", f"{d:%m}/04/{d:%Y},ROTH IRA,-400.00"]
    app.send_file("bank.csv", CARD.format(rows="\n".join(out)), account_id=account)
    app.ok(f"/api/accounts/{account}/estimate", {"as_of": date.today().isoformat(), "amount": 200000})


def _steps(app, guide):
    d = app.get("/api/steps").json()
    return {s["title"]: s for s in next(g for g in d["guides"] if g["key"] == guide)["steps"]}, d


def test_steps_say_they_cannot_tell_before_anything_is_here(app):
    mine, d = _steps(app, "moneyguy")
    assert len(mine) == 9 and mine["Deductibles covered"]["state"] == "ask" and mine["Emergency reserves"]["state"] == "ask" and d["need"] is None


def test_answers_fill_steps_and_can_be_taken_back(app, checking):
    answer = lambda key, value: app.post("/api/steps/answer", json={"key": key, "value": value}).status_code
    assert answer("deductible", "50000") == 200 and _steps(app, "moneyguy")[0]["Deductibles covered"]["state"] == "not"
    assert answer("children", "no") == 200 and _steps(app, "ramsey")[0]["Children’s college"]["state"] == "skip"
    assert answer("children", None) == 200 and _steps(app, "ramsey")[0]["Children’s college"]["state"] == "ask"
    assert answer("children", "maybe") == answer("nonsense", "1") == answer("match", "nan") == answer("match", "200") == 422 and answer("rate:99", "5") == 404


def test_cash_and_living_costs_decide_the_emergency_step(app, checking):
    _pay(app, checking)
    mine, d = _steps(app, "ramsey")
    assert d["cash"] == 200000 and d["need"] and mine["$1,000 starter emergency fund"]["state"] == "done" and mine["3 to 6 months of expenses"]["state"] == "part"
    assert next(g for g in d["guides"] if g["key"] == "ramsey")["at"] == 2


# The retirement sliders

@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
@pytest.mark.parametrize("model", [{}, {"model": "fidelity", "age": 67, "replace_pct": 45, "takeout": 4.5, "growth": 6.2, "inflation": 2.5, "raises": 4, "other": 90000}, {"goal": 90000000}])
def test_the_sliders_do_the_same_arithmetic_as_the_server(app, model):
    account = app.ok("/api/accounts", {"name": "Nest", "type": "investment"})["id"]
    plan = {"model": "moneyguy", "born": "1991-03", "age": 65, "income": 6000000, "replace_pct": 80, "takeout": 4, "growth": None, "inflation": 3, "raises": 3, "unseen": 40000, "accounts": [account]} | model
    assert app.put("/api/retirement", json=plan).status_code == 200
    d = app.get("/api/retirement").json()
    p = {"value": 0, "income": d["income"], "old": d["months_old"], "since": d["since"], "begun": round(plan["age"] * 12) - d["months_old"] - d["months"], "saving": d["saving"], "goal": None, "other": 0} | {k: plan.get(k) for k in ("age", "replace_pct", "takeout", "growth", "inflation", "raises")} | {k: v for k, v in model.items() if k in ("goal", "other")}
    file = Path(__file__).parents[1] / "src/mono/static/nest.js"
    out = json.loads(subprocess.run(["node", "--input-type=module", "-e", f"import {{ nest }} from {json.dumps(file.as_uri())}; console.log(JSON.stringify(nest({json.dumps(p)})))"], capture_output=True, text=True, check=True).stdout)
    assert out["left"] == d["months"]
    for ours, theirs in (("goal", "goal"), ("goal_then", "goal_then"), ("rising", None), ("even", None), ("reaches", "reaches")):
        want = d[theirs] if theirs else d["need"][ours]
        assert out[ours] == pytest.approx(want, rel=1e-6, abs=2), ours


def test_a_years_amount_typed_as_a_months_is_noticed(app, settings):
    account = app.ok("/api/accounts", {"name": "My SIMPLE plan", "type": "investment"})["id"]
    rows, today = [], date.today()
    with connect(settings.db_path) as conn:
        from mono.db import insert, now
        source = insert(conn, "source", sha256="x", name="plan.csv", kind="statement", size=1, added_at=now(), mime="text/csv", path="", kept=0, account_id=account)
        for k in range(12):
            for who in ("SALARY DEFERRAL", "EMPLOYER CONTRIBUTION"):
                insert(conn, "trade", source_id=source, day=(today - timedelta(days=15 + 30 * k)).isoformat(), action="Journal", means="deposit", name=who, amount=10000)
    plan = {"model": "moneyguy", "born": "1991-03", "age": 65, "income": 6000000, "replace_pct": 80, "takeout": 4, "growth": None, "inflation": 3, "raises": 3, "accounts": []}
    app.put("/api/retirement", json=plan | {"unseen": 240000})
    d = app.get("/api/retirement").json()
    assert d["workplace"]["own"] == d["workplace"]["employer"] == 120000 and d["workplace"]["simple"] and d["odd"]["yearly"] and d["saving"] == 240000
    app.put("/api/retirement", json=plan | {"unseen": 0})
    d = app.get("/api/retirement").json()
    assert d["odd"] is None and d["unseen_by"] == "statements" and d["saving"] == d["workplace"]["monthly"] == 20000


# Saving hard until a minimum is enough

CAPS = {"ira": 750000, "plans": {"simple": 1700000}, "hsa": 440000, "family": 875000}
SAVER = {"value": 9_000_000, "income": 6_000_000, "old": 430, "since": 0, "begun": 1, "age": 65, "saving": 100000, "replace_pct": 80, "takeout": 4, "other": 0, "growth": 8, "inflation": 3, "raises": 3, "goal": None,
         "rate": 25, "least": ["ira", "match"], "match_pct": 3, "work_plan": "simple", "extra": 0, "ease": None}


def _aim(*cases):
    file = Path(__file__).parents[1] / "src/mono/static/nest.js"
    code = f"import {{ aim, leastParts, nest }} from {json.dumps(file.as_uri())}; console.log(JSON.stringify({json.dumps(cases)}.map(p => {{ p.parts = leastParts(p, {json.dumps(CAPS)}); return {{ ...aim(p), parts: p.parts, goal_then: nest(p).goal_then }} }})))"
    return json.loads(subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True, check=True).stdout)


def _run(p, a):
    """The same months walked one by one: the amount until `ease`, then only the minimum. Ends with the money of the last day."""
    month = lambda percent: (1 + percent / 100) ** (1 / 12)
    v, r = p["value"], month(p["growth"])
    for m in range(a["left"]):
        least = sum(x * month(rise) ** m for _, x, rise in a["parts"])
        v = v * r + (max(a["pay"] * month(p["raises"]) ** m, least) if m < a["ease"] else least)
    return v


node = pytest.mark.skipif(not shutil.which("node"), reason="needs node")


@node
def test_the_minimum_is_made_of_the_parts_ticked():
    sums = [round(sum(x for _, x, _ in a["parts"])) for a in _aim(SAVER, SAVER | {"least": ["own", "rest"]}, SAVER | {"least": ["hsa", "family"], "extra": 5000}, SAVER | {"work_plan": "none"}, SAVER | {"least": []}, SAVER | {"least": ["own", "rest"], "income": 90_000_000})]
    assert sums == [62500 + 15000, round(1700000 / 12), round(875000 / 12) + 5000, 62500, 0, round(1700000 / 12)]          # own and rest never pass the limit


@node
def test_the_usual_rate_goes_on_until_the_minimum_reaches_the_goal():
    (a,) = _aim(SAVER)
    assert 0 < a["ease"] == a["byRate"] < a["left"] and a["pay"] == pytest.approx(125000) and not a["done"]
    assert 1 <= _run(SAVER, a) / a["goal_then"] < 1.01                          # the first month that is enough
    assert _run(SAVER, a | {"ease": a["ease"] - 1}) < a["goal_then"]


@node
def test_with_the_age_fixed_a_fall_asks_for_more_and_a_gain_for_less():
    age = _aim(SAVER)[0]["ease"] + 60
    cases = [SAVER | {"ease": age, "value": round(9_000_000 * x)} for x in (.8, 1, 1.05, 4)]
    fall, same, gain, plenty = _aim(*cases)
    assert fall["pay"] > same["pay"] > gain["pay"] >= gain["least"]
    for p, a in zip(cases[:3], (fall, same, gain)):
        assert _run(p, a) == pytest.approx(a["goal_then"], rel=1e-6)
        assert a["plan"]["reaches"] * 1.03 ** (a["left"] / 12) == pytest.approx(a["goal_then"], rel=1e-6)
    assert plenty["done"] and plenty["pay"] == plenty["least"] and _run(cases[3], plenty) >= plenty["goal_then"]


@node
def test_an_age_that_passed_or_a_rate_too_low_is_said():
    late, low, over = _aim(SAVER | {"ease": -3}, SAVER | {"rate": 5, "least": ["match"], "value": 0}, SAVER | {"old": 65 * 12})
    assert late["late"] and late["pay"] == pytest.approx(125000) and late["ease"] == late["byRate"]
    assert low["byRate"] is None and low["ease"] == low["left"] and low["plan"]["reaches"] * 1.03 ** (low["left"] / 12) < low["goal_then"]
    assert over["pay"] is None and over["left"] == 0


def test_the_plan_keeps_its_minimum_and_the_day_its_goal_was_written(app, settings):
    app.ok("/api/accounts", {"name": "Nest", "type": "investment"})
    plan = {"model": "moneyguy", "born": "1991-03", "age": 65, "income": 6000000, "replace_pct": 80, "takeout": 4, "growth": None, "inflation": 3, "raises": 3, "goal": 90_000_000, "unseen": 40000, "accounts": []}
    assert app.put("/api/retirement", json=plan).status_code == 200
    d = app.get("/api/retirement").json()
    assert (d["plan"]["rate"], d["plan"]["least"], d["plan"]["span"], d["plan"]["ease_age"]) == (25, "ira|match", 12, None) and d["work_plan"] == "none"
    assert d["averages"]["12"] == d["saving"] == 40000 and len(d["history"]) == 36
    with connect(settings.db_path) as conn:
        conn.execute("UPDATE retirement SET set_on='2025-01-15'")
    more = {"least": ["ira", "own", "ira"], "ease_age": 48.5, "span": 7, "rate": 20, "work_plan": "small", "match_pct": 4}
    assert app.put("/api/retirement", json=plan | more).status_code == 200
    d = app.get("/api/retirement").json()
    assert d["plan"]["least"] == "ira|own" and d["plan"]["ease_age"] == 48.5 and d["work_plan"] == "small" and d["match_pct"] == 4 and "7" in d["averages"]
    assert d["plan"]["set_on"] == "2025-01-15"                       # still the money of the day the number was written
    app.put("/api/retirement", json=plan | {"goal": 95_000_000})
    assert app.get("/api/retirement").json()["plan"]["set_on"] == date.today().isoformat()
    for wrong in ({"least": ["boat"]}, {"span": 0}, {"rate": 0}, {"work_plan": "x"}):
        assert app.put("/api/retirement", json=plan | wrong).status_code == 422


def test_the_average_follows_the_months_chosen(app, settings, checking):
    today, rows = date(2026, 12, 20), [(f"2026-{m:02}-10", "FUND CO", f"-{100 if m < 9 else 400}.00") for m in range(1, 12)]
    app.send_file("a.csv", "Date,Description,Amount\n" + "\n".join(",".join(r) for r in rows), account_id=checking)
    app.ok("/api/bulk", {"ids": [i["id"] for i in app.items()], "set": {"category": "Retirement contribution"}})
    plan = {"model": "moneyguy", "born": "1991-03", "age": 65, "income": 6000000, "replace_pct": 80, "takeout": 4, "growth": 7, "inflation": 3, "raises": 3, "accounts": []}
    from mono import retire
    got = {}
    for span in (3, 6, 12):
        app.put("/api/retirement", json=plan | {"span": span})
        with connect(settings.db_path) as conn:
            d = retire.overview(conn, today.isoformat())
        got[span] = d["saving"]
        assert d["averages"][str(span)] == d["saving"] == d["history"][-1][str(span)]
    assert got == {3: 40000, 6: 25000, 12: round((8 * 100 + 3 * 400) * 100 / 12)}
    assert d["history"][0]["3"] is None                              # nothing is known that far back


def test_limits_follow_the_age():
    from mono import limits
    assert [limits.own("simple", 2027, a) for a in (30, 50, 61, 64)] == [1750000, 2150000, 2275000, 2150000]
    assert limits.own("none", 2026) is None and limits.own("401k", 2026, 40) == 2450000 and limits.own("simple", 1999) is None
    assert limits.hsa(2026, False, 40) == 440000 and limits.hsa(2027, True, 56) == 1000000 and limits.hsa(2020, True) is None


def test_saving_that_is_not_for_retirement_can_be_left_out(app, settings, checking):
    app.send_file("a.csv", "Date,Description,Amount\n" + "\n".join(f"2026-{m:02}-10,{who},-{much}.00" for m in range(1, 13) for who, much in (("FUND CO", 300), ("SHARES CO", 200))), account_id=checking)
    for who, category in (("FUND", "Retirement contribution"), ("SHARES", "Brokerage contribution")):
        app.ok("/api/bulk", {"ids": [i["id"] for i in app.items(find=who)], "set": {"category": category}})
    plan = {"model": "moneyguy", "born": "1991-03", "age": 65, "income": 6000000, "replace_pct": 80, "takeout": 4, "growth": 7, "inflation": 3, "raises": 3, "accounts": []}
    from mono import retire
    def look(**more):
        app.put("/api/retirement", json=plan | more)
        with connect(settings.db_path) as conn:
            return retire.overview(conn, "2027-01-20")
    both, one = look(), look(skip=["Brokerage contribution", "Boat"])
    assert both["saving"] == 50000 and one["saving"] == one["averages"]["12"] == one["history"][-1]["12"] == 30000 and one["plan"]["skip"] == "Brokerage contribution"
    assert {x["category"]: (x["monthly"], x["counts"]) for x in one["seen_parts"]} == {"Retirement contribution": (30000, True), "Brokerage contribution": (20000, False)}


@node
def test_each_target_says_what_to_add_and_where():
    now, p = {"own": 15000, "ira": 58000}, SAVER | {"saving": 88000}
    file = Path(__file__).parents[1] / "src/mono/static/nest.js"
    code = f"import {{ aim, leastParts, targets }} from {json.dumps(file.as_uri())}; const c = {json.dumps(CAPS)}; console.log(JSON.stringify([{json.dumps(p)}, {json.dumps(p | {'rate': 60})}, {json.dumps(p | {'work_plan': 'none'})}].map(p => {{ p.parts = leastParts(p, c); return targets(p, c, {json.dumps(now)}) }})))"
    usual, hard, none = [{x["key"]: x for x in t} for t in json.loads(subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True, check=True).stdout)]
    assert usual["now"]["more"] == 0 and usual["now"]["own"] == 15000
    assert usual["rate"]["more"] == pytest.approx(125000 - 88000) and usual["rate"]["own"] == pytest.approx(15000 + 37000) and usual["rate"]["ira"] == usual["rate"]["over"] == 0
    assert usual["full"]["total"] == pytest.approx(62500 + 1700000 / 12 + 15000)
    assert usual["full"]["from"] < usual["rate"]["from"] < (usual["now"]["from"] or 10 ** 6)               # the more goes in, the sooner the minimum is enough
    over = hard["rate"]                                             # 300000: past the plan's limit, then the rest of the IRA, then nowhere
    assert over["own"] == pytest.approx(1700000 / 12) and over["ira"] == pytest.approx(4500) and over["over"] == pytest.approx(300000 - 88000 - (1700000 / 12 - 15000) - 4500)
    assert none["full"]["total"] == 62500 and none["rate"]["own"] == 15000


WAREHOUSE = """                 SAMPLETOWN #9001
                   1 EXAMPLE DRIVE
                 SAMPLETOWN, CA 90000

              21900100000000000000000
Member
000000000000
2 @ 10.00
E               1111111  FIZZY DRINK            20.00 Y
                400000   / 1111111              5.00-
                1446     CA REDEMP VAL T        0.50
                         EE/1111111
                2222222  GARDEN                 30.00 Y
                GLOVES
                         SUBTOTAL               45.50
                         TAX                    3.50
                ****     TOTAL                  49.00

XXXXXXXXXXXXX1111                               CHIP
APPROVED - PURCHASE
AMOUNT: $49.00
06/08/2026  19:04 9001203  301 703
{paid}CHANGE                                              0
                (A) A                           3.50
                TOTAL TAX                       3.50
TOTAL NUMBER OF ITEMS SOLD = 3
INSTANT SAVINGS                                 $5.00
06/08/2026   19:04   9001 203301   703
     Whse: 9001      Trm: 203     Trn: 301    OPT: 703
"""
PUMPS = """                     Sampletown #9001
                    1 EXAMPLE DRIVE
                 SAMPLETOWN, CA 90000
Member                                          000000000000
Invoice#                                                  12345
Date:                                                  06/09/26
Time:                                                     18:49
Pump                       Gallons                         Price
13                          10.000                       $4.999
Product                                                 Amount
Regular                                                  $49.99
Total Sale                                               $49.99
                       Visit Costco.com
"""


def test_a_warehouse_receipt_keeps_its_total_apart_from_what_was_saved():
    p = shops.read(WAREHOUSE.format(paid="COSTCO VISA                                     49.00\n"))
    c = p.claims[0]
    assert (c.date, p.occurred_at, c.amount, c.merchant, c.extra["place"], c.extra["shop_no"]) == ("2026-06-08", "2026-06-08T19:04:00", -4900, "Costco", "Sampletown", "9001")
    assert [(n["description"], n["quantity"], n["amount"]) for n in c.lines] == [("FIZZY DRINK", 2.0, -2000), ("Instant savings, FIZZY DRINK", None, 500), ("CA REDEMP VAL T, FIZZY DRINK", None, -50),
                                                                              ("GARDEN GLOVES", None, -3000), ("Sales tax", None, -350)]
    assert c.extra["adds_up"] and not p.note


def test_what_a_rebate_paid_is_not_on_the_card(app):
    a = app.ok("/api/accounts", {"name": "Card", "type": "credit"})["id"]
    app.send_file("a.csv", "Date,Description,Amount\n06/08/2026,COSTCO WHSE #9001 SAMPLETOWN,-9.00\n06/09/2026,COSTCO GAS #9001 SAMPLETOWN,-49.99\n", account_id=a)
    app.send_file("r.pdf", make_pdf([WAREHOUSE.format(paid="CITI REBATE                                     40.00\nCOSTCO VISA                                      9.00\n")]))
    app.send_file("g.pdf", make_pdf([PUMPS]))
    assert sorted((i["amount"], i["account_id"]) for i in app.items()) == [(-4999, a), (-900, a)], "each joined its payment"


def test_a_pump_receipt_says_how_many_gallons():
    c = shops.read(PUMPS).claims[0]
    assert (c.amount, c.merchant, c.extra["gallons"], c.extra["adds_up"]) == (-4999, "Costco Gas", 10.0, True)


def test_a_line_about_savings_below_a_total_is_not_the_total():
    text = "CORNER SHOP\n06/09/2026\nLamp 20.00\nTotal 20.00\nTOTAL NUMBER OF ITEMS SOLD = 1\nINSTANT SAVINGS 5.00\n"
    assert read_receipt(text).claims[0].amount == -2000 and read_receipt("CORNER SHOP\n06/09/2026\nLamp 20.00\nTotal\n20.00\n").claims[0].amount == -2000
