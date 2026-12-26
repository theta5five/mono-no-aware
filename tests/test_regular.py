"""Paychecks and other regular payments: one for each day due, extras asked about, stubs as proof. All data is invented."""
from calendar import monthrange
from datetime import date, timedelta

import pytest

from mono.expect import due_dates

TODAY = date.today()
STUB = """{who}                           Earnings Statement
Employee: Sample Person
Pay Date: {on:%m/%d/%Y}

Earnings          Rate      Hours     This Period    Year to Date
Regular          25.00      80.00        2,400.00       44,000.00
Gross Pay                                2,400.00       44,000.00

Deductions                            This Period    Year to Date
Federal Income Tax                         {tax}        4,490.00
Total Deductions                           {tax}        4,490.00

Net Pay                                 ${net}
"""


def paydays(n):
    """The last n paydays before today, oldest first: the 15th and the last day, on the workday before a weekend."""
    out, y, m = [], TODAY.year, TODAY.month
    while len(out) < n + 2:
        for d in (monthrange(y, m)[1], 15):
            when = date(y, m, d)
            while when.weekday() > 4:
                when -= timedelta(days=1)
            if when < TODAY - timedelta(days=1):
                out.append(when)
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return out[:n][::-1]


def send(app, account, *found, name="a.csv"):
    app.send_file(name, "Date,Description,Amount\n" + "".join(f"{d:%m/%d/%Y},{w},{a}\n" for d, w, a in found), account_id=account)


def pay(days, amount="2000.00"):
    return [(d, f"MOBILE DEPOSIT : REF NUMBER :{7000 + n}", amount) for n, d in enumerate(days)]


def rule(first, **more):
    return {"name": "Paycheck", "words": "mobile deposit", "low": 180000, "high": 220000, "every": "twice", "days": "15,31", "shift": "before", "first": first.isoformat(), "category": "Income", "employer": "Acme Corp", **more}


def items(app):
    return {i["date"]: i for i in app.items()}


def opened(app, n=1):
    return app.get(f"/api/regular/{n}").json()


def test_the_15th_and_the_last_day_move_to_the_workday_before():
    e = {"every": "twice", "days": "15,31", "shift": "before", "first": "2026-01-01", "until": None}
    assert due_dates(e, "2026-01-01", "2026-03-31") == ["2026-01-15", "2026-01-30", "2026-02-13", "2026-02-27", "2026-03-13", "2026-03-31"]
    assert due_dates(e | {"shift": "after"}, "2026-01-20", "2026-02-20") == ["2026-02-02", "2026-02-16"]
    assert due_dates(e | {"every": "monthly", "first": "2026-01-31"}, "2026-01-01", "2026-03-31") == ["2026-01-30", "2026-02-27", "2026-03-31"]


def test_pay_is_proposed_and_nothing_happens_until_accepted(app, checking):
    days = paydays(24)
    send(app, checking, *pay(days), (days[5] + timedelta(days=5), "MOBILE DEPOSIT : REF NUMBER :1", "300.00"))
    d = app.get("/api/regular").json()
    (p,) = d["proposals"]
    assert (p["words"], p["days"], p["shift"], p["category"], p["amount"]) == ("mobile deposit", "15,31", "before", "Pay", 200000) and p["count"]["came"] == 24 and d["rules"] == []
    assert {i["category"] for i in app.items()} == {"Uncategorised"} and app.get("/api/status").json()["proposed"][0]["name"] == "Paycheck"
    app.ok("/api/regular", {k: p[k] for k in ("name", "words", "amount", "low", "high", "every", "days", "shift", "early", "late", "first", "category", "account_id")})
    d = app.get("/api/regular").json()
    assert d["proposals"] == [] and d["rules"][0]["count"]["came"] == 24
    assert sorted(i["category"] for i in app.items()) == ["Pay"] * 24 + ["Uncategorised"]
    app.post(f"/api/decisions/{app.get('/api/decisions').json()[0]['id']}/undo")
    assert app.get("/api/regular").json()["rules"] == [] and {i["category"] for i in app.items()} == {"Uncategorised"} and app.get("/api/expectations").json()["expectations"] == []


def test_a_declined_proposal_stays_away(app, checking):
    send(app, checking, *pay(paydays(24)))
    app.ok("/api/findings/dismiss", {"key": app.get("/api/regular").json()["proposals"][0]["key"]})
    assert app.get("/api/regular").json()["proposals"] == []


