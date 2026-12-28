"""Hours spent on an activity each day, and what they should bring in.

For each day, in this order: the hours the user said, a day off, what the phone saw, the usual hours.
Hours become an expected paycheck for the days it covers. It is an estimate until the deposit arrives,
and it never becomes an item. How much an hour is worth after tax is learned from earlier paychecks.
"""
from calendar import monthrange
from datetime import date, datetime, timedelta
from statistics import median

from . import regular, timeline, wages
from .db import one, rows
from .timeline import next_day, stamp

CLOSE = 20                  # minutes. A phone can't tell more exactly, so this near to the usual hours counts as them
LEARN = 12                  # paychecks to learn from
KINDS = {"work": "Job", "self": "Self-employment", "hobby": "Hobby", "home": "Home", "sleep": "Sleep", "other": "Other"}


# Holidays

def _nth(year, month, weekday, n):
    if n > 0:
        first = date(year, month, 1)
        return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))
    last = date(year, month, monthrange(year, month)[1])
    return last - timedelta(days=(last.weekday() - weekday) % 7)


def _easter(y):
    a, b, c = y % 19, y // 100, y % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    k = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = (a + 11 * h + 22 * k) // 451
    return date(y, (h + k - 7 * m + 114) // 31, (h + k - 7 * m + 114) % 31 + 1)


HOLIDAYS = {                # key: name, day of a year, moves to a workday when on a weekend
    "newyear": ("New Year’s Day", lambda y: date(y, 1, 1), True), "mlk": ("Martin Luther King Jr. Day", lambda y: _nth(y, 1, 0, 3), False),
    "presidents": ("Presidents’ Day", lambda y: _nth(y, 2, 0, 3), False), "goodfriday": ("Good Friday", lambda y: _easter(y) - timedelta(days=2), False),
    "memorial": ("Memorial Day", lambda y: _nth(y, 5, 0, -1), False), "juneteenth": ("Juneteenth", lambda y: date(y, 6, 19), True),
    "independence": ("Independence Day", lambda y: date(y, 7, 4), True), "labor": ("Labor Day", lambda y: _nth(y, 9, 0, 1), False),
    "columbus": ("Columbus or Indigenous Peoples’ Day", lambda y: _nth(y, 10, 0, 2), False), "veterans": ("Veterans Day", lambda y: date(y, 11, 11), True),
    "thanksgiving": ("Thanksgiving", lambda y: _nth(y, 11, 3, 4), False), "dayafter": ("Day after Thanksgiving", lambda y: _nth(y, 11, 3, 4) + timedelta(days=1), False),
    "xmaseve": ("Christmas Eve", lambda y: date(y, 12, 24), False), "christmas": ("Christmas Day", lambda y: date(y, 12, 25), True), "nyeve": ("New Year’s Eve", lambda y: date(y, 12, 31), False),
}
COMMON = "newyear,memorial,independence,labor,thanksgiving,christmas"


def holidays(keys, first, last):
    out = {}
    for key in (k for k in (keys or "").split(",") if k in HOLIDAYS):
        name, on_, moves = HOLIDAYS[key]
        for y in range(int(first[:4]) - 1, int(last[:4]) + 2):
            d = on_(y)
            if moves:
                d += timedelta(days={5: -1, 6: 1}.get(d.weekday(), 0))
            if first <= d.isoformat() <= last:
                out[d.isoformat()] = name
    return out


# Usual hours

def usuals(conn):
    return rows(conn, "SELECT * FROM usual ORDER BY activity_id, start")


def _min(clock):
    return int(clock[:2]) * 60 + int(clock[3:])


def length(p):
    """Paid minutes of one usual day."""
    return max(0, ((_min(p["stop"]) - _min(p["start"])) % 1440 or 1440) - p["unpaid"])


def on(plans, day, ever=False):
    """The usual hours that hold that day. ever: also before they were set up, to compare with old paychecks."""
    weekday = str(date.fromisoformat(day).weekday())
    return [p for p in plans if weekday in p["weekdays"].split(",") and (ever or p["first"] <= day) and (not p["until"] or day <= p["until"])]


def window(p, day):
    return stamp(day, p["start"]), stamp(day if p["stop"] > p["start"] else next_day(day), p["stop"])


def offs(conn, first, last, activity_id=None):
    """{(activity, day): {name, minutes, id}}: holidays, and days off the user entered, which count more."""
    out, plans = {}, usuals(conn)
    for a in rows(conn, "SELECT * FROM activity WHERE holidays!='' AND (? IS NULL OR id=?)", activity_id, activity_id):
        for day, name in holidays(a["holidays"], first, last).items():
            usual = sum(length(p) for p in on([p for p in plans if p["activity_id"] == a["id"]], day, ever=True))
            out[a["id"], day] = {"name": name, "minutes": usual if a["holiday_paid"] else 0, "id": None}
    for o in rows(conn, "SELECT * FROM day_off WHERE day>=? AND day<=? AND (? IS NULL OR activity_id=?)", first, last, activity_id, activity_id):
        out[o["activity_id"], o["day"]] = {"name": o["name"], "minutes": o["minutes"], "id": o["id"]}
    return out


# What each day counts for

def days(conn, activity_id, first, last, today=None, now=None, ever=False):
    """[{day, count, paid_off, how, usual, seen, ...}]. how: said, off, seen, usual, away or none. Minutes throughout."""
    now = now or int(datetime.now().timestamp())
    today = today or date.today().isoformat()
    plans, off = [p for p in usuals(conn) if p["activity_id"] == activity_id], offs(conn, first, last, activity_id)
    seen, known, said, near, told = {}, [], {}, {}, {}
    if first <= today and one(conn, "SELECT 1 x WHERE EXISTS (SELECT 1 FROM fix) OR EXISTS (SELECT 1 FROM past)"):
        known = [s for s in timeline.segments(conn, first, min(last, today), now) if s["by"] != "usual"]
        for s in known:
            for d in {timeline.day_of(s["start"]), timeline.day_of(s["end"])}:
                near.setdefault(d, []).append(s)
            if s["type"] == "stay" and s["activity_id"] == activity_id:
                began = max(s["began"], first)                  # a night shift belongs to the day it began
                seen[began] = seen.get(began, 0) + (s["end"] - s["start"]) / 60
                told[began] = s.get("app")
    for x in rows(conn, "SELECT * FROM stretch WHERE activity_id=? AND day>=? AND day<=? ORDER BY start", activity_id, first, last):
        said.setdefault(x["day"], []).append(x)
    out, day = [], first
    while day <= last:
        mine, o, entries = on(plans, day, ever), off.get((activity_id, day)), said.get(day, [])
        usual, there = sum(length(p) for p in mine), round(seen.get(day, 0))
        breaks = sum(p["unpaid"] for p in mine)
        net = there - breaks if there >= 300 else there
        need = have = 0
        for p in mine:
            start, end = window(p, day)
            need += end - start
            around = {id(s): s for d in _span(next_day(day, -1), next_day(day)) for s in near.get(d, ())}
            have += sum(max(0, min(s["end"], end) - max(s["start"], start)) for s in around.values())
        covered, over = need > 0 and have >= .9 * need, day < today or (day == today and bool(mine) and all(window(p, day)[1] <= now for p in mine))
        whole, more = [x for x in entries if x["whole"]], sum(x["minutes"] for x in entries if not x["whole"])
        look = None
        if whole:
            how, count = "said", whole[-1]["minutes"]
        elif o:
            how, count = "off", net if net >= 60 else 0
            look = f"{o['name']}, but you were there" if net >= 60 else None
        elif there >= 15 and (over or not mine) and (covered or not mine or net >= usual - CLOSE):
            how, count = "seen", usual if usual and abs(net - usual) <= CLOSE else net
            look = "Not the usual hours" if usual and abs(net - usual) > 60 else None
        elif mine and over and covered and there < 15:
            how, count, look = "away", 0, "A usual day, but the phone was elsewhere"
        elif mine:
            how, count = "usual", usual
            look = "The phone saw only part of this day" if over and there >= 15 else None
        else:
            how, count = "none", 0
        out.append({"day": day, "count": count + more, "paid_off": o["minutes"] if o and not whole else 0, "more": more, "how": "said" if how == "none" and more else how, "usual": usual, "seen": there if there or covered else None,
                    "off": o and o["name"], "off_id": o and o["id"], "look": look, "app": told.get(day) if how in ("seen", "off") else None, "note": "; ".join(x["note"] for x in entries if x["note"]), "ahead": day > today})
        day = next_day(day)
    return out


def _units(found, overtime, first):
    """Minutes that are paid, time and a half counted as such. Weeks begin on Sunday."""
    week, total, by_day = None, 0, {}
    for d in found:
        when = date.fromisoformat(d["day"])
        sunday = when - timedelta(days=(when.weekday() + 1) % 7)
        if sunday != week:
            week, total = sunday, 0
        over = max(0, total + d["count"] - max(total, overtime * 60)) if overtime else 0
        total += d["count"]
        if d["day"] >= first:
            by_day[d["day"]] = d["count"] + over * .5 + d["paid_off"]
    return by_day


# Pay periods

def periods(e, cutoffs, lag, start, end):
    """[{first, last, payday}] with paydays from start to end. e says when it is paid, like an expectation.

    Paid on the 15th for work up to the 10th, and on the last day for work up to the 25th: cutoffs '10,25'.
    """
    from .expect import EVERY, _workday, due_dates
    lo, hi = next_day(start, -70), next_day(end, 10)
    plain = due_dates(e | {"shift": None, "until": None, "first": min(e["first"], lo) if e["every"] == "twice" else e["first"]}, lo, hi)
    cuts, out = [int(c) for c in cutoffs.split(",") if c], []
    slots = [int(x) for x in (e.get("days") or "15,31").split(",")] if e["every"] == "twice" else [int(e["first"][8:])]
    for d in plain:
        when = date.fromisoformat(d)
        if EVERY[e["every"]][1]:
            last = when - timedelta(days=lag)
            first = last - timedelta(days=EVERY[e["every"]][1] - 1)
        else:
            full = monthrange(when.year, when.month)[1]
            n = min(range(len(slots)), key=lambda n: abs(min(slots[n], full) - when.day))
            cut = cuts[n] if n < len(cuts) else cuts[-1]
            y, m = divmod(when.year * 12 + when.month - 1 - (cut > slots[n]), 12)
            last, first = date(y, m + 1, min(cut, monthrange(y, m + 1)[1])), None
        out.append({"first": first and first.isoformat(), "last": last.isoformat(), "payday": _workday(when, e.get("shift")).isoformat()})
    for a, b in zip(out, out[1:]):
        b["first"] = b["first"] or next_day(a["last"])
    return [p for p in out if p["first"] and p["first"] <= p["last"] and start <= p["payday"] <= end and (not e["until"] or p["payday"] <= e["until"])]


def plans(conn, activity_id=None):
    return rows(conn, "SELECT p.*, a.name activity, a.kind FROM pay_plan p JOIN activity a ON a.id=p.activity_id WHERE ? IS NULL OR a.id=? ORDER BY a.position, a.id", activity_id, activity_id)


def _keep(conn, employer, today):
    """What is left of gross pay, going by the latest stubs. Those over 13 months old had other taxes, so they say nothing about now."""
    found = [s for s in regular.stubs(conn) if s["gross"] and s["date"] >= next_day(today, -400) and 0 < s["net"] <= s["gross"] and (not employer or employer.lower() in s["text"])]
    return round(median(s["net"] / s["gross"] for s in sorted(found, key=lambda s: s["date"])[-6:]) * 1000) if found else None


def worth(paid, units):
    """What that many minutes should bring in, learned from [(minutes, amount)], oldest first: (amount, how)."""
    paid = [(u, a) for u, a in paid if u > 0][-LEARN:]
    if len(paid) < 3 or units <= 0:
        return None, None
    same = [a for u, a in paid if abs(u - units) <= 30]
    if len(same) > 1:
        return int(median(same[-3:])), "same"
    mu, ma = sum(u for u, _ in paid) / len(paid), sum(a for _, a in paid) / len(paid)
    spread = sum((u - mu) ** 2 for u, _ in paid)
    slope = sum((u - mu) * (a - ma) for u, a in paid) / spread if spread > 60 ** 2 else 0
    if spread > 60 ** 2 and max(a for _, a in paid) - min(a for _, a in paid) <= .02 * ma:
        return int(median(a for _, a in paid)), "same"          # a salary: the hours don't matter
    if not .5 * ma / mu <= slope <= 1.5 * ma / mu:              # too few different lengths to tell: by the hour
        slope = ma / mu
    return max(0, int(ma + slope * (units - mu))), "learned"


def pay(conn, plan, today=None, now=None, items=None, back=6, ahead=2):
    """Every pay period of an activity with a paycheck rule: hours, what they should bring, and what came."""
    from .expect import _items
    today = today or date.today().isoformat()
    e = next(iter(regular.load(conn, plan["regular_id"])), None)
    if not e:
        return None
    items = _items(conn) if items is None else items
    slots = regular.run(conn, e, items, today)[0]
    every = periods(e, plan["cutoffs"], plan["lag"], next_day(today, -230), next_day(today, 125))
    if not every:
        return {"periods": [], "rule": e}
    found = days(conn, plan["activity_id"], next_day(every[0]["first"], -7), every[-1]["last"], today, now, ever=True)
    units = _units(found, plan["overtime"], every[0]["first"])
    by_day = {d["day"]: d for d in found}
    keep, learned = plan["keep"] or _keep(conn, e["employer"], today), []
    for p in every:
        p["days"] = [by_day[d] for d in _span(p["first"], p["last"])]
        p["units"] = sum(units[d["day"]] for d in p["days"])
        x = slots.get(p["payday"])
        p["came"] = x and {k: x["item"][k] for k in ("id", "date", "amount")}
        if x:
            learned.append((p["units"], x["item"]["amount"]))
    said = {a["item_id"] for a in rows(conn, "SELECT item_id FROM regular_answer WHERE regular_id=? AND said!='yes'", e["rule_id"])}
    steps = wages.learn(e, [i for i in items if regular.named(e, i) and i["id"] not in said], today, earlier=False) if e["learns"] else wages.NOTHING
    usual_day = max((d["usual"] for d in found), default=0)
    newest = max((i["date"] for i in items if not e["account_id"] or i["account_id"] == e["account_id"]), default="")
    for p in every:
        before = [(q["units"], q["came"]["amount"]) for q in every if q["came"] and q["payday"] < p["payday"]] if p["came"] else learned
        level = None if plan["rate"] or not steps["steps"] else wages.expected(steps, p["payday"], _worked(p["days"], usual_day))
        gross = round(plan["rate"] * p["units"] / 60) if plan["rate"] else None
        if gross is not None and keep:
            p["amount"], p["by"] = round(gross * keep / 1000), "rate"
        elif level:
            (p["amount"], p["low"], p["high"]), p["by"] = level, "level"
        else:
            p["amount"], p["by"] = worth(before, p["units"])
            if p["amount"] is None and p["units"] and gross is not None:
                p["amount"], p["by"] = gross, "gross"
            elif p["amount"] is None and p["units"]:
                p["amount"], p["by"] = e["amount"], "rule"
        p["gross"] = gross
        done = sum(units[d["day"]] for d in p["days"] if d["day"] <= today)
        p["minutes"] = sum(d["count"] for d in p["days"])
        p["off"] = sum(d["paid_off"] for d in p["days"])
        p["so_far"] = 0 if not p["units"] or p["amount"] is None else round(p["amount"] * done / p["units"])
        p["state"] = "paid" if p["came"] else "coming" if p["first"] > today else "open" if p["last"] >= today else "owed" if next_day(p["payday"], e["late"]) >= min(today, newest) else "missing"
        p["look"] = sum(bool(d["look"]) for d in p["days"])
        p["said"] = sum(d["how"] == "said" for d in p["days"])
    past, ahead_ = [p for p in every if p["first"] <= today], [p for p in every if p["first"] > today]
    return {"rule": e, "keep": keep, "learned": len(learned[-LEARN:]), "periods": (past[-back:] + ahead_[:ahead])[::-1], "every": every,
            "owed": sum(p["so_far"] for p in past if p["state"] in ("open", "owed")), "closed": sum(p["so_far"] for p in past if p["state"] == "owed")}


def _worked(found, usual_day):
    """Workdays a paycheck covers. Only what the user said about a day changes the count: pay went on when the phone was elsewhere."""
    n = 0
    for d in found:
        plain = date.fromisoformat(d["day"]).weekday() < 5
        full = d["usual"] or usual_day
        if full and (d["how"] == "said" or d["off_id"]):
            n += round((d["count"] + d["paid_off"]) / full * 4) / 4
        else:
            n += plain
    return n


def _span(first, last):
    out = []
    while first <= last:
        out.append(first)
        first = next_day(first)
    return out


def expected(conn, items=None, today=None):
    """{(rule, payday): amount} from hours, for the paychecks still to come. Coming up and the forecast use it."""
    out = {}
    for plan in plans(conn):
        if plan["regular_id"] and (found := pay(conn, plan, today, items=items)):
            out |= {(plan["regular_id"], p["payday"]): p["amount"] for p in found["every"] if p["amount"] and p["units"] and not p["came"] and p["by"] != "rule"}
    return out


# Money tied to an activity

def money(conn, activity_id, since="0000"):
    """What it brought in and what it cost: items tied to it, and the paychecks its rule found."""
    from .continuity import LIVE
    found = {i["id"]: i | {"by": "you"} for i in rows(conn, f"SELECT i.id, i.date, i.amount, i.merchant, i.currency, i.category, i.status FROM item_activity x JOIN item i ON i.id=x.item_id WHERE x.activity_id=? AND {LIVE} AND i.date>=?", activity_id, since)}
    elsewhere = {r["item_id"] for r in rows(conn, "SELECT item_id FROM item_activity WHERE activity_id!=?", activity_id)}
    for plan in plans(conn, activity_id):
        e = next(iter(regular.load(conn, plan["regular_id"])), None) if plan["regular_id"] else None
        for x in regular.run(conn, e)[0].values() if e else ():
            i = x["item"]
            if i["id"] not in found and i["id"] not in elsewhere and i["date"] >= since:
                found[i["id"]] = {k: i[k] for k in ("id", "date", "amount", "merchant", "currency", "category", "status")} | {"by": "rule"}
    items = sorted(found.values(), key=lambda i: (i["date"], i["id"]), reverse=True)
    return {"items": items, "in": sum(i["amount"] for i in items if i["amount"] > 0), "out": sum(i["amount"] for i in items if i["amount"] < 0)}


def billed(conn, plan, today=None, now=None):
    """Work without a payday: everything worked so far at its rate, minus the income tied to it."""
    today = today or date.today().isoformat()
    if not plan["rate"]:
        return None
    firsts = [r["d"] for r in rows(conn, "SELECT MIN(day) d FROM stretch WHERE activity_id=? UNION ALL SELECT MIN(first) FROM usual WHERE activity_id=?", plan["activity_id"], plan["activity_id"]) if r["d"]]
    seen = one(conn, "SELECT MIN(f.tst) t FROM fix f WHERE EXISTS (SELECT 1 FROM spot WHERE activity_id=?)", plan["activity_id"])["t"]
    if seen:
        firsts.append(timeline.day_of(seen))
    if not firsts or min(firsts) > today:
        return {"since": None, "minutes": 0, "earned": 0, "paid": 0, "owed": 0}
    first = max(min(firsts), next_day(today, -1830))
    minutes = sum(_units(days(conn, plan["activity_id"], first, today, today, now), plan["overtime"], first).values())
    earned, paid = round(plan["rate"] * minutes / 60), money(conn, plan["activity_id"], first)["in"]
    return {"since": first, "minutes": round(minutes), "earned": earned, "paid": paid, "owed": max(0, earned - paid)}


def totals(conn, first, last, now=None):
    """{activity id, 'trip:mode', 'place' or 'unknown': seconds}, with a part per day. Timeless hours the user said replace what was seen."""
    now = now or int(datetime.now().timestamp())
    today = timeline.day_of(now)
    last, by = min(last, today), {}
    if first > last:
        return {"sums": {}, "days": {}, "guessed": 0}
    guessed, per = 0, {d: {} for d in _span(first, last)}
    for s in timeline.segments(conn, first, last, now):
        key = f"trip:{s['mode']}" if s["type"] == "trip" and not s["activity_id"] else s["activity_id"] or (f"name:{s['label']}" if s.get("app") == "Life Cycle" else "place")
        at = s["start"]
        while at < s["end"]:
            day = timeline.day_of(at)
            until = min(s["end"], stamp(next_day(day)))
            per[day][key] = per[day].get(key, 0) + until - at
            guessed += (until - at) * (s["by"] == "usual")
            at = until
    home = {a["id"] for a in rows(conn, "SELECT id FROM activity WHERE kind='home'")}
    for x in rows(conn, "SELECT activity_id, day, SUM(minutes) m, MAX(whole) w FROM stretch WHERE start IS NULL AND day>=? AND day<=? GROUP BY activity_id, day, whole", first, last):
        d = per[x["day"]]
        more = x["m"] * 60 - (d.get(x["activity_id"], 0) if x["w"] else 0)
        if more > 0:                                            # it happened somewhere: taken from time at home first
            d[x["activity_id"]] = d.get(x["activity_id"], 0) + more
            for h in [h for h in d if h in home] + ["place"]:
                take = min(more, d.get(h, 0))
                if take:
                    d[h] -= take
                    more -= take
    for day, d in per.items():
        whole = min(now, stamp(next_day(day))) - stamp(day)
        if (left := whole - sum(d.values())) > 60:
            d["unknown"] = left
        for k, v in d.items():
            by[k] = by.get(k, 0) + v
    return {"sums": by, "days": per, "guessed": guessed}
