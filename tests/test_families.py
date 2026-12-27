"""Accounts that go on elsewhere, groups, and when an account ends. All figures are invented."""
from datetime import date

import pytest

from mono import closing, coverage, families
from mono.db import connect


@pytest.fixture
def conn(app, settings):
    return connect(settings.data_dir / "mono.db")


def account(app, name, kind="loan"):
    return app.ok("/api/accounts", {"name": name, "type": kind})["id"]


def rows_in(app, a, *days):
    app.send_file(f"{a}-{days[0]}.csv", "Date,Description,Amount\n" + "".join(f"{d},PAYMENT {a},10.0{n % 10}\n" for n, d in enumerate(days)), account_id=a)


def shown(app, i):
    return next(a for a in app.get("/api/accounts").json() if a["id"] == i)


@pytest.fixture
def two(app):
    old, new = account(app, "Toy car loan"), account(app, "Auto Loan")
    rows_in(app, old, "2020-01-05", "2020-08-26")
    rows_in(app, new, "2020-08-22", "2021-08-21")
    return old, new


def test_a_loan_that_went_on_elsewhere_is_suggested_and_linked(app, two):
    old, new = two
    (m,) = app.get("/api/accounts/moves").json()
    assert (m["account_id"], m["to"], m["on"]) == (old, new, "2020-08-26")
    assert [f["kind"] for f in app.get("/api/review").json()["findings"] if f["account_id"] == old] == ["moved"], "one question, not two"
    assert app.put(f"/api/accounts/{old}/moved", json={"to": new, "on": m["on"]}).status_code == 200
    a, b = shown(app, old), shown(app, new)
    assert (a["moved_to"], a["closed_on"]) == (new, "2020-08-26") and a["set"] == b["set"] and app.get("/api/accounts/moves").json() == []
    assert app.put(f"/api/accounts/{new}/moved", json={"to": old}).status_code == 409, "they can't follow each other"
    app.post(f"/api/decisions/{app.get('/api/decisions').json()[0]['id']}/undo")
    assert (shown(app, old)["moved_to"], shown(app, old)["closed_on"]) == (None, None)


def test_a_declined_link_stays_away(app, two):
    app.ok("/api/findings/dismiss", {"key": app.get("/api/accounts/moves").json()[0]["key"]})
    assert app.get("/api/accounts/moves").json() == []


def test_the_tracker_ends_where_the_account_does(app, conn, two):
    old, new = two
    app.put(f"/api/accounts/{old}/moved", json={"to": new, "on": "2020-08-26"})
    d = coverage.coverage(conn, {}, date(2026, 12, 27))
    a = next(x for x in d["accounts"] if x["id"] == old)
    assert [y["year"] for y in a["years"]] == [2020]
    assert [c["label"] for c in a["years"][0]["cells"] if c["ends"]] == ["Aug"] and {c["state"] for c in a["years"][0]["cells"][8:]} == {"closed"}
    (t,) = d["together"]
    assert t["name"] == "Auto Loan" and t["closed_on"] is None and max(y["year"] for y in t["years"]) == 2026
    august = next(y for y in t["years"] if y["year"] == 2020)["cells"][7]
    assert august["ends"] and [p["name"] for p in august["parts"]] == ["Auto Loan", "Toy car loan"]


def test_names_and_the_users_word_make_groups(app):
    a, b, c = account(app, "Student loan, one"), account(app, "Student loan, two"), account(app, "Student loan, three")
    x, y = account(app, "CD 1234", "savings"), account(app, "Certificate 5678", "savings")
    assert len({shown(app, i)["set"] for i in (a, b, c)}) == 1 and shown(app, x)["set"] == shown(app, y)["set"] != shown(app, a)["set"]
    assert shown(app, x)["family"] == "Certificates of deposit"
    app.patch(f"/api/accounts/{c}", json={"name": "Student loan, three", "type": "loan", "family": ""})
    assert shown(app, c)["set"] not in (shown(app, a)["set"], shown(app, x)["set"]), "alone"
    app.patch(f"/api/accounts/{c}", json={"name": "Student loan, three", "type": "loan"})
    assert shown(app, c)["family_set"] == "", "left as it was when not mentioned"


def test_an_account_silent_long_before_its_file_ends_may_have_closed(app, conn, checking):
    card = account(app, "Old card", "credit")
    rows_in(app, card, "2019-01-05", "2019-04-28")
    assert closing.suggestions(conn, "2026-12-27") == [], "the file ends with it"
    s = conn.execute("SELECT r.source_id s, i.id i FROM item i JOIN link l ON l.item_id=i.id JOIN record r ON r.id=l.record_id ORDER BY i.date DESC LIMIT 1").fetchone()
    rows_in(app, checking, "2023-10-01", "2023-11-15")
    conn.execute("UPDATE record SET source_id=? WHERE source_id!=?", (s["s"], s["s"]))         # both accounts in one file
    (c,) = closing.suggestions(conn, "2026-12-27")
    assert (c["account_id"], c["on"]) == (card, "2019-04-28") and "2023-11-15" in c["why"][1]


def test_money_moved_between_own_accounts_is_not_pay(app, checking):
    from mono import regular
    days = [f"2026-{m:02}-{d}" for m in range(1, 12) for d in ("01", "15")]
    other = app.ok("/api/accounts", {"name": "Dollars", "type": "savings"})["id"]
    app.send_file("d.csv", "Date,Description,Amount\n" + "".join(f"{d},ACME DOLLARS,75.00\n" for d in days), account_id=other)
    ids = [i["id"] for i in app.items()]
    assert len(app.get("/api/regular").json()["proposals"]) == 1
    app.ok("/api/bulk", {"ids": ids, "set": {"category": "Between my accounts"}})
    assert app.get("/api/regular").json()["proposals"] == []
