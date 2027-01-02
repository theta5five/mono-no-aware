"""Tables on statements, figures about accounts, documents by month, and names a category is remembered for. All invented."""
import pytest

from mono import ingest as reading
from mono.ingest.paper import read_document, read_statement
from mono.ingest.structure import in_text
from test_accounts_in_one_file import make_pdf

SAMPLE = """Example Credit Union                                  Statement Period 10/27/2026 - 11/25/2026

ACCOUNT SUMMARY
Beginning Balance                          $1,200.00
Deposits                                     $500.00
Withdrawals                                  $210.45
Ending Balance                             $1,489.55

MEMBERSHIP SAVINGS  Account ***1234
Post Date    Description                        Withdrawal      Deposit        Balance
10/27        Beginning Balance                                               1,200.00
11/02        MOBILE DEPOSIT                                      500.00     1,700.00
11/05        POS PURCHASE GROCERY STORE           60.45                     1,639.55
             ANYTOWN
11/20        ATM WITHDRAWAL                      150.00                     1,489.55
11/25        Ending Balance                                                  1,489.55

Dividend Summary For Account ***1234
Dividend Rate        APY Earned       YTD Dividends
0.10%                0.10%            $1.23

Summary of Overdraft Paid Items and Returned Item Fees for Account ***1234
                               Total for this period     Total year-to-date
Total Overdraft Fees                 $0.00                    $35.00
Total Returned Item Fees             $0.00                     $0.00

YTD Totals for All Accounts
Account Type          YTD Interest       YTD Dividends
Membership Savings        $0.00              $1.23
"""


@pytest.fixture
def pdf(monkeypatch):
    monkeypatch.setattr(reading, "pdf_text", lambda data: [data.decode().removeprefix("%PDF-")])
    return lambda text: "%PDF-" + text


def test_tables_get_a_title_a_kind_and_named_columns():
    tables = in_text([SAMPLE])[0]
    assert [(t["title"].split("  ")[0][:30], t["kind"]) for t in tables] == [
        ("ACCOUNT SUMMARY", "summary"), ("MEMBERSHIP SAVINGS Account ***", "transactions"), ("Dividend Summary For Account *", "earned"),
        ("Summary of Overdraft Paid Item", "fees"), ("YTD Totals for All Accounts", "year")]
    assert [(c["name"], c["role"]) for c in tables[1]["columns"]] == [("Post Date", "date"), ("Description", "description"), ("Withdrawal", "out"), ("Deposit", "in"), ("Balance", "balance")]
    assert 15 in tables[1]["lines"], "a wrapped line stays in its table"
    p = read_document([SAMPLE])
    assert [(c.merchant, c.amount) for c in p.claims] == [("MOBILE DEPOSIT", 50000), ("POS PURCHASE GROCERY STORE ANYTOWN", -6045), ("ATM WITHDRAWAL", -15000)]
    assert "add up" in p.note


FEES = """Statement Period 11/01/2026 - 11/30/2026
Beginning Balance                    $500.00
Ending Balance                       $405.00
Date        Details                          Paid out       Paid in
11/03       Corner Cafe                           60.00
11/10       Overdraft Item Fee                    35.00

Summary of Overdraft Paid Items and Returned Item Fees
Date        Description                      Amount
11/10       Overdraft Item Fee                35.00
"""


def test_a_list_of_fees_repeats_rows_and_is_left_out_unless_the_balances_need_it():
    p = read_document([FEES])
    assert [(c.merchant, c.amount) for c in p.claims] == [("Corner Cafe", -6000), ("Overdraft Item Fee", -3500)] and "add up" in p.note
    assert [a["text"] for a in p.applied if a["does"] == "skip"][-1] == "Overdraft Item Fee"
    alone = read_document([FEES.replace("11/10       Overdraft Item Fee                    35.00\n", "", 1)])
    assert [(c.merchant, c.amount) for c in alone.claims] == [("Corner Cafe", -6000), ("Overdraft Item Fee", -3500)]
    assert "only adds up with them" in alone.note


