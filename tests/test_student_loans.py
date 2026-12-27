"""Federal student loans, as their servicer's statement lists them. All figures are invented."""
from test_accounts_in_one_file import make_pdf

from mono.ingest import student

MONTH = """Account Summary
Statement Date   {end}
Unpaid Principal   $1,{total}
Loan Information as of {end}
Loan ID   1-01   1-02   Total
Current Balance   {b1}   {b2}   1,{both}
Unpaid Interest   0.50   0.20   0.70
Unpaid Principal   {p1}   {p2}   1,{total}
Original Principal   2,000.00   1,000.00   3,000.00
Capitalized Interest   10.00   0.00   10.00
Principal Reduction   {r1}   {r2}   {r3}
Life of Loan Payments   1,500.00   700.00   2,200.00
Billing Period Summary {start} to {end}
Loan ID   1-01   1-02   Total
Payments Received2   50.00   20.00   70.00
Last Payment Effective   {day}   {day}
Applied to Interest   4.00   2.00   6.00
Applied to Principal   46.00   18.00   64.00
Loan Program   DLSUB   DLUNSUB
"""
OCTOBER = MONTH.format(start="09/14/26", end="10/13/26", day="10/10/26", b1="900.50", b2="400.20", both="300.70", p1="900.00", p2="400.00", total="300.00", r1="-1,110.00", r2="-600.00", r3="-1,710.00")
NOVEMBER = MONTH.format(start="10/14/26", end="11/13/26", day="11/10/26", b1="854.50", b2="382.20", both="236.70", p1="854.00", p2="382.00", total="236.00", r1="-1,156.00", r2="-618.00", r3="-1,774.00")


def test_each_loan_gets_its_payments_and_what_is_owed(app):
    one = app.ok("/api/accounts", {"name": "Loan one", "type": "loan", "last4": "0101"})["id"]
    two = app.ok("/api/accounts", {"name": "Loan two", "type": "loan", "last4": "0102"})["id"]
    for name, text in (("a", OCTOBER), ("b", NOVEMBER)):
        r = app.send_file(name, make_pdf([text]))                       # these come without an extension
        assert r["kind"] == "statement" and not r["needs_account"] and r["name"] == name + ".pdf", r
    assert sorted((i["account_id"], i["amount"], i["category"]) for i in app.items() if i["date"] == "2026-11-10") == [
        (one, -400, "Interest paid"), (one, 5000, "Between my accounts"), (two, -200, "Interest paid"), (two, 2000, "Between my accounts")]
    assert app.get("/api/standing").json()["sums"][-1]["tiers"]["owed"] == -123600
    assert all(i["true"] for i in app.items())


def test_a_loan_statement_that_does_not_add_up_says_so():
    assert student.read_statement(OCTOBER).checks[0]["ok"] is True
    wrong = student.read_statement(OCTOBER.replace("Applied to Principal   46.00", "Applied to Principal   45.00")).checks[0]
    assert wrong["ok"] is False and "loan 1-01" in wrong["says"] and "to principal adds up to 63.00, not 64.00" in wrong["says"]
