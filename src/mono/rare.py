"""Bills that come less often than every month: when they fall, and what they cost per month.

A yearly bill belongs to all the months it pays for, not to the one it happens to be paid in. So every
average, range and plan counts an equal share of it each month, while the calendar and the cash balance
keep the day it really falls. Nothing is stored and no item changes.

Three things make a bill one of these: the user expects it, the user said how many months an item pays for,
or it came at least three times on such a schedule. Twice is only suggested.

Money back on such a bill, with the same category and the same months said on it, lowers it.
"""
from datetime import date, timedelta

from .categories import kinds
from .correlate import merchant_key
from .db import rows

# months it covers, shortest and longest gap in days. Yearly bills wander: a registration may be paid weeks early or late.
STEPS = [(3, 80, 101), (6, 160, 205), (12, 320, 415)]
SAYS = {12: "every year", 24: "every 2 years", 36: "every 3 years"}
EVERY = {3: "quarterly", 6: "halfyear", 12: "yearly"}
LATE = 1.25                                     # how much longer than usual it may take before it counts as stopped


def _day(text):
    return date.fromisoformat(text)


def after(day, months):
    from calendar import monthrange
    y, m = divmod(day.year * 12 + day.month - 1 + months, 12)
    return date(y, m + 1, min(day.day, monthrange(y, m + 1)[1]))


def _run(group):
    """The latest unbroken stretch of one merchant's items on one of the schedules: (months, items) or None."""
    if len(group) < 2:
        return None
    gap = lambda n: (_day(group[n]["date"]) - _day(group[n - 1]["date"])).days
    months, low, high = next((s for s in STEPS if s[1] <= gap(len(group) - 1) <= s[2]), (None, 0, 0))
    if not months:
        return None
    last, n = abs(group[-1]["amount"]), len(group) - 1
    while n > 0 and low <= gap(n) <= high and abs(abs(group[n - 1]["amount"]) - last) <= last * .35:
        n -= 1
    found = group[n:]
    if len(found) >= 3:
        return months, found
    if len(found) == 2 == len(group) and months >= 6 and abs(abs(group[0]["amount"]) - last) <= last * .15:
        return months, found
    return None


def seen(items, no=(), shut=None):
    """What repeats on such a schedule in these items: [(months, items, key)]"""
    groups, out = {}, []
    for i in items:
        groups.setdefault(merchant_key(i["merchant"]), []).append(i)
    newest = max((i["date"] for i in items), default=None)
    for name, group in groups.items():
        group.sort(key=lambda i: (i["date"], i["id"]))
        key = f"repeat:{name}:out"
        if key in no or group[-1]["covers"] or not (run := _run(group)):
            continue
        last = run[1][-1]
        if (_day(newest) - _day(last["date"])).days > run[0] * 30.44 * LATE or (shut or {}).get(last["account_id"], "9999") <= newest:
            continue
        out.append((*run, key))
    return out


def _dismissed(conn):
    return {r["key"] for r in rows(conn, "SELECT key FROM dismissal WHERE key LIKE 'repeat:%'")}


def _shut(conn):
    return {a["id"]: a["closed_on"] for a in rows(conn, "SELECT id, closed_on FROM account WHERE closed_on IS NOT NULL")}


def _books(conn, today, currency, trust="all", back=False):
    from .ledger import _items
    return [i for i in _items(conn, "0000", today, trust) if (i["amount"] > 0) == back and i["kind"] != "transfer" and (currency is None or i["currency"] == currency)]


