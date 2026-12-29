"""What should happen: bills, pay, subscriptions, one-off plans.

An expectation is a statement about the future. It never counts as something that happened and
never touches an item or a balance. When a matching item arrives the two are put side by side.
That match is worked out each time, so a new file or a correction changes it by itself.

What was expected for each date is written down beforehand (`prediction`), so changing an
expectation later doesn't make old guesses look better than they were.
"""
from calendar import monthrange
from datetime import date, timedelta
from statistics import median

from . import regular
from .categories import kinds
from .continuity import LIVE
from .correlate import merchant_key, similar
from .db import insert, now, one, rows, update

EVERY = {"once": ("once", 0, 0, 30), "weekly": ("every week", 7, 0, 2), "2weeks": ("every 2 weeks", 14, 0, 4),
         "twice": ("twice a month", 0, 0, 7), "monthly": ("every month", 0, 1, 10), "2months": ("every 2 months", 0, 2, 12), "quarterly": ("every 3 months", 0, 3, 15), "halfyear": ("every 6 months", 0, 6, 20), "yearly": ("every year", 0, 12, 45), "2years": ("every 2 years", 0, 24, 45), "3years": ("every 3 years", 0, 36, 45)}      # says, days, months, how far off still counts
FROM_PATTERN = {"weekly": "weekly", "every 2 weeks": "2weeks", "monthly": "monthly", "quarterly": "quarterly", "every 6 months": "halfyear", "yearly": "yearly"}
AHEAD = 45                                                      # days for which predictions are written down
COVERS = {"2months": 2, "quarterly": 3, "halfyear": 6, "yearly": 12, "2years": 24, "3years": 36}


def _workday(when, shift):
    """A day on a weekend moves to the Friday before or the Monday after, when the user says so."""
    if shift == "before" and when.weekday() > 4:
        return when - timedelta(days=when.weekday() - 4)
    if shift == "after" and when.weekday() > 4:
        return when + timedelta(days=7 - when.weekday())
    return when


def _twice(e, start, end):
    first, out = date.fromisoformat(e["first"]), []
    n = first.year * 12 + first.month - 1
    if start > e["first"]:
        n = max(n, int(start[:4]) * 12 + int(start[5:7]) - 2)
    while True:
        y, m = divmod(n, 12)
        if date(y, m + 1, 1).isoformat() > (date.fromisoformat(end) + timedelta(days=3)).isoformat():
            return sorted(set(out))
        for day in (e.get("days") or "15,31").split(","):
            when = _workday(date(y, m + 1, min(int(day), monthrange(y, m + 1)[1])), e.get("shift")).isoformat()
            if max(start, e["first"]) <= when <= end:
                out.append(when)
        n += 1


def due_dates(e, start, end):
    """Every date from start to end (both counted) on which it is due."""
    _, days, months, _ = EVERY[e["every"]]
    first, end = date.fromisoformat(e["first"]), min(end, e["until"] or end)
    if e["every"] == "twice":
        return _twice(e, start, end) if end <= "9000" else _twice(e, start, (max(first, date.fromisoformat(max(start, "2000-01-01"))) + timedelta(days=400)).isoformat())
    out, n = [], 0
    while True:
        if months:
            y, m = divmod(first.year * 12 + first.month - 1 + months * n, 12)
            when = date(y, m + 1, min(first.day, monthrange(y, m + 1)[1]))
        else:
            when = first + timedelta(days=days * n)
        plain, when = when, _workday(when, e.get("shift"))
        if when.isoformat() > end and plain.isoformat() > end:
            return out
        if start <= when.isoformat() <= end:
            out.append(when.isoformat())
        if not days and not months:
            return out
        n += 1


def load(conn, expectation_id=None):
    """Those with a rule beside them also carry what the rule looks for. A rule that is off expects nothing."""
    return rows(conn, "SELECT e.*, a.name account, r.id rule_id, r.words, r.early, r.late, r.employer_id, p.name employer FROM expectation e LEFT JOIN account a ON a.id=e.account_id LEFT JOIN regular r ON r.expectation_id=e.id "
                "LEFT JOIN employer p ON p.id=r.employer_id WHERE e.id=? OR (? IS NULL AND COALESCE(r.enabled,1)=1) ORDER BY e.id", expectation_id, expectation_id)


