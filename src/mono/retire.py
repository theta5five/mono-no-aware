"""What to save for retirement, from income, age and what the accounts are worth now. Worked out anew whenever one of them changes.

A calculator, not advice. The goal is a share of the last income, divided by the share of the savings used each year. The part of income
to save is the one that gets there from today's accounts: after a fall the years that are left carry more, after a gain less.

Models fill in the assumptions, and each can be changed:
- moneyguy: 80% of income, 4% taken out, prices and pay +3% a year, return 10% at age 20 and 0.1 less for each year of age. With nothing
  saved these give the savings rates the show publishes (17% from 30, 27% from 35) to within one point; the tests hold them to that.
- fidelity: savings replace 45%, Social Security is expected to bring the rest. Ten times income at 67.
  It doesn't publish its return; 6.2% is what fits the savings rates it does publish (15% from 25, 18% from 30).
"""
import re
from calendar import monthrange
from datetime import date, timedelta

from . import contributions, investments, limits, prices
from .categories import kinds
from .db import one, rows
from .ledger import _items

IN = ("Retirement contribution", "Brokerage contribution", "Saving and investing", "HSA contribution", "Extra investing on dips")
MODELS = {
    "moneyguy": {"name": "The Money Guy Show", "age": 65, "replace_pct": 80, "takeout": 4, "growth": None, "inflation": 3, "raises": 3, "rate": 25, "marks": [[30, 1], [40, 3], [50, 6.4], [60, 13.7], [65, 20]]},
    "fidelity": {"name": "Fidelity", "age": 67, "replace_pct": 45, "takeout": 4.5, "growth": 6.2, "inflation": 2.5, "raises": 4, "rate": 15, "marks": [[30, 1], [40, 3], [50, 6], [60, 8], [67, 10]]},
}


def by_age(age):
    """The Money Guy Show's return for someone of this age, held until 65: 10% at 20, 0.1 less each year, 5.5% at the lowest."""
    return max(min(10 - .1 * (age - 20), 10), 5.5)


def monthly(percent):
    """The monthly rate that comes to this much after twelve months. 7 a year is 0.565 a month, a little less than 7/12."""
    return (1 + percent / 100) ** (1 / 12) - 1


def months_between(start, end):
    a, b = date.fromisoformat(start), date.fromisoformat(end)
    return max((b.year - a.year) * 12 + b.month - a.month - (b.day < a.day), 0)


def at_age(born, age):
    """The first of the month in which that age is reached."""
    y, m = divmod(int(born[:4]) * 12 + int(born[5:7]) - 1 + round(age * 12), 12)
    return f"{y}-{m + 1:02}-01"


def needed(value, goal, months, rate, rise=0.0):
    """The first payment, made at the end of this month and raised by `rise` each month, so that value grows to goal. Below zero: enough is there."""
    if months < 1:
        return None
    grown = (1 + rate) ** months
    each = months * grown / (1 + rate) if abs(rate - rise) < 1e-12 else (grown - (1 + rise) ** months) / (rate - rise)
    return (goal - value * grown) / each


