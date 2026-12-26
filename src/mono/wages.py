"""What a paycheck should have been, going by the workdays it covers and the pay rate of its time.

Pay comes in steps: the same number of workdays brings the same amount until the rate changes. Those steps
are found in the deposits themselves, so an old paycheck is held against what was paid then, not against
today's pay. Nothing is stored. A step is a reading of the deposits; only the user or a stub knows the reason.
"""
from datetime import date, timedelta
from statistics import median

LEAST = 4                                       # paychecks before a new level counts as a step
STEP = .035                                     # a smaller change is taxes or deductions, not a raise
SPREAD = .06                                    # how far off is still usual, at least
REACH = (.6, 1.45)                              # compared with the level around it, what could still be that paycheck

_day = date.fromisoformat
NOTHING = {"checks": {}, "steps": [], "groups": [], "from": None, "span": {}, "usual": 1}


def workdays(first, last):
    a, b = _day(first), _day(last)
    return sum((a + timedelta(days=n)).weekday() < 5 for n in range((b - a).days + 1))


def spans(e, start, end):
    """{payday: (first day, last day, workdays)}"""
    from .hours import periods
    if not e.get("cutoffs"):
        return {}
    return {p["payday"]: (p["first"], p["last"], workdays(p["first"], p["last"])) for p in periods(e, e["cutoffs"], e["lag"], start, end)}


def _walk(dues, near, days, level, taken):
    """Follow pay from one payday to the next while its level drifts: {payday: item}"""
    out, recent = {}, [level] * 3
    for due in dues:
        n, now = days(due), median(recent[-5:])
        fit = [(abs(i["amount"] - now * n), i["id"], i) for i in near(due) if i["id"] not in taken and REACH[0] * now * n <= i["amount"] <= REACH[1] * now * n]
        if fit:
            i = min(fit, key=lambda f: f[:2])[2]
            taken.add(i["id"])
            out[due] = i
            recent.append(i["amount"] / n)
    return out


def _cuts(per):
    """Where the level changes for good: the start of each stretch. Splits where the two sides differ most, again and again."""
    cuts, todo = [0], [(0, len(per))]
    while todo:
        a, b = todo.pop()
        best = None
        for k in range(a + LEAST, b - LEAST + 1):
            x, y = median(per[a:k]), median(per[k:b])
            if abs(y / x - 1) < STEP:
                continue
            won = sum(abs(v - median(per[a:b])) for v in per[a:b]) - sum(abs(v - x) for v in per[a:k]) - sum(abs(v - y) for v in per[k:b])
            if best is None or won > best[0]:
                best = (won, k)
        if best and best[0] > .015 * sum(per[a:b]):
            cuts.append(best[1])
            todo += [(a, best[1]), (best[1], b)]
    return sorted(cuts)


def _worth(group, n):
    """What n workdays bring at the level of these [(workdays, amount)]."""
    same = [a for d, a in group if d == n]
    if len(same) > 1:
        return round(median(same))
    count = {d: sum(x == d for x, _ in group) for d in {d for d, _ in group}}
    solid = {d for d in count if count[d] > 1}      # one alone may be the odd one, so it doesn't speak for itself
    each = {d: median(a for x, a in group if x == d) for d in (solid if len(solid) > 1 else count)}
    if len(each) > 1:                           # the next day brings a little less than the average one: taxes
        d = min(each, key=lambda d: (abs(d - n), -count[d]))
        slope = median((each[y] - each[x]) / (y - x) for x in each for y in each if x < y)
        return round(each[d] + min(max(slope, .6 * each[d] / d), 1.1 * each[d] / d) * (n - d))
    return round(median(a / d for d, a in group) * n)


_kept = {}


def learn(e, items, today=None, earlier=True):
    """See _learn. The last few answers are kept, since one page asks the same thing several times."""
    today = today or date.today().isoformat()
    key = (tuple(e.get(k) for k in ("amount", "low", "high", "every", "days", "shift", "first", "until", "early", "late", "cutoffs", "lag")), tuple((i["id"], i["date"], i["amount"]) for i in items), today, earlier)
    if key not in _kept:
        if len(_kept) > 7:
            _kept.clear()
        _kept[key] = _learn(e, items, today, earlier)
    return _kept[key]


