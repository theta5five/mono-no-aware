"""Schwab, Mint and coins the files leave unclear. Every account, holding and figure here is invented."""
import pytest

from mono.ingest import schwab
from test_coins import by, history
from test_inspection import make_pdf


def statement(month="June", days="1-30", first="06/01", last="06/30", opening="10,000.00", deposits="500.00", income="12.50", market="87.50", fees="0.00", closing="10,600.00", cash=("1,000.00", "912.50"), fund="9,687.50", rows=None, bought="(600.00)", total="($87.50)"):
    rows = rows or f"""06/03       Deposit         Funds Received                EMPLOYER CONTRIBUTION                                                     500.00
06/10       Purchase                         VOO      VANGUARD S&P 500 ETF           1.2000       500.0000                      (600.00)
06/28       Dividend        Cash Dividend    VOO      VANGUARD S&P 500 ETF                                                       12.50"""
    return [f"""                                            SIMPLE IRA of
                                                            Account Number     Statement Period
INVENTED PERSON                                              1234-5222          {month} {days}, 2026
Account Summary
     Ending Account Value as of {last}      Beginning Account Value as of {first}
     ${closing}                             ${opening}
Manage Your Account                                                    This Statement            YTD
Call your Schwab Representative      Beginning Account Value              ${opening}       $9,000.00
                                     Deposits                                 {deposits}        1,000.00
                                     Withdrawals                                0.00            0.00
                                     Dividends and Interest                    {income}           40.00
                                     Market Appreciation/(Depreciation)        {market}          560.00
Charles Schwab & Co., Inc.           Expenses                                  {fees}            0.00
                                     Ending Account Value                 ${closing}      $10,600.00
""", f"""Positions - Summary
Cash and Cash Investments
Type      Symbol     Description       Quantity    Price($)    Beginning Balance($)     Ending Balance($)    Change in Period($)
Cash                                                              {cash[0]}                 {cash[1]}           (87.50)      9%
Total Cash and Cash Investments                                  ${cash[0]}                ${cash[1]}          ($87.50)      9%
Positions - Exchange Traded Funds
Symbol    Description                     Quantity       Price($)     Market Value($)   Cost Basis($)    Gain/(Loss)($)   Yield   Income($)   % of Acct
VOO       VANGUARD S&P 500 ETF (M),◊       19.3750       500.00000          {fund}        8,000.00        1,687.50     1.30%      120.00     91%
Total Exchange Traded Funds                                               ${fund}       $8,000.00       $1,687.50                $120.00     91%
Transactions - Summary
Beginning Cash* as of {first} + Deposits + Withdrawals + Purchases + Sales/Redemptions + Dividends/Interest + Expenses = Ending Cash* as of {last}
${cash[0]}        ${deposits}       $0.00       {bought}       $0.00       ${income}       $0.00       ${cash[1]}
Transaction Details
Date        Category        Action           Symbol   Description              Quantity      Price        Charges       Amount($)      Gain/(Loss)($)
{rows}
Total Transactions                                                                                                          {total}
Date column represents the Settlement/Process date for each transaction.
"""]


HISTORY = '''"Date","Action","Symbol","Description","Quantity","Price","Fees & Comm","Amount"
"07/08/2026 as of 07/07/2026","Reinvest Shares","VOO","VANGUARD S&P 500 ETF","0.025","$500.00","","-$12.50"
"07/08/2026","Reinvest Dividend","VOO","VANGUARD S&P 500 ETF","","","","$12.50"
"07/02/2026","Mystery Entry","","SOMETHING NEW","","","","$1.00"
"06/28/2026","Cash Dividend","VOO","VANGUARD S&P 500 ETF","","","","$12.50"
"06/10/2026","Buy","VOO","VANGUARD S&P 500 ETF","1.2","$500.00","","-$600.00"
'''
POSITIONS = '''"Positions for account Simple IRA ...222 as of 08:11 PM ET, 2026/07/31"

"Symbol","Description","Qty (Quantity)","Price","Price Chng $ (Price Change $)","Mkt Val (Market Value)","Cost Basis","Gain $ (Gain/Loss $)","% of Acct (% of Account)","Security Type"
"VOO","VANGUARD S&P 500 ETF","19.4","$510.00","$1.00","$9,894.00","$8,012.50","$1,881.50","91%","ETFs & Closed End Funds"
"Cash & Cash Investments","--","--","--","--","$913.50","--","--","9%","Cash and Money Market"
"Account Total","--","--","--","--","$10,807.50","$8,012.50","$1,881.50","--","--"
'''


