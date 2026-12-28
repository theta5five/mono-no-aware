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
    assert len(a["trades"]) == 6 and a["unknown"] == ["Mystery Entry SOMETHING NEW"] and len(app.get("/api/accounts").json()) == 1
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


# Quicken files of a broker

def quicken(*accounts, extra=""):
    papers = "".join(f"<STOCKINFO><SECINFO><SECID><UNIQUEID>{uid}<UNIQUEIDTYPE>CUSIP</SECID><SECNAME>{name} ({uid})\n{f'<TICKER>{symbol}' if symbol else ''}</SECINFO></STOCKINFO>"
                     for uid, symbol, name in (("111111111", "AAA", "Rate: 5.000%"), ("222222222", "BBB", "BRAND"), ("9999227", "", "Insured Cash Account")))
    return f"""OFXHEADER:100
DATA:OFXSGML

<OFX><SIGNONMSGSRSV1><SONRS><FI><ORG>LPL
</FI></SONRS></SIGNONMSGSRSV1>{extra}<INVSTMTMSGSRSV1>{"".join(accounts)}</INVSTMTMSGSRSV1><SECLISTMSGSRSV1><SECLIST>{papers}</SECLIST></SECLISTMSGSRSV1></OFX>"""


def broker_account(number, rows="", places="", cash="0.00", margin="0"):
    return f"""<INVSTMTTRNRS><INVSTMTRS><CURDEF>USD
<INVACCTFROM><BROKERID>LPL.COM
<ACCTID>{number}
</INVACCTFROM><INVTRANLIST>{rows}</INVTRANLIST><INVPOSLIST>{places}</INVPOSLIST><INVBAL><AVAILCASH>{cash}
<MARGINBALANCE>{margin}
</INVBAL></INVSTMTRS></INVSTMTTRNRS>"""


def event(tag, day, memo, uid="111111111", total="", more=""):
    return f"<{tag}><INVTRAN><DTTRADE>{day}000000\n<MEMO>{memo}\n</INVTRAN><SECID><UNIQUEID>{uid}\n</SECID>{more}<TOTAL>{total}\n</{tag}>\n"


def position(uid, units, price, value, kind="STOCK"):
    return f"<POS{kind}><INVPOS><SECID><UNIQUEID>{uid}\n</SECID><UNITS>{units}\n<UNITPRICE>{price}\n<MKTVAL>{value}\n<DTPRICEASOF>20260630000000\n</INVPOS></POS{kind}>\n"


def paid(day, kind, amount, memo):
    return f"<INVBANKTRAN><STMTTRN><TRNTYPE>{kind}\n<DTPOSTED>{day}000000\n<TRNAMT>{amount}\n<MEMO>{memo}\n</STMTTRN></INVBANKTRAN>\n"


DONE_IN_QUICKEN = (event("INCOME", "20260615", "FIRST INVENTED CO SER A 061526     25... AS OF 6-15-26", total="25.0000", more="<INCOMETYPE>DIV\n")
        + event("BUYSTOCK", "20260615", "FIRST INVENTED CO SER A", total="-25", more="<UNITS>0.5000\n<UNITPRICE>50\n<FEES>1.25\n")
        + event("RETOFCAP", "20260616", "BRAND SECOND FUND 0... AS OF 6-16-26", "222222222", "10.0000")
        + event("BUYOTHER", "20260616", "INSURED CASH ACCOUNT", "9999227", "-10", "<UNITS>10\n<UNITPRICE>1\n")
        + paid("20260603", "DEP", "100.0000", "2026 IRA CONTRIBUTION PERIODIC TRACE # 021000010000") + paid("20260604", "FEE", "-5.0000", "ACCOUNT FEE... AS OF 6-4-26"))
IN_QUICKEN = position("111111111", "10.5000", "50.00", "525.00") + position("222222222", "4.000", "25.00", "100.00") + position("9999227", "60.0000", "1.00", "60.00", "OTHER")


