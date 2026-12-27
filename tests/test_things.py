"""A car's loan, fuel and miles, and projects with batches. All data is invented."""
import json

import pytest


def csv(*found):
    return "Date,Description,Amount\n" + "".join(f"{d[5:7]}/{d[8:]}/{d[:4]},{w},{a}\n" for d, w, a in found)


@pytest.fixture
def car(app):
    return app.ok("/api/assets", {"name": "Civic", "kind": "car"})["id"]


def look(app):
    return app.get("/api/cars").json()["cars"][0]


def set_up(app, car, **more):
    r = app.put(f"/api/cars/{car}", json={"name": "Civic", "takes": ["Car insurance", "Car repairs", "Fuel", "Car loan"], **more})
    assert r.status_code == 200, r.text


def sort(app, **names):
    for word, category in names.items():
        app.ok("/api/check", {"ids": [i["id"] for i in app.items() if word in i["merchant"]], "category": category})


def test_a_car_gathers_its_categories_without_touching_items(app, checking, car):
    app.send_file("a.csv", csv(("2025-02-03", "COVERAGE", "-600.00"), ("2025-06-03", "WRENCH", "-200.00"), ("2023-01-03", "WRENCH", "-50.00"), ("2025-06-04", "GROCER", "-20.00")), account_id=checking)
    sort(app, COVERAGE="Car insurance", WRENCH="Car repairs")
    set_up(app, car, since="2024-01-01")
    c = look(app)
    assert c["sums"] == {"Insurance": 60000, "Upkeep and repairs": 20000} and c["per"] is None
    assert all(i["asset_id"] is None for i in app.items())
    for at, value in (("2025-01-01", 10000), ("2025-12-31", 18000)):
        app.ok(f"/api/cars/{car}/readings", {"at": at, "value": value})
    c = look(app)
    assert (c["per"]["distance"], c["per"]["running"], c["years"][0]["distance"]) == (8000, 10.0, 8000)


def test_a_loan_is_split_into_principal_and_interest_and_proven(app, settings, car):
    from mono import db
    lent = app.ok("/api/accounts", {"name": "Auto Loan", "type": "loan"})["id"]
    app.send_file("l.csv", csv(("2025-02-10", "Regular Payment", "300.00"), ("2025-02-10", "Interest charge", "-10.00"), ("2025-02-28", "Payment Protection", "-5.00"), ("2025-03-10", "Regular Payment", "300.00"), ("2025-03-10", "Interest charge", "-8.00")), account_id=lent)
    conn = db.connect(settings.db_path)
    conn.execute("UPDATE item SET category='Interest paid' WHERE merchant LIKE '%Protection%'")
    for on, amount in (("2025-01-31", -200000), ("2025-03-31", -142300)):
        conn.execute("INSERT INTO balance (account_id,as_of,amount,basis,created_at) VALUES (?,?,?,'statement','x')", (lent, on, amount))
    set_up(app, car, loans=[lent])
    (l,) = look(app)["loans"]
    assert [(p["principal"], p["interest"], p["other"], p["owed"]) for p in l["payments"]] == [(29000, 1000, 0, 171000), (28700, 800, 500, 142300)] and l["agrees"] is True
    assert look(app)["sums"] == {"Loan principal": 57700, "Loan interest": 1800, "Loan insurance and fees": 500}
    conn.execute("UPDATE balance SET amount=-140000 WHERE as_of='2025-03-31'")
    assert look(app)["loans"][0]["agrees"] is False