@pytest.fixture
def ira(app):
    r = app.send_file("June.pdf", make_pdf(statement()))
    assert r["status"] == "read" and not r["needs_account"], r
    return r["source_id"]


def invested(app):
    (a,) = app.get("/api/investments").json()["accounts"]
    return a


def test_a_schwab_statement_proves_itself_and_makes_a_retirement_account(app, ira):
    d = app.get(f"/api/sources/{ira}/document").json()
    assert [c["ok"] for c in d["judged"]["checks"]] == [True] * 4, d["judged"]["checks"]
    (a,) = app.get("/api/accounts").json()
    assert (a["name"], a["type"], a["access"], a["institution"], a["estimate"], a["last4"]) == ("SIMPLE IRA 222", "investment", "locked", "Charles Schwab", 1060000, "222")
    i = invested(app)
    assert [(p["symbol"], p["quantity"], p["price"], p["value"], p["cost"]) for p in i["holdings"]] == [("VOO", "19.375", "500", 968750, 800000), ("CASH", None, None, 91250, 91250)]
    assert [(t["day"], t["means"], t["symbol"], t["quantity"], t["amount"]) for t in i["trades"]] == [("2026-06-28", "income", "VOO", None, 1250), ("2026-06-10", "buy", "VOO", "1.2", -60000), ("2026-06-03", "deposit", None, None, 50000)]


def test_what_happens_in_an_investment_account_is_never_spending_or_a_gap(app, ira):
    assert app.items() == [] and app.get("/api/review").json()["findings"] == []
    s = app.get("/api/standing", params={"months": 6}).json()
    assert s["sums"][-1]["tiers"]["locked"] == 1060000


def test_the_market_is_what_the_statement_leaves_after_what_went_in(app, ira):
    (y,) = invested(app)["years"]
    assert (y["in"], y["income"], y["market"], y["whole"]) == (50000, 1250, 8750, True)
    # a month without a statement: what the market did isn't known any more
    rows = "08/28       Dividend        Cash Dividend    VOO      VANGUARD S&P 500 ETF                                                       12.50"
    app.send_file("August.pdf", make_pdf(statement("August", "1-31", "08/01", "08/31", "10,700.00", "0.00", "12.50", "87.50", closing="10,800.00", cash=("1,100.00", "1,112.50"), rows=rows, bought="$0.00", total="$12.50")))
    a = invested(app)
    assert a["years"][0]["market"] is None and a["gaps"] == [{"from": "2026-06-30", "to": "2026-07-31"}]


def test_a_figure_that_was_read_wrong_shows(app):
    r = app.send_file("June.pdf", make_pdf(statement(fund="9,687.05")))
    checks = app.get(f"/api/sources/{r['source_id']}/document").json()["judged"]["checks"]
    assert [c["ok"] for c in checks] == [True, False, True, True]


def test_the_history_export_adds_only_what_no_statement_lists(app, ira):
    r = app.send_file("Simple_IRA_XXX222_Transactions_20260801-101010.csv", HISTORY)
    assert not r["needs_account"] and "1 row(s) have an action" in r["note"]
    a = invested(app)
    assert len(a["trades"]) == 6 and a["unknown"] == ["Mystery Entry"] and len(app.get("/api/accounts").json()) == 1
    assert [t["means"] for t in a["trades"] if t["day"] == "2026-07-08"] == ["income", "buy"]
    app.delete(f"/api/sources/{r['source_id']}")
    assert len(invested(app)["trades"]) == 3


