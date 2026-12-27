"""IRA contributions beside the yearly limit. All figures are invented."""
import pytest

from mono import contributions
from mono.db import connect, insert


@pytest.fixture
def conn(app, settings):
    return connect(settings.data_dir / "mono.db")


@pytest.fixture
def ira(app):
    return app.ok("/api/accounts", {"name": "My Roth IRA", "type": "investment"})["id"]


def put(conn, account, payments, text="", day="2025-12-31"):
    s = insert(conn, "source", sha256=f"x{day}{account}{len(payments)}", name="made.pdf", mime="application/pdf", path="files/none", size=1, added_at=day, kind="statement", status="read", account_id=account, occurred_at=day, text=text)
    for d, amount, year in payments:
        insert(conn, "trade", source_id=s, day=d, action="Contribution", means="deposit", name=f"{year} IRA CONTRIBUTION" if year else "", amount=amount)
    return s


def years(conn, today="2026-12-26"):
    return {y["year"]: y for y in contributions.overview(conn, today)["years"]}


def test_a_year_over_the_limit_carries_on_until_there_is_room(ira, conn):
    put(conn, ira, [(f"2024-{m:02}-24", 40000, 2024) for m in range(1, 13)], day="2024-12-31")
    text = "2025\nRetirement Contributions applied to year...   $7,500.00\n"
    put(conn, ira, [(f"2025-{m:02}-24", 60000, 2025) for m in range(1, 12)] + [("2025-12-24", 90000, 2025)], text)
    put(conn, ira, [(f"2026-{m:02}-24", 60000, 2026) for m in range(1, 12)], day="2026-11-30")
    y = years(conn)
    assert (y[2024]["count"], y[2024]["missing"], y[2024]["unused"]) == (12, [], 220000)
    assert (y[2025]["total"], y[2025]["over"], y[2025]["printed"]["agrees"]) == (750000, 50000, True)
    assert y[2025]["crossed"] == {"day": "2025-12-24", "amount": 90000, "before": 660000, "out_since": 0}
    assert y[2025]["early"] == {"amount": 180000, "count": 3, "unused": 220000}
    assert (y[2026]["carried"], y[2026]["left"]) == (50000, 0)
    assert y[2026]["coming"] == {"each": 60000, "count": 1, "total": 720000, "over": 20000, "without": 0}


def test_a_payment_counts_for_the_year_the_broker_names(ira, conn):
    put(conn, ira, [("2025-02-01", 100000, 2024), ("2025-03-01", 100000, None)])
    y = years(conn)
    assert (y[2024]["total"], y[2025]["total"], y[2025]["seen"]) == (100000, 100000, 0)


def test_what_the_broker_prints_differently_is_said(ira, conn):
    put(conn, ira, [("2025-02-01", 100000, 2025)], "2025\nRetirement Contributions applied to year...   $1,500.00\n")
    assert years(conn)[2025]["printed"]["off"] == -50000


def test_workplace_plans_stay_out(app, conn):
    b = app.ok("/api/accounts", {"name": "Simple IRA", "type": "investment"})["id"]
    put(conn, b, [("2025-02-01", 100000, None)])
    assert contributions.overview(conn, "2025-12-31")["years"] == []


def test_from_fifty_on_the_limit_is_higher():
    assert contributions.limit(2026, "1976-05") == 860000 and contributions.limit(2026, "1990-01") == 750000 and contributions.limit(1999) is None
