"""Amounts are proven by statements, categories are checked by the user, transfers are found by rules. All data is invented."""
from datetime import date, timedelta

import pytest

from mono import ingest

HEAD = "Date,Description,Amount\n"
day = lambda ago: date.today() - timedelta(days=ago)
line = lambda ago, who, amount: f"{day(ago):%m/%d/%Y},{who},{amount}\n"
STATEMENT = "Statement period 12/28/2025 to 01/27/2026\nBeginning balance $100.00\nEnding balance ${end}\n01/02 SHOP 20.00 DR\n01/03 CAFE 5.00 DR\n"
NEXT = "Statement period 01/27/2026 to 02/27/2026\nBeginning balance ${start}\nEnding balance $60.00\n02/02 SHOP 15.00 DR\n"


@pytest.fixture
def two(app, checking):
    return checking, app.ok("/api/accounts", {"name": "Rainy day", "type": "savings"})["id"]


@pytest.fixture(autouse=True)
def pdf(monkeypatch):
    """Skip making real PDFs: the text is handed straight to the reader."""
    monkeypatch.setattr(ingest, "pdf_text", lambda data: [data.decode().removeprefix("%PDF-")])


def reading(app, name):
    s = next(s for s in app.get("/api/sources").json() if s["name"] == name)
    r = app.get(f"/api/sources/{s['id']}/document").json()["reading"]
    assert (r["state"], r["says"]) == (s["badge"], s["badge_says"])          # the list and the page say the same
    return r["state"], {c["key"]: c["ok"] for c in r["criteria"]}


def test_criteria_are_shown_and_a_good_statement_needs_nobody(app, checking):
    told = app.get("/api/criteria").json()
    assert {"read", "account", "balances", "rows", "beside"} <= {c["key"] for c in told["criteria"]} and all(k["needs"] for k in told["kinds"])
    app.send_file("a.pdf", "%PDF-" + STATEMENT.replace("{end}", "75.00"), account_id=checking)
    state, c = reading(app, "a.pdf")
    assert state == "pass" and c["rows"] and c["balances"] and c["account"] and c["beside"] is None
    d = app.get("/api/check").json()
    assert d["amounts"]["statement"] == 2 and d["amounts"]["left"] == 0 and d["categories"]["left"] == 2        # proven, and still to be categorized


@pytest.mark.parametrize("end, key", [("70.00", "rows"), ("75.00", "beside")])
def test_what_is_wrong_is_named(app, checking, end, key):
    app.send_file("a.pdf", "%PDF-" + STATEMENT.replace("{end}", end), account_id=checking)
    app.send_file("b.pdf", "%PDF-" + NEXT.replace("{start}", "75.00" if key == "rows" else "80.00"), account_id=checking)
    state, c = reading(app, "a.pdf")
    assert state == "fail" and c[key] is False


def test_an_unknown_account_is_not_a_misreading(app):
    app.send_file("a.pdf", "%PDF-" + STATEMENT.replace("{end}", "75.00"))
    state, c = reading(app, "a.pdf")
    assert state == "review" and c["account"] is None and c["rows"]


def test_a_typed_file_is_not_taken_for_the_banks_word(app, checking):
    app.send_file("a.txt", STATEMENT.replace("{end}", "75.00"), account_id=checking)
    state, c = reading(app, "a.txt")
    assert state == "review" and c["rows"] and c["bank"] is None and app.get("/api/check").json()["amounts"]["statement"] == 0
    app.patch("/api/sources/1", json={"trusted": True})
    assert reading(app, "a.txt")[0] == "pass" and app.get("/api/check").json()["amounts"]["statement"] == 2


def test_an_export_is_proven_by_statements(app, checking):
    app.send_file("x.csv", HEAD + "01/02/2026,SHOP,-20.00\n01/03/2026,CAFE,-5.00\n", account_id=checking)
    assert reading(app, "x.csv")[0] == "review"
    app.send_file("a.pdf", "%PDF-" + STATEMENT.replace("{end}", "75.00"), account_id=checking)
    assert reading(app, "x.csv")[0] == "pass"


