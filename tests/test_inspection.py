"""What a document is taken for, what proves it, and the boxes a user draws on its pages. All invented."""
import pytest

from mono.ingest.paper import prove, read_document
from mono.ingest.structure import in_text
from test_accounts_in_one_file import make_pdf
from test_layout import SAMPLE

STUB = """ACME CORP                           Earnings Statement
Employee: Sample Person      Pay Period: 11/01/2026 - 11/15/2026
Pay Date: 11/20/2026

Earnings          Rate      Hours     This Period    Year to Date
Regular          25.00      80.00        2,000.00       44,000.00
Overtime         37.50       4.00          150.00          900.00
Gross Pay                                2,150.00       44,900.00

Deductions                            This Period    Year to Date
Federal Income Tax                         215.00        4,490.00
Social Security                            133.30        2,783.80
Medicare                                    31.18          651.05
401(k)                                     107.50        2,245.00
Total Deductions                           486.98       10,169.85

Net Pay                                 $1,663.02
"""
# Headings that say nothing: only the figures tell which column is which.
VAGUE = """EXAMPLE BANK
Statement period 11/01/2026 to 11/30/2026
Beginning balance     $1,000.00
Ending balance        $1,289.75

Date        Details                    Column A      Column B      Column C
11/02       Corner Cafe                   60.25                      939.75
11/05       Acme Payroll                               400.00      1,339.75
11/09       City Water                    30.00                    1,309.75
11/12       Parking                       20.00                    1,289.75
"""
RECEIPT = """CORNER STORE
11/03/2026
Bread               4.00
Milk                3.50
Subtotal            7.50
Total               7.50
VISA
"""
FULL = lambda *roles, x=(.05, .15, .42, .56, .70, .84): [{"x0": a, "x1": b, "role": r} for a, b, r in zip(x, x[1:], roles)]


def roles(table):
    return [c["role"] for c in table["columns"]]


def send(app, text, name="d.pdf", **form):
    return app.send_file(name, make_pdf(text if isinstance(text, list) else [text]), **form)["source_id"]


def page(app, i, n=1):
    return app.get(f"/api/sources/{i}/pages/{n}/layout").json()


def judged(app, i):
    return app.get(f"/api/sources/{i}/document").json()["judged"]


def share(p, table):
    b = table["box"]
    return [b[0] / p["width"] - .003, b[1] / p["height"] - .002, b[2] / p["width"] + .003, b[3] / p["height"] + .002]


def columns(p, table, **said):
    """The table's columns as the page would send them, with roles only where the user chose one."""
    return [{"x0": max(0, c["x0"] / p["width"] - .002), "x1": min(1, c["x1"] / p["width"] + .002), "role": said.get(c["name"].replace(" ", "_"))} for c in table["columns"]]


# Columns, from how their figures behave

def test_figures_say_what_columns_are_when_headings_do_not():
    t = next(t for t in in_text([VAGUE])[0] if t["kind"] == "transactions")
    assert roles(t) == ["date", "description", "out", "in", "balance"]
    assert "plus or minus the row’s amount" in t["columns"][4]["why"] and "goes down" in t["columns"][2]["why"]
    assert t["checks"][0]["ok"] and [c.amount for c in read_document([VAGUE]).claims] == [-6025, 40000, -3000, -2000]


def test_a_balance_that_does_not_follow_names_the_row():
    t = next(t for t in in_text([VAGUE.replace("1,309.75", "1,308.75") + "11/15       Cafe                      10.00                    1,279.75\n11/16       Cafe                      10.00                    1,269.75\n"])[0] if t["kind"] == "transactions")
    bad = next(c for c in t["checks"] if c["ok"] is False)
    assert "in only" in bad["says"] and {r["cells"][1] for r in t["rows"] if r["n"] in bad["lines"]} >= {"City Water"}


def test_newest_first_and_a_balance_printed_once_a_day():
    text = "Activity\n" + "".join(f"{d}   {n:<20}{a:>10}{b:>14}\n" for d, n, a, b in (
        ("11/12", "Parking", "20.00", "1,289.75"), ("11/09", "City Water", "30.00", "1,309.75"), ("11/05", "Payroll", "400.00", "1,339.75"), ("11/02", "Cafe", "60.25", "939.75")))
    assert roles(in_text([text])[0][0])[-1] == "balance"
    text = "Activity\n" + "".join(f"{d}   {n:<20}{a:>10}{b:>14}\n" for d, n, a, b in (
        ("11/02", "Cafe", "60.25", "939.75"), ("11/05", "Payroll", "400.00", ""), ("11/05", "City Water", "30.00", "1,309.75"), ("11/12", "Parking", "20.00", "1,289.75")))
    assert roles(in_text([text])[0][0])[-1] == "balance"


