"""Rules for reading statements. All banks, shops and numbers are invented."""
import sqlite3

import pytest

from mono import reading
from mono.ingest.paper import read_statement
from test_accounts_in_one_file import CHECKING, SAVINGS, make_pdf
from test_statements import doc

HEAD = "RIVERBANK\nStatement period 03/01/2026 through 03/31/2026\nChecking account number xxxx4321\nBeginning balance $1,000.00\nEnding balance ${:.2f}\n"
ROW = lambda *values, field="row", test="contains", no=False: {"op": "all", "of": [{"field": field, "test": test, "values": list(values), "not": no}]}


def rule(app, does, conditions, name="Mine", **more):
    return app.ok("/api/reading-rules", {"name": name, "does": does, "conditions": conditions, **more})


def by_name(app, name):
    return next(r for r in app.get("/api/reading-rules").json() if r["name"] == name)


def amounts(p):
    return [c.amount for c in p.claims]


def test_a_credit_limit_is_not_a_transaction_and_a_mobile_deposit_comes_in():
    p = read_statement([HEAD.format(1140) + "Withdrawals\nMar 05, 2026 CORNER SHOP 10.00\nMar 09, 2026 Mobile deposit ref 123 150.00\nMar 16, 2026 Credit limit $20,000.00\n"])
    assert amounts(p) == [-1000, 15000] and [a["does"] for a in p.applied] == ["in", "skip"]


@pytest.mark.parametrize("line, end, cents", [("MOBILE DEPOSIT RETURNED 50.00", 950, -5000), ("MOBILE DEPOSIT -50.00", 950, -5000), ("TOTAL WINE AND MORE 50.00", 950, -5000), ("ATM FEE REFUND 3.00", 1003, 300)])
def test_exceptions(line, end, cents):
    assert amounts(read_statement([HEAD.format(end) + f"03/05 {line}\n"])) == [cents]


def test_the_balances_overrule_a_rule_about_direction():
    p = read_statement([HEAD.format(850) + "Withdrawals\n03/05 BRANCH DEPOSIT BOX RENT 100.00\n03/06 DIRECT DEPOSIT SETUP 50.00\n"])
    assert sum(amounts(p)) == -15000


def test_a_running_balance_beats_a_rule():
    p = read_statement([HEAD.format(800) + "03/05 MOBILE DEPOSIT CORRECTED X 50.00 950.00\n03/06 CASH DEPOSIT 150.00 800.00\n"])
    assert amounts(p) == [-5000, -15000]


def test_own_rule_leaves_a_line_out_and_it_can_be_put_back(app):
    a = app.ok("/api/accounts", {"name": "Everyday", "type": "checking"})["id"]
    r = app.send_file("s.pdf", make_pdf([HEAD.format(990) + "Withdrawals\n03/05 CORNER SHOP 10.00\n03/16 REWARDS LEVEL 500.00\n"]), account_id=a)
    assert [(c["kind"], c["line"]) for c in doc(app, r)["clues"]][0] == ("extra", 8)
    start = app.ok("/api/reading-rules/draft", {"source_id": r["source_id"], "line": 8})
    assert start["conditions"]["of"][0]["values"] == ["REWARDS LEVEL"] and start["does"] == "skip"
    seen = app.ok("/api/reading-rules/preview", start | {"name": "Rewards"})
    assert (seen["count"], seen["documents"], seen["better"], seen["worse"]) == (1, 1, ["s.pdf"], [])
    made = app.ok("/api/reading-rules", {**{k: start[k] for k in ("does", "conditions")}, "name": "Rewards"})
    assert made["again"] == [r["source_id"]] and app.get("/api/sources").json()[0]["outdated"]
    app.ok(f"/api/sources/{r['source_id']}/reread")
    d = doc(app, r)
    whole = app.get(f"/api/sources/{r['source_id']}/document").json()
    assert d["check"]["off"] == 0 and len(app.items()) == 1 and not app.get("/api/sources").json()[0]["outdated"]
    assert [(x["text"], x["name"]) for x in whole["left_out"]] == [("REWARDS LEVEL", "Rewards")]
    assert (by_name(app, "Rewards")["used"], by_name(app, "Rewards")["documents"]) == (1, 1)
    app.ok(f"/api/sources/{r['source_id']}/rows", {"line": 8, "date": "2026-03-16", "merchant": "Rewards", "amount": -50000})
    assert len(app.items()) == 2 and not app.get(f"/api/sources/{r['source_id']}/document").json()["left_out"]


