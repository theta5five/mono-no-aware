"""A pile of statements from two banks, added together."""
import pytest

from test_accounts_in_one_file import CHECKING, SAVINGS, make_pdf
from test_statements import doc


def month(bank, last4, m, opening, spent):
    return make_pdf([f"{bank}\nStatement period {m:02}/01/2026 through {m:02}/28/2026\nChecking account number xxxx{last4}\nBeginning balance ${opening:.2f}\nWithdrawals\n"
                     f"{m:02}/05 {bank.split()[0].upper()} SHOP {m} {spent:.2f}\nEnding balance ${opening - spent:.2f}\n"])


@pytest.fixture
def pile(app):
    files = [(f"{b}{m}.pdf", month(b, n, m, 100 - 10 * m, 10)) for b, n in (("Alpha Bank", "1111"), ("Beta Bank", "2222")) for m in (1, 2, 3)]
    r = app.post("/api/sources", files=[("files", f) for f in files])
    return r.json()


def test_each_file_says_which_account_it_needs(app, pile):
    assert [(n["label"], n["last4"]) for r in pile for n in r["needs"]] == [("Checking 1111", "1111")] * 3 + [("Checking 2222", "2222")] * 3


def test_one_choice_places_the_group(app, pile):
    a = app.ok("/api/accounts", {"name": "Everyday", "type": "checking"})["id"]
    left = app.ok("/api/sources/accounts", {"account_id": a, "documents": [{"source_id": r["source_id"]} for r in pile[:3]]})["needs"]
    assert [len(left[str(r["source_id"])]) for r in pile] == [0, 0, 0, 1, 1, 1]
    assert [s["expected"] for r in pile[:3] for s in doc(app, r)["sections"]] == [0, 0, 0]
    assert app.get("/api/accounts").json()[0]["estimate"] == 6000 and sum(i["true"] for i in app.items()) == 3


def test_placing_one_lets_the_rest_follow_by_number(app, pile):
    a = app.ok("/api/accounts", {"name": "Everyday", "type": "checking"})["id"]
    app.patch(f"/api/sources/{pile[0]['source_id']}", json={"account_id": a})
    assert [(doc(app, r)["account_id"], doc(app, r)["expected"]) for r in pile] == [(a, 0), (a, 1), (a, 1), (None, 0), (None, 0), (None, 0)]
    assert app.get("/api/accounts").json()[0]["last4"] == "1111"


def test_parts_of_several_files_can_be_placed_together(app):
    one = app.send_file("a.pdf", make_pdf([CHECKING, SAVINGS]))
    two = app.send_file("b.pdf", make_pdf([CHECKING.replace("12/28/2025 through 01/27/2026", "01/28/2026 through 02/27/2026").replace("12/30", "02/01").replace("01/05", "02/05"), SAVINGS.replace("01/09", "02/09")]))
    assert [n["key"] for n in one["needs"]] == ["s1", "s2"]
    s = app.ok("/api/accounts", {"name": "Rainy day", "type": "savings"})["id"]
    left = app.ok("/api/sources/accounts", {"account_id": s, "documents": [{"source_id": r["source_id"], "section": "s2"} for r in (one, two)]})["needs"]
    assert [[n["key"] for n in left[str(r["source_id"])]] for r in (one, two)] == [["s1"], ["s1"]]


def test_a_bad_file_does_not_stop_the_others(app):
    r = app.post("/api/sources", files=[("files", ("x.pdf", b"%PDF-1.4 no")), ("files", ("empty.csv", b"")), ("files", ("a.csv", b"Date,Description,Amount\n01/02/2026,A B,-1.00\n"))]).json()
    assert [bool(x.get("error")) for x in r] == [False, True, False] and r[0]["status"] == "unread" and r[2]["new"] == 1


def test_alike_rows_in_two_accounts_both_count(app, pile):
    """Before the accounts are known, the same amount on the same day looks like a duplicate."""
    assert "duplicate" in str(app.get("/api/review").json())
    for name, part in (("Everyday", pile[:3]), ("Other", pile[3:])):
        a = app.ok("/api/accounts", {"name": name, "type": "checking"})["id"]
        app.ok("/api/sources/accounts", {"account_id": a, "documents": [{"source_id": r["source_id"]} for r in part]})
    assert sum(i["true"] for i in app.items()) == 6
    assert "duplicate" not in str(app.get("/api/review").json())