def test_quantity_times_price_is_found_without_headings_that_say_so():
    t = in_text(["Order summary\nName              Num      Cost        Sum\nNail boxes        2        4.00        8.00\nBoards            3       10.00       30.00\n"])[0][0]
    assert roles(t)[1:] == ["quantity", "unit", "amount"]


# What it is

def test_a_paystub_is_recognised_proven_and_counts_nothing(app, checking):
    i = send(app, STUB)
    j = judged(app, i)
    assert j["kind"] == "paystub" and j["by"] == "app" and j["proven"] and "it states net pay" in j["why"] and not app.items()
    assert any("No deposit of 1,663.02" in c["says"] and c["ok"] is None for c in j["checks"])
    app.send_file("a.csv", "Date,Description,Amount\n11/20/2026,ACME CORP DIR DEP,1663.02\n", account_id=checking)
    assert any("exactly the net pay" in c["says"] and c["ok"] for c in judged(app, i)["checks"])
    names = {f["name"]: f["amount"] for f in app.get(f"/api/sources/{i}/document").json()["sections"][0]["details"]}
    assert names["Gross Pay"] == 215000 and names["401(k)"] == 10750 and names["Medicare, year to date"] == 65105


def test_a_paystub_that_does_not_add_up_says_so():
    p = read_document([STUB.replace("133.30", "183.30").replace("486.98", "536.98")])
    assert p.kind == "paystub" and [c["ok"] for c in prove(p)] == [False]


def test_kinds_come_with_reasons_and_alternatives(app):
    j = judged(app, send(app, RECEIPT))
    assert j["kind"] == "receipt" and j["proven"] and "it has a subtotal" in j["why"]
    assert read_document(["NORTHWIND\nInvoice #12\nBill to: Sample\nAmount due  $60.00\nDue date 12/03/2026"]).kind == "bill"
    assert read_document(["Form W-2 Wage and Tax Statement 2025"]).kind == "tax"


def test_saying_a_guess_is_wrong_tries_the_next_and_can_be_undone(app):
    i = send(app, RECEIPT)
    assert len(app.items()) == 1
    app.ok(f"/api/sources/{i}/wrong")
    j = judged(app, i)
    assert j["kind"] != "receipt" and j["ruled_out"] == ["receipt"] and not app.items()
    app.ok(f"/api/decisions/{app.get('/api/decisions').json()[0]['id']}/undo")
    assert judged(app, i)["kind"] == "receipt" and len(app.items()) == 1


def test_choosing_a_kind_can_be_tried_first_and_undone(app):
    i = send(app, STUB)
    tried = app.ok(f"/api/sources/{i}/try", {"read_as": "document"})
    assert tried["kind"] == "document" and judged(app, i)["kind"] == "paystub", "trying keeps nothing"
    app.ok("/api/sources/many", {"ids": [i], "read_as": "document"})
    assert judged(app, i)["kind"] == "document" and judged(app, i)["by"] == "you"
    app.ok(f"/api/decisions/{app.get('/api/decisions').json()[0]['id']}/undo")
    assert judged(app, i)["kind"] == "paystub"


# Boxes

def test_the_page_says_what_was_pulled_from_each_table(app, checking):
    i = send(app, SAMPLE, account_id=checking)
    p = page(app, i)
    t = p["tables"][1]
    assert t["by"] == "app" and t["rows"][1]["cells"] == ["11/02", "MOBILE DEPOSIT", "", "500.00", "1,700.00"] and t["rows"][0]["state"] == "opening"
    b = share(p, t)
    r = app.get(f"/api/sources/{i}/pages/1/part", params=dict(zip(("x0", "y0", "x1", "y1"), b)))
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"