def test_only_one_for_each_payday_and_the_rest_is_asked(app, checking):
    a, b, c, d = paydays(4)
    send(app, checking, *pay([a, b, c]), (d, "MOBILE DEPOSIT : REF NUMBER :9", "1500.00"), (b + timedelta(days=2), "MOBILE DEPOSIT : REF NUMBER :8", "1900.00"), (c + timedelta(days=1), "MOBILE DEPOSIT : REF NUMBER :7", "60.00"))
    app.ok("/api/regular", rule(a, decides=True))
    r, by = opened(app), items(app)
    extra, odd = by[(b + timedelta(days=2)).isoformat()], by[d.isoformat()]
    assert [x["how"] for x in r["dues"] if x["item"]] == ["unusual", "usual", "usual", "usual"] and [i["id"] for i in r["extras"]] == [extra["id"]] and r["count"]["ask"] == 2
    settled = lambda: {i["date"] for i in app.get("/api/check", params={"checked": True, "source_id": 1}).json()["new"] if i["done"]}
    assert settled() == {x.isoformat() for x in (a, b, c)}                      # the unusual one is suggested, not settled
    assert odd["category"] == "Income" and extra["category"] == "Uncategorised"
    app.ok("/api/regular/1/answer", {"ids": [extra["id"]], "said": "bonus"})
    app.ok("/api/regular/1/answer", {"ids": [odd["id"]], "said": "yes"})
    r = opened(app)
    assert r["count"]["ask"] == 0 and r["more"][0]["said"] == "bonus" and items(app)[extra["date"]]["category"] == "Bonus or commission" and len(settled()) == 5
    (e,) = app.get("/api/regular").json()["employers"]
    assert e["name"] == "Acme Corp" and sum(y["pay"] for y in e["years"]) == 4 and sum(y["bonus"] for y in e["years"]) == 190000
    assert app.get(f"/api/items/{extra['id']}").json()["regular"]["employer"] == "Acme Corp"
    app.ok("/api/regular/1/answer", {"ids": [extra["id"]], "said": None})
    assert opened(app)["count"]["ask"] == 1 and items(app)[extra["date"]]["category"] == "Uncategorised"


def test_a_stub_proves_the_deposit_even_when_it_is_unusual(app, checking):
    a, b, c = paydays(3)
    send(app, checking, *pay([a, c]), (b, "MOBILE DEPOSIT : REF NUMBER :9", "1600.00"))
    app.ok("/api/regular", rule(a, decides=True))
    assert opened(app)["dues"][-2]["how"] == "unusual"
    app.send_file("stub.txt", STUB.format(who="ACME CORP", on=b, tax="800.00", net="1,600.00"))
    x = opened(app)["dues"][-2]
    assert x["how"] == "stub" and x["stub"]["agrees"] and x["stub"]["names"] and opened(app)["count"]["proven"] == 1
    assert len(app.items()) == 3                                              # a stub is no second income
    source = next(s for s in app.get("/api/sources").json() if s["name"] == "stub.txt")
    assert any("from Acme Corp" in k["says"] for k in app.get(f"/api/sources/{source['id']}/document").json()["judged"]["checks"])
    app.send_file("other.txt", STUB.format(who="ACME CORP", on=c, tax="500.00", net="1,900.00"))
    x = opened(app)["dues"][-3]
    assert x["how"] == "usual" and not x["stub"]["agrees"] and x["stub"]["net"] == 190000 and opened(app)["count"]["proven"] == 1


def test_a_stub_from_somebody_else_proves_nothing(app, checking):
    a, b = paydays(2)
    send(app, checking, *pay([a, b]))
    app.ok("/api/regular", rule(a))
    app.ok("/api/regular", rule(a, name="Side job", words="zorp", employer="Quux Ltd"))
    app.send_file("stub.txt", STUB.format(who="QUUX LTD", on=b, tax="400.00", net="2,000.00"))
    assert opened(app)["count"]["proven"] == 0


