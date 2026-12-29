"""The promises the app makes, each as a test."""
import json

import pytest

RECEIPT = """TRADER JOE'S #123
123 Main St
06/03/2026 14:22
BANANAS 1.99
2 OAT MILK 7.98
COFFEE BEANS 9.99
SUBTOTAL 19.96
TAX 0.54
TOTAL 20.50
VISA 20.50
"""
BANK = "Date,Description,Amount\n06/04/2026,TRADER JOE S 123 SEATTLE WA,-20.50\n06/02/2026,SHELL OIL 5744,-41.10\n"


def ofx(*trns, acct="999001234", kind="CHECKING", bal="500.00"):
    body = "".join(f"<STMTTRN><TRNTYPE>X<DTPOSTED>{d}<TRNAMT>{a}<FITID>{f}<NAME>{n}</STMTTRN>" for d, a, f, n in trns)
    return (f"OFXHEADER:100\n<OFX><STMTRS><CURDEF>USD<BANKACCTFROM><BANKID>1<ACCTID>{acct}<ACCTTYPE>{kind}</BANKACCTFROM>"
            f"<BANKTRANLIST>{body}</BANKTRANLIST><LEDGERBAL><BALAMT>{bal}<DTASOF>20260630</LEDGERBAL></STMTRS></OFX>")


def totals(app, trust="all"):
    return app.get("/api/ledger", params={"level": "item", "start": "2000-01-01", "trust": trust}).json()["summary"]


def test_nothing_is_confirmed_by_importing(app, checking):
    app.send_file("a.csv", BANK, account_id=checking)
    assert {i["status"] for i in app.items()} == {"unconfirmed"}
    assert totals(app)["confirmed"] == 0 and totals(app, "confirmed")["count"] == 0


def test_same_file_twice_adds_nothing(app, checking):
    app.send_file("a.csv", BANK, account_id=checking)
    assert app.send_file("renamed.csv", BANK, account_id=checking)["duplicate"]
    assert len(app.items()) == 2


@pytest.mark.parametrize("receipt_first", [True, False])
def test_receipt_and_bank_row_are_one_purchase(app, checking, receipt_first):
    sends = [lambda: app.send_file("r.txt", RECEIPT), lambda: app.send_file("a.csv", BANK, account_id=checking)]
    for send in sends if receipt_first else reversed(sends):
        send()
    tj = [i for i in app.items() if i["amount"] == -2050]
    assert len(tj) == 1 and tj[0]["documents"] == 2
    assert tj[0]["date"] == "2026-06-03" and tj[0]["account_id"] == checking
    b = app.get(f"/api/items/{tj[0]['id']}").json()
    assert len(b["lines"]) == 4 and sum(n["amount"] for n in b["lines"]) == -2050
    assert any(x["hit"] for e in b["evidence"] for x in e["excerpt"])


def test_overlapping_exports_keep_real_repeats(app, checking):
    head = "Date,Description,Amount\n"
    coffee = "06/05/2026,BLUE BOTTLE COFFEE,-5.00\n"
    app.send_file("june1.csv", head + coffee * 2, account_id=checking)
    app.send_file("june2.csv", head + coffee * 3, account_id=checking)
    assert len(app.items()) == 3


def test_bank_ids_decide(app):
    app.send_file("a.ofx", ofx(("20260605", "-5.00", "A1", "COFFEE"), ("20260605", "-5.00", "A2", "COFFEE")))
    r = app.send_file("b.ofx", ofx(("20260605", "-5.00", "A2", "COFFEE"), ("20260606", "-5.00", "A3", "COFFEE")))
    assert (r["matched"], r["new"]) == (1, 1) and len(app.items()) == 3
    assert len(app.get("/api/accounts").json()) == 1