def test_one_corrected_column_changes_the_reading_and_the_other_guesses(app, checking):
    # The bank swapped its headings: what it calls Deposit is money out.
    text = SAMPLE.replace("Withdrawal      Deposit        Balance", "Extra one       Extra two      Extra 3")
    i = send(app, text, account_id=checking)
    p = page(app, i)
    t = next(t for t in p["tables"] if t["kind"] == "transactions")
    body = {"page": 1, "box": share(p, t), "columns": columns(p, t, Extra_one="in")}
    tried = app.ok(f"/api/sources/{i}/boxes/try", body)
    one = next(c for c in tried["columns"] if c["name"] == "Extra one")
    assert one["role"] == "in" and one["by"] == "you" and tried["columns"][-1]["role"] == "balance"
    assert any(c["ok"] is False and "look like money out" in c["says"] for c in tried["checks"]), "the figures object"
    whole = app.ok(f"/api/sources/{i}/try", {"box": body})
    assert whole["proven"] is False and judged(app, i)["proven"], "nothing kept yet"
    app.ok(f"/api/sources/{i}/boxes", body)
    assert not judged(app, i)["proven"] and sorted(x["amount"] for x in app.items()) == [6045, 15000, 50000]
    app.ok(f"/api/decisions/{app.get('/api/decisions').json()[0]['id']}/undo")
    assert judged(app, i)["proven"] and sorted(x["amount"] for x in app.items()) == [-15000, -6045, 50000]


def test_a_table_the_app_missed_can_be_drawn(app, checking):
    text = """EXAMPLE BANK
Statement period 11/01/2026 to 11/30/2026
Beginning balance     $1,000.00
Ending balance        $1,309.75

on          what                       took          gave          left
 2 Nov      Corner Cafe                60.25                       939.75
 5 Nov      Acme Payroll                             400.00      1,339.75



 9 Nov      City Water                 30.00                     1,309.75
"""
    i = send(app, text, account_id=checking)
    assert not app.items() and judged(app, i)["kind"] == "statement"
    body = {"page": 1, "box": [.05, .125, .75, .25], "kind": "transactions"}
    tried = app.ok(f"/api/sources/{i}/boxes/try", body)
    assert [r["cells"][1] for r in tried["rows"]] == ["Corner Cafe", "Acme Payroll", "City Water"], tried
    app.ok(f"/api/sources/{i}/boxes", body)
    assert sorted((x["date"], x["amount"]) for x in app.items()) == [("2026-11-02", -6025), ("2026-11-05", 40000), ("2026-11-09", -3000)]
    assert judged(app, i)["proven"]


def test_columns_are_read_where_they_are_drawn(app, checking):
    i = send(app, VAGUE, account_id=checking)
    p = page(app, i)
    t = next(t for t in p["tables"] if t["kind"] == "transactions")
    cols = columns(p, t)
    del cols[1]                                             # no column over the names
    tried = app.ok(f"/api/sources/{i}/boxes/try", {"page": 1, "box": share(p, t), "columns": cols})
    assert len(tried["rows"][0]["cells"]) == 4 and "Corner" not in " ".join(tried["rows"][0]["cells"])


def test_leaving_a_table_out_and_going_back(app, checking):
    i = send(app, SAMPLE, account_id=checking)
    p = page(app, i)
    r = app.ok(f"/api/sources/{i}/boxes", {"page": 1, "box": share(p, p["tables"][1]), "kind": "ignore"})
    assert not app.items() and page(app, i)["tables"][1]["kind"] == "ignore"
    assert app.delete(f"/api/sources/{i}/boxes/{r['id']}").status_code == 200
    assert len(app.items()) == 3 and page(app, i)["tables"][1]["by"] == "app"


def test_what_is_said_on_one_page_holds_for_the_same_table_on_the_next(app, checking):
    head = "Date        Details                    Column A      Column B\n"
    one = "EXAMPLE BANK\nStatement period 11/01/2026 to 11/30/2026\nBeginning balance     $1,000.00\nEnding balance        $1,320.00\n\n" + head + \
        "11/02       Corner Cafe                   60.00\n11/05       Acme Payroll                               400.00\n"
    two = head + "11/09       City Water                    30.00\n11/12       Refund                                      10.00\n"
    i = send(app, [one, two], account_id=checking)
    p = page(app, i)
    t = next(t for t in p["tables"] if t["kind"] == "transactions")
    app.ok(f"/api/sources/{i}/boxes", {"page": 1, "box": share(p, t), "columns": columns(p, t, Column_A="out", Column_B="in")})
    other = next(t for t in page(app, i, 2)["tables"] if t["kind"] == "transactions")
    assert other["by"] == "same" and roles(other)[-2:] == ["out", "in"] and "page 1" in other["columns"][-1]["why"]
    assert sorted(x["amount"] for x in app.items()) == [-6000, -3000, 1000, 40000] and judged(app, i)["proven"]