def test_checking_a_category_says_nothing_about_the_amount(app, checking):
    app.send_file("a.csv", HEAD + line(3, "ZORP", "-5.00") + line(200, "OLDSHOP", "-6.00") + line(230, "OLDSHOP", "-7.00") + line(240, "QUUX", "-8.00"), account_id=checking)
    d = app.get("/api/check").json()
    assert [i["merchant"] for i in d["new"]] == ["ZORP"] and [(g["name"], g["count"]) for g in d["older"]] == [("oldshop", 2), ("QUUX", 1)]
    group = [i["id"] for i in d["older"][0]["items"]]
    assert app.post("/api/check", json={"ids": group}).status_code == 409                  # nothing to agree with yet
    app.ok("/api/check", {"ids": group, "category": "Hobbies"})
    d = app.get("/api/check").json()
    assert d["categories"]["you"] == 2 and d["amounts"]["you"] == 0 and len(d["older"]) == 1
    assert {i["status"] for i in app.items()} == {"unconfirmed"}
    app.post(f"/api/decisions/{app.get('/api/decisions').json()[0]['id']}/undo")
    assert app.get("/api/check").json()["categories"]["you"] == 0


def test_only_one_document_and_checking_again(app, checking):
    app.send_file("a.csv", HEAD + line(3, "ZORP", "-5.00"), account_id=checking)
    app.send_file("b.csv", HEAD + line(300, "QUUX", "-8.00"), account_id=checking)
    d = app.get("/api/check", params={"source_id": 2}).json()
    assert [i["merchant"] for i in d["new"]] == ["QUUX"]
    app.ok("/api/check", {"ids": [d["new"][0]["id"]], "category": "Hobbies"})
    assert app.get("/api/check", params={"source_id": 2}).json()["new"] == []
    app.ok(f"/api/items/{d['new'][0]['id']}/recheck")
    assert len(app.get("/api/check", params={"source_id": 2}).json()["new"]) == 1


def move(app, two, *ago, out="TRANSFER TO 1", came="FROM 2"):
    app.send_file("c.csv", HEAD + "".join(line(n, out, f"-{100 + n}.00") for n in ago), account_id=two[0])
    app.send_file("s.csv", HEAD + "".join(line(n - 1, came, f"{100 + n}.00") for n in ago), account_id=two[1])


def test_transfers_are_answered_together_and_undone_together(app, two):
    move(app, two, 5, 100, 130)
    d = app.get("/api/check").json()
    assert [bool(i["pair"]) for i in d["new"]] == [True] and [(w["from"], w["to"], w["count"]) for w in d["transfers"]] == [("Checking", "Rainy day", 2)] and d["older"] == []
    app.ok("/api/transfers", {"ids": [p["id"] for p in d["transfers"][0]["pairs"]], "yes": True})
    d = app.get("/api/check").json()
    assert d["transfers"] == [] and d["categories"]["you"] == 4
    app.post(f"/api/decisions/{app.get('/api/decisions').json()[0]['id']}/undo")
    assert app.get("/api/check").json()["transfers"][0]["count"] == 2


def rules(app):
    return {r["name"]: r for r in app.get("/api/transfer-rules").json()}


def change(app, name, **more):
    r = rules(app)[name]
    body = {k: r[k] for k in ("name", "from_type", "to_type", "days", "words", "category")} | {k: bool(r[k]) for k in ("decides", "enabled")} | more
    assert (a := app.put(f"/api/transfer-rules/{r['id']}", json=body)).status_code == 200, a.text