def test_a_quicken_file_of_a_broker_gives_holdings_and_what_happened():
    from mono.ingest.ofx import read_ofx
    p = read_ofx(quicken(broker_account("77771234", DONE_IN_QUICKEN, IN_QUICKEN, margin="-625.00")))
    assert p.status == "read" and not p.claims and not p.sections
    assert [(t["action"], t["means"], t["symbol"], t["amount"]) for t in p.trades] == [
        ("Dividend", "income", "AAA", 2500), ("Buy", "buy", "AAA", -2500), ("Return of capital", "income", "BBB", 1000), ("Deposit", "deposit", None, 10000), ("Fee", "fee", None, -500)]
    assert p.trades[1]["quantity"] == "0.5" and p.trades[1]["fee"] == 125 and p.trades[3]["name"] == "2026 IRA CONTRIBUTION PERIODIC" and p.trades[4]["name"] == "ACCOUNT FEE"
    assert [(h["symbol"], h["name"], h["value"]) for h in p.holdings] == [("AAA", "FIRST INVENTED CO SER A", 52500), ("BBB", "BRAND SECOND FUND", 10000), ("CASH", "Insured Cash Account", 6000)]
    assert p.balances[0]["amount"] == 68500 and p.balances[0]["as_of"] == "2026-06-30"           # a margin equal to the holdings isn't a debt
    (about,) = p.accounts.values()
    assert about["name"] == "LPL IRA 1234" and about["access"] == "locked" and p.checks[0]["ok"]


def test_money_really_borrowed_and_loose_cash_count_in_a_quicken_file():
    from mono.ingest.ofx import read_ofx
    p = read_ofx(quicken(broker_account("77771234", DONE_IN_QUICKEN, position("111111111", "10", "50.00", "500.00"), margin="-120.00")))
    assert p.balances[0]["amount"] == 38000
    assert read_ofx(quicken(broker_account("77771234", "", position("111111111", "10", "50.00", "500.00"), cash="20.00"))).balances[0]["amount"] == 52000
    assert read_ofx(quicken(broker_account("77771234", "", position("111111111", "10", "50.00", "900.00")))).checks[0]["ok"] is False


def test_a_reinvestment_in_a_quicken_file_is_income_and_a_purchase():
    from mono.ingest.ofx import read_ofx
    p = read_ofx(quicken(broker_account("77771234", event("REINVEST", "20260615", "FIRST INVENTED CO", total="-8.00", more="<INCOMETYPE>DIV\n<UNITS>0.16\n<UNITPRICE>50\n"))))
    assert [(t["means"], t["amount"], t["quantity"]) for t in p.trades] == [("income", 800, None), ("buy", -800, "0.16")]


def test_two_accounts_in_a_quicken_file_each_get_their_own(app):
    r = app.send_file("both.qfx", quicken(broker_account("77771234", DONE_IN_QUICKEN, IN_QUICKEN), broker_account("88885678", event("INCOME", "20260615", "BRAND", "222222222", "3.00", "<INCOMETYPE>DIV\n"), position("222222222", "2", "25.00", "50.00"))))
    assert {n["last4"] for n in r["needs"]} == {"1234", "5678"}
    for need, name in zip(sorted(r["needs"], key=lambda n: n["last4"]), ("Retirement", "Brokerage")):
        a = app.post("/api/accounts", json={"name": name, "type": "investment"}).json()["id"]
        app.post("/api/sources/accounts", json={"account_id": a, "documents": [{"source_id": r["source_id"], "section": need["key"]}]})
    got = {a["name"]: a for a in app.get("/api/investments").json()["accounts"]}
    assert (got["Retirement"]["value"], len(got["Retirement"]["trades"])) == (68500, 5) and (got["Brokerage"]["value"], len(got["Brokerage"]["trades"])) == (5000, 1)
    assert not app.get("/api/check").json()["amounts"]["total"]                                 # nothing in it is spending or income


def test_a_split_is_known():
    assert schwab.meaning("", "Stock Split", None) == "split"


