"""Does what we know add up over time?

Each known balance is an anchor. Between two anchors the transactions should explain the
change exactly. When they do, that stretch is proven. When they don't, the size of the gap
is a fact on its own, and usually a good clue. The same idea applies to an odometer.
"""
from datetime import date, timedelta

from .db import once, one, rows
from .text import money

# The day the bank counted it, which can be later than the purchase date on a receipt.
POSTED = ("COALESCE((SELECT COALESCE(MIN(json_extract(r.data,'$.posted')), MIN(json_extract(r.data,'$.date'))) FROM link l JOIN record r ON r.id=l.record_id "
          "WHERE l.item_id=i.id AND l.status!='rejected' AND r.role='bank'), i.date)")
LIVE = "i.status IN ('confirmed','unconfirmed') AND i.held_for IS NULL"


def anchors(conn, account_id, today):
    """One per day. A statement beats a typed amount, and the file added last beats earlier ones."""
    from .trust import official
    best, found = {}, rows(conn, "SELECT b.*, s.name source_name, s.kind source_kind FROM balance b LEFT JOIN source s ON s.id=b.source_id WHERE b.account_id=? AND "
                  "b.status!='rejected' AND b.as_of<=? ORDER BY b.basis='statement', b.status='confirmed', b.id", account_id, today)
    for b in sorted(found, key=lambda b: (b["basis"] == "statement", b["status"] == "confirmed",
                                          bool(b["source_id"]) and official({"name": b["source_name"], "kind": b["source_kind"]}), b["id"])):
        best[b["as_of"]] = b
    return [best[k] for k in sorted(best)]


def chain(conn, account_id, today=None, firm=None):
    """The stretches between known balances. `firm` picks which statements may serve as ends."""
    today = today or date.today().isoformat()
    stops = [b for b in anchors(conn, account_id, today) if not firm or (b["basis"] == "statement" and b["source_id"] and firm(b))]
    if not stops:
        return []
    items = once(conn, ("posted", account_id), lambda: rows(conn, f"SELECT i.id, i.amount, i.status, i.approx, i.merchant, {POSTED} posted FROM item i WHERE {LIVE} AND account_id=?", account_id))
    # What investments are worth changes without anything happening in the account.
    moves_by_itself = one(conn, "SELECT type FROM account WHERE id=?", account_id)["type"] == "investment"
    out = []
    for a, b in zip(stops, stops[1:]):
        between = [i for i in items if a["as_of"] < i["posted"] <= b["as_of"]]
        expected = a["amount"] + sum(i["amount"] for i in between)
        stated = a["basis"] == b["basis"] == "statement"
        gap = b["amount"] - expected
        out.append({"from": a, "to": b, "count": len(between), "moved": expected - a["amount"], "expected": expected, "gap": gap,
                    "state": "market" if moves_by_itself else ("proven" if stated else "agrees") if gap == 0 else "gap" if stated else "estimate", "item_ids": [i["id"] for i in between]})
    return out


def beside(conn, account_id, source_id, start, end):
    """The statements right before and after one: does the last closing balance equal its opening, and its closing the next opening?

    start and end: {as_of, amount}, start None when it isn't stated. Returns {before, after}, each None or
    {source_id, name, as_of, amount, agrees, days}. agrees is None when the two don't meet, so a statement between them may be missing.
    """
    others = {}
    for b in rows(conn, "SELECT b.source_id, b.as_of, b.amount, s.name FROM balance b JOIN source s ON s.id=b.source_id WHERE b.account_id=? AND b.source_id!=? AND b.basis='statement' AND b.status!='rejected' ORDER BY b.as_of, b.id", account_id, source_id):
        others.setdefault(b["source_id"], []).append(b)
    apart = lambda a, b: (date.fromisoformat(b) - date.fromisoformat(a)).days

    def judge(b, mine, days):
        met = abs(days) <= 4
        return {"source_id": b["source_id"], "name": b["name"], "as_of": b["as_of"], "amount": b["amount"], "days": days, "agrees": b["amount"] == mine["amount"] if met else None}

    before = after = None
    if start:
        ends = [b[-1] for b in others.values() if b[-1]["as_of"] < end["as_of"] and apart(b[-1]["as_of"], start["as_of"]) >= -4]
        if ends:                                            # the nearest; among those of one day, one that agrees
            b = max(ends, key=lambda b: (b["as_of"], b["amount"] == start["amount"], b["source_id"]))
            before = judge(b, start, apart(b["as_of"], start["as_of"]))
    starts = [b[0] for b in others.values() if len(b) > 1 and b[-1]["as_of"] > end["as_of"] and apart(end["as_of"], b[0]["as_of"]) >= -4]
    if starts:
        b = min(starts, key=lambda b: (b["as_of"], b["amount"] != end["amount"], b["source_id"]))
        after = judge(b, end, apart(end["as_of"], b["as_of"]))
    return {"before": before, "after": after}