def test_positions_give_a_value_of_the_day(app, ira):
    r = app.send_file("Simple IRA-Positions-2026-07-31-201100.csv", POSITIONS)
    a = invested(app)
    assert (a["value"], a["as_of"], a["cost"], len(a["holdings"])) == (1080750, "2026-07-31", 801250 + 91350, 2)
    assert app.get(f"/api/sources/{r['source_id']}/document").json()["proof"][0]["ok"] is True


def test_words_of_schwab():
    said = {"Reinvest Shares": "buy", "Qual Div Reinvest": "income", "Long Term Cap Gain Reinvest": "income", "Bank Interest": "income", "Sell": "sell", "ADR Mgmt Fee": "fee", "Security Transfer": "moved", "Journaled Shares": "moved", "Service Fee": "fee"}
    assert {k: schwab.meaning("", k, 100) for k in said} == said
    assert schwab.meaning("", "MoneyLink Transfer", 100) == "deposit" and schwab.meaning("", "Funds Paid", -100) == "withdrawal" and schwab.meaning("", "Something", 5) == "other"
    assert schwab.meaning("Other Activity", "Transfer of Assets", None) == "moved"


# Mint

MINT = '"Date","Description","Original Description","Amount","Transaction Type","Category","Account Name","Labels","Notes"\n'


def mint(*lines, account="Everyday Checking"):
    return MINT + "".join(f'"{d}","{w}","{w}","{a}","{t}","{c}","{account}","",""\n' for d, w, a, t, c in lines)


PRINTED = "Statement period 03/01/2020 to 03/31/2020\nBeginning balance on 3/1 $1,000.00\nEnding balance on 3/31 $1,380.00\n\nDate   Description   Amount\n03/04/2020  CORNER CAFE 8821  -20.00\n03/10/2020  ACME PAYROLL  500.00\n03/20/2020  RIVER GAS STATION  -100.00\n"
ROWS = [("3/20/2020", "RIVER GAS STATION", "100.00", "debit", "Gas & Fuel"), ("3/10/2020", "ACME PAYROLL", "500.00", "credit", "Acme Paycheck"), ("3/05/2020", "CORNER CAFE", "20.00", "debit", "Date Night"), ("2/11/2015", "OLD BOOKSHOP", "35.00", "debit", "Books")]


@pytest.fixture
def printed(app, checking):
    r = app.send_file("March.pdf", make_pdf([PRINTED]), account_id=checking)
    assert r["new"] == 3, r
    return r["source_id"]


def test_mint_fills_in_what_no_statement_covers_and_counts_nothing_twice(app, checking, printed):
    r = app.send_file("transactions.csv", mint(*ROWS))
    assert (r["new"], r["matched"]) == (1, 3) and not r["needs_account"]
    assert sorted((i["date"], i["amount"]) for i in app.items()) == [("2015-02-11", -3500), ("2020-03-04", -2000), ("2020-03-10", 50000), ("2020-03-20", -10000)]
    assert app.get("/api/review").json()["findings"] == []


def test_a_name_made_up_in_mint_waits_until_it_has_a_place(app, checking, printed):
    app.send_file("transactions.csv", mint(*ROWS))
    cats = lambda: {i["amount"]: i["category"] for i in app.items()}
    assert cats()[50000] == "Pay" and cats()[-3500] == "Books" and "Date Night" not in cats().values()
    name = next(t for t in app.get("/api/tracker-names").json() if t["name"] == "Date Night")
    assert name["category"] is None
    app.put(f"/api/tracker-names/{name['id']}", json={"category": "Eating out"})
    assert cats()[-2000] == "Eating out"


@pytest.mark.parametrize("mint_first", [True, False])
def test_a_mint_row_the_balances_have_no_room_for_is_left_out_until_they_do(app, checking, mint_first):
    rows, pdf = mint(*ROWS, ("3/15/2020", "DELETED LONG AGO", "77.00", "debit", "Shopping")), make_pdf([PRINTED])
    send = [lambda: app.send_file("transactions.csv", rows, account_id=checking), lambda: app.send_file("March.pdf", pdf, account_id=checking)]
    made = [f() for f in (send if mint_first else send[::-1])]
    source = made[1 if mint_first else 0]["source_id"]
    assert -7700 not in [i["amount"] for i in app.items()] and len(app.items()) == 4
    assert app.get("/api/review").json()["findings"] == []
    assert app.delete(f"/api/sources/{source}").status_code == 200
    assert -7700 in [i["amount"] for i in app.items()] and len(app.items()) == 5