def test_a_transfer_rule_can_be_changed_settle_and_be_turned_off(app, two):
    move(app, two, 100, 130, out="ZORP", came="QUUX")
    assert app.get("/api/check").json()["transfers"] == []
    plain = "Same amount, though nothing says transfer"
    change(app, plain, enabled=True)
    assert app.get("/api/check").json()["transfers"][0]["rule"] == plain and "within 2 days" in rules(app)[plain]["says"]
    change(app, plain, decides=True)
    d = app.get("/api/check").json()
    assert d["transfers"] == [] and d["categories"]["rule"] == 4 and d["amounts"]["you"] == 0
    change(app, plain, enabled=False)
    d = app.get("/api/check").json()
    assert d["categories"]["rule"] == 0 and d["transfers"] == [] and sum(g["count"] for g in d["older"]) == 4 and {i["category"] for g in d["older"] for i in g["items"]} == {"Uncategorised"}
    change(app, plain, enabled=True)                                                       # found again, the same questions
    assert app.get("/api/check").json()["transfers"] == [] and app.get("/api/check").json()["categories"]["rule"] == 4


def test_an_answer_outlives_the_rule(app, two):
    move(app, two, 100, 130)
    a, b = app.get("/api/check").json()["transfers"][0]["pairs"]
    app.ok("/api/transfers", {"ids": [a["id"]], "yes": True})
    app.ok("/api/transfers", {"ids": [b["id"]], "yes": False})
    for r in rules(app).values():
        assert app.delete(f"/api/transfer-rules/{r['id']}").status_code == 200
    app.ok("/api/transfer-rules", {"name": "Mine", "words": "transfer"})
    d = app.get("/api/check").json()
    assert d["transfers"] == [] and d["categories"]["you"] == 2
    assert app.post("/api/transfer-rules", json={"name": "Bad", "category": "Groceries"}).status_code == 409


def test_money_put_aside_by_how_soon_it_can_be_used(app, two):
    move(app, two, 3)
    app.send_file("r.csv", HEAD + line(2, "ZORP PLAN", "-50.00") + line(1, "TRANSFER TO 99", "-30.00"), account_id=two[0])
    plan = next(i["id"] for i in app.items() if i["merchant"] == "ZORP PLAN")
    app.ok("/api/check", {"ids": [plan], "category": "Retirement contribution"})
    a = app.get("/api/standing").json()["aside"]
    assert {(l["key"], p["name"], p["total"]) for l in a["levels"] for p in l["places"]} == {("days", "Rainy day", 10300), ("locked", "Retirement contribution", 5000)}
    assert (a["unknown"]["count"], a["unknown"]["total"]) == (1, 3000)
    lost = next(i["id"] for i in app.items() if i["amount"] == -3000)
    app.ok("/api/check", {"ids": [lost], "category": "Short-term savings"})
    a = app.get("/api/standing").json()["aside"]
    assert a["unknown"]["count"] == 0 and next(l for l in a["levels"] if l["key"] == "days")["total"] == 13300