def test_a_fund_with_dividend_in_its_name_is_still_bought():
    from mono.ingest.mint import _investing
    assert _investing("Buy", "Buy Stock INVENTED SECTOR DIVIDEND FUND", -5000) == "buy" and _investing("Dividend & Cap Gains", "INVENTED FUND", 500) == "income"


# LPL's printed statement

def lpl_account(number, kind="", start="$1,000.00", inflows="$100.00", market="$15.00", end="$1,115.00", rows="", fund="$1,055.00", heading="Cash Inflows and Outflows"):
    return f"""   Account Statement August 2025
                                                      Page 1 of 4
   {kind}
   INVENTED PERSON
   $900.00            {start}           {end}
   January 1, 2025    July 31, 2025     August 31, 2025
Account Summary
 Account                Current Month      Quarter to Date    Year to Date
({number})              08/01 - 08/31      07/01 - 08/31      01/01 - 08/31
Starting Value          {start}            $950.00            $900.00
   Inflows              {inflows}          {inflows}          {inflows}
   Outflows             $0.00              $0.00              $0.00
   Change in Market Value   {market}       $65.00             $115.00
Total Ending Value      {end}              {end}              {end}
   LPL Financial
Account Holdings
Cash and Cash Equivalents
   Total Cash and Cash Equivalents                          $60.00
Equities and Options
   Quantity   Cost Basis
Security ID / Description        Price        Market Value
AAA  FIRST INVENTED CO CL A R    10.500      {fund}      $900.00     $900.00
Avg unit cost: $85.71            $100.4762    $155.00
Total Account Holdings
   Activity Summary
   Securities Sold or Redeemed              $0.00       $0.00       $0.00
   Cash Inflows                             {inflows}   {inflows}   {inflows}
   Dividends                                $5.00       $5.00       $5.00
   Interest                                 $0.02       $0.02       $0.02
   Capital Gains and Other Distributions    $3.00       $3.00       $3.00
   Securities Purchased4                    $0.00       $0.00       $0.00
   Cash Outflows                            $0.00       $0.00       $0.00
   Reinvestments                            ($5.00)     ($5.00)     ($5.00)
   Fees/Expenses                            ($2.00)     ($2.00)     ($2.00)
   Activity Details
   Income and Distributions and Reinvestments
   Date    Security ID / Description                          Transaction                        Amount
   08/15   AAA FIRST INVENTED CO CL A 081525   10             Cash Dividend                      $5.00
   08/15   AAA FIRST INVENTED CO CL A REINVEST AT  50.000     Dividend Reinvest Quantity 0.100   ($5.00)
   08/29   09999227 INSURED CASH ACCOUNT 082925   60          Interest                           $0.02
{heading}
{rows}
   Credits, Fees, and Other
   Date    Security ID / Description                          Transaction                        Amount
   08/29   RETIREMENT ACCT FEE                                Fee                                ($2.00)
   08/29   AAA FIRST INVENTED CO CL A 082925                  Return Of Capital                  $3.00
Cash Sweep Activity
   Date    Description                                        Transaction                        Amount
   08/28   INSURED CASH ACCOUNT                               Sweep (Deposit)                    $100.00
   Messages
"""


NEW_ROWS = """   Date    Description                                        Transaction                        Amount
   08/28   2025 IRA CONTRIBUTION PERIODIC TRACE #             Contribution                       $100.00
           021000010000000"""
OLD_ROWS = """   Date    Transaction                Description                                    Quantity     Amount
   08/28/2025   Contribution          2025 IRA CONTRIBUTION PERIODIC                                 $100.00
   08/28/2025   Sweep (Deposit) 3     INSURED CASH ACCOUNT                                           $100.00"""


