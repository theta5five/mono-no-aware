"""Card statements of three issuers, as they print them. All figures are invented."""
import pytest
from test_accounts_in_one_file import make_pdf

CITI = """www.citicards.com Costco Anywhere Visa Card by Citi
Account number ending in: 1111
Billing Period: 12/19/25-01/18/26
New balance as of 01/18/26:   $150.00
Previous balance   $80.00
Payments   -$80.00
Fees   +$0.00
Interest   +$0.00
New balance   $150.00
01/15   AUTOPAY 000000000011111RAUTOPAY AUTO-PMT   -$80.00
12/20   12/20   INVENTED GAS #1   SOMEWHERE   CA   $60.00   Rewards $4.00
          INVENTED CLINIC SOMEWHERE
01/05   01/05                                      $100.00
          CA
01/06   01/06   INVENTED GAS #1   SOMEWHERE   CA   -$10.00
"""
CAPITAL = """Card ending in 2222   capitalone.com
Dec 16, 2025 - Jan 16, 2026 |   32 days in Billing Cycle
Previous Balance   $50.00
Fees Charged   + $0.00
Interest Charged   + $1.25
New Balance   = $31.25
A PERSON #2222: Payments, Credits and Adjustments
Jan 10   Jan 10   CAPITAL ONE AUTOPAY PYMT   - $50.00
A PERSON #2222: Transactions
Dec 30   Dec 31   INVENTED SHOP SEATTLE WA   $30.00
"""
WELLS = """Account ending in 3333   wellsfargo.com
Statement Period {start}to 02/16/2026
Previous Balance   $20.00
+  Fees Charged   $0.00
+  Interest Charged   $0.00
=  New Balance   $7.00
Payments
02/12   02/12   F000000AA00INVENTD   AUTOMATIC PAYMENT - THANK YOU   20.00
Other Credits
02/13   02/13   F000000AA01INVENTD   INVENTED SHOP   3.00
Purchases, Balance Transfers & Other Charges
3333   01/20   01/21   0000000AA00INVENTD   INVENTED COFFEE   10.00
"""


@pytest.mark.parametrize("text, name, rows, closing", [
    (CITI, "Citi card 1111", [("2025-12-20", -6000, "INVENTED GAS #1 SOMEWHERE CA"), ("2026-01-05", -10000, "INVENTED CLINIC SOMEWHERE CA"), ("2026-01-06", 1000, "INVENTED GAS #1 SOMEWHERE CA"), ("2026-01-15", 8000, None)], -15000),
    (CAPITAL, "Capital One card 2222", [("2025-12-30", -3000, "INVENTED SHOP SEATTLE WA"), ("2026-01-10", 5000, None), ("2026-01-16", -125, "Interest charged")], -3125),
    (WELLS.format(start="01/19/2026 "), "Wells Fargo card 3333", [("2026-01-20", -1000, "INVENTED COFFEE"), ("2026-02-12", 2000, None), ("2026-02-13", 300, "INVENTED SHOP")], -700)])
def test_a_card_statement_is_proven_by_its_balances(app, text, name, rows, closing):
    r = app.send_file("card.pdf", make_pdf([text]))
    assert r["kind"] == "statement" and not r["needs_account"], r
    (account,) = app.get("/api/accounts").json()
    assert (account["name"], account["type"]) == (name, "credit")
    got = sorted((i["date"], i["amount"], None if i["category"] == "Credit card payment" else i["merchant"]) for i in app.items())
    assert got == rows
    assert app.get("/api/standing").json()["sums"][-1]["tiers"]["owed"] == closing


def test_a_period_without_its_first_day_still_reads(app):
    r = app.send_file("card.pdf", make_pdf([WELLS.format(start="")]))
    assert r["kind"] == "statement" and len(app.items()) == 3
    assert app.get("/api/standing").json()["sums"][-1]["tiers"]["owed"] == -700


def test_placing_many_at_once_sorts_them_once(app, monkeypatch):
    from mono import ingest, review, rules
    ids = [app.send_file(f"{n}.csv", f"Date,Description,Amount\n2026-0{n}-03,INVENTED GROCER,-{n}.00\n")["source_id"] for n in (1, 2, 3)]
    account = app.ok("/api/accounts", {"name": "Card", "type": "credit"})["id"]
    real, sorted_ = rules.contexts, []
    monkeypatch.setattr(rules, "contexts", lambda conn: sorted_.append(1) or real(conn))
    app.ok("/api/sources/accounts", {"account_id": account, "documents": [{"source_id": i, "section": None} for i in ids]})
    assert len(sorted_) == 1 and {(i["account_id"], i["category"]) for i in app.items()} == {(account, "Groceries")}