def proven_items(conn, account_id, today=None):
    return {i for seg in chain(conn, account_id, today) if seg["state"] == "proven" for i in seg["item_ids"]}


def explain(conn, account_id, seg):
    """Items whose amount fits the gap. Clues for the user, not conclusions."""
    gap, found = seg["gap"], []
    near = ((date.fromisoformat(seg["from"]["as_of"]) - timedelta(days=7)).isoformat(), (date.fromisoformat(seg["to"]["as_of"]) + timedelta(days=7)).isoformat())
    for i in rows(conn, f"SELECT i.*, {POSTED} posted FROM item i WHERE i.status!='merged' AND (account_id=? OR account_id IS NULL) AND i.date BETWEEN ? AND ?", account_id, *near):
        counted = i["id"] in seg["item_ids"]
        why = None
        if counted and i["amount"] == -gap:
            why = "is counted here. It may be a duplicate, or not have happened"
        elif counted and -2 * i["amount"] == gap:
            why = "may have money in and money out the wrong way round"
        elif not counted and i["amount"] == gap:
            why = ("was left out as a possible duplicate" if i["held_for"] else "was rejected" if i["status"] == "rejected" else
                   "has no account set" if i["account_id"] is None else "falls just outside these dates")
        if why:
            found.append({"item_id": i["id"], "text": f"{i['merchant']} on {i['date']} {why}."})
    return found[:6]


def odometer(conn, asset_id):
    return rows(conn, "SELECT r.*, s.name source_name FROM reading r LEFT JOIN source s ON s.id=r.source_id WHERE r.asset_id=? AND "
                "metric='odometer_km' AND r.status!='rejected' ORDER BY at, r.id", asset_id)


def account_findings(conn, today):
    for a in rows(conn, "SELECT * FROM account WHERE archived=0"):
        for seg in chain(conn, a["id"], today):
            if seg["state"] != "gap":
                continue
            clues = explain(conn, a["id"], seg)
            start, end = seg["from"], seg["to"]
            yield {"key": f"gap:{a['id']}:{start['id']}:{end['id']}:{seg['gap']}", "kind": "balance", "account_id": a["id"],
                   "title": f"{a['name']} is off by {money(abs(seg['gap']), a['currency'])}", "amount": seg["gap"], "currency": a["currency"],
                   "detail": f"It had {money(start['amount'], a['currency'])} on {start['as_of']}. The {seg['count']} item(s) after that lead to "
                             f"{money(seg['expected'], a['currency'])}, but {end['source_name']} says {money(end['amount'], a['currency'])} on {end['as_of']}.",
                   "clues": clues or [{"item_id": None, "text": f"Something {'coming in' if seg['gap'] > 0 else 'going out'} is probably missing. "
                                       f"Check that you've added every export between {start['as_of']} and {end['as_of']}."}]}


def asset_findings(conn):
    for a in rows(conn, "SELECT * FROM asset"):
        seen = odometer(conn, a["id"])
        for x, y in zip(seen, seen[1:]):
            if y["value"] < x["value"] - 1:
                unit = 1.609344 if a["distance_unit"] == "mi" else 1
                yield {"key": f"odometer:{x['id']}:{y['id']}", "kind": "odometer", "title": f"{a['name']}'s odometer goes backwards",
                       "detail": f"It read {x['value'] / unit:,.0f} {a['distance_unit']} on {x['at'][:10]} and {y['value'] / unit:,.0f} on {y['at'][:10]}. One of them is wrong, or belongs to another car.", "clues": []}


