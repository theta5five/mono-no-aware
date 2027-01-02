"""Transfers whose other side isn't here, and why. All names, numbers and figures are invented."""
import pytest

from mono.db import connect
from mono.lone import NUMBER

HEAD = "Date,Description,Amount\n"


def csv(*rows):
    return HEAD + "".join(f"{d},{m},{a}\n" for d, m, a in rows)


@pytest.fixture
def make(app):
    def account(name, kind, last4=None, bank=None):
        n = app.ok("/api/accounts", {"name": name, "type": kind, **({"last4": last4} if last4 else {})})["id"]
        if bank:
            with connect(bank[0]) as conn:
                conn.execute("INSERT OR IGNORE INTO institution(name) VALUES(?)", (bank[1],))
                conn.execute("UPDATE account SET institution_id=(SELECT id FROM institution WHERE name=?) WHERE id=?", (bank[1], n))
        return n
    return account


def look(app):
    return app.get("/api/transfers/alone").json()


def sort(app, item, category):
    app.ok("/api/check", {"ids": [item], "category": category})


def by_name(app, word):
    return [i["id"] for i in app.items() if word in i["merchant"]]


def test_a_transfer_seen_on_both_sides_is_fine(app, make):
    a, b = make("Checking", "checking"), make("Rainy day", "savings")
    app.send_file("a.csv", csv(("01/05/2026", "TRANSFER TO SAVINGS", "-50.00")), account_id=a)
    app.send_file("b.csv", csv(("01/06/2026", "TFR FR CHECKING", "50.00")), account_id=b)
    d = look(app)
    assert (d["total"], d["both"], d["groups"]) == (2, 2, [])


def test_tfr_is_enough_to_ask(app, make):
    a, b = make("Checking", "checking"), make("Rainy day", "savings")
    app.send_file("a.csv", csv(("01/05/2026", "WEB TFR 0001", "-50.00")), account_id=a)
    app.send_file("b.csv", csv(("01/06/2026", "DEPOSIT", "50.00")), account_id=b)
    assert [w["count"] for w in app.get("/api/check").json()["transfers"]] == [1]


def test_an_account_that_is_not_here_is_named_by_its_number(app, make):
    a = make("Rainy day", "savings")
    app.send_file("a.csv", csv(("01/05/2026", "TRANSFER TO 007001234567", "-2000.00"), ("03/05/2026", "TRANSFER FROM 7001234567", "2040.00"), ("03/09/2026", "TRANSFER TO 007009998888", "-10.00")), account_id=a)
    groups = look(app)["groups"]
    assert {(g["state"], g["name"], tuple(g["months"])) for g in groups} == {("number", "Account ending in 4567", ("2026-01", "2026-03")), ("number", "Account ending in 8888", ("2026-03",))}
    one = next(g for g in groups if "4567" in g["name"])
    assert (one["out"], one["in"], one["count"]) == (200000, 204000, 2)


def test_a_statement_that_is_missing_or_one_that_does_not_show_it(app, make):
    a, b = make("Checking", "checking"), make("Blue card", "credit")
    app.send_file("a.csv", csv(*((f"{m:02}/10/2026", "BLUECO AUTOPAY", f"-{m}0.00") for m in (1, 2, 3, 5))), account_id=a)
    app.send_file("b.csv", csv(("01/01/2026", "SHOP", "-5.00"), ("01/10/2026", "PAYMENT THANK YOU", "10.00"), ("02/10/2026", "PAYMENT THANK YOU", "20.00"), ("03/30/2026", "SHOP", "-5.00")), account_id=b)
    for i in by_name(app, "BLUECO"):
        sort(app, i, "Credit card payment")
    got = {g["state"]: g for g in look(app)["groups"]}
    assert set(got) == {"unmatched", "paper"}
    assert got["unmatched"]["items"][0]["date"] == "2026-03-10" and got["unmatched"]["name"] == "Checking → Blue card"
    assert got["paper"]["months"] == ["2026-05"] and got["paper"]["name"] == "Blue card"


def test_one_payment_divided_over_the_loans_of_one_lender(app, settings, make):
    bank = (settings.db_path, "Sample Lender")
    a, x, y = make("Checking", "checking"), make("Student loan A", "loan", bank=bank), make("Student loan B", "loan", bank=bank)
    app.send_file("a.csv", csv(("01/10/2026", "SAMPLE LENDER STUDENT LOAN", "-100.00"), ("02/10/2026", "SAMPLE LENDER STUDENT LOAN", "-100.00")), account_id=a)
    app.send_file("x.csv", csv(("01/11/2026", "PAYMENT RECEIVED", "60.00"), ("02/11/2026", "PAYMENT RECEIVED", "60.00")), account_id=x)
    app.send_file("y.csv", csv(("01/11/2026", "PAYMENT RECEIVED", "40.00"), ("02/11/2026", "PAYMENT RECEIVED", "39.00")), account_id=y)
    for i in by_name(app, "SAMPLE LENDER"):
        sort(app, i, "Student loan")
    for i in by_name(app, "PAYMENT RECEIVED"):
        sort(app, i, "Between my accounts")
    d = look(app)
    assert d["divided"] == 1 and {i["date"][:7] for g in d["groups"] for i in g["items"]} == {"2026-02"}