def test_mint_alone_is_never_taken_as_true(app, checking):
    app.send_file("transactions.csv", mint(*ROWS), account_id=checking)
    assert app.items() and not any(i["true"] for i in app.items())
    assert app.get("/api/accounts").json()[0]["estimate"] is None


def test_mint_dividends_go_to_the_investment_account_not_to_income(app, ira):
    text = mint(("6/28/2026", "VANGUARD S&P 500 ETF", "12.50", "credit", "Dividend & Cap Gains"), ("5/28/2026", "VANGUARD S&P 500 ETF", "11.00", "credit", "Dividend & Cap Gains"), account="Simple IRA ...222")
    r = app.send_file("dividends.csv", text)
    assert not r["needs_account"] and app.items() == []
    assert [(t["day"], t["amount"]) for t in invested(app)["trades"] if t["means"] == "income"] == [("2026-06-28", 1250), ("2026-05-28", 1100)]


def rows_of(*lines):
    return MINT + "".join(f'"{d}","{w}","{w}","{a}","{t}","{c}","{account}","",""\n' for account, d, w, a, t, c in lines)


def test_other_cards_and_loans_in_mint_are_not_taken_for_the_only_one_here(app, checking, printed):
    for name, kind in (("New Card", "credit"), ("Auto Loan", "loan")):
        app.ok("/api/accounts", {"name": name, "type": kind})
    r = app.send_file("transactions.csv", rows_of(*(("Everyday Checking", *x) for x in ROWS), ("Old Visa", "1/5/2016", "BOOKS", "10.00", "debit", "Books"), ("Direct Loan", "1/6/2016", "PAYMENT", "50.00", "credit", "Loan Payment")))
    assert sorted((n["label"], n["type"]) for n in r["needs"]) == [("Direct Loan", "loan"), ("Old Visa", "credit")]


def test_a_loan_in_mint_reads_the_same_whichever_sign_mint_gave_it(app, checking):
    r = app.send_file("transactions.csv", rows_of(("NEW AUTO", "8/22/2020", "New Loan Disbursement", "9000.00", "debit", "Loans"), ("NEW AUTO", "9/21/2020", "Regular Payment", "475.00", "credit", "Loan Payment"),
                                                  ("NEW AUTO", "10/21/2020", "Funds Transfer", "475.00", "debit", "Loan Payment"), ("NEW AUTO", "10/31/2020", "Payment Protection", "32.89", "credit", "Loan Interest"),
                                                  ("NEW AUTO", "10/31/2020", "Loan Charge Capitalization Payment Protection", "32.89", "debit", "Loan Interest")))
    assert r["needs"][0]["type"] == "loan"
    assert sorted((i["date"], i["amount"], i["category"]) for i in app.items()) == [
        ("2020-08-22", -900000, "Between my accounts"), ("2020-09-21", 47500, "Between my accounts"), ("2020-10-21", 47500, "Between my accounts"), ("2020-10-31", -3289, "Interest paid")]


# Coins

def check(app, kind):
    return [x for x in app.get("/api/crypto").json()["check"] if x["kind"] == kind]


def test_coins_sent_to_the_own_wallet_are_still_owned(app):
    app.send_file("a.csv", history(("a1", "2025-01-10", "Buy", "ETH", "1", "3000", "3000.00", "0.00", "Bought 1 ETH for 3000 USD"), ("a2", "2025-02-10", "Send", "ETH", "-0.4", "3000", "-1200.00", "0.00", "Sent 0.4 ETH to 0xabc")))
    (x,) = check(app, "move")
    assert app.put("/api/crypto/choices", json={"ref": x["ref"], "means": "send"}).status_code == 200
    eth = by(app, "ETH")
    assert (eth["held"], eth["away"], eth["cost"], eth["complete"], eth["gains"]) == ("0.6", "0.4", 300000, True, []) and not check(app, "move")
    app.put("/api/crypto/choices", json={"ref": x["ref"], "means": "spend"})
    assert by(app, "ETH")["away"] is None and by(app, "ETH")["gains"][0]["gain"] == 0
    app.put("/api/crypto/choices", json={"ref": x["ref"], "means": None})
    assert len(check(app, "move")) == 1