def test_confirmed_items_and_corrections_survive_a_drawn_box(app, checking):
    i = send(app, SAMPLE, account_id=checking)
    cafe = next(x for x in app.items() if "GROCERY" in x["merchant"])
    app.ok("/api/confirm", {"ids": [cafe["id"]]})
    p = page(app, i)
    app.ok(f"/api/sources/{i}/boxes", {"page": 1, "box": share(p, p["tables"][1]), "kind": "transactions"})
    after = {x["id"]: x for x in app.items()}
    assert len(after) == 3 and after[cafe["id"]]["status"] == "confirmed" and after[cafe["id"]]["amount"] == cafe["amount"]


def test_boxes_that_make_no_sense_are_refused(app, checking):
    i = send(app, SAMPLE, account_id=checking)
    post = lambda **b: app.post(f"/api/sources/{i}/boxes", json={"page": 1, "box": [.1, .1, .5, .5], **b}).status_code
    assert post(box=[.1, .1, .1, .1]) == 409 and post(kind="nonsense") == 409 and post(page=9) == 422 and post(box=[0, 0, 2, 2]) == 422 and post(id=99) == 404
    assert post(columns=[{"x0": .1, "x1": .4, "role": None}, {"x0": .15, "x1": .4, "role": None}]) == 409
    assert app.post(f"/api/sources/{i}/try", json={"read_as": "poem"}).status_code == 422


def test_a_document_with_boxes_can_be_removed(app, checking):
    i = send(app, SAMPLE, account_id=checking)
    app.ok(f"/api/sources/{i}/boxes", {"page": 1, "box": [.05, .5, .5, .6], "kind": "ignore"})
    assert app.delete(f"/api/sources/{i}").status_code == 200


def test_the_printed_row_of_a_pdf_receipt_can_be_shown(app):
    i = send(app, RECEIPT)
    assert app.get(f"/api/sources/{i}/crop?line=6").status_code == 200


def test_a_card_statement_goes_up_when_money_goes_out():
    text = "Statement period 11/01/2026 to 11/30/2026\nPrevious balance $100.00\nNew balance $135.00\nMinimum payment $25.00\n\n" \
           "Date        Details                     Charged       Credited       Left to pay\n" \
           "11/02       Corner Cafe                   60.00                        160.00\n11/05       Thank you                                    50.00       110.00\n11/09       Shop                          25.00                        135.00\n"
    t = next(t for t in in_text([text])[0] if t["kind"] == "transactions")
    assert roles(t)[2:] == ["out", "in", "balance"]
    p = read_document([text], account_type="credit")
    assert [c.amount for c in p.claims][0::2] == [-6000, -2500]


def test_a_row_without_its_amount_does_not_run_into_the_next(app, checking):
    i = send(app, VAGUE, account_id=checking)
    p = page(app, i)
    t = next(t for t in p["tables"] if t["kind"] == "transactions")
    app.ok(f"/api/sources/{i}/boxes", {"page": 1, "box": share(p, t), "columns": columns(p, t, Column_B="ignore")})
    assert sorted((x["merchant"], x["amount"]) for x in app.items()) == [("City Water", -3000), ("Corner Cafe", -6025), ("Parking", -2000)]
    assert judged(app, i)["proven"] is False


# A bank that prints the description last, a heading over two lines, and no first day

def last(rows, opening, closing, ends="11/30/2026", days=30, down=0, names=("Withdrawal", "Deposit", "Balance", "Description"), cycle=True):
    top = f"""SAMPLE CREDIT UNION
STATEMENT DATE: {ends}
""" + "\n" * down + f"""
     0000 SHARE                          MEMBERSHIP SAVINGS
          Beginning Balance   +    Deposits & Other Credits     -   Withdrawals & Other Debits    =     Ending Balance
                     {opening}                         0.00                            0.00               {closing}
   Post
   Date      Eff Date    {names[0]:<11}       {names[1]:<8}       {names[2]} _ {names[3]}
                                                        {opening:>8}   Beginning Balance
"""
    body = "".join(f"   {d:<6}               {o:>10}     {i:>10}     {b:>10}   {n}\n" for d, o, i, b, n in rows)
    return top + body + f"                                                        {closing:>8}   Ending Balance\n" + (f"\n\n     Days In Cycle:                  {days}\n" if cycle else "")


NOV = last([("Nov 20", "", "50.00", "612.77", "External Deposit XK47 - DDA TO DDA"), ("Nov 30", "", "0.01", "612.78", "Credit Interest")], "562.77", "612.78")