def test_money_that_became_a_deposit_in_an_investment_account(app, settings, make):
    a, r = make("Checking", "checking"), make("Nest egg", "investment")
    app.send_file("a.csv", csv(("01/10/2026", "NEST EGG CONTRIBUTION", "-75.00"), ("02/10/2026", "NEST EGG CONTRIBUTION", "-75.00")), account_id=a)
    for i in by_name(app, "NEST"):
        sort(app, i, "Retirement contribution")
    with connect(settings.db_path) as conn:
        conn.execute("INSERT INTO source(sha256, name, mime, kind, path, size, added_at, account_id) VALUES('x','nest.csv','text/csv','statement','x',1,'2026-01-31',?)", (r,))
        conn.execute("INSERT INTO trade(source_id, day, action, means, amount) VALUES((SELECT MAX(id) FROM source),'2026-01-12','Contribution','deposit',7500)")
    d = look(app)
    assert d["invested"] == 1 and [(g["state"], g["count"]) for g in d["groups"]] == [("paper", 1)]


def test_sides_far_apart_are_joined_by_hand_and_undone(app, make):
    a, b = make("Checking", "checking"), make("Rainy day", "savings")
    app.send_file("a.csv", csv(("01/05/2026", "TRANSFER TO SAVINGS", "-50.00")), account_id=a)
    app.send_file("b.csv", csv(("01/17/2026", "TRANSFER FROM CHECKING", "50.00"), ("01/18/2026", "ODD", "51.00")), account_id=b)
    (g,) = look(app)["groups"]
    assert g["state"] == "near" and "12 days apart" in g["why"]
    x, y = (i["id"] for i in g["items"])
    assert app.post("/api/transfers/join", json={"a": x, "b": by_name(app, "ODD")[0]}).status_code == 409
    app.ok("/api/transfers/join", {"a": y, "b": x})
    assert look(app)["groups"] == [] and app.post("/api/transfers/join", json={"a": x, "b": y}).status_code == 409
    app.ok(f"/api/decisions/{app.get('/api/decisions').json()[0]['id']}/undo")
    assert len(look(app)["groups"]) == 1


def test_a_group_that_is_hidden_comes_back_with_a_new_one(app, make):
    a = make("Rainy day", "savings")
    app.send_file("a.csv", csv(("01/05/2026", "TRANSFER TO 007001234567", "-20.00")), account_id=a)
    app.ok("/api/reminders/later", {"key": look(app)["groups"][0]["key"], "days": None})
    d = look(app)
    assert d["groups"] == [] and len(d["quiet"]) == 1
    app.send_file("b.csv", csv(("02/05/2026", "TRANSFER TO 007001234567", "-21.00")), account_id=a)
    assert look(app)["groups"][0]["count"] == 2


@pytest.mark.parametrize("text, number", [("TRANSFER TO 007001234567", "007001234567"), ("WEB TFR FR 006001112222", "006001112222"), ("ONLINE TRANSFER TO CHECKING XXXXXX1234", "1234"), ("TRANSFER FROM 04/12", None), ("SHOP 12345", None)])
def test_numbers_printed_in_a_transfer(text, number):
    m = NUMBER.search(text)
    assert (m and m[1]) == number


def test_the_rule_learns_tfr_only_where_its_words_were_not_changed(app, settings):
    from mono.db import MIGRATIONS
    script = next(m for m in MIGRATIONS if m.name.startswith("034")).read_text()
    with connect(settings.db_path) as conn:
        old = conn.execute("SELECT words FROM transfer_rule WHERE name='Between my accounts'").fetchone()[0]
        assert old.endswith(", tfr")
        conn.execute("UPDATE transfer_rule SET words=? WHERE name='Between my accounts'", (old.removesuffix(", tfr"),))
        conn.executescript(script)
        assert conn.execute("SELECT words FROM transfer_rule WHERE name='Between my accounts'").fetchone()[0] == old
        conn.execute("UPDATE transfer_rule SET words='mine' WHERE name='Between my accounts'")
        conn.executescript(script)
        assert conn.execute("SELECT words FROM transfer_rule WHERE name='Between my accounts'").fetchone()[0] == "mine"


def test_a_loan_that_opens_and_pays_off_the_one_before(app, settings, make):
    old, new = make("Old car loan", "loan"), make("Car loan", "loan")
    app.send_file("new.csv", csv(("08/22/2025", "New Loan Disbursement x1234", "-5000.00"), ("10/22/2025", "TRANSFER FEE ADVANCE", "-40.00")), account_id=new)
    app.send_file("old.csv", csv(("07/26/2025", "PAYMENT MAIL", "90.00"), ("08/26/2025", "PAYMENT MAIL", "4900.00")), account_id=old)
    for i in app.items():
        sort(app, i["id"], "Between my accounts")
    d = look(app)
    assert d["opened"] == 1 and sorted(i["amount"] for g in d["groups"] for i in g["items"]) == [-4000, 9000, 490000]      # nothing says one took the other's place
    with connect(settings.db_path) as conn:
        conn.execute("UPDATE account SET moved_to=? WHERE id=?", (new, old))
    d = look(app)
    assert d["opened"] == 2 and sorted(i["amount"] for g in d["groups"] for i in g["items"]) == [-4000, 9000]
