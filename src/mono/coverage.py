"""Which stretches of time each account's documents cover, and which statements are missing.

Printed statements are counted by the period they close in: a month, a quarter or a year, whichever
fits how often they come. Exports cover the days between their first and last row. A statement is
missing when the ones before and after it, or the usual rhythm up to today, say there should be one. Those after
the last one that is here are `due`, each with the day it should have closed; the others are `gaps`. A card that owes nothing and isn't used often gets no
statement: where the balances, the transactions and the payments all say so, the period is `quiet` instead.
"""
import calendar
from datetime import date, timedelta
from collections import Counter, defaultdict
from statistics import median

from . import families
from .correlate import merchant_key
from .db import one, rows
from .ingest import reader_for

PRINTED = ("pdf", "text", "photo")


def _span(kind, d):
    """(start, end, label) of the month, quarter or year a day falls in."""
    if kind == "month":
        return date(d.year, d.month, 1), date(d.year, d.month, calendar.monthrange(d.year, d.month)[1]), d.strftime("%b")
    if kind == "quarter":
        q = (d.month - 1) // 3
        return date(d.year, q * 3 + 1, 1), date(d.year, q * 3 + 3, calendar.monthrange(d.year, q * 3 + 3)[1]), f"Q{q + 1}"
    return date(d.year, 1, 1), date(d.year, 12, 31), str(d.year)


def _cells(kind, year):
    first = date(year, 1, 1)
    count = {"month": 12, "quarter": 4, "year": 1}[kind]
    out, d = [], first
    for _ in range(count):
        start, end, label = _span(kind, d)
        out.append((start, end, label))
        d = end + timedelta(days=1)
    return out


