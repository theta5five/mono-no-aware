"""Receipts of shops, which purchases should have one, and everything bought. All shops' numbers and figures are invented."""
import json
import shutil
import subprocess
from datetime import date, timedelta
from pathlib import Path

import pytest
from test_accounts_in_one_file import make_pdf

from mono.db import connect
from mono.ingest import shops
from mono.ingest.mint import _investing
from mono.ingest.paper import read_receipt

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