def test_an_upgrade_brings_the_rules_and_keeps_open_questions(tmp_path):
    from mono import db
    conn = db.connect(tmp_path / "m.db")
    db.migrate(conn)
    conn.executescript("INSERT INTO account (id,name,type,currency) VALUES (1,'A','checking','USD'),(2,'B','savings','USD');"
                       "INSERT INTO item (id,date,merchant,amount,currency,category,account_id,status,basis,created_at) VALUES (1,'2026-01-02','TRANSFER TO',-500,'USD','Between my accounts',1,'unconfirmed','{}','2026-01-02'),(2,'2026-01-03','X',500,'USD','Between my accounts',2,'unconfirmed','{}','2026-01-02');"
                       "INSERT INTO question (kind,a_id,b_id,status,reason) VALUES ('transfer',1,2,'open','same');"
                       "DELETE FROM rule WHERE name LIKE '%more names'; DELETE FROM category WHERE name='Short-term savings';"
                       "DROP TABLE album_snap; DROP TABLE album; DROP TABLE snap; DROP TABLE shot; DROP TABLE shot_dir; DROP TABLE shot_folder; DROP TABLE camera; DROP TABLE item_place; DROP TABLE shop_place; DROP TABLE snooze; DROP TABLE shared_item; DROP TABLE future; ALTER TABLE account DROP COLUMN pile; DROP TABLE receipt_choice; DROP TABLE step_answer; DROP TABLE earning; DROP TABLE tax_rate; DROP TABLE price_index; DROP TABLE retirement; DROP TABLE batch_use; DROP TABLE batch; DROP TABLE project_item; DROP TABLE project; DROP TABLE fill; ALTER TABLE asset DROP COLUMN takes; ALTER TABLE asset DROP COLUMN since; ALTER TABLE account DROP COLUMN moved_to; ALTER TABLE account DROP COLUMN family; ALTER TABLE account DROP COLUMN asset_id; ALTER TABLE account DROP COLUMN earlier; DROP TABLE transfer_rule; DROP TABLE past_name; DROP TABLE past; DROP TABLE history; DROP TABLE item_activity; DROP TABLE pay_plan; DROP TABLE stretch; DROP TABLE day_off; DROP TABLE usual; DROP TABLE spot; DROP TABLE activity; DROP TABLE fix; DROP TABLE phone; DROP TABLE regular_answer; DROP TABLE regular; DROP TABLE employer; ALTER TABLE expectation DROP COLUMN days; ALTER TABLE expectation DROP COLUMN shift; ALTER TABLE question DROP COLUMN rule_id; ALTER TABLE category DROP COLUMN access; PRAGMA user_version=15;")
    db.migrate(conn, backups=tmp_path / "b")
    assert [tuple(r) for r in conn.execute("SELECT status, rule_id FROM question")] == [("open", 2)]
    assert conn.execute("SELECT COUNT(*) FROM rule WHERE name LIKE '%more names'").fetchone()[0] == 5
    assert dict(conn.execute("SELECT name, access FROM category WHERE name IN ('Short-term savings','HSA contribution','Groceries')").fetchall()) == {"Short-term savings": "days", "HSA contribution": "locked", "Groceries": None}


def test_a_category_says_how_soon_its_money_is_back(app):
    app.ok("/api/categories", {"name": "Boat", "kind": "saving", "need": "", "parent": None, "access": "term"})
    boat = next(c for c in app.get("/api/status").json()["categories"] if c["name"] == "Boat")
    assert boat["access"] == "term"


@pytest.fixture
def loan(app, two):
    app.ok("/api/accounts", {"name": "Auto Loan", "type": "loan"})
    lent = next(a["id"] for a in app.get("/api/accounts").json() if a["name"] == "Auto Loan")
    app.send_file("s.csv", HEAD + "".join(line(n, "TRANSFER TO LOAN", "-475.00") for n in (100, 130)), account_id=two[1])
    app.send_file("l.csv", HEAD + "".join(line(n, "REGULAR PAYMENT", "475.00") + line(n, "INTEREST CHARGE", "-9.00") for n in (100, 130)) + line(60, "INTEREST CHARGE", "-1.00"), account_id=lent)
    return lent


def spent(app):
    return app.get("/api/ledger", params={"level": "category"}).json()


def test_paying_a_loan_is_a_debt_payment_and_its_interest_counts_once(app, loan):
    (w,) = app.get("/api/check").json()["transfers"]
    assert (w["from"], w["to"], w["rule"], w["category"], w["kind"], w["to_type"], w["count"]) == ("Rainy day", "Auto Loan", "Paying my loan", "Car loan", "debt", "loan", 2)
    assert {p["b"]["category"] for p in w["pairs"]} == {"Between my accounts"}
    s = spent(app)
    assert s["summary"]["out"] == 95100 and s["summary"]["in"] == 0                         # two payments, and the interest no payment covers
    assert {r["category"]: r["total"] for r in s["rows"] if r["kind"] == "debt"} == {"Car loan": -95000}
    ids = [p["id"] for p in w["pairs"]]
    app.ok("/api/transfers", {"ids": ids[:1], "yes": True})
    app.ok("/api/transfers", {"ids": ids[1:], "yes": True, "category": "Personal loan"})
    by = {}
    for i in app.items():
        by.setdefault(i["category"], []).append(i["amount"])
    assert by["Car loan"] == by["Personal loan"] == [-47500] and by["Between my accounts"] == [47500, 47500] and spent(app)["summary"]["out"] == 95100
    app.post(f"/api/decisions/{app.get('/api/decisions').json()[0]['id']}/undo")
    assert app.get("/api/check").json()["transfers"][0]["count"] == 1


