"""Crypto. Every transaction, price and bank here is invented."""
from decimal import Decimal

import pytest

from mono import coins

HEAD = ("\nTransactions\nUser,Invented Person,abc\nID,Timestamp,Transaction Type,Asset,Quantity Transacted,Price Currency,Price at Transaction,Subtotal,"
        "Total (inclusive of fees and/or spread),Fees and/or Spread,Notes,Sender Address,Recipient Address\n")


def history(*lines):
    """(id, day, type, coin, quantity, price, total, fee, note)"""
    return HEAD + "".join(f'{i},{day} 18:00:00 UTC,{kind},{coin},{q},USD,${p},${t},${t},${fee},"{note}",,\n' for i, day, kind, coin, q, p, t, fee, note in lines)


BASIC = [("a1", "2025-01-10", "Buy", "USDC", "500", "1.00", "500.00", "0.00", "Bought 500 USDC for 500 USD"), ("a2", "2025-01-15", "Buy", "BTC", "0.01", "50000", "505.00", "5.00", "Bought 0.01 BTC for 505 USD"),
         ("a3", "2025-02-01", "Reward Income", "USDC", "2.1234", "1.00", "2.1234", "0.00", ""), ("a4", "2025-02-02", "Staking Income", "ETH", "0.000025534449123456", "3000", "0.0766", "0.00", ""),
         ("a5", "2025-02-03", "Credit Card Reward", "BTC", "0.0000067", "60000", "0.402", "0.00", ""), ("a6", "2025-02-04", "Credit Card Reward", "BTC", "0.0000033", "60000", "0.198", "0.00", ""),
         ("a7", "2025-03-01", "Credit Card Balance Payment", "USDC", "-100", "1.00", "-100.00", "0.00", "")]


@pytest.fixture
def loaded(app):
    r = app.send_file("history.csv", history(*BASIC))
    assert r["status"] == "read" and r["needs_account"] is False, r
    return r


def by(app, symbol):
    return next(c for c in app.get("/api/crypto").json()["coins"] if c["symbol"] == symbol)


def test_usdc_is_a_savings_account_and_other_coins_stay_out_of_the_money(app, loaded):
    (account,) = app.get("/api/accounts").json()
    assert (account["name"], account["type"], account["institution"]) == ("USDC at Coinbase", "savings", "Coinbase")
    assert sorted((i["amount"], i["category"]) for i in app.items()) == [(-10000, "Credit card payment"), (212, "Interest earned"), (50000, "Between my accounts")]
    assert by(app, "BTC")["held"] == "0.01001" and by(app, "ETH")["held"] == "0.000025534449123456" and by(app, "USDC")["held"] == "402.1234"


def test_small_rewards_are_grouped_by_month(app, loaded):
    groups = {(g["month"], g["symbol"]): g for g in app.get("/api/crypto").json()["rewards"]}
    g = groups["2025-02", "BTC"]
    assert (g["count"], g["quantity"], g["value"], len(g["rows"])) == (2, "0.00001", 60, 2)


def test_bank_payments_find_what_they_bought(app, loaded):
    a = app.ok("/api/accounts", {"name": "Bank", "type": "checking"})["id"]
    app.send_file("bank.csv", "Date,Description,Amount\n01/13/2025,COINBASE INC 8889087930,-500.00\n01/16/2025,COINBASE INC 8889087930,-505.00\n01/20/2025,CORNER SHOP,-505.00\n", account_id=a)
    cats = {(i["date"], i["amount"]): i["category"] for i in app.items()}
    assert cats["2025-01-13", -50000] == "Between my accounts" and cats["2025-01-16", -50500] == "Crypto bought and sold" and cats["2025-01-20", -50500] == "Uncategorised"
    buy = next(m for m in app.get("/api/crypto").json()["moves"] if m["symbol"] == "BTC" and m["means"] == "buy")
    assert buy["paid_by"] and app.get("/api/ledger", params={"level": "month", "start": "2025-01-01"}).json()["summary"]["out"] in (-50500, 50500)