def test_the_description_may_come_last(app, checking):
    i = send(app, NOV, account_id=checking)
    assert sorted((x["date"], x["amount"]) for x in app.items()) == [("2026-11-20", 5000), ("2026-11-30", 1)]
    t = next(t for t in page(app, i)["tables"] if t["kind"] == "transactions")
    assert [(c["name"], c["role"]) for c in t["columns"]] == [("Post Date", "date"), ("Eff Date", "date"), ("Withdrawal", "out"), ("Deposit", "in"), ("Balance", "balance"), ("Description", "description")]
    d = app.get(f"/api/sources/{i}/document").json()
    assert d["judged"]["proven"] and d["sections"][0]["check"]["off"] == 0 and d["sections"][0]["check"]["from"] == "2026-10-31"


def test_an_opening_date_nobody_printed_moves_with_the_first_row(app, checking):
    # Only the last row can be read at first, so the period looks a day long. The row the user adds is before that.
    text = """EXAMPLE BANK
Statement date 11/30/2026
Beginning balance     $562.77
Ending balance        $612.78

11/30      Credit Interest           0.01
on the twentieth, a deposit came in of 50.00
"""
    i = send(app, text, account_id=checking)
    app.ok(f"/api/sources/{i}/rows", {"line": None, "part": 0, "date": "2026-11-20", "merchant": "Deposit", "amount": 5000})
    c = app.get(f"/api/sources/{i}/document").json()["sections"][0]["check"]
    assert c["from"] == "2026-11-19" and c["off"] in (0, 2), c
    assert c["rows"] in (5001, 4999), "both rows count"


def test_keeping_the_same_box_twice_leaves_one(app, checking):
    i = send(app, SAMPLE, account_id=checking)
    p = page(app, i)
    t = next(t for t in p["tables"] if t["kind"] == "transactions")
    body = {"page": 1, "box": share(p, t), "columns": columns(p, t)}
    before = sorted(x["amount"] for x in app.items())
    ids = {app.ok(f"/api/sources/{i}/boxes", body)["id"] for _ in range(3)}
    now = page(app, i)["tables"]
    assert len(ids) == 1 and sum(t["by"] == "you" for t in now) == 1 and app.get(f"/api/sources/{i}/document").json()["boxes"] == 1
    assert sorted(x["amount"] for x in app.items()) == before
    says = [c["says"] for c in judged(app, i)["checks"]]
    assert len(says) == len(set(says))


def test_copies_kept_by_an_earlier_version_count_once_and_go_together(app, checking, settings):
    from mono.db import connect
    i = send(app, SAMPLE, account_id=checking)
    p = page(app, i)
    t = next(t for t in p["tables"] if t["kind"] == "transactions")
    app.ok(f"/api/sources/{i}/boxes", {"page": 1, "box": share(p, t), "columns": columns(p, t)})
    conn = connect(settings.db_path)
    for _ in range(2):
        conn.execute("INSERT INTO region (source_id,page,box,kind,columns,at) SELECT source_id,page,box,kind,columns,at FROM region LIMIT 1")
    conn.commit()
    mine = [t for t in page(app, i)["tables"] if t["by"] == "you"]
    assert len(mine) == 1
    assert app.delete(f"/api/sources/{i}/boxes/{mine[0]['id']}").status_code == 200
    assert not [t for t in page(app, i)["tables"] if t["by"] == "you"]


def test_nothing_is_found_through_a_box(app, checking):
    i = send(app, SAMPLE, account_id=checking)
    p = page(app, i)
    t = next(t for t in p["tables"] if t["kind"] == "transactions")
    b = share(p, t)
    middle = (b[1] + b[3]) / 2                              # over the middle rows only, and not as wide as the table
    app.ok(f"/api/sources/{i}/boxes", {"page": 1, "box": [b[0] + .1, middle - .015, b[2] - .1, middle + .015]})
    from mono.regions import shared
    every = page(app, i)["tables"]
    mine = next(t for t in every if t["by"] == "you")
    assert all(shared(mine["box"], t["box"]) <= .1 for t in every if t is not mine)


# The statements before and after

def test_neighbouring_statements_confirm_the_balances(app, checking):
    a = send(app, NOV, "nov.pdf", account_id=checking)
    side = lambda i: app.get(f"/api/sources/{i}/document").json()["sections"][0]["beside"]
    assert side(a) == {"before": None, "after": None}
    b = send(app, last([("Dec 10", "", "10.00", "622.78", "Transfer"), ("Dec 31", "", "0.02", "622.80", "Credit Interest")], "612.78", "622.80", "12/31/2026", 31), "dec.pdf", account_id=checking)
    assert side(a)["after"]["agrees"] and side(a)["after"]["source_id"] == b and side(b)["before"]["agrees"] and side(b)["after"] is None
    assert any("what nov.pdf closed with" in c["says"] and c["ok"] for c in judged(app, b)["checks"])


