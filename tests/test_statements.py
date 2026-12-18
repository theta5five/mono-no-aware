"""Printed statements in several invented layouts, and what follows from them."""
import pytest
from dataclasses import replace

from mono import ingest as reading
from mono.ingest.paper import read_statement

RUNNING = """EXAMPLE BANK                       December 28, 2025 through January 27, 2026
Account summary
Beginning Balance                  $1,000.00
Deposits and Additions              2,000.00
Electronic Withdrawals             -1,350.50
Ending Balance                     $1,649.50
TRANSACTION DETAIL
DATE     DESCRIPTION                             AMOUNT      BALANCE
         Beginning Balance                                  $1,000.00
12/30    City Water                              60.25        939.75
01/05    Cedarview Rent                       1,200.00       -260.25
01/15    Acme Payroll                         2,000.00      1,739.75
01/20    Safeway 1448                            90.25      1,649.50
         Ending Balance                                     $1,649.50
"""
COLUMNS = """Statement Period: 12/28/2025 - 01/27/2026
Beginning balance on 12/28      $1,000.00
Ending balance on 1/27          $1,649.50
                                           Deposits/     Withdrawals/    Ending daily
Date    Description                        Additions     Subtractions         balance
12/30   City Water                                              60.25          939.75
1/5     Cedarview Rent                                       1,200.00         -260.25
1/15    Acme Payroll                        2,000.00                         1,739.75
1/20    Safeway 1448                                            45.00
1/20    Corner Cafe                                             45.25        1,649.50
"""
SECTIONS = """Your statement for December 28, 2025 to January 27, 2026
Beginning balance on December 28, 2025      $1,000.00
Ending balance on January 27, 2026          $1,649.50
Deposits and other additions
Date      Description        Amount
01/15/26  Acme Payroll     2,000.00
Total deposits and other additions $2,000.00
Withdrawals and other subtractions
12/30/25  City Water         -60.25
01/05/26  Cedarview Rent  -1,200.00
01/20/26  Safeway 1448       -90.25
Daily ledger balances
12/28   1,000.00   12/30   939.75
01/05    -260.25   01/15 1,739.75
"""
NO_HINTS = """Previous balance      Deposits      Withdrawals      New balance
       1,000.00      2,000.00         1,350.50         1,649.50
Dec 30  City Water 60.25
Jan 5   Cedarview Rent 1,200.00
Jan 15  Acme Payroll 2,000.00
Jan 20  Safeway 1448 90.25
"""
WANT = [("2025-12-30", -6025), ("2026-01-05", -120000), ("2026-01-15", 200000), ("2026-01-20", -9025)]


@pytest.mark.parametrize("text,name", [(RUNNING, ""), (SECTIONS, ""), (NO_HINTS, "Statement 01_27_26.pdf")])
def test_layouts(text, name):
    p = read_statement([text], name=name)
    assert sorted((c.date, c.amount) for c in p.claims) == WANT
    assert [b["amount"] for b in p.balances] == [100000, 164950] and p.balances[1]["as_of"] == "2026-01-27"
    assert "add up" in p.note


def test_column_layout():
    p = read_statement([COLUMNS])
    assert [c.amount for c in p.claims] == [-6025, -120000, 200000, -4500, -4525] and p.balances[0] == {"as_of": "2025-12-27", "amount": 100000, "account_key": None}


def test_card_statement_counts_what_is_owed():
    p = read_statement(["Statement period 12/28/2025 to 01/27/2026\nPrevious Balance $100.00\nNew Balance $85.00\nMinimum Payment Due $25.00\n"
                        "01/02 PAYMENT THANK YOU -100.00\n01/05 SHOP 60.00\n01/09 CAFE 25.00"], account_type="credit")
    assert [c.amount for c in p.claims] == [10000, -6000, -2500] and [b["amount"] for b in p.balances] == [-10000, -8500] and "add up" in p.note


def test_a_misread_statement_says_by_how_much():
    assert "by 90.25" in read_statement([RUNNING.replace("01/20    Safeway 1448                            90.25      1,649.50\n", "")]).note


CSV = ("Date,Description,Amount\n12/29/2025,CITY WATER WEB PMT,-60.25\n01/05/2026,CEDARVIEW RENT,-1200.00\n01/15/2026,ACME PAYROLL,2000.00\n"
       "01/20/2026,SAFEWAY #1448,-90.25\n02/02/2026,CHEVRON,-40.00\n")