@pytest.mark.parametrize("rows, heading", [(NEW_ROWS, "Cash Inflows and Outflows"), (OLD_ROWS, "Inflows and Outflows")])
def test_an_lpl_statement_proves_itself(rows, heading):
    from mono.ingest import lpl
    text = lpl_account("7777-1234", "PTC CUST ROTH IRA FBO", rows=rows, heading=heading)
    assert lpl.is_statement(text) and not schwab.is_statement(text)
    p = lpl.read_statement(text)
    assert [c for c in p.checks if not c["ok"]] == [] and len(p.checks) == 3
    assert [(t["day"], t["means"], t["symbol"], t["amount"]) for t in p.trades] == [("2025-08-15", "income", "AAA", 500), ("2025-08-15", "buy", "AAA", -500), ("2025-08-29", "income", None, 2),
                                                                                  ("2025-08-28", "deposit", None, 10000), ("2025-08-29", "fee", None, -200), ("2025-08-29", "income", "AAA", 300)]
    assert (p.trades[1]["quantity"], p.trades[1]["price"]) == ("0.1", "50")
    assert [(h["symbol"], h["name"], h["quantity"], h["price"], h["value"], h["cost"]) for h in p.holdings][1] == ("AAA", "FIRST INVENTED CO CL A", "10.5", "100.4762", 105500, 90000)
    assert {b["as_of"]: b["amount"] for b in p.balances} == {"2025-07-31": 100000, "2025-08-31": 111500}
    (about,) = p.accounts.values()
    assert about["name"] == "LPL Roth IRA 1234" and about["access"] == "locked"


def test_an_lpl_statement_says_what_does_not_add_up():
    from mono.ingest import lpl
    p = lpl.read_statement(lpl_account("7777-1234", rows="", fund="$1,000.00"))
    assert [c["ok"] for c in p.checks] == [True, False, False] and "cash inflows come to 0.00, not 100.00" in p.checks[2]["says"]


def test_two_accounts_in_an_lpl_statement_and_its_quicken_twin(app):
    both = lpl_account("5555-4321", rows=NEW_ROWS.replace("IRA CONTRIBUTION", "GIFT")) + lpl_account("7777-1234", "PTC CUST ROTH IRA FBO", rows=NEW_ROWS)
    for n, last4 in (("Brokerage", "4321"), ("Roth", "1234")):
        assert app.post("/api/accounts", json={"name": n, "type": "investment", "last4": last4}).status_code == 200
    r = app.send_file("lpl.pdf", make_pdf([both[i:i + 10 ** 6] for i in (0,)]))
    assert r["needs"] == []
    app.send_file("lpl.qfx", quicken(broker_account("77771234", paid("20250828", "DEP", "100.00", "2025 IRA CONTRIBUTION"))))
    got = {a["name"]: a for a in app.get("/api/investments").json()["accounts"]}
    assert {n: (got[n]["value"], len(got[n]["trades"])) for n in ("Brokerage", "Roth")} == {"Brokerage": (111500, 6), "Roth": (111500, 6)}
    assert not app.get("/api/check").json()["amounts"]["total"]


def test_a_schwab_statement_with_wide_gaps_between_words_is_recognised():
    pages = ["\n".join(l.replace(" ", "   ") for l in p.splitlines()) for p in statement()]
    assert schwab.is_statement("\n".join(pages)) and all(c["ok"] for c in schwab.read_statement("\n".join(pages)).checks)