def bills(conn, currency="USD", today=None, trust="all"):
    """[{name, category, months, amount, per_month, next, last, put_by, source, ...}], the next one first.

    put_by: what would be set aside by now, had an equal part been kept since the last one.
    source: expected (by the user), said (how long an item pays for), seen (three times or more).
    """
    from . import expect
    today = today or date.today().isoformat()
    items, table, taken, out = _books(conn, today, currency, trust), kinds(conn), set(), []
    refunds = [i for i in _books(conn, today, currency, trust, back=True) if (i["covers"] or 0) > 1]

    def add(name, category, months, amount, next_, past, source, spread=True, **more):
        taken.update(i["id"] for i in past)
        last = past[-1] if past else None
        begin = after(_day(next_), -months) if not last else _day(last["date"])
        back = [i for i in refunds if last and i["category"] == category and i["covers"] == months and i["date"] >= past[0]["date"] and i["id"] not in taken]
        taken.update(i["id"] for i in back)
        returned = sum(i["amount"] for i in back if last["date"] <= i["date"])
        if source != "expected":                    # there the user says what the next one will be
            amount = min(amount + returned, 0)
        whole = max((_day(next_) - begin).days, 1)
        gone = min(max((_day(today) - begin).days / whole, 0), 1)
        out.append({"name": name, "category": category or "Uncategorised", "kind": table.get(category) or "expense", "months": months, "says": SAYS.get(months, f"every {months} months"), "amount": amount, "per_month": round(amount / months),
                    "next": next_, "late": next_ <= today, "last": last and {k: last[k] for k in ("id", "date", "amount")}, "put_by": round(-amount * gone) if spread else 0, "source": source, "spread": spread,
                    "seen": len(past), "item_ids": [i["id"] for i in past + back], "returned": returned, "asset_id": last and last["asset_id"], **more})

    waiting = [e for e in expect.load(conn) if e["every"] in expect.COVERS and e["amount"] < 0 and (currency is None or e["currency"] == currency) and table.get(e["category"]) != "transfer"]
    if waiting:
        due = {}
        for e, day, amount in ((e, d, a) for c in {e["currency"] for e in waiting} for e, d, a in expect.coming(conn, today, (_day(today) + timedelta(days=1200)).isoformat(), c, today)):
            due.setdefault(e["id"], (day, amount))
        for e in waiting:
            past = [i for i in items if i["id"] not in taken and expect.fits(e, i) and expect._near_enough(e, i["amount"])]
            if e["id"] in due:
                add(e["name"], e["category"], expect.COVERS[e["every"]], due[e["id"]][1], due[e["id"]][0], past, "expected", bool(e["spread"]), expectation_id=e["id"], account_id=e["account_id"])
    said = {}
    for i in items:
        if i["id"] not in taken and (i["covers"] or 0) > 1:
            said.setdefault(merchant_key(i["merchant"]), []).append(i)
    for group in said.values():
        group.sort(key=lambda i: i["date"])
        last = group[-1]
        next_ = after(_day(last["date"]), last["covers"])
        if (_day(today) - next_).days <= last["covers"] * 30.44 * (LATE - 1):
            add(last["merchant"], last["category"], last["covers"], last["amount"], next_.isoformat(), group, "said", account_id=last["account_id"])
    for months, group, key in seen([i for i in items if i["id"] not in taken], _dismissed(conn), _shut(conn)):
        if len(group) >= 3:
            last = group[-1]
            add(last["merchant"], last["category"], months, last["amount"], after(_day(last["date"]), months).isoformat(), group, "seen", key=key, account_id=last["account_id"])
    return sorted(out, key=lambda b: (b["next"], b["name"]))


def falls(bill, start, end, today):
    """The days it falls on from start up to, not counting, end. One that is late is taken to come tomorrow."""
    out, n, first = [], 0, _day(bill["next"])
    while (due := after(first, bill["months"] * n)).isoformat() < end:
        n += 1
        day = due.isoformat() if due.isoformat() > today else (_day(today) + timedelta(days=1)).isoformat() if n == 1 else None
        if day and start <= day < end:
            out.append(day)
    return out


def suggestions(conn, today=None):
    """Those seen on a schedule and not expected yet, also when only twice."""
    today = today or date.today().isoformat()
    from .expect import answers, load
    mine, out = load(conn), []
    books = _books(conn, today, None)
    for currency in {i["currency"] for i in books}:
        for months, group, key in seen([i for i in books if i["currency"] == currency], _dismissed(conn), _shut(conn)):
            last, amounts = group[-1], [i["amount"] for i in group]
            if any(answers(e, last) for e in mine):
                continue
            steady = max(amounts) - min(amounts) <= max(abs(last["amount"]) * .02, 1)
            out.append({"key": key, "name": last["merchant"], "amount": last["amount"], "every": EVERY[months], "first": last["date"], "seen": len(group), "next": after(_day(last["date"]), months).isoformat(), "category": last["category"],
                        "account_id": last["account_id"], "account": last["account"], "currency": currency, "steady": steady, "low": None if steady else round(min(amounts) * 1.1), "high": None if steady else round(max(amounts) * .9)})
    return out


def overview(conn, currency="USD", today=None):
    """The bills, what they come to per month, and the next twelve months with a pot that pays for them."""
    today = today or date.today().isoformat()
    found = bills(conn, currency, today)
    even = [b for b in found if b["spread"]]
    pot, share = sum(b["put_by"] for b in even), -sum(b["amount"] / b["months"] for b in even)
    months, first = [], _day(today).replace(day=1)
    for n in range(13):
        begin, end = after(first, n), after(first, n + 1)
        due = sorted(({"name": b["name"], "due": d, "amount": b["amount"], "spread": b["spread"]} for b in found for d in falls(b, begin.isoformat(), end.isoformat(), today)), key=lambda x: x["due"])
        part = (end - _day(today)).days / (end - begin).days if n == 0 else 1
        pot += share * part + sum(x["amount"] for x in due if x["spread"])
        months.append({"month": begin.isoformat()[:7], "partial": n == 0, "bills": due, "total": sum(x["amount"] for x in due), "pot": max(round(pot), 0)})
    return {"bills": found, "per_month": round(-share), "per_year": round(-share * 12), "put_by": sum(b["put_by"] for b in even), "months": months, "guessed": sum(b["source"] == "seen" for b in found)}


def shares(conn, currency="USD", today=None):
    """For averages: (items to leave out, [(category, kind, amount per month)])."""
    even = [b for b in bills(conn, currency, today) if b["spread"]]
    return {i for b in even for i in b["item_ids"]}, [(b["category"], b["kind"], b["amount"] / b["months"]) for b in even]
