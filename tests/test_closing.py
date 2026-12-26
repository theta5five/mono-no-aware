"""Accounts that close, and boxes that belong to another account than the rest of the document."""
from mono.ingest.paper import read_document

from test_inspection import LOAN, NOV, columns, judged, last, page, send, share

PAID = (LOAN.replace("Regular Payment", "Account Payoff").replace("6,475.36", "  461.89").replace("475.00        461.75        13.25                   6,013.61", "462.86        461.89         0.97                       0.00")
        .replace("     Nov 30                     8.72          8.72        0.00                    6,022.33  Payment Protection\n", "").replace("475.00                     13.25", "462.86                      0.97").replace("6,022.33", "    0.00"))
NOTES = "\n       Annual Percentage Rate:       2.490%  Interest Paid This Period:            0.97\n       Any payment above what is due will be applied to the loan balance.\n       Call us on 1-800-555-0100 with questions about your account.\n"


def loan(app, name="Car loan 4448"):
    return app.ok("/api/accounts", {"name": name, "type": "loan"})["id"]


def account(app, i):
    return next(a for a in app.get("/api/accounts").json() if a["id"] == i)


def closings(app):
    return [f for f in app.get("/api/review").json()["findings"] if f["kind"] == "closing"]


def table(app, i, word):
    p = page(app, i)
    return p, next(t for t in p["tables"] if any(word in " ".join(r["cells"]) for r in t["rows"]) and t["kind"] == "transactions")


def box(p, t, **more):
    return {"page": 1, "box": [min(1, v) for v in share(p, t)], "kind": None, "columns": None, **more}


def test_a_loan_that_is_paid_off_is_split_from_savings_that_prove_themselves(app, checking):
    owed = loan(app)
    saving = app.ok("/api/accounts", {"name": "Share savings", "type": "savings"})["id"]
    i = send(app, NOV + PAID + NOTES, account_id=saving)
    d = app.get(f"/api/sources/{i}/document").json()
    assert [(s["account_id"], s["expected"], s["check"]["off"]) for s in d["sections"]] == [(saving, 0, 0), (owed, 1, 0)], "the account that was chosen stays with its part"
    assert [x["doc_amount"] for x in d["sections"][1]["items"]] == [46286, -97] and d["judged"]["proven"]


def test_the_app_asks_whether_a_paid_off_loan_closed(app, checking):
    owed = loan(app)
    send(app, NOV + PAID + NOTES)
    f, = closings(app)
    assert f["account_id"] == owed and f["on"] == "2026-11-21" and "Account Payoff" in f["detail"]
    assert account(app, owed)["closed_on"] is None, "it only asks"
    app.ok("/api/findings/dismiss", {"key": f["key"]})
    assert not closings(app)


def test_an_account_can_be_closed_and_opened_again(app, checking):
    owed = loan(app)
    send(app, NOV + LOAN)
    assert not closings(app), "something is still owed"
    before = account(app, owed)
    assert before["estimate"] == -602233
    assert app.put(f"/api/accounts/{owed}/closed", json={"on": "2999-01-01"}).status_code == 422
    assert app.put(f"/api/accounts/{owed}/closed", json={"on": "2026-11-30"}).status_code == 200
    shut = account(app, owed)
    assert (shut["closed_on"], shut["estimate"], shut["held"]) == ("2026-11-30", 0, -602233), "what was left is still said"
    row = next(a for a in app.get("/api/coverage").json()["accounts"] if a["id"] == owed)
    states = {c["from"]: c["state"] for y in row["years"] for c in y["cells"]}
    assert not row["missing"] and states["2026-11-01"] == "statement" and states["2026-12-01"] in ("closed", "future")
    app.ok(f"/api/decisions/{app.get('/api/decisions').json()[0]['id']}/undo")
    assert account(app, owed)["closed_on"] is None
    app.put(f"/api/accounts/{owed}/closed", json={"on": "2026-11-10"})
    late = [f for f in app.get("/api/review").json()["findings"] if f["kind"] == "closed"]
    assert len(late) == 1 and len(late[0]["clues"]) == 3, "items after that day are pointed out"
    assert app.delete(f"/api/accounts/{owed}/closed").status_code == 200 and account(app, owed)["estimate"] == -602233


def test_a_box_can_go_to_another_account_and_back(app, checking):
    # Two tables under one opening balance: nothing in the print says the second is another account's.
    text = NOV.split("     Days In Cycle")[0] + "\n\n\n\n" + """     Date        Amount       Principal     Interest Charge     Balance   Description
                                                                 461.89   Beginning Figure
     Nov 21      462.86          461.89               0.97         0.00   Account Payoff
"""
    owed = loan(app, "Car")
    i = send(app, text, account_id=checking)
    p, t = table(app, i, "Payoff")
    app.ok(f"/api/sources/{i}/boxes", box(p, t, account_id=owed))
    d = app.get(f"/api/sources/{i}/document").json()
    assert [s["account_id"] for s in d["sections"]] == [checking, owed]
    assert [x["doc_amount"] for x in d["sections"][0]["items"]] == [5000, 1] and d["sections"][0]["check"]["off"] == 0
    assert [x["doc_amount"] for x in d["sections"][1]["items"]] == [46286, -97]
    mine = next(t for t in page(app, i)["tables"] if t["by"] == "you")
    assert mine["account_id"] == owed
    app.delete(f"/api/sources/{i}/boxes/{mine['id']}")
    d = app.get(f"/api/sources/{i}/document").json()
    assert [s["account_id"] for s in d["sections"]] == [checking], "one account's again, and still the one that was chosen"


def test_a_box_joins_the_part_that_account_already_has(app, checking):
    owed = loan(app)
    i = send(app, NOV + PAID + NOTES, account_id=checking)
    p, t = table(app, i, "Payoff")
    r = app.ok(f"/api/sources/{i}/try", {"box": box(p, t, account_id=owed)})
    assert r["proven"] and r["rows"] == 4, "tried out first"
    app.ok(f"/api/sources/{i}/boxes", box(p, t, account_id=owed))
    d = app.get(f"/api/sources/{i}/document").json()
    assert [(s["account_id"], len(s["items"]), s["expected"]) for s in d["sections"]] == [(checking, 2, 0), (owed, 2, 0)] and d["judged"]["proven"]
    assert app.post(f"/api/sources/{i}/boxes", json=box(p, t, account_id=999)).status_code == 404


def test_money_in_on_a_loan_is_read_as_principal(app, checking):
    loan(app)
    i = send(app, NOV + PAID + NOTES, account_id=checking)
    p, t = table(app, i, "Payoff")
    app.ok(f"/api/sources/{i}/boxes", box(p, t, kind="transactions", columns=columns(p, t, Principal="in")))
    assert judged(app, i)["proven"] and sorted(x["amount"] for x in app.items()) == [-97, 1, 5000, 46286]


def test_an_empty_card_is_not_taken_for_closed(app, checking):
    card = app.ok("/api/accounts", {"name": "Card", "type": "credit"})["id"]
    send(app, """EXAMPLE CARD
Statement period 10/01/2026 to 10/31/2026
Credit limit $5,000.00
Previous balance     $20.00
New balance          $0.00
10/20   PAYMENT THANK YOU       -20.00
""", account_id=card)
    assert not closings(app)