def test_overlapping_files_count_once(app, loaded):
    r = app.send_file("again.csv", history(*BASIC[2:], ("b1", "2025-04-01", "Reward Income", "USDC", "1.5", "1.00", "1.50", "0.00", "")))
    assert by(app, "USDC")["held"] == "403.6234" and len(app.items()) == 4 and r["new"] == 1
    app.delete(f"/api/sources/{r['source_id']}")
    assert by(app, "USDC")["held"] == "402.1234" and len(app.items()) == 3


def test_counts_that_agree_make_the_rows_true(app, loaded):
    usdc = by(app, "USDC")
    assert not any(i["true"] for i in app.items())
    app.ok(f"/api/crypto/coins/{usdc['id']}/count", {"quantity": "0", "as_of": "2025-01-01"})
    app.ok(f"/api/crypto/coins/{usdc['id']}/count", {"quantity": "402.12", "as_of": "2025-03-31"})
    assert by(app, "USDC")["gaps"][0]["gap"] == "-0.0034" and not any(i["true"] for i in app.items())
    app.ok(f"/api/crypto/coins/{usdc['id']}/count", {"quantity": "402.1234", "as_of": "2025-03-31"})
    assert not by(app, "USDC")["gaps"] and all(i["true"] for i in app.items())
    assert app.get("/api/accounts").json()[0]["estimate"] == 40212
    app.ok(f"/api/decisions/{app.get('/api/decisions').json()[0]['id']}/undo")
    assert not any(i["true"] for i in app.items())


CONVERT = ("c1", "2025-05-01", "Convert", "USDC", "{}", "1.00", "100.00", "1.00", "Converted 100 USDC to 0.04 ETH")


@pytest.mark.parametrize("lines", [[(*CONVERT[:4], "100", *CONVERT[5:])], [(*CONVERT[:4], "-100", *CONVERT[5:])], [(*CONVERT[:4], "-100", *CONVERT[5:]), ("c2", "2025-05-01", "Convert", "ETH", "0.04", "2475", "99.00", "0.00", "Converted 100 USDC to 0.04 ETH")],
                                   [(*CONVERT[:4], "100", *CONVERT[5:]), ("c2", "2025-05-01", "Convert", "ETH", "0.04", "2475", "99.00", "0.00", "Converted 100 USDC to 0.04 ETH")], [("c2", "2025-05-01", "Convert", "ETH", "0.04", "2475", "99.00", "0.00", "Converted 100 USDC to 0.04 ETH")]])
def test_a_conversion_has_two_sides_however_it_is_written(app, lines):
    app.send_file("h.csv", history(BASIC[0], *lines))
    assert (by(app, "USDC")["held"], by(app, "ETH")["held"]) == ("400", "0.04")
    assert [(i["amount"], i["merchant"], i["category"]) for i in app.items() if i["amount"] < 0] == [(-10000, "Bought ETH for USDC", "Crypto bought and sold")]


@pytest.mark.parametrize("minus", ["-", ""])
def test_renamed_eth2_keeps_its_cost(app, minus):
    app.send_file("h.csv", history(("d1", "2024-01-01", "Buy", "ETH2", "0.5", "2000", "1000.00", "0.00", ""), ("d2", "2025-01-01", "Retail Eth2 Deprecation", "ETH2", f"{minus}0.5", "3000", "1500.00", "0.00", ""),
                                   ("d3", "2025-01-01", "Retail Eth2 Deprecation", "ETH", "0.5", "3000", "1500.00", "0.00", "")))
    eth = by(app, "ETH")
    assert (by(app, "ETH2")["held"], eth["held"], eth["cost"], eth["gain"], eth["gains"]) == ("0", "0.5", 100000, 50000, [])