def test_neighbours_that_disagree_or_do_not_meet_say_so(app, checking):
    a = send(app, NOV, "nov.pdf", account_id=checking)
    b = send(app, last([("Dec 10", "", "10.00", "632.78", "Transfer"), ("Dec 31", "", "0.02", "632.80", "Credit Interest")], "622.78", "632.80", "12/31/2026", 31), "dec.pdf", account_id=checking)
    c = send(app, last([("Feb 10", "", "10.00", "642.80", "Transfer"), ("Feb 28", "", "0.02", "642.82", "Credit Interest")], "632.80", "642.82", "02/28/2027", 28), "feb.pdf", account_id=checking)
    side = lambda i: app.get(f"/api/sources/{i}/document").json()["sections"][0]["beside"]
    assert side(b)["before"]["agrees"] is False and side(b)["before"]["amount"] == 61278 and judged(app, b)["proven"] is False
    assert side(c)["before"]["source_id"] == b and side(c)["before"]["agrees"] is None and side(c)["before"]["days"] > 20, "January is missing"
    assert judged(app, a)["proven"] is False


# The same bank, laid out the same way

# Headings that say nothing and the words last: a statement with one row can't be worked out alone.

def odd(rows, opening, closing, ends, down=0, left=0, head="Date"):
    return f"SAMPLE CREDIT UNION\nSTATEMENT DATE: {ends}\nBeginning balance   ${opening}\nEnding balance   ${closing}\n" + "\n" * down + (
        "\n" + " " * left + f"{head:<10}{'Fub':>12}{'Nim':>12}{'Wex':>12}    Zot\n") + "".join(" " * left + f"{d:<10}{a:>12}{b:>12}{c:>12}    {n}\n" for d, a, b, c, n in rows)


ODD_NOV = odd([("11/02", "60.25", "", "939.75", "Corner Cafe"), ("11/05", "", "400.00", "1,339.75", "Acme Payroll"), ("11/09", "30.00", "", "1,309.75", "City Water"), ("11/12", "20.00", "", "1,289.75", "Parking")], "1,000.00", "1,289.75", "11/30/2026")
ODD_DEC = odd([("12/03", "", "10.25", "1,300.00", "A refund with a rather long name")], "1,289.75", "1,300.00", "12/31/2026", down=9, left=5)


def bank_table(app, i):
    return [t for t in page(app, i)["tables"] if t["by"] == "bank"]


def test_a_statement_is_laid_out_like_the_others_from_its_bank(app, checking):
    alone = send(app, ODD_DEC, "alone.pdf", account_id=checking, institution="Another Bank")
    assert not judged(app, alone)["proven"], "nothing to go by"
    app.delete(f"/api/sources/{alone}")
    nov = send(app, ODD_NOV, "nov.pdf", account_id=checking, institution="Sample Credit Union")
    assert judged(app, nov)["proven"]
    dec = send(app, ODD_DEC, "dec.pdf", account_id=checking, institution="Sample Credit Union")
    d = app.get(f"/api/sources/{dec}/document").json()
    assert d["judged"]["proven"] and [(i["doc_amount"], i["doc_merchant"]) for i in d["sections"][0]["items"]] == [(1025, "A refund with a rather long name")]
    t, = bank_table(app, dec)                               # lower on the page, further right, fewer rows
    assert roles(t) == ["date", "out", "in", "balance", "description"] and t["from"] == {"id": nov, "name": "nov.pdf"} and "nov.pdf" in t["why"]
    assert app.get(f"/api/sources/{dec}/document").json()["boxes"] == 0, "it isn't a box of the user"


def test_the_bank_pattern_gives_way_to_the_user_and_to_proof(app, checking):
    send(app, ODD_NOV, "nov.pdf", account_id=checking, institution="Sample Credit Union")
    wrong = send(app, ODD_DEC.replace("Ending balance   $1,300.00", "Ending balance   $1,500.00"), "wrong.pdf", account_id=checking, institution="Sample Credit Union")
    assert not bank_table(app, wrong) and not judged(app, wrong)["proven"], "it doesn't add up that way, so it isn't used"
    dec = send(app, ODD_DEC, "dec.pdf", account_id=checking, institution="Sample Credit Union")
    p = page(app, dec)
    t, = bank_table(app, dec)
    app.ok(f"/api/sources/{dec}/boxes", {"page": 1, "box": share(p, t), "kind": "ignore"})
    assert not bank_table(app, dec) and not app.get(f"/api/sources/{dec}/document").json()["sections"][0]["items"]