def test_a_reward_received_is_told_from_coins_that_came_from_elsewhere(app):
    app.send_file("a.csv", history(("a1", "2025-01-10", "Receive", "XLM", "20", "0.1", "2.00", "0.00", "Received 20 XLM from Coinbase Earn"), ("a2", "2025-01-11", "Receive", "ETH", "0.2", "3000", "600.00", "0.00", "Received 0.2 ETH from an external account"),
                                   ("a3", "2025-01-12", "Send", "ETH", "-0.1", "3000", "-300.00", "0.00", "")))
    assert by(app, "XLM")["held"] == "20" and [x["day"] for x in check(app, "move")] == ["2025-01-11", "2025-01-12"]


def test_unstaking_and_a_wrong_note_in_a_swap(app):
    app.send_file("a.csv", history(("a1", "2025-01-10", "Buy", "USDC", "500", "1", "500.00", "0.00", "Bought 500 USDC for 500 USD"), ("a2", "2025-01-11", "Convert", "USDC", "-500", "1", "-500.00", "0.00", "Converted 500 USDC to 490.8 USDC"),
                                   ("a3", "2025-01-11", "Convert", "XRP", "236", "2.1", "499.00", "0.00", "Converted 500 USDC to 490.8 USDC"), ("a4", "2025-01-12", "Staking Income", "ETH2", "0.003", "3000", "9.00", "0.00", ""),
                                   ("a5", "2025-01-13", "Retail Unstaking Transfer", "ETH2", "-0.003", "3000", "-9.00", "0.00", ""), ("a6", "2025-01-13", "Retail Unstaking Transfer", "ETH", "0.003", "3000", "9.00", "0.00", "")))
    assert ("Bought XRP for USDC", "Crypto bought and sold") in [(i["merchant"], i["category"]) for i in app.items()]
    assert (by(app, "ETH2")["held"], by(app, "ETH")["held"], by(app, "ETH")["cost"]) == ("0", "0.003", 900)
    kind = next(t for t in app.get("/api/crypto").json()["types"] if t["name"] == "Retail Unstaking Transfer")
    app.put(f"/api/crypto/types/{kind['id']}", json={"means": "ignore"})
    (x,) = check(app, "type")
    assert "0.003 ETH2 into ETH" in x["says"] and by(app, "ETH2")["held"] == "0.003"


def test_an_old_export_without_ids_adds_nothing_new_and_old_files_say_so(app):
    app.send_file("a.csv", history(("a1", "2025-01-10", "Buy", "BTC", "0.01", "50000", "500.00", "0.00", "Bought 0.01 BTC for 500 USD")))
    old = "Transactions\n\nTimestamp,Transaction Type,Asset,Quantity Transacted,USD Spot Price at Transaction,USD Subtotal,USD Total (inclusive of fees),USD Fees,Notes\n2025-01-10T17:59:59Z,Buy,BTC,0.01,50000,500.00,500.00,0.00,Bought 0.01 BTC for 500 USD\n"
    app.send_file("old.csv", old)
    d = app.get("/api/crypto").json()
    assert by(app, "BTC")["held"] == "0.01" and len(d["moves"]) == 1
    assert (d["covers"]["to"], d["covers"]["old"]) == ("2025-01-10", True)


def test_tiny_rewards_are_not_asked_about(app):
    app.send_file("a.csv", history(("a1", "2025-01-10", "Receive", "XLM", "20", "0.1", "2.00", "0.00", "Received 20 XLM from an external account")))
    kind = next(t for t in app.get("/api/crypto").json()["types"] if t["name"] == "Receive")
    assert kind["means"] == "unknown" and check(app, "move") == []          # the word itself is still asked about
    app.put(f"/api/crypto/types/{kind['id']}", json={"means": "income"})
    assert check(app, "move") == [] and by(app, "XLM")["held"] == "20"