def test_a_rule_that_breaks_statements_says_so_first_and_undo_marks_them_again(app):
    r = app.send_file("s.pdf", make_pdf([HEAD.format(990) + "Withdrawals\n03/05 CORNER SHOP 10.00\n"]))
    assert app.ok("/api/reading-rules/preview", {"does": "skip", "conditions": ROW("corner")})["worse"] == ["s.pdf"]
    rule(app, "skip", ROW("corner"))
    app.ok(f"/api/sources/{r['source_id']}/reread")
    assert app.get("/api/sources").json()[0]["badge"] == "fail"
    clue = app.get(f"/api/sources/{r['source_id']}/document").json()["sections"][0]["clues"][0]
    assert clue["kind"] == "ruled" and clue["name"] == "Mine" and clue["amount"] == -1000
    app.ok(f"/api/decisions/{app.get('/api/decisions').json()[0]['id']}/undo")
    assert app.get("/api/sources").json()[0]["outdated"]
    app.ok(f"/api/sources/{r['source_id']}/reread")
    assert doc(app, r)["check"]["off"] == 0


def test_text_on_a_statement_names_its_bank_and_account(app):
    a = app.ok("/api/accounts", {"name": "Everyday", "type": "checking"})["id"]
    app.ok("/api/accounts", {"name": "Other", "type": "checking"})
    rule(app, "belongs", {"op": "all", "of": [*ROW("riverbank", field="page")["of"], *ROW("xxxx4321", field="part")["of"]]}, institution="River Bank", account_id=a)
    r = app.send_file("s.pdf", make_pdf([HEAD.format(990) + "Withdrawals\n03/05 CORNER SHOP 10.00\n"]))
    assert (r["institution"], r["needs_account"]) == ("River Bank", False)
    assert (doc(app, r)["account_id"], doc(app, r)["expected"]) == (a, 0)
    assert by_name(app, "Mine")["documents"] == 1


def test_one_rule_per_account_sorts_a_combined_statement(app):
    ids = {}
    r = app.send_file("a.pdf", make_pdf([CHECKING, SAVINGS]))
    for key, name, kind in (("s1", "Daily", "checking"), ("s2", "Rainy", "savings")):
        ids[key] = app.ok("/api/accounts", {"name": name, "type": kind})["id"]
        start = app.ok("/api/reading-rules/draft", {"source_id": r["source_id"], "section": key})
        assert start["does"] == "belongs" and start["conditions"]["of"][-1]["values"]
        app.ok("/api/reading-rules", {**start, "name": name, "account_id": ids[key]})
    app.ok(f"/api/sources/{r['source_id']}/reread")
    found = app.get(f"/api/sources/{r['source_id']}/document").json()["sections"]
    assert {s["key"]: (s["account_id"], s["expected"]) for s in found} == {k: (i, 0) for k, i in ids.items()}


def test_what_the_user_chose_is_not_changed_by_a_rule(app):
    a, b = (app.ok("/api/accounts", {"name": n, "type": "checking"})["id"] for n in ("A", "B"))
    r = app.send_file("s.pdf", make_pdf([HEAD.format(990) + "Withdrawals\n03/05 CORNER SHOP 10.00\n"]), account_id=a, institution="Chosen Bank")
    rule(app, "belongs", ROW("riverbank", field="page"), institution="Other Bank", account_id=b)
    app.ok(f"/api/sources/{r['source_id']}/reread")
    assert doc(app, r)["account_id"] == a and app.get("/api/sources").json()[0]["institution"] == "Chosen Bank"