def test_a_late_check_and_a_missing_one(app, checking):
    a, b, c, d = paydays(4)
    late = b + timedelta(days=9)
    send(app, checking, *pay([a, late, d]), (d + timedelta(days=1), "SHOP", "-5.00"))
    app.ok("/api/regular", rule(a))
    x = opened(app)["dues"][::-1]
    assert (x[1]["days"], x[1]["how"], x[2]["how"]) == (9, "usual", "missing" if (TODAY - c).days > 10 else "waiting")


def test_coming_up_follows_the_rule_and_the_rule_can_be_switched_off(app, checking):
    days = paydays(4)
    send(app, checking, *pay(days))
    app.ok("/api/regular", rule(days[0]))
    e = app.get("/api/expectations").json()
    assert e["expectations"][0]["seen"] == 4 and e["expectations"][0]["year"] == 4800000 and any(x["state"] == "coming" for x in e["coming"])
    assert app.put("/api/expectations/1", json={"name": "x", "amount": 1, "every": "monthly", "first": days[0].isoformat()}).status_code == 409
    assert app.put("/api/regular/1", json=rule(days[0], enabled=False)).status_code == 200
    assert app.get("/api/expectations").json()["expectations"] == [] and {i["category"] for i in app.items()} == {"Uncategorised"}
    assert app.put("/api/regular/1", json=rule(days[0], employer="Acme Corporation")).status_code == 200
    assert [p["name"] for p in app.get("/api/regular").json()["employers"]] == ["Acme Corporation"]              # corrected, not a second one
    assert app.delete("/api/regular/1").status_code == 200 and app.get("/api/regular").json()["rules"] == []
    app.post(f"/api/decisions/{app.get('/api/decisions').json()[0]['id']}/undo")
    assert app.get("/api/regular").json()["rules"][0]["count"]["came"] == 4


def test_changing_the_category_by_hand(app, checking):
    days = paydays(3)
    send(app, checking, *pay(days))
    app.ok("/api/regular", rule(days[0]))
    by = items(app)
    app.ok("/api/check", {"ids": [by[days[0].isoformat()]["id"]], "category": "Pay"})                 # still income, so still that paycheck
    app.ok("/api/check", {"ids": [by[days[1].isoformat()]["id"]], "category": "Between my accounts"})
    assert opened(app)["count"]["came"] == 2


@pytest.mark.parametrize("more", [{"words": " , "}, {"low": -100}, {"category": "Nope"}, {"days": "15,15"}, {"until": "2000-01-01"}, {"amount": 1}])
def test_odd_rules_are_refused(app, checking, more):
    assert app.post("/api/regular", json=rule(TODAY, **more)).status_code == 409


def test_regular_bills_work_the_same_way(app, checking):
    m = [(TODAY.replace(day=1) - timedelta(days=1)).replace(day=4)]
    send(app, checking, (m[0], "ZORP WATER 88", "-61.00"))
    app.ok("/api/regular", {"name": "Water", "words": "zorp water", "low": -7000, "high": -5000, "every": "monthly", "first": m[0].isoformat(), "category": "Water and sewer" if any(c["name"] == "Water and sewer" for c in app.get("/api/status").json()["categories"]) else "Hobbies"})
    assert opened(app)["count"]["came"] == 1 and "usually $50 to $70" in opened(app)["rule"]["says"]


def month_total(app, day, **more):
    end = f"{day.year}-{day.month:02}-{monthrange(day.year, day.month)[1]}"
    return app.get("/api/ledger", params={"level": "category", "start": f"{day.year}-{day.month:02}-01", "end": end, **more}).json()["summary"]["in"]


def month_end(n=2):
    """The last payday of a month at least n months back, and the paydays around it."""
    days = paydays(12)
    at = [k for k, d in enumerate(days) if k and k < len(days) - 1 and d.day > 20 and days[k + 1].month != d.month][-n]
    return days[at - 1], days[at], days[at + 1]