def test_gains_first_in_first_out_and_say_when_history_is_missing(app):
    app.send_file("h.csv", history(("e1", "2024-01-01", "Buy", "BTC", "0.01", "40000", "400.00", "0.00", ""), ("e2", "2024-06-01", "Buy", "BTC", "0.01", "60000", "600.00", "0.00", ""), ("e3", "2025-01-01", "Sell", "BTC", "-0.015", "80000", "1200.00", "0.00", "")))
    btc = by(app, "BTC")
    assert btc["gains"] == [{"year": "2025", "gain": 50000, "incomplete": False}] and (btc["cost"], btc["complete"]) == (30000, True)
    app.send_file("more.csv", history(("e4", "2025-02-01", "Sell", "BTC", "-0.5", "80000", "40000.00", "0.00", "")))
    assert by(app, "BTC")["gains"][0]["incomplete"] and by(app, "BTC")["gain"] is None and by(app, "BTC")["negative"]


def test_prices_typed_and_looked_up_stand_side_by_side(app, loaded, monkeypatch):
    btc = by(app, "BTC")
    assert btc["price"]["by"] == "file" and app.get("/api/status").json()["prices_due"]
    app.ok(f"/api/crypto/coins/{btc['id']}/price", {"price": "100000", "at": "2026-01-01"})
    monkeypatch.setattr(coins, "fetch", lambda: {"BTC": "0.0000125", "ETH": "0.0005", "USDC": "1"})
    assert app.ok("/api/crypto/lookup") == {"found": 3}
    btc = by(app, "BTC")
    assert (btc["price"]["price"], btc["worth"], btc["own_price"]["price"], btc["own_worth"]) == ("80000", 80080, "100000", 100100)
    assert not app.get("/api/status").json()["prices_due"] and by(app, "USDC")["worth"] == 40212
    app.ok("/api/crypto/lookup")
    assert btc["worth"] == by(app, "BTC")["worth"]
    app.delete(f"/api/crypto/prices/{btc['own_price']['id']}")
    assert by(app, "BTC")["own_price"] is None

    def down():
        raise OSError
    monkeypatch.setattr(coins, "fetch", down)
    assert app.post("/api/crypto/lookup").status_code == 502


def test_lookup_can_be_switched_off(app, loaded):
    app.ok("/api/prefs", {"prices": False})
    assert not app.get("/api/status").json()["prices_due"]


def test_typed_moves_use_the_price_given_and_give_way_to_a_file(app):
    app.ok("/api/crypto/moves", {"symbol": "btc", "means": "buy", "quantity": "0.01", "price": "50000", "fee": "5", "date": "2025-01-15"})
    assert (by(app, "BTC")["held"], by(app, "BTC")["cost"]) == ("0.01", 50500)
    app.ok("/api/crypto/moves", {"symbol": "USDC", "means": "income", "quantity": "2.1234", "date": "2025-02-01"})
    assert [(i["amount"], i["category"]) for i in app.items()] == [(212, "Interest earned")]
    app.send_file("history.csv", history(*BASIC))
    assert by(app, "BTC")["held"] == "0.01001" and by(app, "USDC")["held"] == "402.1234" and len(app.items()) == 3


def test_the_lens_and_the_meanings_can_be_changed(app, loaded):
    usdc = by(app, "USDC")
    (source,) = app.patch(f"/api/crypto/coins/{usdc['id']}", json={"cash": False}).json()["again"]
    app.ok(f"/api/sources/{source}/reread")
    assert app.items() == [] and by(app, "USDC")["held"] == "402.1234"
    app.patch(f"/api/crypto/coins/{usdc['id']}", json={"cash": True})
    app.ok(f"/api/sources/{source}/reread")
    assert len(app.items()) == 3
    kind = next(t for t in app.get("/api/crypto").json()["types"] if t["name"] == "Staking Income")
    app.put(f"/api/crypto/types/{kind['id']}", json={"means": "ignore"})
    assert by(app, "ETH")["held"] == "0"