def test_lpl_older_layouts():
    """Until the end of 2023 the words stood far apart and the kind of a row ran over two lines. A scan loses some of them."""
    from mono.ingest import lpl_older
    text = """ Retirement   Account
 Account   Number:   5555-7777
 LPL   Financial
 PTC CUST ROTH   IRAFBO
 Value  on January 1,2023   Value as oflaststatement 02/28/2023   Value  on March  31, 2023
   $900.00   $1,000.00   $1,162.50
  Starting Value   $900.00   $900.00
  Inflows   $150.00   $150.00
  Outflows   —   —
  Net  Investment   Returns   $112.50   $112.50
  Total Ending  Value  (March  31, 2023)   $1,162.50   $1,162.50
  Annual  Maintenance   fee due August  31, 2023   $40.00
 Account   Holdings   As   of March   31,  2023
  Total  Cash   and  Cash   Equivalents   $150.00
 ETPs,   Mutual   Funds,   Exchange-Traded
  INVX   INVENTED   GROWTH   CL  A   101.250   $10.00   1,012.50   1.36%
 Cash   Activity   Summary
  Securities  Purchased   —   ($50.00)
  Cash  Inflows   $100.00   $150.00
  Dividends   $12.50   $12.50
  Interest   $1.00   $2.00
  Reinvestments   ($12.50)   ($12.50)
 Account   Activity   March   1 - March   31, 2023   (Since  last statement)
  03/10/2023   Interest   INSURED  CASH   ACCOUNT   031023   140   —   $1.00
   —
   Sweep   —
  03/10/2023   (Interest   INSURED  CASH   ACCOUNT   $1.00
   Deposit)4   —
  03/14/2023   INVENTED   GROWTH   CL A  031423   100.00000   INVX   —   $12.50
   Dividend   —
  03/14/2023   Dividend   INVENTED   GROWTH   CL A  REINVEST   AT  10.000   INVX   —   ($12.50)
   Reinvest   1.250
  03/24/2023   Contribution   2023  IRA  CONTRIBUTION   PERIODIC   CONTRIBUTION   TRACE   —   $100.00
   # 000000000000001   —
 Messages   From   LPL   Financial
"""
    assert lpl_older.is_statement(text)
    read = lpl_older.read_statement(text)
    assert [c["ok"] for c in read.checks] == [True] * 3, read.checks
    assert [(b["as_of"], b["amount"]) for b in read.balances] == [("2022-12-31", 90000), ("2023-02-28", 100000), ("2023-03-31", 116250)]
    assert [(t["means"], t["symbol"], t["quantity"], t["amount"]) for t in read.trades] == [("income", None, None, 100), ("income", "INVX", None, 1250), ("buy", "INVX", "1.25", -1250), ("deposit", None, None, 10000)]
    scan = lpl_older.read_statement(text.replace("$900.00   $1,000.00   $1,162.50", "").replace("$1.00\n   —", "$1.00\n   -"))
    assert [(b["as_of"], b["amount"]) for b in scan.balances] == [("2023-03-31", 116250)] and all(c["ok"] for c in scan.checks)
    wrong = lpl_older.read_statement(text.replace("—   $100.00", "—   $90.00"))
    assert "cash inflows come to 90.00, not 100.00" in wrong.checks[-1]["says"]


def test_stocks_held_at_coinbase(app):
    text = """Coinbase Capital Markets                      Account Statement
Account Number:   ABC1234
Statement Date:   2026-11-01 - 2026-11-30
ACCOUNT SUMMARY
Cash Balance      0.00      5.00
Securities Valuation      300.00      520.00
Total Net Worth      300.00      525.00
PORTFOLIO
Description      Symbol      Quantity
INVENTED STORES INC COM      M      10.00      0      20.00      200.00      210.00      2.49      5.40
INVENTED INDEX FDS TTL      INVX      2.00      0      160.00      320.00      90.00      45.77      94.60
Total      520.00      300.00
TRADING ACTIVITIES
BUY      2026-11-06      2026-11-09      INVENTED INDEX FDS TTL      INVX      1.00      150.0000      150.00      0.00      0.00      0.00      AGENCY
TRADING ACTIVITY PENDING SETTLEMENT
No Information to be displayed
NON-TRADING ACTIVITY
2026-11-06      DEPOSIT      ICT Deposit      0.00      150.00      0.00
2026-11-20      DIVIDEND      INVENTED INDEX FDS TTL      INVX      0.00      5.00      0.00
Investment objectives and Financial information
"""
    r = app.send_file("statement.pdf", make_pdf([text]))
    assert not r["needs_account"] and app.items() == [], r
    (a,) = app.get("/api/investments").json()["accounts"]
    assert (a["name"], a["value"], a["as_of"], a["gaps"]) == ("Stocks at Coinbase", 52500, "2026-11-30", [])
    assert [(h["symbol"], h["quantity"], h["value"]) for h in a["holdings"]] == [("INVX", "2", 32000), ("M", "10", 20000), ("CASH", None, 500)]
    assert [(y["in"], y["income"]) for y in a["years"]] == [(15000, 500)]