def _next(closings, kind, today):
    """The days statements should have closed on since the last one, up to today. Banks move a day or so around weekends, so each
    counts only once the latest day of the month they closed on lately is past."""
    last, recent = closings[-1], closings[-12:]
    end = lambda d: calendar.monthrange(d.year, d.month)[1]
    monthly = all(end(d) - d.day <= 3 for d in recent)
    slack = 0 if monthly else min(5, max(0, *((d.day - last.day + 15) % 30 - 15 for d in recent)))
    step, n, out = {"month": 1, "quarter": 3, "year": 12}[kind], 0, []
    while True:
        n += step
        first = date(last.year + (last.month - 1 + n) // 12, (last.month - 1 + n) % 12 + 1, 1)
        day = first.replace(day=end(first) if monthly else min(last.day, end(first)))
        if day + timedelta(days=slack) > today:
            return out
        out.append(day)


def _days(ranges, start, end):
    """Days from start to end that fall in any of the ranges."""
    covered = set()
    for a, b in ranges:
        a, b = max(a, start), min(b, end)
        covered |= {a + timedelta(days=k) for k in range((b - a).days + 1)} if a <= b else set()
    return len(covered)


def _quiet(conn, a, printed, start, end, today):
    """Why there was probably no statement in a period, or None. Only for cards: the statement before closed at nothing, the next one
    opened at nothing, and no transaction or payment is known between them. The payments count because a purchase that was paid off
    again leaves nothing in the balances."""
    if a["type"] != "credit":
        return None
    before = max((p for p in printed if p["closing"] < start), key=lambda p: p["closing"], default=None)
    after = min((p for p in printed if p["closing"] > end), key=lambda p: p["closing"], default=None)
    if not before or before["closes"] != 0 or after and after["opens"] != 0:
        return None
    first, last = before["closing"].isoformat(), after["from"] if after else (today + timedelta(days=1)).isoformat()
    if one(conn, "SELECT id FROM item WHERE account_id=? AND date>? AND date<? AND merged_into IS NULL AND status!='rejected' LIMIT 1", a["id"], first, last):
        return None
    paid = Counter((merchant_key(p["merchant"]), p["account_id"]) for p in rows(conn, "SELECT p.merchant, p.account_id FROM item i JOIN item p ON p.id=i.pair_id WHERE i.account_id=? AND p.amount<0 AND p.account_id IS NOT NULL", a["id"]))
    usual = {k for k, n in paid.items() if n >= 3}
    payers = {k[1] for k in usual}
    for p in rows(conn, "SELECT merchant, account_id FROM item WHERE amount<0 AND pair_id IS NULL AND merged_into IS NULL AND status!='rejected' AND date>? AND date<?", first, last):
        if p["account_id"] in payers and (merchant_key(p["merchant"]), p["account_id"]) in usual:
            return None
    said = f"The statement before closed at 0.00 on {first}" + (f" and the next one, from {last}, starts at 0.00" if after else "")
    known = max((r["d"] for n in payers if (r := one(conn, "SELECT MAX(date) d FROM item WHERE account_id=? AND date<=? AND merged_into IS NULL AND status!='rejected'", n, today.isoformat())) and r["d"]), default=None)
    return said + (f". No purchase or payment is known since, as far as your records go ({known})" if not after and known else ". No purchase or payment is known since" if not after else ". No purchase or payment is known between them")


def _merge(s, accounts):
    """One grid for accounts that stand together: each box says how the ones open in that period are covered, the worst first."""
    mine = [a for a in accounts if a["id"] in s["ids"] and a["kind"]]
    if len(mine) < 2 or len({a["kind"] for a in mine}) > 1:
        return None
    at = {(a["id"], y["year"], n): c for a in mine for y in a["years"] for n, c in enumerate(y["cells"])}
    born = {a["id"]: min(c["from"] for y in a["years"] for c in y["cells"] if c["state"] not in ("none", "closed", "future")) for a in mine if any(c["state"] not in ("none", "closed", "future") for y in a["years"] for c in y["cells"])}
    grid = []
    for year in sorted({y["year"] for a in mine for y in a["years"]}, reverse=True):
        cells = []
        for n, (start, end, label) in enumerate(_cells(mine[0]["kind"], year)):
            every = [(a, c) for a in mine if (c := at.get((a["id"], year, n)))]
            here = [(a, c) for a, c in every if c["state"] != "closed" and born.get(a["id"], "9999") <= c["from"]]
            has = lambda s: any(c["state"] == s for _, c in here)
            state = next((s for s in ("missing", "statement", "partial", "export", "quiet", "none", "future") if has(s)), "closed" if every and all(c["state"] == "closed" for _, c in every) or not every and year > min(y["year"] for a in mine for y in a["years"]) else "future" if every and all(c["state"] in ("future", "closed") for _, c in every) else "none")
            papers = list({p["source_id"]: p for _, c in here for p in c["statements"]}.values())
            badges = [c["badge"] for _, c in here if c["badge"]]
            cells.append({"label": label, "from": start.isoformat(), "to": end.isoformat(), "state": state, "statements": papers, "share": max((c["share"] for _, c in here), default=0), "ends": any(c["ends"] for _, c in every),
                          "badge": next((b for b in ("fail", "review", "pass") if b in badges), None), "open": len(here),
                          "parts": [{"name": a["name"], "state": c["state"], "ends": c["ends"]} for a, c in here]})
        grid.append({"year": year, "cells": cells})
    shut = [a["closed_on"] for a in mine]
    return {"name": s["name"], "ids": s["ids"], "kind": mine[0]["kind"], "years": grid, "statements": len({p["source_id"] for y in grid for c in y["cells"] for p in c["statements"]}),
            "missing": [f"{m} ({a['name']})" for a in mine for m in a["missing"]], "closed_on": max(shut) if all(shut) else None}


def stretches(conn, account):
    """[(first day, last day)] each document of an account covers. A statement starts the day after its opening balance: that
    balance belongs to the statement before it, and a purchase from before that day can still be listed when it was booked late."""
    held, out = defaultdict(list), []
    for b in rows(conn, "SELECT source_id, as_of FROM balance WHERE account_id=? AND source_id IS NOT NULL AND status!='rejected'", account):
        held[b["source_id"]].append(b["as_of"])
    dated = {d["source_id"]: d for d in rows(conn, "SELECT r.source_id, MIN(i.date) first, MAX(i.date) last FROM record r JOIN link l ON l.record_id=r.id AND l.status!='rejected' JOIN item i ON i.id=l.item_id "
                                             "WHERE i.account_id=? AND r.role IN ('bank','copy') AND i.status IN ('confirmed','unconfirmed') GROUP BY r.source_id", account)}
    for s in held.keys() | dated.keys():
        ends, d = sorted(set(held.get(s, []))), dated.get(s)
        if len(ends) > 1:
            out.append(((date.fromisoformat(ends[0]) + timedelta(days=1)).isoformat(), ends[-1]))
        elif d:
            out.append((d["first"], ends[0] if ends else d["last"]))
    return sorted(out)


def coverage(conn, badges, today=None):
    today = today or date.today()
    sources = {s["id"]: s for s in rows(conn, "SELECT id, name, kind, account_id, occurred_at FROM source WHERE kind!='typed'")}
    balances = rows(conn, "SELECT source_id, section, account_id, as_of, amount FROM balance WHERE source_id IS NOT NULL AND status!='rejected'")
    dated = rows(conn, "SELECT r.source_id, json_extract(r.locator,'$.section') section, i.account_id, MIN(i.date) first, MAX(i.date) last FROM record r "
                 "JOIN link l ON l.record_id=r.id AND l.status!='rejected' JOIN item i ON i.id=l.item_id JOIN source s ON s.id=r.source_id WHERE s.kind!='typed' AND i.status IN ('confirmed','unconfirmed') AND i.account_id IS NOT NULL "
                 "GROUP BY r.source_id, section, i.account_id")
    traded = rows(conn, "SELECT t.source_id, COALESCE(n.account_id, CASE WHEN t.section IS NULL THEN s.account_id END) account_id, MIN(t.day) first, MAX(t.day) last FROM trade t JOIN source s ON s.id=t.source_id "
                  "LEFT JOIN section n ON n.source_id=t.source_id AND n.key=t.section GROUP BY t.source_id, 2")
    parts = rows(conn, "SELECT source_id, key, account_id FROM section")
    whose = {(p["source_id"], p["key"]): p["account_id"] for p in parts}
    unplaced = sum(1 for p in parts if not p["account_id"]) + sum(1 for s in sources.values() if s["kind"] == "statement" and not s["account_id"]
                                                                  and not any(p["source_id"] == s["id"] for p in parts))
    out = []
    for a in rows(conn, "SELECT a.id, a.name, a.type, a.last4, a.closed_on, n.name institution FROM account a LEFT JOIN institution n ON n.id=a.institution_id WHERE a.archived=0 ORDER BY n.name, a.name"):
        printed, exports = [], [{"source_id": t["source_id"], "name": sources[t["source_id"]]["name"], "from": t["first"], "to": t["last"]} for t in traded if t["account_id"] == a["id"] and reader_for(sources[t["source_id"]]["name"]) not in PRINTED]
        for d in dated:
            s = sources[d["source_id"]]
            if d["account_id"] != a["id"]:
                continue
            first, last = date.fromisoformat(d["first"]), date.fromisoformat(d["last"])
            if s["kind"] == "statement" and reader_for(s["name"]) in PRINTED:
                held = sorted(((date.fromisoformat(b["as_of"]), b["amount"]) for b in balances if b["source_id"] == s["id"] and (b["section"] == d["section"] or b["section"] is None)), key=lambda x: x[0])
                ends = [h[0] for h in held]
                start = ends[0] + timedelta(days=1) if len(ends) > 1 else first
                closing = ends[-1] if ends else date.fromisoformat(s["occurred_at"][:10]) if s["occurred_at"] else last
                printed.append({"source_id": s["id"], "name": s["name"], "from": min(start, first).isoformat(), "to": closing.isoformat(), "closing": closing, "opens": held[0][1] if len(held) > 1 else None, "closes": held[-1][1] if held else None,
                                "badge": badges.get(s["id"], ("none", ""))[0], "says": badges.get(s["id"], ("none", ""))[1]})
            else:
                exports.append({"source_id": s["id"], "name": s["name"], "from": d["first"], "to": d["last"]})
        # statements that hold no transactions still close a period
        for b in balances:
            s = sources.get(b["source_id"])
            if not s or s["kind"] != "statement" or reader_for(s["name"]) not in PRINTED or any(p["source_id"] == s["id"] for p in printed):
                continue
            mine = whose.get((s["id"], b["section"]), s["account_id"]) if b["section"] else (b["account_id"] or s["account_id"])
            if mine == a["id"]:
                held = sorted(((date.fromisoformat(x["as_of"]), x["amount"]) for x in balances if x["source_id"] == s["id"] and x["section"] == b["section"]), key=lambda x: x[0])
                ends = [h[0] for h in held]
                printed.append({"source_id": s["id"], "name": s["name"], "from": (ends[0] + timedelta(days=1) if len(ends) > 1 else ends[0]).isoformat(), "to": ends[-1].isoformat(),
                                "closing": ends[-1], "opens": held[0][1], "closes": held[-1][1], "badge": badges.get(s["id"], ("none", ""))[0], "says": badges.get(s["id"], ("none", ""))[1]})
        if not printed and not exports:
            out.append({**a, "kind": None, "years": [], "exports": [], "statements": 0, "missing": [], "due": [], "gaps": [], "quiet": []})
            continue
        lengths = [(date.fromisoformat(p["to"]) - date.fromisoformat(p["from"])).days for p in printed if p["from"] != p["to"]]
        cycle = median(lengths) if lengths else 30
        kind = "month" if cycle <= 45 else "quarter" if cycle <= 120 else "year"
        closings = sorted(p["closing"] for p in printed)
        expected, after = set(), []
        if closings:                                           # from the first statement to the last one the rhythm says is out by now
            after = [x for x in _next(closings, kind, today) if not a["closed_on"] or x.isoformat() <= a["closed_on"]]
            last, d = (after or closings)[-1], closings[0]
            while d <= last and not (a["closed_on"] and _span(kind, d)[0].isoformat() > a["closed_on"]):
                expected.add(_span(kind, d)[0])
                d = _span(kind, d)[1] + timedelta(days=1)
        ranges = [(date.fromisoformat(e["from"]), date.fromisoformat(e["to"])) for e in exports]
        shut = a["closed_on"] and date.fromisoformat(a["closed_on"])
        years = range(min([c.year for c in closings] + [r[0].year for r in ranges]), max([shut.year if shut else today.year] + [c.year for c in closings] + [r[1].year for r in ranges]) + 1)
        grid, missing, due, gaps, quiet = [], [], [], [], []
        for y in years:
            cells = []
            for start, end, label in _cells(kind, y):
                here = [{k: v for k, v in p.items() if k not in ("closing", "opens", "closes")} for p in printed if start <= p["closing"] <= end]
                upto = min(end, today)
                share = _days(ranges, start, upto) / ((upto - start).days + 1) if start <= today else 0
                state = "statement" if here else "missing" if start in expected else "export" if share >= .999 else "partial" if share else "closed" if shut and start > shut else "future" if start > today else "none"
                why = _quiet(conn, a, printed, start, end, today) if state == "missing" else None
                if why:
                    state = "quiet"
                    quiet.append({"label": f"{label} {y}" if kind != "year" else label, "why": why})
                if state == "missing":
                    missing.append(f"{label} {y}" if kind != "year" else label)
                    day = next((x for x in after if start <= x <= end), None)
                    due.append({"label": missing[-1], "day": day.isoformat()}) if day else gaps.append(missing[-1])
                cells.append({"label": label, "from": start.isoformat(), "to": end.isoformat(), "state": state, "statements": here, "why": why, "share": round(share, 3), "ends": bool(shut and start <= shut <= end),
                              "badge": "fail" if any(p["badge"] == "fail" for p in here) else "review" if any(p["badge"] == "review" for p in here) else "pass" if here else None})
            grid.append({"year": y, "cells": cells})
        out.append({**a, "kind": kind, "years": grid[::-1], "exports": sorted(exports, key=lambda e: e["from"]), "statements": len(printed), "missing": missing, "due": due, "gaps": gaps, "quiet": quiet,
                    "latest": max(printed, key=lambda p: p["closing"])["source_id"] if printed else None})
    return {"accounts": out, "unplaced": unplaced, "together": [t for s in families.sets(conn) if (t := _merge(s, out))]}