def fits(e, item):
    """Could this item be what was expected? Going by name, direction and account, or by its rule."""
    if e.get("rule_id"):
        return regular.could(e, item)
    if item["currency"] != e["currency"] or (item["amount"] > 0) != (e["amount"] > 0):
        return False
    if e["account_id"] and item["account_id"] and e["account_id"] != item["account_id"]:
        return False
    return merchant_key(item["merchant"]) == merchant_key(e["name"]) or similar(item["merchant"], e["name"]) >= .8


def answers(e, item):
    """Like fits, and near one of its dates. Pay on the 1st doesn't speak for pay on the 15th."""
    if not fits(e, item):
        return False
    window, day = max(e["early"], e["late"]) if e.get("rule_id") else EVERY[e["every"]][3], date.fromisoformat(item["date"])
    if item["date"] < e["first"]:                               # going back from the first date by whole steps
        e = e | {"first": _earlier(e, item["date"])}
    return bool(due_dates(e | {"until": None}, (day - timedelta(days=window)).isoformat(), (day + timedelta(days=window)).isoformat()))


def _earlier(e, before):
    _, days, months, _ = EVERY[e["every"]]
    first = date.fromisoformat(e["first"])
    if e["every"] == "twice":
        return (date.fromisoformat(before) - timedelta(days=40)).isoformat()
    if days:
        return (first - timedelta(days=days * ((first - date.fromisoformat(before)).days // days + 2))).isoformat()
    if months:
        n = first.year * 12 + first.month - 1 - months * (((first - date.fromisoformat(before)).days // (months * 28)) + 2)
        return date(n // 12, n % 12 + 1, min(first.day, 28)).isoformat()
    return e["first"]


def _near_enough(e, amount):
    if e["low"] is not None and e["high"] is not None:
        return e["low"] <= amount <= e["high"]
    return abs(amount - e["amount"]) <= max(abs(e["amount"]) * .35, 500)


def _items(conn):
    return rows(conn, f"SELECT i.id, i.date, i.amount, i.merchant, i.currency, i.account_id, i.category, i.status FROM item i WHERE {LIVE} ORDER BY i.date, i.id")


def follow(conn, today=None, ahead=AHEAD, items=None):
    """[(expectation, [{due, state, amount, item, ...}])]. One item meets at most one expected date.

    States: met, coming, late (should be here, and there is data for those days), no data (nothing covers
    those days yet, so it can't be told), skipped. "Not found" and "not looked at" are never mixed up.
    """
    today = today or date.today().isoformat()
    end = (date.fromisoformat(today) + timedelta(days=ahead)).isoformat()
    items, used, out = _items(conn) if items is None else items, set(), []
    newest = {}
    for i in items:
        newest[i["account_id"]] = max(newest.get(i["account_id"], ""), i["date"])
    said = {}
    for p in rows(conn, "SELECT * FROM prediction"):
        said[p["expectation_id"], p["due"]] = p
    from . import hours
    worked = hours.expected(conn, items, today)                 # pay that hours point to, instead of the usual amount
    for e in load(conn):
        ruled = {k: v["item"] for k, v in regular.run(conn, e, items, today)[0].items()} if e["rule_id"] else None      # one finder, so every page agrees
        window, mine = e["late"] if e["rule_id"] else EVERY[e["every"]][3], [] if e["rule_id"] else [i for i in items if _near_enough(e, i["amount"]) and fits(e, i)]
        seen_to = newest.get(e["account_id"], "") if e["account_id"] else max(newest.values(), default="")
        series = []
        for due in due_dates(e, "0000", end):
            p = said.get((e["id"], due))
            off = lambda i: abs((date.fromisoformat(i["date"]) - date.fromisoformat(due)).days)
            near = [i for i in mine if i["id"] not in used and off(i) <= window and i["date"] <= today] if ruled is None else [ruled[due]] if due in ruled and ruled[due]["id"] not in used else []
            x = {"due": due, "amount": p["amount"] if p else e["amount"], "predicted": bool(p), "prediction_id": p and p["id"], "item": None, "off": None, "days": None}
            if p and p["skipped"]:
                x["state"] = "skipped"
            elif near:
                i = min(near, key=lambda i: (off(i), abs(i["amount"] - x["amount"])))
                used.add(i["id"])
                x |= {"state": "met", "item": i, "off": i["amount"] - x["amount"], "days": (date.fromisoformat(i["date"]) - date.fromisoformat(due)).days}
            elif due > today:
                x["state"] = "coming"
            elif due < e["created_at"][:10]:
                continue                                        # nobody expected it then, so it can't be late
            else:
                last = (date.fromisoformat(due) + timedelta(days=window)).isoformat()
                x["state"] = "late" if seen_to > last else "no data"
            if x["state"] != "met" and (e["rule_id"], due) in worked:
                x |= {"amount": worked[e["rule_id"], due], "worked": True}
            series.append(x)
        out.append((e, series))
    return out


def record(conn, today=None):
    """Write down what is expected for the coming weeks, once. Past predictions are never rewritten."""
    today = today or date.today().isoformat()
    from . import hours
    end, n, worked = (date.fromisoformat(today) + timedelta(days=AHEAD)).isoformat(), 0, hours.expected(conn, today=today)
    for e in load(conn):
        have = {p["due"] for p in rows(conn, "SELECT due FROM prediction WHERE expectation_id=?", e["id"])}
        for due in due_dates(e, (date.fromisoformat(today) + timedelta(days=1)).isoformat(), end):
            if due not in have:
                insert(conn, "prediction", expectation_id=e["id"], due=due, amount=worked.get((e["rule_id"], due), e["amount"]), made_at=now())
                n += 1
    return n


def changed(conn, expectation_id, today=None):
    """After an edit, what lies ahead follows it. What was said about the past stays."""
    today = today or date.today().isoformat()
    conn.execute("DELETE FROM prediction WHERE expectation_id=? AND due>? AND skipped=0", (expectation_id, today))
    record(conn, today)


def how_well(series):
    """How far off the written-down predictions were. None until one has been met."""
    met = [x for x in series if x["state"] == "met" and x["predicted"]]
    if not met:
        return None
    return {"met": len(met), "late": sum(x["state"] == "late" for x in series), "amount_off": round(median(abs(x["off"]) for x in met)), "days_off": round(median(abs(x["days"]) for x in met))}


def overview(conn, today=None):
    today, table = today or date.today().isoformat(), kinds(conn)
    out, coming = [], []
    for e, series in follow(conn, today):
        met = [x for x in series if x["state"] == "met"]
        change = met[-1]["item"]["amount"] - met[-2]["item"]["amount"] if len(met) > 1 else 0
        ended = bool(e["until"] and e["until"] <= today) or (e["every"] == "once" and bool(met))
        ahead = [x for x in series if x["state"] == "coming"]
        out.append({**e, "says": EVERY[e["every"]][0], "kind": table.get(e["category"]) or ("income" if e["amount"] > 0 else "expense"), "ended": ended, "next": ahead[0]["due"] if ahead else next(iter(due_dates(e, (date.fromisoformat(today) + timedelta(days=1)).isoformat(), "9999-12-31" if e["every"] == "once" else (date.fromisoformat(today) + timedelta(days=370)).isoformat())), None),
                    "last": met[-1]["item"] if met else None, "change": change, "well": how_well(series), "seen": len(met),
                    "year": round(abs(e["amount"]) * {"once": 1, "weekly": 365 / 7, "2weeks": 365 / 14, "twice": 24, "monthly": 12, "quarterly": 4, "halfyear": 2, "yearly": 1}[e["every"]])})
        if not ended:
            coming += [{"id": e["id"], "name": e["name"], "account": e["account"], "account_id": e["account_id"], "category": e["category"], "kind": out[-1]["kind"], **{k: x[k] for k in ("due", "amount", "state")}, "worked": x.get("worked", False)}
                       for x in series if x["state"] in ("coming", "late", "no data", "skipped") and (x["state"] != "skipped" or x["due"] > today)]
    return {"expectations": out, "coming": sorted(coming, key=lambda x: (x["due"], x["name"])), "suggestions": suggestions(conn, today), "every": {k: v[0] for k, v in EVERY.items()}}


def suggestions(conn, today=None):
    """Charges that repeat on a steady schedule and aren't expected yet. The user decides."""
    from .closing import going
    from .forecast import recurring
    from .ledger import _items as books
    today = date.fromisoformat(today) if today else date.today()
    found = [i for i in books(conn, (today - timedelta(days=800)).isoformat(), today.isoformat()) if i["kind"] != "transfer"]
    by_id, mine, out = {i["id"]: i for i in found}, load(conn), []
    no = {r["key"] for r in rows(conn, "SELECT key FROM dismissal WHERE key LIKE 'repeat:%'")}
    for currency in {i["currency"] for i in found}:
        some = [i for i in found if i["currency"] == currency]
        for r in going(conn, recurring(some, max(date.fromisoformat(i["date"]) for i in some)), some):
            last = by_id[r["item_ids"][-1]]
            key = f"repeat:{merchant_key(r['merchant'])}:{'in' if r['amount'] > 0 else 'out'}{r['part']}"
            if key in no or any(answers(e, last) for e in mine):
                continue
            amounts = [by_id[i]["amount"] for i in r["item_ids"]]
            steady = max(amounts) - min(amounts) <= max(abs(r["amount"]) * .02, 1)
            out.append({"key": key, "name": r["merchant"], "amount": last["amount"] if steady or amounts[-1] == amounts[-2] else r["amount"], "every": FROM_PATTERN[r["cadence"]], "first": last["date"], "seen": r["seen"], "next": r["next"],
                        "category": r["category"], "account_id": last["account_id"], "account": last["account"], "currency": currency, "steady": steady, "low": None if steady else min(amounts), "high": None if steady else max(amounts)})
    from . import rare
    have = {s["key"] for s in out}
    return out + [s for s in rare.suggestions(conn, today.isoformat()) if s["key"] not in have]


def coming(conn, start, end, currency, today=None, followed=None):
    """What is still to come from start to end: [(expectation, due, amount)]. Already met, paid early or skipped ones are left out."""
    today, out = today or date.today().isoformat(), []
    reach = max((date.fromisoformat(end) - date.fromisoformat(today)).days, 0)
    for e, series in followed if followed is not None else follow(conn, today, ahead=reach):
        if e["currency"] == currency:
            out += [(e, x["due"], x["amount"]) for x in series if x["state"] == "coming" and start <= x["due"] <= end]
    return out


def covers(conn, items=None):
    """{item id: months} for what quarterly and yearly expectations were paid by, and other bills that come as rarely."""
    from . import rare
    return {i: b["months"] for b in rare.bills(conn, None) if b["spread"] for i in b["item_ids"]} | {x["item"]["id"]: COVERS[e["every"]] for e, series in follow(conn, items=items) if e["every"] in COVERS and e["spread"] for x in series if x["item"]}


def day_by_day(conn, days=90, currency="USD", today=None):
    """Where each account is heading, going only by what is expected, and all of them together with usual spending."""
    from .forecast import project
    from .ledger import accounts
    start = date.fromisoformat(today) if today else date.today()
    end, table = start + timedelta(days=days), kinds(conn)
    ahead = coming(conn, (start + timedelta(days=1)).isoformat(), end.isoformat(), currency, start.isoformat())
    held = [a for a in accounts(conn, start.isoformat()) if a["currency"] == currency and a["type"] in ("checking", "savings", "cash", "credit")]
    known = [a for a in held if a["estimate"] is not None]
    out = []
    for a in known:
        if a["type"] == "credit":
            continue
        mine = sorted((x for x in ahead if x[0]["account_id"] == a["id"]), key=lambda x: (x[1], x[2]))
        left, low, steps = a["estimate"], (a["estimate"], start.isoformat()), []
        for e, due, amount in mine:
            left += amount
            steps.append({"due": due, "name": e["name"], "amount": amount, "balance": left})
            low = min(low, (left, due))
        out.append({"id": a["id"], "name": a["name"], "now": a["estimate"], "trust": a["trust"], "lowest": low[0], "lowest_on": low[1], "end": left, "steps": steps})
    usual = sum(c["expected"] for c in project(conn, 1, "all", currency, start)["categories"]) / 30.4
    # Money moving between the user's own accounts changes nothing overall.
    flows, total, with_usual, points = {}, sum(a["estimate"] for a in known), float(sum(a["estimate"] for a in known)), []
    for e, due, amount in ahead:
        if table.get(e["category"]) != "transfer":
            flows[due] = flows.get(due, 0) + amount
    from . import rare
    for b in rare.bills(conn, currency, start.isoformat()):         # not in what is usual, so on the day it falls
        for due in rare.falls(b, start.isoformat(), (end + timedelta(days=1)).isoformat(), start.isoformat()) if b["source"] != "expected" else ():
            flows[due] = flows.get(due, 0) + b["amount"]
    for n in range(days + 1):
        day = (start + timedelta(days=n)).isoformat()
        total += flows.get(day, 0)
        with_usual += flows.get(day, 0) + (usual if n else 0)
        points.append({"day": day, "known": total, "usual": round(with_usual)})
    return {"accounts": out, "points": points if known else [], "usual_per_day": round(usual), "no_account": sum(1 for e, _, _ in ahead if not e["account_id"]),
            "missing": [a["name"] for a in held if a["estimate"] is None], "learning": bool(usual)}