@pytest.fixture
def pdf(monkeypatch):
    """Skip making a real PDF: its text is handed straight to the reader."""
    monkeypatch.setattr(reading, "pdf_text", lambda data: [data.decode().removeprefix("%PDF-")])
    return lambda text: "%PDF-" + text


def doc(app, r):
    d = app.get(f"/api/sources/{r['source_id']}/document").json()
    return d | d["sections"][0]


def test_forgotten_account_can_be_set_later_and_the_balance_follows(app, checking, pdf):
    a, b = app.send_file("a.csv", CSV), app.send_file("Statement.pdf", pdf(RUNNING))
    assert len(app.items()) == 5 and not any(i["true"] for i in app.items())
    d = doc(app, b)
    assert d["check"]["off"] == 0 and len(d["items"]) == 4 and all(i["also"] == "a.csv" for i in d["items"])
    for r in (a, b):
        assert app.patch(f"/api/sources/{r['source_id']}", json={"account_id": checking}).status_code == 200
    items = {i["merchant"]: i for i in app.items()}
    assert len(items) == 5 and {i["account_id"] for i in items.values()} == {checking}
    assert [n for n, i in items.items() if not i["true"]] == ["CHEVRON"]                  # after the statement: one source only
    acc = app.get("/api/accounts").json()[0]
    assert acc["anchor"]["as_of"] == "2026-01-27" and acc["estimate"] == 164950 - 4000
    assert [i["id"] for i in app.get("/api/review").json()["items"]] == [items["CHEVRON"]["id"]]
    assert doc(app, b)["elsewhere"] == []


def test_export_alone_stays_unconfirmed_until_marked_accurate(app, checking):
    r = app.send_file("a.csv", CSV, account_id=checking)
    assert not any(i["true"] for i in app.items())
    app.patch(f"/api/sources/{r['source_id']}", json={"trusted": True})
    assert all(i["true"] and i["status"] == "unconfirmed" for i in app.items())
    assert app.get("/api/review").json()["items"] == []


def test_a_conflict_takes_acceptance_back(app, checking, pdf):
    r = app.send_file("a.csv", CSV, account_id=checking)
    app.patch(f"/api/sources/{r['source_id']}", json={"trusted": True})
    app.send_file("Statement.pdf", pdf(RUNNING), account_id=checking)
    assert all(i["true"] for i in app.items())
    app.send_file("b.csv", "Date,Description,Amount\n01/10/2026,MYSTERY SHOP,-12.00\n", account_id=checking)
    off = {i["merchant"] for i in app.items() if not i["true"]}
    assert "MYSTERY SHOP" in off and "CEDARVIEW RENT" in off and "CHEVRON" not in off
    f = app.get("/api/review").json()["findings"][0]
    assert f["clues"][0]["text"].startswith("MYSTERY SHOP")
    assert [i["merchant"] for i in doc(app, {"source_id": 2})["elsewhere"]] == ["MYSTERY SHOP"]


def test_balances_can_be_typed_from_the_page(app, checking, pdf):
    r = app.send_file("Statement.pdf", pdf("\n".join(l for l in RUNNING.splitlines() if "Balance" not in l)), account_id=checking)
    assert doc(app, r)["check"] is None
    assert app.put(f"/api/sources/{r['source_id']}/balances", json={"opening_date": "2025-12-27", "opening": 100000, "closing_date": "2026-01-27", "closing": 164950}).status_code == 200
    assert doc(app, r)["check"]["off"] == 0 and all(i["true"] for i in app.items())
    app.ok(f"/api/sources/{r['source_id']}/reread")
    assert doc(app, r)["check"]["off"] == 0


def test_wrong_account_separates_then_rejoins(app, checking, pdf):
    other = app.ok("/api/accounts", {"name": "Joint", "type": "checking"})["id"]
    app.send_file("a.csv", CSV, account_id=checking)
    r = app.send_file("Statement.pdf", pdf(RUNNING))
    app.patch(f"/api/sources/{r['source_id']}", json={"account_id": other})
    assert len(app.items()) == 9
    app.patch(f"/api/sources/{r['source_id']}", json={"account_id": checking})
    assert len(app.items()) == 5 and sum(i["true"] for i in app.items()) == 4


def test_card_account_set_later_flips_signs(app):
    r = app.send_file("card.csv", "Date,Description,Amount\n01/02/2026,SHOP,10.00\n01/03/2026,CAFE,4.00\n")
    card = app.ok("/api/accounts", {"name": "Visa", "type": "credit"})["id"]
    app.patch(f"/api/sources/{r['source_id']}", json={"account_id": card})
    assert sorted(i["amount"] for i in app.items()) == [-1000, -400]


