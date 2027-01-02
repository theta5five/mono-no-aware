"""Statements of certificates of deposit: one account for each, and rows Mint kept in one pool. All figures are invented."""
import pytest
from test_accounts_in_one_file import make_pdf

from mono.db import connect

OLD = """Statement Ending 07/22/2024
synchronybank.com   Synchrony Bank
Certificate of Deposit   Number   Ending Balance
9 MONTH CD   {n}   {end}
9 MONTH CD - XXXXXXXX{n}
Certificate Summary
Date   Description   Amount   Interest Summary
04/23/2024   Beginning Balance   $1,000.00   Description   Amount
07/22/2024   Ending Balance   {end}   Interest Rate   4.000%
Maturity Date   02/15/2025   Interest Paid YTD   $9.00
9 MONTH CD - XXXXXXXX{n} (continued)
Post   Effective   Description   Amount   Balance
04/23/2024   Beginning Balance   $1,000.00
05/15/2024   05/15/2024   INTEREST ADDED   $4.00   $1,004.00
06/14/2024   06/14/2024   INTEREST ADDED   $5.00   $1,009.00
{rows}
07/22/2024   Ending Balance   {end}
"""
plain = OLD.format(n="1111", end="$1,009.00", rows="")
shut = OLD.format(n="2222", end="$0.00", rows="07/15/2024   07/15/2024   CLSE OUT W/D   $1,009.00   $0.00")


@pytest.fixture
def db(app, settings):
    conn = connect(settings.db_path)
    yield conn
    conn.close()


def savings(app):
    return app.post("/api/accounts", json={"name": "Rainy day", "type": "savings", "institution": "Synchrony", "last4": "9999"}).json()["id"]


def test_each_certificate_is_an_account_of_its_own(app):
    mine = savings(app)                                             # the only account at this bank isn't taken for it
    for n, text in enumerate((plain, shut)):
        r = app.send_file(f"{n}.pdf", make_pdf([text]))
        assert r["kind"] == "statement" and not r["needs_account"], r
    accounts = {a["name"]: a for a in app.get("/api/accounts").json()}
    assert set(accounts) == {"Rainy day", "CD 1111", "CD 2222"}
    assert accounts["CD 1111"]["held"] == 100900 and accounts["CD 2222"]["held"] == 0
    assert accounts["Rainy day"]["id"] == mine and not accounts["Rainy day"]["history"]
    got = sorted((i["date"], i["amount"], i["category"]) for i in app.items() if i["account_id"] == accounts["CD 2222"]["id"])
    assert got == [("2024-05-15", 400, "Interest earned"), ("2024-06-14", 500, "Interest earned"), ("2024-07-15", -100900, "Between my accounts")]


def test_a_guessed_account_gives_way_to_the_number_printed(app, db):
    mine, r = savings(app), app.send_file("a.pdf", make_pdf([plain]))
    db.execute("UPDATE source SET account_id=?, expected=1 WHERE id=?", (mine, r["source_id"]))
    db.execute("UPDATE item SET account_id=?", (mine,))
    db.execute("UPDATE record SET data=json_set(data,'$.account_id',?)", (mine,))
    db.commit()
    assert app.post(f"/api/sources/{r['source_id']}/reread").status_code == 200
    cd = next(a["id"] for a in app.get("/api/accounts").json() if a["name"] == "CD 1111")
    assert {i["account_id"] for i in app.items()} == {cd}
    assert tuple(db.execute("SELECT account_id, expected FROM source WHERE id=?", (r["source_id"],)).fetchone()) == (cd, 0)
    db.execute("UPDATE source SET account_id=?, expected=0 WHERE id=?", (mine, r["source_id"]))      # the user's own word stays
    db.commit()
    app.post(f"/api/sources/{r['source_id']}/reread")
    assert db.execute("SELECT account_id FROM source WHERE id=?", (r["source_id"],)).fetchone()[0] == mine


def test_a_row_mint_kept_in_the_pool_counts_once(app, db):
    mint = ('"Date","Description","Original Description","Amount","Transaction Type","Category","Account Name","Labels","Notes"\n'
            '"5/15/2024","Interest Added","INTEREST ADDED","4.00","credit","Interest Income","Certificates of deposit","",""\n'
            '"5/15/2024","Interest Added","INTEREST ADDED","7.00","credit","Interest Income","Certificates of deposit","",""\n')
    pool = app.post("/api/accounts", json={"name": "Certificates of deposit", "type": "savings"}).json()["id"]
    app.send_file("transactions.csv", mint.encode())
    db.execute("UPDATE item SET account_id=?", (pool,))
    db.execute("UPDATE record SET data=json_set(data,'$.account_id',?)", (pool,))
    db.commit()
    r = app.send_file("a.pdf", make_pdf([plain]))
    cd = next(a["id"] for a in app.get("/api/accounts").json() if a["name"] == "CD 1111")
    for _ in range(2):                                              # and reading it again changes nothing
        assert sorted((i["amount"], i["account_id"] == cd) for i in app.items()) == [(400, True), (500, True), (700, False)]
        app.post(f"/api/sources/{r['source_id']}/reread")


def test_a_row_that_does_not_lead_to_its_balance_is_told(app):
    from mono.ingest.certificates import is_statement, read_statement
    assert is_statement(plain) and not is_statement(plain + "\nSAVINGS - XXXXXXXX3333\n")
    assert all(c["ok"] for c in read_statement(plain).checks)
    assert not all(c["ok"] for c in read_statement(plain.replace("$5.00", "$6.00")).checks)