def test_the_table_columns_say_which_way_money_went():
    text = """Statement period 11/01/2026 to 11/30/2026
Date        Details                          Paid out       Paid in
11/02       Example Payroll                                  900.00
11/05       Grocery Store                       60.45
"""
    p = read_statement([text])
    assert [c.amount for c in p.claims] == [90000, -6045] and not any(c.extra.get("direction_guessed") for c in p.claims)


def test_print_that_looks_like_a_statement_is_never_a_receipt():
    p = read_document(["EXAMPLE BANK  Statement period 11/01/2026 to 11/30/2026\nAccount number xxxx1111\nPrevious balance $10.00\nTotal $10.00"])
    assert p.kind == "statement" and "looks like a statement" in p.note


def test_what_a_document_is_can_be_said_for_many_at_once(app, pdf, checking):
    receipt = "Corner Cafe\n11/03/2026\nLatte 5.00\nTotal 5.00"
    a, b = (app.send_file(f"r{n}.pdf", pdf(receipt + "\n" * n)) for n in (1, 2))
    kinds = lambda: {s["id"]: s["kind"] for s in app.get("/api/sources").json()}
    assert set(kinds().values()) == {"receipt"}
    r = app.ok("/api/sources/many", {"ids": [a["source_id"], b["source_id"]], "read_as": "document"})
    assert r["changed"] == 2 and set(kinds().values()) == {"document"} and not app.items()
    app.ok("/api/sources/many", {"ids": [a["source_id"]], "read_as": "auto"})
    assert kinds()[a["source_id"]] == "receipt" and len(app.items()) == 1


def statement(month, apy, end):
    return f"""Statement Period {month:02}/01/2026 - {month:02}/28/2026
Beginning Balance                $100.00
Ending Balance                   ${end:.2f}
{month:02}/05   Corner Cafe                  {100 - end:.2f}
Annual Percentage Yield Earned        {apy}%
Interest Paid Year-to-Date            $1.{month:02}
"""


def test_statements_fill_in_what_the_account_earns_over_time(app, pdf, checking):
    for month, apy in ((1, "0.10"), (2, "0.15")):
        app.send_file(f"s{month}.pdf", pdf(statement(month, apy, 90)), account_id=checking)
    d = {f["name"]: f for f in app.get(f"/api/accounts/{checking}/details").json()}
    apy = d["Annual Percentage Yield Earned"]
    assert apy["latest"]["value"] == "0.15%" and [h["value"] for h in apy["history"]] == ["0.15%", "0.10%"] and apy["changed"]
    assert d["Interest Paid Year-to-Date"]["latest"]["amount"] == 102
    doc = app.get(f"/api/sources/{app.get('/api/sources').json()[0]['id']}/document").json()
    assert {f["name"] for f in doc["sections"][0]["details"]} == {"Annual Percentage Yield Earned", "Interest Paid Year-to-Date"}


def test_months_with_a_statement_missing_ones_and_days_an_export_covers(app, pdf, checking):
    for month in (1, 2, 4):
        app.send_file(f"s{month}.pdf", pdf(statement(month, "0.10", 90)), account_id=checking)
    app.send_file("a.csv", "Date,Description,Amount\n05/02/2026,Shop,-1.00\n05/16/2026,Shop,-2.00\n", account_id=checking)
    c = next(a for a in app.get("/api/coverage").json()["accounts"] if a["id"] == checking)
    assert c["kind"] == "month" and c["statements"] == 3
    year = next(y for y in c["years"] if y["year"] == 2026)["cells"]
    assert [x["state"] for x in year[:5]] == ["statement", "statement", "missing", "statement", "missing"], "the rhythm says May's is out too"
    assert "Mar 2026" in c["missing"] and 0.4 < year[4]["share"] < 0.5 and c["exports"][0]["from"] == "2026-05-02"