def test_a_check_cashed_in_another_month_counts_for_its_own_payday(app, checking):
    before, due, after = month_end()
    late = after + timedelta(days=5)                                         # much later than the rule looks, and the next one has come
    send(app, checking, *pay([before, after]), (late, "MOBILE DEPOSIT : REF NUMBER :9", "1980.40"))
    assert late.month != due.month
    app.ok("/api/regular", rule(before))
    item = items(app)[late.isoformat()]
    page = app.get(f"/api/items/{item['id']}").json()["regular"]
    assert page["how"] == "extra" and {"due": due.isoformat(), "taken": None} in page["paydays"]
    assert month_total(app, due) == (200000 if before.month == due.month else 0)
    app.ok("/api/regular/1/answer", {"ids": [item["id"]], "said": "yes", "due": due.isoformat()})
    page = app.get(f"/api/items/{item['id']}").json()
    assert (page["regular"]["due"], page["regular"]["month"], page["item"]["date"]) == (due.isoformat(), due.isoformat()[:7], late.isoformat())
    assert month_total(app, due) == 398040 and month_total(app, late) == 200000             # moved, not doubled
    assert month_total(app, due, lens="cash") == 200000 and month_total(app, late, lens="cash") == 398040
    spread = {m["month"]: m["in"] for m in app.get("/api/ledger", params={"level": "month", "lens": "spread"}).json()["rows"]}
    exact = {m["month"]: m["in"] for m in app.get("/api/ledger", params={"level": "month"}).json()["rows"]}
    assert exact == spread and exact[due.isoformat()[:7]] == 398040
    assert app.get("/api/accounts").status_code == 200 and opened(app)["count"]["missing"] == 0
    app.ok("/api/regular/1/answer", {"ids": [item["id"]], "said": None})
    assert month_total(app, late) == 398040


def test_a_payday_can_be_chosen_only_once_and_only_when_one_was_due(app, checking):
    a, b, c = paydays(3)
    send(app, checking, *pay([a, b, c]), (b + timedelta(days=1), "MOBILE DEPOSIT : REF NUMBER :9", "1900.00"))
    app.ok("/api/regular", rule(a))
    by, say = items(app), lambda i, **k: app.post("/api/regular/1/answer", json={"ids": [i["id"]], "said": "yes", **k}).status_code
    second, first = by[(b + timedelta(days=1)).isoformat()], by[b.isoformat()]
    assert say(second, due=(b + timedelta(days=1)).isoformat()) == 409
    assert say(second, due=b.isoformat(), said="bonus") == 409
    assert say(second, due=b.isoformat()) == 200                             # the user's word goes before what was worked out
    r = opened(app)
    assert next(x for x in r["dues"] if x["due"] == b.isoformat())["item"]["id"] == second["id"] and [i["id"] for i in r["extras"]] == [first["id"]]
    assert say(first, due=b.isoformat()) == 409


def test_a_paycheck_counts_for_the_month_with_most_of_its_workdays():
    from mono.regular import _most
    assert _most("2024-12-26", "2025-01-10") == "2025-01" and _most("2024-12-11", "2024-12-25") == "2024-12" and _most("2025-01-20", "2025-02-02") == "2025-01"


def test_a_deposit_far_from_the_usual_can_be_a_bonus(app, checking):
    a, b, c = paydays(3)
    on = b + timedelta(days=2)
    send(app, checking, *pay([a, b, c]), (on, "MOBILE DEPOSIT : REF NUMBER :9", "1000.00"), (on, "SHOP", "-4.00"))
    app.ok("/api/regular", rule(a))
    item = next(i for i in app.items() if i["amount"] == 100000)
    r = opened(app)
    assert [i["id"] for i in r["others"]] == [item["id"]] and r["count"]["ask"] == 0
    assert app.get(f"/api/items/{item['id']}").json()["regular"]["how"] == "none"
    assert app.get(f"/api/items/{next(i['id'] for i in app.items() if i['amount'] < 0)}").json()["regular"] is None
    app.ok("/api/regular/1/answer", {"ids": [item["id"]], "said": "bonus"})
    r = opened(app)
    assert r["others"] == [] and r["more"][0]["said"] == "bonus" and next(i for i in app.items() if i["id"] == item["id"])["category"] == "Bonus or commission"
    app.ok("/api/regular/1/answer", {"ids": [item["id"]], "said": "no"})
    assert app.get(f"/api/items/{item['id']}").json()["regular"]["how"] == "no"
    app.ok("/api/regular/1/answer", {"ids": [item["id"]], "said": "correction", "due": a.isoformat()})
    assert opened(app)["more"][0]["due"] == a.isoformat() and opened(app)["dues"][-1]["item"]["id"] != item["id"]


# Pay that changed over the years