def test_unclear_duplicate_is_held_then_merged_and_undone(app, checking):
    app.send_file("a.csv", "Date,Description,Amount\n06/04/2026,SQ *XKCD HOLDINGS,-20.50\n", account_id=checking)
    app.send_file("r.txt", RECEIPT)
    assert totals(app)["total"] == -2050                       # counted once while undecided
    q = app.get("/api/review").json()["questions"][0]
    app.ok(f"/api/questions/{q['id']}", {"yes": True})
    item = app.items()[0]
    assert len(app.items()) == 1 and item["documents"] == 2 and item["merchant"].startswith("TRADER")
    app.ok(f"/api/decisions/{app.get('/api/decisions').json()[0]['id']}/undo")
    q = app.get("/api/review").json()["questions"][0]
    app.ok(f"/api/questions/{q['id']}", {"yes": False})
    assert totals(app)["total"] == -4100


def test_tip_is_asked_about_and_explained(app, checking):
    app.send_file("r.txt", "LUIGI PIZZA\n06/03/2026\nMARGHERITA 20.00\nTOTAL 20.00\n")
    app.send_file("a.csv", "Date,Description,Amount\n06/04/2026,LUIGI PIZZA,-24.00\n", account_id=checking)
    q = app.get("/api/review").json()["questions"][0]
    assert "tip" in q["reason"]
    app.ok(f"/api/questions/{q['id']}", {"yes": True})
    detail = app.get("/api/ledger", params={"level": "line", "start": "2000-01-01"}).json()["rows"]
    assert sorted(r["amount"] for r in detail) == [-2000, -400]


def test_confirmed_values_survive_new_documents(app, checking):
    app.send_file("a.csv", BANK, account_id=checking)
    tj = next(i for i in app.items() if i["amount"] == -2050)
    app.ok("/api/confirm", {"ids": [tj["id"]], "fields": {"merchant": "Trader Joe's", "category": "Groceries"}})
    app.send_file("r.txt", RECEIPT)
    after = app.get(f"/api/items/{tj['id']}").json()
    assert after["item"]["merchant"] == "Trader Joe's" and after["item"]["date"] == "2026-06-04"
    assert after["item"]["basis"]["merchant"] == "user" and after["item"]["basis"]["amount"] == "document"
    assert [i["id"] for i in app.get("/api/review").json()["new_evidence"]] == [tj["id"]]


def test_wrong_match_can_be_split(app, checking):
    app.send_file("a.csv", BANK, account_id=checking)
    app.send_file("r.txt", RECEIPT)
    tj = next(i for i in app.items() if i["amount"] == -2050)
    link = next(e["link_id"] for e in app.get(f"/api/items/{tj['id']}").json()["evidence"] if e["role"] == "receipt")
    app.ok(f"/api/links/{link}/split")
    both = [i for i in app.items() if i["amount"] == -2050]
    assert len(both) == 2 and {i["documents"] for i in both} == {1}
    assert next(i for i in both if i["id"] == tj["id"])["date"] == "2026-06-04"


def test_transfers_are_not_spending(app):
    app.send_file("a.ofx", ofx(("20260610", "-300.00", "T1", "ONLINE TRANSFER TO SAVINGS")))
    app.send_file("b.ofx", ofx(("20260611", "300.00", "S1", "TRANSFER FROM CHECKING"), acct="5556", kind="SAVINGS"))
    q = app.get("/api/review").json()["questions"]
    assert [x["kind"] for x in q] == ["transfer"] and totals(app)["count"] == 0
    app.ok(f"/api/questions/{q[0]['id']}", {"yes": True})
    assert {i["category"] for i in app.items()} == {"Between my accounts"}


def test_every_detail_level_adds_up(app, checking):
    app.send_file("a.csv", BANK, account_id=checking)
    app.send_file("r.txt", RECEIPT)
    sums = {l: sum(r.get("total", r.get("amount")) for r in app.get("/api/ledger", params={"level": l, "start": "2000-01-01"}).json()["rows"])
            for l in ("month", "category", "item", "line")}
    assert set(sums.values()) == {-6160}