def test_a_general_name_is_not_remembered_and_what_is_remembered_can_be_changed(app, checking):
    app.send_file("a.csv", "Date,Description,Amount\n01/02/2026,MOBILE DEPOSIT,100.00\n01/09/2026,MOBILE DEPOSIT,40.00\n"
                  "01/03/2026,CORNER CAFE,-5.00\n01/10/2026,CORNER CAFE,-6.00\n", account_id=checking)
    cats = [c["name"] for c in app.get("/api/status").json()["categories"]]
    first, other = cats[1], cats[2]
    by = lambda: {(i["merchant"], i["date"]): i for i in app.items()}
    i = by()
    app.ok("/api/bulk", {"ids": [i["MOBILE DEPOSIT", "2026-01-02"]["id"], i["CORNER CAFE", "2026-01-03"]["id"]], "set": {"category": first}})
    i = by()
    assert i["CORNER CAFE", "2026-01-10"]["category"] == first and i["CORNER CAFE", "2026-01-10"]["why"]["shop"]
    assert i["MOBILE DEPOSIT", "2026-01-09"]["category"] != first
    shops = {(s["key"], s["incoming"]): s for s in app.get("/api/shops").json()}
    assert shops["corner cafe", False]["state"] == "choices" and shops["corner cafe", False]["used"] == 1
    assert shops["mobile deposit", True]["state"] == "general" and shops["mobile deposit", True]["category"] is None
    assert app.put("/api/shops", json={"key": "corner cafe", "incoming": False, "category": None}).status_code == 200
    assert by()["CORNER CAFE", "2026-01-10"]["category"] != first
    app.put("/api/shops", json={"key": "mobile deposit", "incoming": True, "category": other})
    assert by()["MOBILE DEPOSIT", "2026-01-09"]["category"] == other
    app.put("/api/shops", json={"key": "corner cafe", "incoming": False, "back": True})
    assert by()["CORNER CAFE", "2026-01-10"]["category"] == first
    app.ok(f"/api/decisions/{app.get('/api/decisions').json()[0]['id']}/undo")
    assert by()["CORNER CAFE", "2026-01-10"]["category"] != first


def test_review_can_find_items_by_way_size_and_whether_you_chose_the_category(app, checking):
    app.send_file("a.csv", "Date,Description,Amount\n01/02/2026,PAY,100.00\n01/03/2026,CAFE,-5.00\n01/04/2026,RENT,-900.00\n", account_id=checking)
    names = lambda **q: sorted(i["merchant"] for i in app.items(**q))
    assert names(way="out") == ["CAFE", "RENT"] and names(low=400, high=50000) == ["CAFE", "PAY"] and names(chosen="no") == ["CAFE", "PAY", "RENT"]
    app.ok("/api/bulk", {"ids": [i["id"] for i in app.items(find="CAFE")], "set": {"category": app.get("/api/status").json()["categories"][1]["name"]}})
    assert names(chosen="yes") == ["CAFE"]


def test_the_page_shows_its_tables_and_what_was_read(app, checking):
    r = app.send_file("Statement.pdf", make_pdf([SAMPLE]), account_id=checking)
    page = app.get(f"/api/sources/{r['source_id']}/pages/1/layout").json()
    assert [t["kind"] for t in page["tables"]] == ["summary", "transactions", "earned", "fees", "year"]
    assert [c["name"] for c in page["tables"][1]["columns"]] == ["Post Date", "Description", "Withdrawal", "Deposit", "Balance"]
    rows = [m for m in page["marks"] if m["state"] == "row"]
    assert len(rows) == 3 and all(page["tables"][1]["box"][1] <= m["box"][1] <= page["tables"][1]["box"][3] for m in rows)
    assert app.get(f"/api/sources/{r['source_id']}/pages/1?large=true").status_code == 200