def test_bulk_edit_teaches_without_confirming(app, checking):
    r = app.send_file("a.csv", "Date,Description,Amount\n" + "".join(f"01/{d:02}/2026,ZORP {d},-5.00\n" for d in (3, 9, 15)) + "01/20/2026,SAFEWAY,-9.00\n")
    mine = app.items(source_id=r["source_id"])
    assert len(mine) == 4 and app.get("/api/status").json()["to_sort"] == 4
    app.ok("/api/bulk", {"ids": [i["id"] for i in mine], "set": {"account_id": checking}})
    assert {i["account_id"] for i in app.items()} == {checking}
    zorp = [i for i in app.items() if i["merchant"].startswith("ZORP")]
    app.ok("/api/bulk", {"ids": [zorp[0]["id"]], "set": {"category": "Hobbies"}})
    now = [i for i in app.items() if i["merchant"].startswith("ZORP")]
    assert {i["category"] for i in now} == {"Hobbies"} and sum(i["sorted"] for i in now) == 1     # others only suggested
    assert {i["status"] for i in now} == {"unconfirmed"} and len(app.get("/api/sort").json()) == 3
    app.ok(f"/api/decisions/{app.get('/api/decisions').json()[0]['id']}/undo")
    assert "Hobbies" not in {i["category"] for i in app.items()}


def test_kinds_decide_what_counts(app, checking):
    app.send_file("a.csv", "Date,Description,Amount\n01/01/2026,PAYROLL,1000.00\n01/02/2026,SAFEWAY,-100.00\n01/03/2026,SAFEWAY REFUND,30.00\n"
                  "01/04/2026,VANGUARD BUY,-200.00\n01/05/2026,ONLINE TRANSFER TO 99,-50.00\n01/06/2026,NELNET STUDENT LOAN,-70.00\n", account_id=checking)
    m = app.get("/api/ledger", params={"level": "month", "start": "2000-01-01"}).json()["rows"][0]
    assert (m["in"], m["out"], m["saved"], m["total"]) == (100000, 14000, 20000, 66000)


def test_categories_show_use_and_can_change(app, checking):
    app.send_file("a.csv", CSV, account_id=checking)
    cats = {c["name"]: c for c in app.get("/api/status").json()["categories"]}
    assert len(cats) > 130 and cats["Fuel"]["used"] == 1 and cats["Flights"]["used"] == 0 and cats["Fuel"]["need"] == "variable" and cats["Pay"]["kind"] == "income"
    app.patch(f"/api/categories/{cats['Fuel']['id']}", json={"name": "Petrol", "kind": "expense", "need": "fixed"})
    assert "Petrol" in {i["category"] for i in app.items()}
    app.ok("/api/categories", {"name": "Bees", "parent": "Home", "kind": "expense", "need": "choice"})
    assert app.post("/api/categories", json={"name": "bees"}).status_code == 409


def test_layout_mask_hides_everything_personal():
    from mono.layout import mask
    assert mask("01/05 Cedarview Rent 1,200.00 Ending Balance") == "99/99 xxxxxx xxxx 9,999.99 Ending Balance"


def test_rows_past_the_last_statement_need_more_than_the_export(app, checking, pdf):
    """The export's own running balance agrees with the statement, but nothing else backs its later rows."""
    app.send_file("a.csv", "Date,Description,Amount,Balance\n12/30/2025,CITY WATER,-60.25,939.75\n01/05/2026,CEDARVIEW RENT,-1200.00,-260.25\n"
                  "01/15/2026,ACME PAYROLL,2000.00,1739.75\n01/20/2026,SAFEWAY,-90.25,1649.50\n02/02/2026,CHEVRON,-40.00,1609.50\n", account_id=checking)
    app.send_file("Statement.pdf", pdf(RUNNING), account_id=checking)
    assert [i["merchant"] for i in app.items() if not i["true"]] == ["CHEVRON"]
    assert app.get("/api/accounts").json()[0]["trust"] == "unconfirmed"


def test_next_months_statement_carries_on(app, checking, pdf):
    app.send_file("a.csv", CSV, account_id=checking)
    app.send_file("Jan.pdf", pdf(RUNNING), account_id=checking)
    app.send_file("Feb.pdf", pdf("January 28, 2026 through February 27, 2026\nBeginning Balance $1,649.50\nEnding Balance $1,609.50\n02/02 Chevron 40.00 1,609.50\n"), account_id=checking)
    assert all(i["true"] for i in app.items()) and len(app.items()) == 5
    assert app.get("/api/accounts").json()[0]["trust"] == "confirmed"