def test_payments_from_before_the_first_statement_are_worked_out_backwards(app, settings, checking, car):
    """A loan of 10,000 at 6%, 500 a month. The first eight months are known only from the bank, and one of those is missing."""
    from datetime import date

    from mono import db
    lent = app.ok("/api/accounts", {"name": "Auto Loan", "type": "loan"})["id"]
    owed, last, interest, bank, loan, stops = 1_000_000, date(2024, 1, 10), 0, [], [], []
    for n in range(14):
        day = date(2024 + (n + 1) // 12, (n + 1) % 12 + 1, 10)
        i = round(owed * .06 / 365 * (day - last).days)
        if n < 8:
            interest += i
            if n != 4:
                bank.append((day.isoformat(), "TRANSFER FOR CAR LOAN PAYOFF", "-500.00"))
        else:
            loan += [(day.isoformat(), "Regular Payment", "500.00"), (day.isoformat(), "Interest charge", f"-{i / 100:.2f}")]
        owed, last = owed - 50000 + i, day
        if n in (7, 13):
            stops.append((day.replace(day=28).isoformat(), -owed))
    app.send_file("a.csv", csv(*bank), account_id=checking)
    app.send_file("l.csv", csv(*loan), account_id=lent)
    conn = db.connect(settings.db_path)
    for on, amount in stops:
        conn.execute("INSERT INTO balance (account_id,as_of,amount,basis,created_at) VALUES (?,?,?,'manual','x')", (lent, on, amount))
    set_up(app, car, loans=[lent])
    assert look(app)["loans"][0]["before"] is None
    set_up(app, car, loans=[lent], earlier={str(lent): "car loan payoff"})
    c = look(app)
    b = c["loans"][0]["before"]
    assert (len(b["payments"]), b["assumed"]) == (8, 1)
    assert abs(b["opened"] - 1_000_000) < 500 and abs(b["total"]["interest"] - interest) < 500
    assert c["sums"]["Loan principal"] + c["sums"]["Loan interest"] == 7 * 50000 + 6 * 50000      # the assumed one isn't a cost


def test_a_loan_known_from_the_day_it_was_lent_is_followed_to_the_first_statement(app, settings, checking, car):
    """Lent 10,000 at 6%. Eight payments are in Mint, one of them doubled, then two only in the bank, then statements."""
    from datetime import date

    from mono import db
    lent = app.ok("/api/accounts", {"name": "Auto Loan", "type": "loan"})["id"]
    owed, last, interest, bank, loan, copied, stops = 1_000_000, date(2024, 1, 10), 0, [], [], ["01/10/2024,New Loan Disbursement,10000.00,debit,Loans"], []
    for n in range(16):
        day = date(2024 + (n + 1) // 12, (n + 1) % 12 + 1, 10)
        i, paid = round(owed * .06 / 365 * (day - last).days), 100000 if n == 3 else 50000
        if n < 10:
            interest += i
            bank.append((day.replace(day=5).isoformat(), "TRANSFER FOR CAR LOAN PAYOFF", "-500.00"))
        if n < 8:
            copied += [f"{day:%m/%d/%Y},Funds Transfer {k},500.00,debit,Loan Payment" for k in range(paid // 50000)]
        elif n >= 10:
            loan += [(day.isoformat(), "Regular Payment", "500.00"), (day.isoformat(), "Interest charge", f"-{i / 100:.2f}")]
        owed, last = owed - paid + i, day
        if n in (9, 15):
            stops.append((day.replace(day=15).isoformat(), -owed))
    app.send_file("a.csv", csv(*bank), account_id=checking)
    app.send_file("l.csv", csv(*loan), account_id=lent)
    r = app.send_file("m.csv", "Date,Description,Amount,Transaction Type,Category,Account Name\n" + "".join(f"{c},NEW AUTO\n" for c in copied))
    app.ok("/api/sources/accounts", {"account_id": lent, "documents": [{"source_id": r["source_id"], "section": r["needs"][0]["key"]}]})
    conn = db.connect(settings.db_path)
    for on, amount in stops:
        conn.execute("INSERT INTO balance (account_id,as_of,amount,basis,created_at) VALUES (?,?,?,'manual','x')", (lent, on, amount))
    set_up(app, car, loans=[lent], earlier={str(lent): "car loan payoff"})
    c = look(app)
    b = c["loans"][0]["before"]
    assert (b["opened"], b["on"], len(b["payments"]), b["own"], b["assumed"]) == (1_000_000, "2024-01-10", 11, 9, 0)
    assert abs(b["off"]) < 100 and abs(b["total"]["interest"] - interest) < 100
    assert len(c["loans"][0]["payments"]) == 6 and "Loan payments, split not known" not in c["sums"]
    assert c["sums"]["Loan principal"] + c["sums"]["Loan interest"] == 17 * 50000


def test_payments_to_a_loan_without_statements_say_so(app, checking, car):
    app.send_file("a.csv", csv(("2020-02-03", "TOY FINANCE", "-500.00")), account_id=checking)
    sort(app, TOY="Car loan")
    set_up(app, car)
    c = look(app)
    assert c["unsplit"] == 50000 and c["sums"] == {"Loan payments, split not known": 50000}


def test_a_yearly_bill_counts_per_mile_for_the_days_it_pays_for(app, checking, car):
    app.send_file("a.csv", csv(("2025-01-01", "COVERAGE", "-730.00")), account_id=checking)
    sort(app, COVERAGE="Car insurance")
    app.ok(f"/api/items/{app.items()[0]['id']}/covers", {"months": 12})
    set_up(app, car)
    for at, value in (("2025-03-01", 1000), ("2025-05-10", 1700)):          # 70 of its 365 days
        app.ok(f"/api/cars/{car}/readings", {"at": at, "value": value})
    app.ok(f"/api/cars/{car}/fills", {"at": "2025-04-01", "gallons": 10, "amount": 7000})
    c = look(app)
    assert c["per"]["groups"] == {"Fuel": 10.0, "Insurance": 20.0} and c["alone"] == {"count": 1, "amount": 7000}


def test_fill_ups_find_their_payment_and_the_use(app, checking, car):
    app.send_file("a.csv", csv(("2025-05-02", "GAS STOP", "-40.00"), ("2025-05-16", "GAS STOP", "-38.00"), ("2025-05-16", "OTHER", "-39.00")), account_id=checking)
    set_up(app, car)
    sort(app, GAS="Fuel")
    app.ok(f"/api/cars/{car}/fills", {"at": "2025-05-01", "gallons": 10, "amount": 4000, "odometer": 20000})
    app.ok(f"/api/cars/{car}/fills", {"at": "2025-05-08", "gallons": 2, "whole": False})
    last = app.ok(f"/api/cars/{car}/fills", {"at": "2025-05-15", "gallons": 8, "amount": 3800, "odometer": 20300})["id"]
    c = look(app)
    assert [(f["use"], f["item"] and f["item"]["amount"]) for f in c["fills"]] == [(30.0, -3800), (None, None), (None, -4000)]       # the part tank in between counts too
    assert c["use"] == 30.0 and c["fills"][0]["price"] == 475
    assert app.get("/api/payments-near?day=2025-05-15&amount=3800").json()[0]["amount"] == -3800
    assert app.delete(f"/api/fills/{last}").status_code == 200 and len(look(app)["fills"]) == 2


def test_a_gas_receipt_waits_to_be_read_and_is_tied_to_the_bank(app, checking, car):
    app.send_file("a.csv", csv(("2025-05-03", "SHELL OIL 123", "-41.23")), account_id=checking)
    sent = app.send_file("gas.txt", "SHELL OIL\n05/02/2025\nUnleaded 10.250 GAL\nFuel 41.23\nTotal 41.23\n")
    app.ok("/api/sources/many", {"ids": [app.get("/api/sources").json()[0]["id"]], "read_as": "receipt"})
    waiting = app.get("/api/cars").json()["photos"]
    (p,) = waiting
    assert (p["guess"], p["gallons"], p["amount"], p["at"]) == ("fuel", 10.25, 4123, "2025-05-02")
    app.ok(f"/api/cars/{car}/fills", {"at": p["at"], "gallons": p["gallons"], "amount": p["amount"], "source_id": p["id"]})
    d = app.get("/api/cars").json()
    assert not d["photos"] and d["cars"][0]["fills"][0]["item"]["amount"] == -4123
    assert sent


@pytest.fixture
def brewing(app, checking):
    app.send_file("a.csv", csv(("2025-01-03", "HOMEBREW DEPOT", "-60.00"), ("2025-01-05", "SSBREWTECH KETTLE", "-240.00"), ("2025-01-09", "BOTTLE BARN", "-30.00"), ("2025-01-10", "BREW PUB PIZZA", "-25.00")), account_id=checking)
    p = app.ok("/api/projects", {"name": "Brewing", "words": "homebrew, brew"})["id"]
    return p, {i["merchant"]: i["id"] for i in app.items()}


def project(app):
    return app.get("/api/projects").json()[0]


def test_a_batch_gives_the_cost_of_a_bottle_with_and_without_equipment(app, brewing):
    p, ids = brewing
    before = {i["id"]: i["category"] for i in app.items()}
    offers = {o["merchant"]: o["part"] for o in project(app)["offers"]}
    assert offers == {"HOMEBREW DEPOT": "ingredients", "SSBREWTECH KETTLE": "equipment", "BREW PUB PIZZA": "ingredients"}
    app.ok("/api/findings/dismiss", {"key": f"project:{p}:{ids['BREW PUB PIZZA']}"})
    for name, part in (("HOMEBREW DEPOT", "ingredients"), ("SSBREWTECH KETTLE", "equipment"), ("BOTTLE BARN", "packaging")):
        app.ok(f"/api/projects/{p}/items", {"item_ids": [ids[name]], "part": part})
    b = app.ok(f"/api/projects/{p}/batches", {"name": "Pale ale", "made_on": "2025-01-12", "units": 40})["id"]
    row = {x["merchant"]: x["id"] for x in project(app)["items"]}
    uses = [{"project_item_id": row["HOMEBREW DEPOT"], "amount": 3000}, {"project_item_id": row["BOTTLE BARN"], "amount": 3000}]
    assert app.put(f"/api/batches/{b}/uses", json={"uses": uses}).status_code == 200
    d = project(app)
    assert (d["total"], d["sums"]["equipment"], d["unused"], d["offers"]) == (33000, 24000, 3000, [])
    assert (d["batches"][0]["each"], d["batches"][0]["each_all"]) == (150.0, 750.0)
    assert before == {i["id"]: i["category"] for i in app.items()}
    too_much = [{"project_item_id": row["HOMEBREW DEPOT"], "amount": 6001}]
    assert app.put(f"/api/batches/{b}/uses", json={"uses": too_much}).status_code == 409
    gear = [{"project_item_id": row["SSBREWTECH KETTLE"], "amount": 1}]
    assert app.put(f"/api/batches/{b}/uses", json={"uses": gear}).status_code == 409


def test_a_project_can_go_and_come_back(app, brewing):
    p, ids = brewing
    app.ok(f"/api/projects/{p}/items", {"item_ids": [ids["HOMEBREW DEPOT"]], "part": "ingredients"})
    b = app.ok(f"/api/projects/{p}/batches", {"name": "Stout", "made_on": "2025-02-01"})["id"]
    app.put(f"/api/batches/{b}/uses", json={"uses": [{"project_item_id": project(app)["items"][0]["id"], "amount": 100}]})
    assert app.delete(f"/api/projects/{p}").status_code == 200 and app.get("/api/projects").json() == []
    found = app.get("/api/decisions").json()
    app.ok(f"/api/decisions/{(found['decisions'] if isinstance(found, dict) else found)[0]['id']}/undo")
    assert project(app)["batches"][0]["goods"] == 100


def test_one_line_of_a_receipt_can_belong_and_never_counts_twice(app, settings, brewing):
    from mono import db
    p, ids = brewing
    conn = db.connect(settings.db_path)
    record = conn.execute("SELECT record_id FROM link WHERE item_id=?", (ids["BOTTLE BARN"],)).fetchone()[0]
    line = conn.execute("INSERT INTO line (record_id, ordinal, description, amount) VALUES (?,0,'Caps',-500)", (record,)).lastrowid
    app.ok(f"/api/projects/{p}/items", {"item_ids": [ids["BOTTLE BARN"]], "part": "packaging", "line_id": line})
    assert project(app)["items"][0]["cost"] == 500
    assert app.post(f"/api/projects/{p}/items", json={"item_ids": [ids["BOTTLE BARN"]], "part": "packaging"}).status_code == 409
    assert json.loads(conn.execute("PRAGMA integrity_check").fetchone()[0].replace("ok", "1")) == 1