def test_starters_can_be_changed_and_rules_can_be_for_one_bank(app):
    totals = by_name(app, "Totals")
    app.ok(f"/api/reading-rules/{totals['id']}/enabled", {"yes": False})
    rule(app, "keep", ROW("credit limit"), name="Keep")
    bank = app.send_file("x.pdf", make_pdf([HEAD.format(990) + "Withdrawals\n03/05 CORNER SHOP 10.00\n"]), institution="Riverbank")
    inst = app.get("/api/status").json()["institutions"][0]["id"]
    rule(app, "skip", {"op": "all", "of": [*ROW("corner")["of"], {"field": "institution", "test": "is", "values": [inst], "not": False}]}, name="Only there")
    one = app.send_file("y.pdf", make_pdf([HEAD.format(985).replace("RIVERBANK", "RIVERBANK\nhello") + "Withdrawals\n03/05 CORNER SHOP 10.00\n03/06 BAKERY 5.00\n03/07 Total fees 3.00\n03/08 Credit limit 9.00\n"]))
    other = app.send_file("z.pdf", make_pdf([HEAD.format(985).replace("RIVERBANK", "HILLBANK") + "Withdrawals\n03/05 CORNER SHOP 10.00\n03/06 BAKERY 5.00\n"]))
    assert [i["doc_merchant"] for i in doc(app, one)["items"]] == ["BAKERY", "Total fees", "Credit limit"]
    assert len(doc(app, other)["items"]) == 2 and bank["institution"] == one["institution"] == "Riverbank"


@pytest.mark.parametrize("body", [{"does": "skip", "conditions": ROW("x", field="page")}, {"does": "belongs", "conditions": ROW("x", field="page")}, {"does": "skip", "conditions": {"op": "all", "of": []}},
                                  {"does": "skip", "conditions": ROW("(", test="pattern")}, {"does": "explode", "conditions": ROW("x")}])
def test_bad_rules_are_refused(app, body):
    assert app.post("/api/reading-rules", json={"name": "x", **body}).status_code == 409


def test_category_rules_cannot_use_reading_conditions(app):
    assert app.post("/api/rules", json={"name": "x", "category": "Fuel", "conditions": ROW("x")}).status_code == 409


def test_mentioning_a_credit_limit_does_not_make_it_a_card():
    lines = "Credit limit $500.00\n03/05 CORNER SHOP 10.00\n03/09 MOBILE DEPOSIT 150.00\n"
    for head in (HEAD.format(1140), HEAD.format(1140).replace("Checking account number", "Number")):
        assert amounts(read_statement([head + lines])) == [-1000, 15000]
    card = "Statement period 03/01/2026 through 03/31/2026\nPrevious balance $100.00\nNew balance $110.00\nCredit limit $500.00\n03/05 CORNER SHOP 10.00\n"
    assert amounts(read_statement([card])) == [-1000] and read_statement([card]).balances[1]["amount"] == -11000


def test_an_existing_database_gets_the_starter_rules(tmp_path):
    from mono.db import MIGRATIONS, connect, migrate
    old = sqlite3.connect(tmp_path / "m.db")
    for n, script in enumerate(MIGRATIONS[:8], start=1):
        old.executescript(f"BEGIN;{script.read_text()};PRAGMA user_version={n};COMMIT;")
    old.close()
    conn = connect(tmp_path / "m.db")
    migrate(conn, tmp_path / "copies")
    assert len(reading.load(conn)) == len(reading.starters()) and list((tmp_path / "copies").glob("*.db"))
    migrate(conn)
    assert len(reading.load(conn)) == len(reading.starters())