def test_an_upgrade_adds_only_the_new_reading_rule_and_keeps_renamed_ones(tmp_path):
    from mono import db
    conn = db.connect(tmp_path / "m.db")
    db.migrate(conn)
    conn.executescript("DELETE FROM reading_rule WHERE name LIKE 'Rows in summaries%'; UPDATE reading_rule SET position=position-1; DROP TABLE album_snap; DROP TABLE album; DROP TABLE snap; DROP TABLE shot; DROP TABLE shot_dir; DROP TABLE shot_folder; DROP TABLE camera; DROP TABLE item_place; DROP TABLE shop_place; DROP TABLE snooze; DROP TABLE shared_item; DROP TABLE future; ALTER TABLE account DROP COLUMN pile; DROP TABLE receipt_choice; DROP TABLE step_answer; DROP TABLE earning; DROP TABLE tax_rate; DROP TABLE price_index; DROP TABLE retirement; DROP TABLE batch_use; DROP TABLE batch; DROP TABLE project_item; DROP TABLE project; DROP TABLE fill; ALTER TABLE asset DROP COLUMN takes; ALTER TABLE asset DROP COLUMN since; ALTER TABLE account DROP COLUMN moved_to; ALTER TABLE account DROP COLUMN family; ALTER TABLE account DROP COLUMN asset_id; ALTER TABLE account DROP COLUMN earlier; DROP TABLE detail; DROP TABLE shop_choice; DROP TABLE region; DROP TABLE holding; DROP TABLE trade; DROP TABLE tracker_name; DROP TABLE coin_choice; DROP TABLE transfer_rule; DROP TABLE past_name; DROP TABLE past; DROP TABLE history; DROP TABLE item_activity; DROP TABLE pay_plan; DROP TABLE stretch; DROP TABLE day_off; DROP TABLE usual; DROP TABLE spot; DROP TABLE activity; DROP TABLE fix; DROP TABLE phone; DROP TABLE regular_answer; DROP TABLE regular; DROP TABLE employer; ALTER TABLE expectation DROP COLUMN days; ALTER TABLE expectation DROP COLUMN shift; ALTER TABLE question DROP COLUMN rule_id; ALTER TABLE category DROP COLUMN access; ALTER TABLE account DROP COLUMN closed_on; "
                       "ALTER TABLE source DROP COLUMN read_as; ALTER TABLE source DROP COLUMN not_as; ALTER TABLE analysis DROP COLUMN judged; UPDATE reading_rule SET name='My opening lines' WHERE position=1; PRAGMA user_version=11;")
    before = conn.execute("SELECT COUNT(*) FROM reading_rule").fetchone()[0]
    db.migrate(conn, backups=tmp_path / "b")
    names = [r[0] for r in conn.execute("SELECT name FROM reading_rule ORDER BY position")]
    assert names[:2] == ["Rows in summaries, fee lists and year-to-date tables", "My opening lines"] and len(names) == before + 1
    assert list((tmp_path / "b").iterdir())


def test_statements_that_should_be_out_by_now_wait_in_review(app, pdf, checking):
    for month in (1, 2, 4):
        app.send_file(f"s{month}.pdf", pdf(statement(month, "0.10", 90)), account_id=checking)
    papers = app.get("/api/reminders").json()["papers"]["now"]
    due, gap = next(x for x in papers if x["kind"] == "due"), next(x for x in papers if x["kind"] == "gaps")
    assert due["account_ids"] == [checking] and due["count"] >= 1 and (gap["count"], "Mar 2026" in gap["says"]) == (1, True)
    app.ok("/api/reminders/later", {"key": due["key"], "days": None})
    d = app.get("/api/reminders").json()
    assert [x["kind"] for x in d["papers"]["now"]] == ["gaps"] and [x["key"] for x in d["papers"]["quiet"]] == [due["key"]]
    assert not [x for x in d["now"] if x["kind"] == "papers"], "one list, not two"
    app.put(f"/api/accounts/{checking}/closed", json={"on": "2026-04-28"}).raise_for_status()
    d = app.get("/api/reminders").json()["papers"]
    assert not [x for x in d["now"] + d["quiet"] if x["kind"] == "due"], "a closed account sends no more"