def test_correcting_one_statement_helps_those_added_before(app, checking):
    # Dates the app can't place, until the user says which column is what.
    dec = send(app, ODD_DEC, "dec.pdf", account_id=checking, institution="Sample Credit Union")
    nov = send(app, odd([("11/03", "", "10.00", "1,289.75", "Refund")], "1,279.75", "1,289.75", "11/30/2026"), "nov.pdf", account_id=checking, institution="Sample Credit Union")
    assert not judged(app, dec)["proven"] and not judged(app, nov)["proven"]
    p = page(app, nov)
    t = next(t for t in p["tables"] if len(t["columns"]) == 5)
    app.ok(f"/api/sources/{nov}/boxes", {"page": 1, "box": share(p, t), "kind": "transactions", "columns": columns(p, t, Fub="out", Nim="in", Wex="balance", Zot="description")})
    d = app.get(f"/api/sources/{nov}/document").json()
    assert d["judged"]["proven"] and d["could_follow"] == [dec]
    app.ok(f"/api/sources/{dec}/reread")
    assert judged(app, dec)["proven"] and app.get(f"/api/sources/{nov}/document").json()["could_follow"] == []


def test_wide_gaps_do_not_slow_reading():
    import time
    started = time.monotonic()
    read_document([NOV.replace("   External", " " * 40 + "External") * 3])
    assert time.monotonic() - started < 2


def test_an_amount_belongs_to_the_column_it_stands_in():
    # One long figure stretches the column to the right, so the edge of its neighbour is nearer to the short ones.
    text = f"""EXAMPLE BANK
Statement period 11/01/2026 to 11/30/2026
Beginning balance     $1,000.00
Ending balance        $949.75

{'Date':<10}{'Description':<30}{'Additions':>16}   {'Subtractions':<34}{'balance':>10}
{'11/02':<10}{'Payroll':<30}{'100.00':>16}   {'':<34}{'1,100.00':>10}
{'11/05':<10}{'Rent':<30}{'':>16}   {'              (one of two)  50.00':<34}{'1,050.00':>10}
{'11/09':<10}{'Zelle payment to a person whose':<30}{'':>16}   {'60.25':<34}
{'':<10}{'name goes on'}
{'11/12':<10}{'Another payment to a person':<30}{'':>16}   {'40.00':<34}
"""
    assert [c.amount for c in read_document([text]).claims] == [10000, -5000, -6025, -4000]


LOAN = """
     0048                                NEW AUTO
      Previous Balance            Payments           Interest Charge          Advances         Fees/Other                New Balance
               6,475.36              475.00                     13.25              0.00               0.00                   6,022.33
     Post     Eff                                      Interest
     Date     Date          Amount        Principal     Charge     Fee            Balance   Description
                                                                                  6,475.36  Beginning Balance
     Nov 21                   475.00        461.75        13.25                   6,013.61  Regular Payment
     Nov 30                     8.72          8.72        0.00                    6,022.33  Payment Protection
                                                                                  6,022.33  Ending Balance

                                                       Summary for Loan ********4448
"""


def test_savings_and_a_loan_on_one_statement(app, checking):
    owed = app.ok("/api/accounts", {"name": "Car loan 4448", "type": "loan"})["id"]
    i = send(app, NOV + LOAN)
    d = app.get(f"/api/sources/{i}/document").json()
    savings, loan = d["sections"]
    assert savings["check"]["off"] == 0 and [x["doc_amount"] for x in savings["items"]] == [5000, 1]
    assert [(x["doc_merchant"], x["doc_amount"]) for x in loan["items"]] == [("Regular Payment", 47500), ("Interest charge on Regular Payment", -1325), ("Payment Protection", -872)]
    assert loan["check"]["off"] == 0 and (loan["check"]["opening"], loan["check"]["closing"]) == (-647536, -602233) and d["judged"]["proven"]
    assert "4448" in loan["label"] and loan["account_id"] == owed
    t = next(t for t in page(app, i)["tables"] if "principal" in roles(t))
    assert roles(t) == ["date", "date", "amount", "principal", "interest", "fee", "balance", "description"] and all(c["ok"] for c in t["checks"])
    assert app.ok(f"/api/sources/{i}/reread")["same"] == 5 and judged(app, i)["proven"], "reading it again with the account known changes nothing"