def movement_findings(conn):
    """Nobody travels faster than an airliner. Only compares times recorded the same way (with or without a time zone)."""
    from .ingest.track import metres
    from datetime import datetime
    ends = []
    for s in rows(conn, "SELECT s.id, s.name, MIN(p.at) first, MAX(p.at) last FROM point p JOIN source s ON s.id=p.source_id WHERE p.at IS NOT NULL GROUP BY s.id"):
        spot = lambda at: one(conn, "SELECT lat,lon FROM point WHERE source_id=? AND at=? LIMIT 1", s["id"], at)
        ends.append({**s, "a": spot(s["first"]), "b": spot(s["last"])})
    for zoned in (True, False):
        line = sorted((e for e in ends if (datetime.fromisoformat(e["first"]).tzinfo is not None) == zoned), key=lambda e: e["first"])
        for x, y in zip(line, line[1:]):
            hours = (datetime.fromisoformat(y["first"]) - datetime.fromisoformat(x["last"])).total_seconds() / 3600
            far = metres((x["b"]["lat"], x["b"]["lon"]), (y["a"]["lat"], y["a"]["lon"])) / 1000
            if hours >= 0 and far > 5 and far > 1000 * max(hours, .01):
                yield {"key": f"move:{x['id']}:{y['id']}", "kind": "place", "title": f"{x['name']} and {y['name']} can't both be yours",
                       "detail": f"They are {far:,.0f} km apart but only {hours * 60:,.0f} minutes. One may be downloaded, from someone else, or have the wrong time.", "clues": []}


def time_findings(conn, today):
    odd = rows(conn, "SELECT id,name,occurred_at FROM source WHERE kind IN ('photo','receipt') AND (occurred_at<'1990' OR occurred_at>?) ORDER BY id",
               (date.fromisoformat(today) + timedelta(days=2)).isoformat())
    if odd:
        names = ", ".join(s["name"] for s in odd[:5]) + (f" and {len(odd) - 5} more" if len(odd) > 5 else "")
        yield {"key": "times:" + "-".join(str(s["id"]) for s in odd[-3:]) + f":{len(odd)}", "kind": "time", "title": f"{len(odd)} file(s) with an impossible date",
               "detail": f"The camera clock was probably wrong: {names}.", "clues": []}


def missing_findings(conn, today):
    from .forecast import recurring
    items = rows(conn, f"SELECT i.* FROM item i WHERE {LIVE} AND i.date>=? AND category NOT IN (SELECT name FROM category WHERE kind='transfer')", (date.fromisoformat(today) - timedelta(days=400)).isoformat())
    newest = {}
    for i in items:
        newest[i["account_id"]] = max(newest.get(i["account_id"], ""), i["date"])
    from .closing import going
    for r in going(conn, recurring(items, date.fromisoformat(max(newest.values())), patience=2.5), items) if items else []:
        account = next(i["account_id"] for i in items if i["id"] == r["item_ids"][-1])
        if (date.fromisoformat(newest[account]) - date.fromisoformat(r["next"])).days > 5:
            yield {"key": f"missing:{r['merchant']}:{r['next']}", "kind": "expected", "title": f"{r['merchant']} didn't show up",
                   "detail": f"It usually comes {r['cadence']} and was expected around {r['next']}, but your records run to {newest[account]} without it.", "clues": []}


def findings(conn, today=None):
    today = today or date.today().isoformat()
    quiet = {r["key"] for r in rows(conn, "SELECT key FROM dismissal")}
    from . import closing
    every = [*closing.findings(conn), *account_findings(conn, today), *asset_findings(conn), *movement_findings(conn), *time_findings(conn, today), *missing_findings(conn, today)]
    return [f for f in every if f["key"] not in quiet]