def test_an_unknown_type_is_asked_about_not_guessed(app):
    r = app.send_file("h.csv", history(("f1", "2025-01-01", "Mystery Event", "BTC", "1", "1", "1", "0", "")))
    assert "Mystery Event" in r["note"] and by(app, "BTC")["held"] == "0" and app.get("/api/crypto").json()["types"][0]["means"] == "unknown"


def test_interest_rate():
    move = lambda day, q, means: {"day": day, "signed": Decimal(q), "means": means}
    rate = coins.yearly_rate([move("2025-01-01", "1000", "buy"), move("2025-12-31", "40", "income")], Decimal(0), "2026-01-01")
    assert 3.9 < rate < 4.1 and coins.yearly_rate([move("2025-01-01", "10", "buy"), move("2025-01-20", "1", "income")], Decimal(0), "2026-01-01") is None


@pytest.mark.parametrize("bad", ["abc", "NaN", "1e999", "-5"])
def test_bad_numbers_are_refused(app, loaded, bad):
    assert app.post(f"/api/crypto/coins/{by(app, 'BTC')['id']}/count", json={"quantity": bad, "as_of": "2025-01-01"}).status_code == 409


def test_stocks_bought_at_coinbase_leave_the_stablecoin(app):
    """Dollars that only stand there for stocks don't mean the bank's dollars passed through."""
    app.send_file("history.csv", history(("s1", "2026-05-01", "Buy", "USDC", "500", "1.00", "500.00", "0.00", "Bought 500 USDC for 500 USD"), ("s2", "2026-05-04", "Simple Equity Settlement", "USDC", "-120.5", "1.00", "-120.50", "0.00", ""),
                                         ("s3", "2026-06-30", "Simple Equity Settlement", "USD", "3.13", "1.00", "3.13", "0.00", "")))
    names = {a["id"]: a["name"] for a in app.get("/api/accounts").json()}
    assert sorted((names[i["account_id"]], i["amount"], i["category"]) for i in app.items()) == [
        ("USD at Coinbase", 313, "Dividends"), ("USDC at Coinbase", -12050, "Brokerage contribution"), ("USDC at Coinbase", 50000, "Between my accounts")]
    assert by(app, "USDC")["held"] == "379.5"


def test_a_reward_swapped_at_once_shares_an_id_with_the_swap_and_both_count(app):
    app.send_file("history.csv", history(BASIC[0], ("r1", "2025-05-01", "Convert", "USDC", "-7.5", "1.00", "-7.50", "0.00", "Converted 7.5 USDC to 0.0001 BTC; USDC Rewards paid in BTC"),
                                         ("r1", "2025-05-01", "Convert", "BTC", "0.0001", "75000", "7.50", "0.00", "Converted 7.5 USDC to 0.0001 BTC; USDC Rewards paid in BTC"), ("r1", "2025-05-01", "Reward Income", "USDC", "7.5", "1.00", "7.50", "0.00", "")))
    assert by(app, "USDC")["held"] == "500" and by(app, "USDC")["income"] == [{"year": "2025", "value": 750}] and by(app, "BTC")["held"] == "0.0001"


def test_the_pdf_of_the_history_adds_no_rows(app):
    from test_accounts_in_one_file import make_pdf
    r = app.send_file("statement.pdf", make_pdf(["Coinbase Global, Inc.\nTransaction History Report for Invented Person\nTo 2025-05-31 23:59:59 UTC   Asset: all\nPortfolio Summary\nBTC   0.0001   75000.00 USD/BTC   7.50 USD\n"
                                                 "Timestamp   Transaction   Asset   Quantity\n2025-05-04 Simple Equity USDC -713.5 USD $1.00 $0.00 -$713.50 -$713.50\n"]))
    assert r["kind"] == "coins" and "0.0001 BTC" in r["note"] and app.items() == [] and not r["needs_account"], r