def test_a_loan_payment_can_stay_only_a_transfer(app, loan):
    ids = [p["id"] for p in app.get("/api/check").json()["transfers"][0]["pairs"]]
    assert app.post("/api/transfers", json={"ids": ids, "yes": True, "category": "Groceries"}).status_code == 409
    app.ok("/api/transfers", {"ids": ids, "yes": True, "category": "Between my accounts"})
    assert spent(app)["summary"]["out"] == 1900                                              # then what the loan charges is what it cost


def test_not_a_loan_payment_after_all(app, loan):
    ids = [p["id"] for p in app.get("/api/check").json()["transfers"][0]["pairs"]]
    app.ok("/api/transfers", {"ids": ids, "yes": False})
    assert app.get("/api/check").json()["transfers"] == [] and "Car loan" not in {i["category"] for i in app.items()}


def test_a_debt_payment_has_to_arrive_in_a_loan(app, two):
    move(app, two, 100)
    (w,) = app.get("/api/check").json()["transfers"]
    assert app.post("/api/transfers", json={"ids": [w["pairs"][0]["id"]], "yes": True, "category": "Car loan"}).status_code == 409
    assert app.post("/api/transfer-rules", json={"name": "Bad", "to_type": "savings", "category": "Car loan"}).status_code == 409
    assert app.post("/api/transfer-rules", json={"name": "Good", "to_type": "loan", "category": "Car loan"}).status_code == 200


def test_an_upgrade_asks_about_open_loan_payments_as_payments(app, loan, settings):
    from mono import db
    conn = db.connect(settings.db_path)
    conn.executescript("DELETE FROM transfer_rule WHERE name='Paying my loan'; UPDATE transfer_rule SET position=2 WHERE id=2; UPDATE question SET rule_id=2; UPDATE item SET category='Between my accounts' WHERE category='Car loan'; ALTER TABLE regular_answer DROP COLUMN due; DROP TABLE album_snap; DROP TABLE album; DROP TABLE snap; DROP TABLE shot; DROP TABLE shot_dir; DROP TABLE shot_folder; DROP TABLE camera; DROP TABLE item_place; DROP TABLE shop_place; DROP TABLE snooze; DROP TABLE shared_item; DROP TABLE future; ALTER TABLE account DROP COLUMN pile; DROP TABLE receipt_choice; DROP TABLE step_answer; DROP TABLE earning; DROP TABLE tax_rate; DROP TABLE price_index; DROP TABLE retirement; DROP TABLE batch_use; DROP TABLE batch; DROP TABLE project_item; DROP TABLE project; DROP TABLE fill; ALTER TABLE asset DROP COLUMN takes; ALTER TABLE asset DROP COLUMN since; ALTER TABLE account DROP COLUMN moved_to; ALTER TABLE account DROP COLUMN family; ALTER TABLE account DROP COLUMN asset_id; ALTER TABLE account DROP COLUMN earlier; ALTER TABLE regular DROP COLUMN learns; PRAGMA user_version=19;")
    db.migrate(conn)
    (w,) = app.get("/api/check").json()["transfers"]
    assert (w["rule"], w["category"], w["count"]) == ("Paying my loan", "Car loan", 2)