@pytest.mark.parametrize("closings, today, expected", [
    (["2026-10-31", "2026-11-30"], "2026-12-30", []),
    (["2026-10-31", "2026-11-30"], "2026-12-31", ["2026-12-31"]),
    (["2026-09-30", "2026-10-30", "2026-11-30"], "2027-01-31", ["2026-12-31", "2027-01-31"]),      # the last working day is the end of the month too
    (["2026-09-07", "2026-10-05", "2026-11-05", "2026-12-06"], "2027-01-06", []),                 # it was the 7th once, so not late yet
    (["2026-09-07", "2026-10-05", "2026-11-05", "2026-12-06"], "2027-01-07", ["2027-01-06"]),
    (["2026-12-31"], "2027-02-28", ["2027-01-31", "2027-02-28"]),
    (["2026-11-02", "2026-12-01"], "2027-01-02", ["2027-01-01"])])
def test_when_the_next_statement_should_be_out(closings, today, expected):
    from datetime import date

    from mono.coverage import _next
    assert [d.isoformat() for d in _next([date.fromisoformat(c) for c in closings], "month", date.fromisoformat(today))] == expected
    assert _next([date(2026, 9, 30)], "quarter", date(2026, 12, 31)) == [date(2026, 12, 31)] and _next([date(2025, 12, 31)], "year", date(2026, 12, 30)) == []


def test_a_card_that_owes_nothing_and_is_not_used_gets_no_statement(app, settings):
    from datetime import date

    from mono import coverage, db
    card, bank = (app.ok("/api/accounts", {"name": n, "type": t})["id"] for n, t in (("Card", "credit"), ("Bank", "checking")))
    def send(month, opens, closes, row):
        app.send_file(f"c{month}.pdf", make_pdf([f"Minimum Payment Due $0.00\nCredit Limit $5,000.00\nStatement Period {month:02}/01/2026 - {month:02}/28/2026\nPrevious Balance ${opens}\nNew Balance ${closes}\n{row}\n"]), account_id=card)
    send(1, "10.00", "0.00", "01/05 PAYMENT THANK YOU -10.00")
    send(4, "0.00", "20.00", "04/05 Corner Cafe 20.00")
    send(6, "20.00", "0.00", "06/05 PAYMENT THANK YOU -20.00")
    conn = db.connect(settings.db_path)
    look = lambda: next(a for a in coverage.coverage(conn, {}, date(2026, 8, 31))["accounts"] if a["id"] == card)
    a = look()
    assert ([q["label"] for q in a["quiet"]], a["gaps"], a["due"]) == (["Feb 2026", "Mar 2026", "Jul 2026", "Aug 2026"], ["May 2026"], []), "in May something was owed"
    assert "starts at 0.00" in a["quiet"][0]["why"]
    # A payment from the bank to the card, in a name that paid it before, says it was used after all
    add = lambda account, day, amount: conn.execute("INSERT INTO item (date, amount, merchant, account_id, status, currency, category, created_at) VALUES (?,?,?,?,'confirmed','USD','Uncategorised','2026-01-01')", (day, amount, "CARDCO AUTOPAY", account)).lastrowid
    for day in ("2025-06-02", "2025-07-02", "2025-08-02"):
        x, y = add(bank, day, -500), add(card, day, 500)
        conn.execute("UPDATE item SET pair_id=? WHERE id=?", (y, x)), conn.execute("UPDATE item SET pair_id=? WHERE id=?", (x, y))
    assert [q["label"] for q in look()["quiet"]][-1] == "Aug 2026"
    add(bank, "2026-07-12", -700)
    conn.commit()
    a = look()
    assert ([q["label"] for q in a["quiet"]], [x["label"] for x in a["due"]]) == (["Feb 2026", "Mar 2026"], ["Jul 2026", "Aug 2026"])