def spans_for(days):
    """Workdays of each pay period: the 11th to the 25th, or the 26th to the 10th."""
    from mono.wages import spans
    e = {"every": "twice", "days": "15,31", "shift": "before", "first": days[0].isoformat(), "until": None, "cutoffs": "10,25", "lag": 5}
    return {k: v[2] for k, v in spans(e, days[0].isoformat(), days[-1].isoformat()).items()}


def raised(app, account, odd=None):
    """Two years of pay by the workday, with a raise halfway, and the rule for today's pay."""
    days = paydays(48)
    n = spans_for(days)
    cents = lambda k, d: round((150 if k < 24 else 200) * n[d.isoformat()], 2)
    send(app, account, *[(d, f"MOBILE DEPOSIT : REF NUMBER :{7000 + k}", f"{(odd or {}).get(k, cents(k, d)):.2f}") for k, d in enumerate(days)])
    r = app.ok("/api/regular", rule(days[24], low=170000, high=250000, account_id=account))["id"]
    return days, n, r


def test_earlier_pay_at_a_lower_rate_is_offered_and_joins(app, checking):
    days, n, r = raised(app, checking)
    d = app.get(f"/api/regular/{r}").json()
    assert d["count"]["came"] == 24 and d["pay"]["earlier"]["count"] == 24 and d["pay"]["earlier"]["first"] == days[0].isoformat()
    assert app.ok(f"/api/regular/{r}/earlier", {})["count"] == 24
    d = app.get(f"/api/regular/{r}").json()
    assert (d["count"]["came"], d["pay"]["earlier"], len(d["pay"]["steps"])) == (48, None, 2)
    old, new = d["pay"]["steps"]
    assert old["count"] == 24 and new["first"] == days[24].isoformat() and .25 < new["change"] < .42
    assert sum(i["category"] == "Income" for i in app.items()) == 48
    undo = app.get("/api/decisions").json()
    undo = (undo["decisions"] if isinstance(undo, dict) else undo)[0]["id"]
    app.ok(f"/api/decisions/{undo}/undo", {})
    assert app.get(f"/api/regular/{r}").json()["count"]["came"] == 24


def test_an_old_paycheck_is_held_against_the_pay_of_its_time():
    from mono import wages
    from mono.regular import match
    days = paydays(48)
    n = spans_for(days)
    e = {"name": "Paycheck", "words": "deposit", "amount": 200000, "low": 170000, "high": 250000, "every": "twice", "days": "15,31", "shift": "before", "first": days[0].isoformat(), "until": None, "early": 4, "late": 10, "account_id": None, "currency": "USD", "learns": 1, "cutoffs": "10,25", "lag": 5}
    given = [{"id": k, "date": d.isoformat(), "amount": (15000 if k < 24 else 20000) * n[d.isoformat()], "merchant": "DEPOSIT", "currency": "USD", "account_id": 1} for k, d in enumerate(days)]
    given[5]["amount"] = round(given[5]["amount"] * 1.3)                      # overtime then; an ordinary amount today
    slots, extras, _ = match(e, given)
    assert {k for k, x in ((x["item"]["id"], x) for x in slots.values()) if x["how"] == "unusual"} == {5} and len(slots) == 48 and not extras
    assert slots[days[5].isoformat()]["want"] == 15000 * n[days[5].isoformat()]
    found = wages.learn(e, given, earlier=False)
    ahead = next(d for d in sorted(found["span"]) if d > TODAY.isoformat())
    assert wages.expected(found, ahead)[0] == pytest.approx(20000 * found["span"][ahead][2], rel=.01)
    assert wages.expected(found, ahead, 8)[0] < wages.expected(found, ahead, 10)[0] < wages.expected(found, ahead, 12)[0]


def test_only_what_was_said_changes_the_workdays_of_a_paycheck():
    from mono.hours import _worked
    d = lambda day, how="usual", count=480, off_id=None, paid=0, usual=480: {"day": day, "how": how, "count": count, "off_id": off_id, "paid_off": paid, "usual": usual}
    week = [d(f"2026-06-0{n}") for n in range(1, 6)]
    assert _worked(week, 480) == 5
    assert _worked(week[:3] + [d("2026-06-04", "away", 0), d("2026-06-05", "off", 0, 7)], 480) == 4      # the phone elsewhere doesn't count, an unpaid day off does
    assert _worked(week + [d("2026-06-06", "said", 240, usual=0)], 480) == 5.5