WRAPPED = """Statement period 12/28/2025 through 01/27/2026
Beginning balance $1,000.00
Ending balance $1,229.50
Deposits and other credits
01/05 Zelle payment from
      Sample Person Conf 8823            1,019.80
Withdrawals and other debits
01/06 Corner Hardware 47.30 42.10
01/09 City Water                           98.20
Checks paid
Number   Date    Amount      Number   Date    Amount
1201     01/10   300.00      1202 *   01/12   350.00
Daily ending balance
01/05   2,019.80   01/06   1,977.70   01/09   1,879.50
"""


def test_wrapped_rows_check_tables_and_numbers_in_names():
    p = read_statement([WRAPPED])
    assert [(c.merchant, c.amount) for c in p.claims] == [("Zelle payment from Sample Person Conf 8823", 101980), ("Corner Hardware 47.30", -4210),
                                                          ("City Water", -9820), ("Check 1201", -30000), ("Check 1202", -35000)]
    assert p.note == "The rows add up to the closing balance."


def test_balances_turn_a_row_listed_under_the_wrong_heading():
    p = read_statement(["Statement period 12/28/2025 to 01/27/2026\nBeginning balance $100.00\nEnding balance $580.00\nWithdrawals\n01/02 SHOP 20.00\n01/03 WINDFALL 500.00\n"])
    assert [c.amount for c in p.claims] == [-2000, 50000] and "other way" in p.note


def test_credit_and_debit_marks():
    p = read_statement(["Statement period 12/28/2025 to 01/27/2026\nBeginning balance $100.00\nEnding balance $580.00\n01/02 SHOP 20.00 DR\n01/03 WINDFALL 500.00 CR\n"])
    assert [c.amount for c in p.claims] == [-2000, 50000]


def test_gap_is_explained_and_a_correction_lasts(app, checking, pdf):
    """A row the reader can't see: found by its amount, added by hand, kept when read again, and matched to the export."""
    text = RUNNING.replace("01/20    Safeway 1448                            90.25      1,649.50", "Safeway store purchase of 20 January   90.25").replace("AMOUNT      BALANCE", "AMOUNT")
    app.send_file("a.csv", CSV, account_id=checking)
    r = app.send_file("Statement.pdf", pdf(text), account_id=checking)
    d = doc(app, r)
    assert d["check"]["off"] == -9025 and {"add", "line"} <= {c["kind"] for c in d["clues"]}
    line = next(c for c in d["clues"] if c["kind"] == "line")
    app.ok(f"/api/sources/{r['source_id']}/rows", {"from_line": line["line"], "date": "2026-01-20", "amount": -9025, "merchant": "Safeway"})
    d = doc(app, r)
    assert d["check"]["off"] == 0 and len(app.items()) == 5 and sum(i["true"] for i in app.items()) == 4
    assert app.ok(f"/api/sources/{r['source_id']}/reread")["same"] == 4
    app.delete(f"/api/sources/{r['source_id']}/rows")
    assert doc(app, r)["check"]["off"] == -9025


def test_turning_a_row_joins_it_to_the_export(app, checking, pdf):
    app.send_file("a.csv", "Date,Description,Amount\n01/03/2026,BIG WINDFALL,500.00\n01/04/2026,BIG SHOP,-500.00\n", account_id=checking)
    r = app.send_file("Statement.pdf", pdf("Statement period 12/28/2025 to 01/27/2026\nBeginning balance $100.00\nEnding balance $100.00\nWithdrawals\n01/03 BIG WINDFALL 500.00\n01/04 BIG SHOP 500.00\n"), account_id=checking)
    turns = [c for c in doc(app, r)["clues"] if c["kind"] == "turn"]
    assert len(turns) == 2 and len(app.items()) == 3             # two rows fit equally, so it asks instead of guessing
    t = next(c for c in turns if "WINDFALL" in c["merchant"])
    app.ok(f"/api/sources/{r['source_id']}/rows", {k: t[k] for k in ("line", "part", "date", "merchant", "amount")})
    assert doc(app, r)["check"]["off"] == 0 and len(app.items()) == 2 and all(i["true"] for i in app.items())


def test_screens_cannot_be_older_than_the_server(app):
    import re
    page = app.get("/")
    address = re.search(r'src="(/static/[0-9a-f]{12}/app.js)"', page.text)[1]
    assert page.headers["cache-control"] == "no-store" and app.get(address).headers["content-type"].startswith(("text/javascript", "application/javascript"))
    assert app.get("/static/x/..%2fapi.py").status_code == 404