def test_manual_balance_is_an_estimate_and_steps_aside(app, checking):
    app.ok(f"/api/accounts/{checking}/estimate", {"amount": 100000, "as_of": "2026-06-01"})
    a = app.get("/api/accounts").json()[0]
    assert (a["estimate"], a["trust"]) == (100000, "estimate")
    app.send_file("a.csv", BANK, account_id=checking)
    a = app.get("/api/accounts").json()[0]
    assert a["estimate"] == 100000 - 6160 and len(app.items()) == 2      # no made-up transaction
    app.send_file("s.csv", "Date,Description,Amount,Balance\n06/20/2026,PAYROLL,1000.00,1900.00\n", account_id=checking)
    a = app.get("/api/accounts").json()[0]
    assert a["estimate"] == 190000 and a["anchor"]["basis"] == "statement" and a["trust"] == "unconfirmed"
    app.ok(f"/api/settle/balance/{a['anchor']['id']}", {"accept": True})
    assert app.get("/api/accounts").json()[0]["trust"] == "confirmed"


def test_notes_never_change_figures(app, checking):
    app.send_file("a.csv", BANK, account_id=checking)
    before = totals(app)
    app.ok("/api/observations", {"text": "Paid Sam $500 cash for the fence", "about_date": "2026-06-02"})
    assert totals(app) == before
    item = next(i for i in app.items() if i["date"] == "2026-06-02")
    assert app.get(f"/api/items/{item['id']}").json()["observations"][0]["text"].startswith("Paid Sam")


def test_hand_typed_purchase_joins_its_bank_row(app, checking):
    app.ok("/api/items", {"date": "2026-06-03", "amount": -2050, "merchant": "Trader Joe's"})
    app.send_file("a.csv", BANK, account_id=checking)
    tj = [i for i in app.items() if i["amount"] == -2050]
    assert len(tj) == 1 and tj[0]["documents"] == 1 and tj[0]["status"] == "unconfirmed"


def test_shared_items_arrive_unconfirmed_and_match(app, checking):
    app.send_file("a.csv", BANK, account_id=checking)
    tj = next(i for i in app.items() if i["amount"] == -2050)
    assert app.post("/api/share", json={"ids": [tj["id"]]}).status_code == 409
    app.ok("/api/confirm", {"ids": [tj["id"]]})
    bundle = app.post("/api/share", json={"ids": [tj["id"]]}).json()
    assert "Checking" not in json.dumps(bundle)
    bundle["items"].append({"date": "2026-06-09", "amount": -999, "currency": "USD", "merchant": "Corner Bakery"})
    r = app.send_file("from-sam.json", json.dumps(bundle))
    assert (r["matched"], r["new"]) == (1, 1)
    assert next(i for i in app.items() if i["amount"] == -999)["status"] == "unconfirmed"


def test_removing_a_wrong_upload(app, checking):
    app.send_file("a.csv", BANK, account_id=checking)
    r = app.send_file("r.txt", RECEIPT)
    assert app.delete(f"/api/sources/{r['source_id']}").status_code == 200
    assert next(i for i in app.items() if i["amount"] == -2050)["date"] == "2026-06-04"
    app.ok("/api/confirm", {"ids": [app.items()[0]["id"]]})
    assert app.delete("/api/sources/1").status_code == 409


def test_undo_refuses_when_later_decisions_depend_on_it(app, checking):
    app.send_file("a.csv", BANK, account_id=checking)
    i = app.items()[0]["id"]
    app.ok("/api/confirm", {"ids": [i]})
    first = app.get("/api/decisions").json()[0]["id"]
    app.ok("/api/confirm", {"ids": [i], "fields": {"category": "Gifts"}})
    assert app.post(f"/api/decisions/{first}/undo").status_code == 409