def _return(plan, day):
    """Monthly return assumed on a day. The rule by age is compounded the way its source does it, a twelfth each month."""
    if plan["growth"] is None:
        return by_age(months_between(plan["born"] + "-01", day) // 12) / 1200
    return monthly(plan["growth"])


def target(plan, income, day):
    """What is needed on the last day, in the money of that day. income: a year's, on `day`."""
    end = at_age(plan["born"], plan["age"])
    left, since = months_between(day, end), months_between(plan["set_on"], end)
    dearer = (1 + monthly(plan["inflation"])) ** since
    if plan["goal"]:
        return plan["goal"] * dearer
    last = income * (1 + monthly(plan["raises"])) ** left
    return max(last * plan["replace_pct"] / 100 - plan["other"] * 12 * dearer, 0) / (plan["takeout"] / 100)


def ask_for(plan, value, income, day, shift=0.0):
    """{even, rising, share}: the same each month, or starting lower and rising with pay, and the share of income that is."""
    left, r = months_between(day, at_age(plan["born"], plan["age"])), _return(plan, day) + shift / 1200
    goal = target(plan, income, day)
    even, rising = needed(value, goal, left, r), needed(value, goal, left, r, monthly(plan["raises"]))
    return {"even": None if even is None else round(even), "rising": None if rising is None else round(rising), "share": round(rising * 1200 / income, 1) if rising is not None and income else None}


def mark(marks, age):
    """How many times a year's income should be there at this age, between the published ages."""
    if age <= marks[0][0]:
        return round(max(marks[0][1] * age / marks[0][0], 0), 1) if age >= 20 else None
    for (a, x), (b, y) in zip(marks, marks[1:]):
        if age <= b:
            return round(x + (y - x) * (age - a) / (b - a), 1)
    return marks[-1][1]


def _worth(conn, chosen):
    """[{day, amount}] for all chosen accounts together, from the day each of them has a balance."""
    stops = {a["id"]: investments.anchors(conn, a["id"], date.today().isoformat()) for a in chosen}
    stops = {k: v for k, v in stops.items() if v}
    if not stops:
        return []
    start = max(v[0]["as_of"] for v in stops.values())
    months = {}
    for d in sorted({s["as_of"] for v in stops.values() for s in v if s["as_of"] >= start}):
        months[d[:7]] = d                               # one for each month, the last one in it
    return [{"day": d, "amount": sum([s for s in v if s["as_of"] <= d][-1]["amount"] for v in stops.values())} for d in months.values()]


def so_far(conn, chosen, today):
    """What the chosen accounts held at each month's end: {points: [{day, amount, real, held, missing}], since: [{id, name, from}]}.

    Only what statements and typed balances say. Between two of them a straight line is taken, after the last one it stays as it is, and
    before the first one the account is missing: its worth then isn't known, and what was bought back then doesn't say it. An account
    that began at nothing had nothing before. real: in today's money, by consumer prices."""
    known, dearer, since = [], prices.dearer(conn), []
    for a in chosen:
        stops = [(date.fromisoformat(s["as_of"]), s["amount"]) for s in investments.anchors(conn, a["id"], today)]
        if a["closed_on"]:
            stops = [s for s in stops if s[0] < date.fromisoformat(a["closed_on"])]
        known.append((a, stops))
    days = [d for _, stops in known for d, _ in stops]
    if not days:
        return {"points": [], "since": []}

    def held(a, stops, day):
        if a["closed_on"] and day >= date.fromisoformat(a["closed_on"]):
            return 0
        before, after = [s for s in stops if s[0] <= day], [s for s in stops if s[0] > day]
        if not before:
            return 0 if stops and stops[0][1] == 0 else None
        (d1, v1), (d2, v2) = before[-1], after[0] if after else before[-1]
        return v1 if d1 == d2 else round(v1 + (v2 - v1) * (day - d1).days / (d2 - d1).days)

    ends, first, last = [], min(days), max(days)
    y, m = first.year, first.month
    while (end := date(y + m // 12, m % 12 + 1, 1) - timedelta(days=1)) < last:
        ends.append(end)
        y, m = y + m // 12, m % 12 + 1
    points = []
    for day in ends + [last]:
        worth = [held(a, stops, day) for a, stops in known]
        total = sum(w for w in worth if w is not None)
        points.append({"day": day.isoformat(), "amount": total, "real": round(total * dearer(day.isoformat())), "held": [a["name"] for (a, _), w in zip(known, worth) if w], "missing": [a["name"] for (a, _), w in zip(known, worth) if w is None]})
    gone = {n for p in points for n in p["missing"]}
    since = [{"id": a["id"], "name": a["name"], "from": stops[0][0].isoformat() if stops else None, "closed": a["closed_on"]} for a, stops in known if a["name"] in gone]
    return {"points": points, "since": since}


def _back(day, months):
    """The same day so many months earlier, or the last one that month has."""
    y, m = divmod(int(day[:4]) * 12 + int(day[5:7]) - 1 - months, 12)
    return f"{y}-{m + 1:02}-{min(int(day[8:10]), monthrange(y, m + 1)[1]):02}"


def workplace(conn, today, span=12, trades=None):
    """What a workplace plan's statements say went in from pay over so many months: {own, employer, own_year, monthly, simple, account}, or None."""
    back, parts = _back(today, span), {"own": 0, "employer": 0, "own_year": 0}
    names, months = {}, set()
    for t in investments.trades(conn) if trades is None else trades:
        if t["means"] != "deposit" or not t["amount"] or not t["day"] > back or t["day"] > today:
            continue
        said = f"{t['action']} {t['name'] or ''}".lower()
        whose = "employer" if re.search(r"employer|company match|\bmatch\b", said) else "own" if re.search(r"salary deferral|deferral|elective|employee contribution", said) else None
        if whose:
            parts[whose] += t["amount"]
            parts["own_year"] += t["amount"] if whose == "own" and t["day"][:4] == today[:4] else 0
            names[t["account_id"]] = names.get(t["account_id"], 0) + t["amount"]
            months.add(t["day"][:7])
    if not names:
        return None
    a = one(conn, "SELECT id, name FROM account WHERE id=?", max(names, key=names.get))
    n = min(max(months_between(min(months) + "-01", today) + 1, 1), span)        # a plan that began this year isn't spread over months before it
    return parts | {"monthly": round((parts["own"] + parts["employer"]) / n), "months": n, "simple": bool(re.search(r"\bsimple\b", a["name"], re.I)), "account": a["name"]}


def _put_in(paid, trades, conn, plan, today, span):
    """What went in on average a month, over the full months before today."""
    this = today[:7] + "-01"
    seen = -sum(i["amount"] for i in paid if 1 <= months_between(i["date"][:7] + "-01", this) <= span) / span
    if plan and plan["unseen"]:
        return round(seen) + plan["unseen"]
    work = workplace(conn, today, span, trades)
    return round(seen) + (work["monthly"] if work else 0)


def choices(conn, today=None):
    """What the least each month can be made of: the yearly limits at this age, how full they are, and the match."""
    today = today or date.today().isoformat()
    plan, year = one(conn, "SELECT * FROM retirement ORDER BY id DESC LIMIT 1"), int(today[:4])
    if not plan:
        return {}
    said = {r["key"]: r["value"] for r in rows(conn, "SELECT key, value FROM step_answer")}
    work = workplace(conn, today)
    kind = plan["work_plan"] or ("simple" if work and work["simple"] else "401k" if work else "none")
    match = plan["match_pct"] if plan["match_pct"] is not None else float(said["match"]) if said.get("match") else 3 if kind in ("simple", "small") else 0
    ira = next((y for y in contributions.overview(conn, today)["years"] if y["year"] == year), None)
    hsa = -sum(i["amount"] for i in _items(conn, f"{year}-01-01", today) if i["category"] == "HSA contribution")
    caps = lambda y, age: {"year": y, "ira": contributions.limit(y, plan["born"]), "plans": {k: limits.own(k, y, age) for k in limits.PLANS}, "hsa": limits.hsa(y, False, age), "family": limits.hsa(y, True, age), "roth": limits.ROTH.get(y)}
    then = year - int(plan["born"][:4])
    return {"limits": caps(year, then), "next_limits": caps(year + 1, then + 1), "work_plan": kind, "match_pct": match, "plans": {k: v[0] for k, v in limits.PLANS.items()},
            "so_far": {"ira": ira["total"] if ira else 0, "own": work["own_year"] if work else 0, "hsa": hsa}}


def overview(conn, today=None):
    today = today or date.today().isoformat()
    accounts = rows(conn, "SELECT id, name, closed_on FROM account WHERE type='investment' AND archived=0 ORDER BY name")
    plan, table = one(conn, "SELECT * FROM retirement ORDER BY id DESC LIMIT 1"), kinds(conn)
    every, this = _items(conn, "0000", today), today[:7] + "-01"
    span, trades = plan["span"] if plan else 12, investments.trades(conn)
    year = [i for i in every if 1 <= months_between(i["date"][:7] + "-01", this) <= 12]
    skip = set(plan["skip"].split("|")) if plan else set()
    into = [i for i in every if i["category"] in IN]
    paid = [i for i in into if i["category"] not in skip]
    lately = [i for i in paid if 1 <= months_between(i["date"][:7] + "-01", this) <= span]
    seen = round(-sum(i["amount"] for i in lately) / span)
    asides = [i for i in into if 1 <= months_between(i["date"][:7] + "-01", this) <= span]
    came = sum(i["amount"] for i in year if i["amount"] > 0 and i["kind"] == "income")
    work, typed = workplace(conn, today, trades=trades), plan["unseen"] if plan else 0
    recent = work if span == 12 else workplace(conn, today, span, trades)
    unseen = typed or (recent["monthly"] if recent else 0)
    # A figure typed in by hand goes first. It is held against the statements, where a year's amount written as a month's is easy to see.
    odd = typed and work and abs(typed - work["monthly"]) > work["monthly"] * .25
    parts = {}
    for i in asides:
        parts[i["category"]] = parts.get(i["category"], 0) - i["amount"]
    out = {"unseen": unseen, "unseen_by": "you" if typed else "statements" if recent else None, "workplace": work, "recent": recent, "span": span, "odd": {"typed": typed, "yearly": abs(typed / 12 - work["monthly"]) <= work["monthly"] * .25} if odd else None,
           "seen_parts": [{"category": k, "monthly": round(v / span), "counts": k not in skip} for k, v in sorted(parts.items(), key=lambda x: -x[1])], "accounts": accounts, "plan": plan, "models": MODELS, "seen": seen, "came": came, "value": None, "as_of": None}
    ids = {int(x) for x in plan["accounts"].split("|") if x} if plan else set()
    chosen = [a for a in accounts if not ids or a["id"] in ids]
    worth, out["past"] = _worth(conn, chosen), so_far(conn, chosen, today)
    # What other investment accounts hold: not counted, but there to compare with what is missing
    apart = [w[-1]["amount"] for a in accounts if ids and a["id"] not in ids and not a["closed_on"] and (w := _worth(conn, [a]))]
    out["outside"] = sum(apart)
    if worth:
        out |= {"value": worth[-1]["amount"], "as_of": worth[-1]["day"]}
    income = (plan["income"] or came) if plan else came
    if not plan or not (income or plan["goal"]):
        return out
    end, value = at_age(plan["born"], plan["age"]), out["value"] or 0
    left, age = months_between(today, end), months_between(plan["born"] + "-01", today) / 12
    r, saving, up = _return(plan, today), seen + unseen, monthly(plan["raises"])
    dearer = (1 + monthly(plan["inflation"])) ** left
    final, need = target(plan, income, today), ask_for(plan, value, income, today)
    checks, path = [], []
    for old, new in zip(worth, worth[1:]):
        n, r_then = months_between(old["day"], new["day"]) or 1, _return(plan, new["day"])
        put = [(-i["amount"], months_between(i["date"], new["day"])) for i in paid if old["day"] < i["date"] <= new["day"]] + [(unseen, n - 1 - k) for k in range(n) if unseen]
        expected = old["amount"] * (1 + r_then) ** n + sum(a * (1 + r_then) ** m for a, m in put)
        # What the time left needs after that value, beside what it would have needed had the assumed return come true.
        checks.append({"day": new["day"], "worth": new["amount"], "put_in": sum(a for a, _ in put), "expected": round(expected), "off": round(new["amount"] - expected),
                       "need": ask_for(plan, new["amount"], income, new["day"]), "would": ask_for(plan, expected, income, new["day"])})
    # What went in, as the average of the months before each date, for every span there is to choose from
    ends = [_back(today, k) for k in range(35, 0, -1)] + [today]
    begun = min([i["date"] for i in paid] + [t["day"] for t in trades if t["means"] == "deposit" and t["day"]], default=today)
    out |= {"averages": {str(n): _put_in(paid, trades, conn, plan, today, n) for n in sorted({3, 6, 12, 24, 36, span})},
            "history": [{"month": d[:7], **{str(n): _put_in(paid, trades, conn, plan, d, n) if d >= begun else None for n in sorted({3, 6, 12, 24, 36, span})}} for d in ends]}
    planned = as_is = value
    pay, own = max(need["rising"] or 0, 0), saving
    for m in range(left + 1):
        if m % 12 == 0 or m == left:
            y, mo = divmod(int(today[:4]) * 12 + int(today[5:7]) - 1 + m, 12)
            shrink = (1 + monthly(plan["inflation"])) ** m
            path.append({"label": f"{y}-{mo + 1:02}", "planned": round(planned / shrink), "as_is": round(as_is / shrink)})
        planned, as_is, pay, own = planned * (1 + r) + pay, as_is * (1 + r) + own, pay * (1 + up), own * (1 + up)
    others = [{"shift": s, "growth": round((by_age(int(age)) if plan["growth"] is None else plan["growth"]) + s, 1), **ask_for(plan, value, income, today, s)} for s in (-2, -1, 0, 1)]
    return out | {"income": income, "end": end, "age_now": round(age, 1), "months": left, "goal": round(final / dearer), "goal_then": round(final), "need": need, "months_old": months_between(plan["born"] + "-01", today), "since": months_between(plan["set_on"], end) - left, "saving": saving, "saving_share": round(saving * 1200 / income, 1) if income else None,
                  "growth": others[2]["growth"], "path": path, "checks": checks[::-1], "others": others, "reaches": path[-1]["as_is"], "alone": round(value * (1 + r) ** left / dearer), "times": round(value * 1. / income, 1) if income else None,
                  "marks": {k: mark(m["marks"], age) for k, m in MODELS.items()}}