def test_a_loan_payment_counts_once_with_the_interest_in_it(app, checking):
    app.ok("/api/accounts", {"name": "Car loan 4448", "type": "loan"})
    app.ok("/api/accounts", {"name": "Share savings", "type": "savings"})
    saved = last([("Nov 21", "475.00", "", "87.77", "Withdrawal Transfer to loan"), ("Nov 30", "", "0.01", "87.78", "Credit Interest")], "562.77", "87.78")
    i = send(app, saved + LOAN)
    assert judged(app, i)["proven"]
    items = {x["merchant"]: x for x in app.items()}
    assert items["Interest charge on Regular Payment"]["category"] == "Interest paid"
    both = [x for x in app.items() if abs(x["amount"]) == 47500]
    assert len(both) == 2 and {x["amount"] for x in both} == {47500, -47500}, "two sides, not one merged item"
    assert {x["amount"]: x["category"] for x in both} == {-47500: "Car loan", 47500: "Between my accounts"}
    assert app.get("/api/ledger", params={"level": "item", "start": "2000-01-01"}).json()["summary"]["out"] == 47500 + 872, "the interest is in the payment; the charge after it is in the next one"


def test_a_loan_payment_with_a_fee_and_no_running_balance():
    text = """EXAMPLE LENDER
Statement date 11/30/2026
Previous balance     $1,000.00
New balance          $905.00

Date        Description           Amount     Principal     Interest Paid     Late Fee
11/05       Payment               110.00        100.00              7.00         3.00
11/20       Payment protection      5.00          5.00
"""
    p = read_document([text])
    assert [c.amount for c in p.claims] == [11000, -700, -300, -500], p.note
    assert [b["amount"] for b in p.balances] == [-100000, -90500] and all(c["ok"] for c in prove(p))


def test_the_columns_of_a_loan_can_be_corrected(app, checking):
    i = send(app, "EXAMPLE LENDER\nSTATEMENT DATE: 11/30/2026\n" + LOAN.replace("Principal", "Xyzzy    "))
    p = page(app, i)
    t = next(t for t in p["tables"] if any(c["name"] == "Xyzzy" for c in t["columns"]))
    app.ok(f"/api/sources/{i}/boxes", {"page": 1, "box": [min(1, v) for v in share(p, t)], "kind": "transactions", "columns": columns(p, t, Xyzzy="principal")})
    assert judged(app, i)["proven"] and sorted(x["amount"] for x in app.items()) == [-1325, -872, 47500]


def test_a_balance_misread_in_one_place_is_taken_from_the_other(app, checking):
    top, rest = NOV.split("Post", 1)
    i = send(app, top.replace("612.78", " 12.78") + "Post" + rest, account_id=checking)       # the summary line lost a digit
    d = app.get(f"/api/sources/{i}/document").json()
    assert [b["amount"] for b in d["sections"][0]["stated"]] == [56277, 61278] and d["judged"]["proven"]
    assert any("12.78 was read in one place and 612.78 in another" in c["says"] for c in d["judged"]["checks"])
    app.ok(f"/api/sources/{i}/boxes", {"page": 1, "box": share(p := page(app, i), t := next(t for t in p["tables"] if t["kind"] == "transactions")), "kind": "transactions", "columns": columns(p, t)})
    assert judged(app, i)["proven"], "also with a table the user marked"

    j = send(app, top.replace("562.77", "662.77") + "Post" + rest, "e.pdf", account_id=checking)
    assert [b["amount"] for b in app.get(f"/api/sources/{j}/document").json()["sections"][0]["stated"]] == [56277, 61278]


def test_another_balance_never_hides_missed_rows():
    text = """EXAMPLE BANK
Statement period 11/01/2026 to 11/30/2026
Beginning balance     $900.00
Ending balance        $480.00
11/20   CORNER CAFE       -20.00
"""
    for other in ("Balance forward   $500.00", "Beginning balance   $512.00"):       # carried over; not a slip of one digit
        p = read_document([text + other])
        assert [b["amount"] for b in p.balances] == [90000, 48000] and any(c["ok"] is False for c in prove(p))


def test_a_notice_does_not_change_the_date_of_a_statement(app, checking):
    i = send(app, [NOV, "ANNUAL MEETING\nThe statement of accounts as of January 17, 2027 will be read at the meeting.\nLoans must be submitted between 12/01/2026-12/31/2026 to qualify."], account_id=checking)
    d = app.get(f"/api/sources/{i}/document").json()
    assert d["source"]["occurred_at"] == "2026-11-30" and [b["as_of"] for b in d["sections"][0]["stated"]] == ["2026-10-31", "2026-11-30"]