def test_forgery_and_password_guards(app, settings):
    assert app.post("/api/accounts", json={"name": "x"}, headers={"X-Mono": ""}).status_code == 403
    assert app.get("/", headers={"host": "evil.example"}).status_code == 400
    from dataclasses import replace
    from fastapi.testclient import TestClient
    from mono.api import create_app
    with TestClient(create_app(replace(settings, password="pw"))) as locked:
        assert locked.get("/api/status").status_code == 401
        assert locked.get("/api/status", auth=("me", "pw")).status_code == 200


def test_uploaded_html_is_never_served_as_html(app):
    r = app.send_file("x.html", "<script>alert(1)</script>")
    assert app.get(f"/api/sources/{r['source_id']}/file").headers["content-type"].startswith("text/plain")


def test_wrong_rough_guess_is_refined_by_the_bank(app, checking):
    app.ok("/api/items", {"date": "2026-06-01", "amount": -4500, "merchant": "Shell", "amount_about": True, "date_about": "few"})
    item = app.items()[0]
    assert item["approx"] == 1
    a = app.get(f"/api/items/{item['id']}").json()["assessment"]
    assert a["fields"]["amount"]["exact"] == 10 and a["fields"]["amount"]["sure"] == 10
    assert {e["purpose"]: e["enough"] for e in a["enough_for"]} == {"budget": True, "account": False, "tax": False}
    app.send_file("a.csv", BANK, account_id=checking)
    shell = [i for i in app.items() if "SHELL" in i["merchant"].upper()]
    assert len(shell) == 1 and shell[0]["amount"] == -4110 and shell[0]["approx"] == 0 and shell[0]["date"] == "2026-06-02"


def test_typing_after_the_bank_joins_and_can_be_undone(app, checking):
    app.send_file("a.csv", BANK, account_id=checking)
    r = app.ok("/api/items", {"date": "2026-06-04", "amount": -2000, "merchant": "Trader Joes", "amount_about": True})
    assert r["matched"] and len(app.items()) == 2
    assert next(i for i in app.items() if i["id"] == r["id"])["amount"] == -2050
    app.ok(f"/api/decisions/{app.get('/api/decisions').json()[0]['id']}/undo")
    assert len(app.get(f"/api/items/{r['id']}").json()["evidence"]) == 1


def test_a_page_works_things_out_once_and_a_change_makes_it_forget(settings):
    from mono.db import connect, insert, migrate, once
    conn, asked = connect(settings.db_path), []
    migrate(conn)
    count = lambda: once(conn, "accounts", lambda: asked.append(1) or conn.execute("SELECT COUNT(*) FROM account").fetchone()[0])
    assert (count(), count(), len(asked)) == (0, 0, 2)              # off unless a request that reads turned it on
    conn.remembers = True
    assert (count(), count(), len(asked)) == (0, 0, 3)
    insert(conn, "account", name="Checking", type="checking", currency="USD")
    assert (count(), count(), len(asked)) == (1, 1, 4)


def test_what_one_part_of_a_page_changes_does_not_reach_the_next(app, checking, settings):
    from mono.db import connect
    from mono.ledger import accounts
    from mono.trust import accepted
    conn = connect(settings.db_path)
    conn.remembers = True
    accounts(conn)[0]["name"] = "Changed"
    accepted(conn)[1] = "Changed"
    assert accounts(conn)[0]["name"] == "Checking" and accepted(conn) == {}


def test_figures_are_worked_out_one_page_after_another(app, monkeypatch):
    import threading
    import time
    from mono import api
    busy, most, codes = [], [], []

    def slow(*_, **__):
        busy.append(1)
        most.append(len(busy))
        time.sleep(.05)
        busy.pop()
        return {}
    monkeypatch.setattr(api.standing, "overview", slow)
    threads = [threading.Thread(target=lambda: codes.append(app.get("/api/standing").status_code)) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert codes == [200] * 5 and max(most) == 1