def _learn(e, items, today, earlier):
    """{"checks": {payday: {...}}, "steps": [...], "from": the first payday found}. items: named deposits only."""
    from .expect import due_dates
    items = sorted((i for i in items if i["amount"] > 0 and i["date"] <= today), key=lambda i: (i["date"], i["id"]))
    if not items:
        return dict(NOTHING)
    begin = items[0]["date"] if earlier else e["first"]
    whole = e | {"first": _shifted(e, begin)}
    dues = [d for d in due_dates(whole, "0000", (_day(today) + timedelta(days=e["early"])).isoformat()) if d >= (_day(begin) - timedelta(days=e["late"])).isoformat()]
    if not dues:
        return dict(NOTHING)
    span = spans(whole, dues[0], (_day(today) + timedelta(days=130)).isoformat())
    usual = median(s[2] for s in span.values()) if span else 1
    days = lambda due: span[due][2] if due in span else usual
    by_day = {}
    for i in items:
        by_day.setdefault(i["date"], []).append(i)
    near = lambda due: [i for n in range(-e["early"], e["late"] + 1) for i in by_day.get((_day(due) + timedelta(days=n)).isoformat(), [])]
    ends = (e["low"], e["high"]) if e["low"] is not None else (e["amount"] * .9, e["amount"] * 1.1)
    known = [(due, i["amount"] / days(due)) for due in dues for i in near(due) if ends[0] <= i["amount"] <= ends[1]]
    if not known:
        return dict(NOTHING)
    at, taken = known[-1][0], set()
    level = median(v for _, v in known[-6:])
    found = _walk([d for d in reversed(dues) if d <= at], near, days, level, taken)
    found |= _walk([d for d in dues if d > at], near, days, level, taken)
    order = sorted(found)
    per = [found[d]["amount"] / days(d) for d in order]
    starts = _cuts(per) if len(per) >= 2 * LEAST else [0]
    steps, checks = [], {}
    for n, a in enumerate(starts):
        mine = order[a:starts[n + 1] if n + 1 < len(starts) else len(order)]
        group = [(days(d), found[d]["amount"]) for d in mine]
        off = sorted(abs(amount / _worth(group, d) - 1) for d, amount in group)
        width = min(max(SPREAD, off[int(len(off) * .8)] * 1.25), .3)
        steps.append({"first": mine[0], "last": mine[-1], "count": len(mine), "usual": _worth(group, usual), "days": usual, "width": round(width, 3),
                      "levels": {d: _worth(group, d) for d in sorted({d for d, _ in group})}, "change": None})
        if n:
            steps[-1]["change"] = round(steps[-1]["usual"] / steps[-2]["usual"] - 1, 4)
        for d in mine:
            want, i = _worth(group, days(d)), found[d]
            checks[d] = {"due": d, "days": days(d) if span else None, "item": i, "want": want, "low": round(want * (1 - width)), "high": round(want * (1 + width)), "step": n,
                         "paid_days": round(i["amount"] / want * days(d), 1) if span else None}
    return {"checks": checks, "steps": steps, "from": order[0] if order else None, "groups": [[(days(d), found[d]["amount"]) for d in order[a:b]] for a, b in zip(starts, starts[1:] + [len(order)])], "span": span, "usual": usual}


def _shifted(e, before):
    """The same schedule, begun early enough to reach back to that day."""
    from .expect import _earlier
    return min(e["first"], _earlier(e, before)) if before < e["first"] else e["first"]


def expected(found, due, days=None):
    """(amount, low, high) for any payday, at the level of its time: the latest one for those still to come. days: workdays worked, when known."""
    if not found["steps"]:
        return None
    at = max((n for n, s in enumerate(found["steps"]) if s["first"] <= due), default=0)
    group, width = found["groups"][at][-26:], found["steps"][at]["width"]
    n = days if days is not None else found["span"][due][2] if due in found["span"] else found["usual"]
    want = _worth(group, n) if n == int(n) else round(_worth(group, int(n)) * (1 - n % 1) + _worth(group, int(n) + 1) * (n % 1))
    return want, round(want * (1 - width)), round(want * (1 + width))
