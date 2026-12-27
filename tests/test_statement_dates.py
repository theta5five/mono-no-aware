"""Which days a statement covers, when the years or the range aren't spelled out."""
import pytest

from mono.ingest import paper
from test_accounts_in_one_file import make_pdf
from test_statements import doc

HEAD = "MY BANK\nNovember 25, 2026\nYour last statement was 9/28/2026\nBeginning balance on 10/27 $1,000.00\nEnding balance on 11/25 $900.00\nWithdrawals\n"
ROWS = "10/28 CORNER SHOP 40.00\n11/10 BAKERY 60.00\n"
CSV = b"Date,Description,Amount\n09/29/2026,OLD SHOP,-5.00\n10/16/2026,OTHER SHOP,-7.00\n10/28/2026,CORNER SHOP,-40.00\n11/10/2026,BAKERY,-60.00\n12/02/2026,LATER SHOP,-8.00\n"


def ends(text, name="s.pdf"):
    return [b["as_of"] for b in paper.read_statement([text], name=name).balances]


@pytest.mark.parametrize("opening, closing, around, expected", [
    ("on 10/27", "on 11/25", "November 25, 2026", ["2026-10-26", "2026-11-25"]),
    ("on 10/27", "on 11/25", "Next statement 12/28/2026", ["2026-10-26", "2026-11-25"]),
    ("on 10/27", "on 11/25", "Last statement 9/28/2026", ["2026-10-26", "2026-11-25"]),
    ("on 12/28", "on 01/27", "Printed 02/01/2026. Member since 01/20/2011", ["2025-12-27", "2026-01-27"]),
    ("as of October 27, 2026", "as of November 25, 2026", "", ["2026-10-26", "2026-11-25"]),
    ("", "", "10/27/2026 - 11/25/2026", ["2026-10-26", "2026-11-25"])])
def test_the_dates_on_the_balances_decide(opening, closing, around, expected):
    a, b = ("12/30", "01/05") if "12/" in opening else ("10/28", "11/10")
    assert ends(f"MY BANK\n{around}\nBeginning balance {opening} $1,000.00\nEnding balance {closing} $900.00\nWithdrawals\n{a} SHOP A 40.00\n{b} SHOP B 60.00\n") == expected


def test_a_dated_line_that_is_no_transaction_is_left_out_only_when_the_balances_say_so():
    read = paper.read_statement([HEAD + "09/28 REMINDER ABOUT FEES 12.00\n" + ROWS])
    assert len(read.claims) == 2 and "left out" in read.note
    read = paper.read_statement([HEAD + "10/25 BOUGHT EARLIER 12.00\n" + ROWS.replace("60.00", "48.00")])
    assert len(read.claims) == 3 and read.claims[0].date == "2026-10-25" and read.claims[0].extra["posted"] == "2026-10-27"
    read = paper.read_statement([HEAD + "09/28 UNCLEAR 12.00\n" + ROWS.replace("60.00", "61.00")])
    assert len(read.claims) == 3 and "miss the closing balance" in read.note


def test_a_purchase_from_before_the_first_day_still_adds_up(app):
    a = app.ok("/api/accounts", {"name": "Everyday", "type": "checking"})["id"]
    r = app.send_file("s.pdf", make_pdf([HEAD + "10/25 BOUGHT EARLIER 12.00\n" + ROWS.replace("60.00", "48.00")]), account_id=a)
    part = doc(app, r)["sections"][0]
    assert part["check"]["off"] == 0 and all(i["true"] for i in app.items())


@pytest.mark.parametrize("wrong", [("2026-09-28", "2026-11-25"), ("2025-10-27", "2026-09-28")])
def test_reading_again_repairs_wrong_dates(app, monkeypatch, wrong):
    a = app.ok("/api/accounts", {"name": "Everyday", "type": "checking"})["id"]
    app.send_file("all.csv", CSV, account_id=a)
    with monkeypatch.context() as m:
        m.setattr(paper, "_period", lambda *x: wrong)
        r = app.send_file("s.pdf", make_pdf([HEAD + ROWS]), account_id=a)
    assert {"OLD SHOP", "OTHER SHOP"} & {i["merchant"] for i in doc(app, r)["sections"][0]["elsewhere"]} or wrong[0] < "2026"
    app.ok(f"/api/sources/{r['source_id']}/reread", {})
    part = doc(app, r)["sections"][0]
    assert part["elsewhere"] == [] and part["check"]["off"] == 0
    assert len(app.items()) == 5 and sorted(i["merchant"] for i in app.items() if i["true"]) == ["BAKERY", "CORNER SHOP"]


def test_a_row_whose_year_is_corrected_proves_the_payment_of_that_year(app, monkeypatch):
    """The same payment stands in both years, so the wrong one had taken the statement as its proof."""
    a = app.ok("/api/accounts", {"name": "Everyday", "type": "checking"})["id"]
    app.send_file("all.csv", CSV + b"10/28/2025,CORNER SHOP,-40.00\n11/10/2025,BAKERY,-60.00\n", account_id=a)
    with monkeypatch.context() as m:
        m.setattr(paper, "_period", lambda *x: ("2025-10-27", "2025-11-25"))
        r = app.send_file("s.pdf", make_pdf([HEAD + ROWS]), account_id=a)
    proof = lambda: {i["date"]: len(app.get(f"/api/items/{i['id']}").json()["evidence"]) for i in app.items() if i["merchant"] in ("BAKERY", "CORNER SHOP")}
    assert proof() == {"2025-10-28": 2, "2025-11-10": 2, "2026-10-28": 1, "2026-11-10": 1}
    app.ok(f"/api/sources/{r['source_id']}/reread")
    assert proof() == {"2025-10-28": 1, "2025-11-10": 1, "2026-10-28": 2, "2026-11-10": 2}
