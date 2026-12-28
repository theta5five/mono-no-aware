"""Investment accounts: what they held, what went in, what they earned and how much the market did.

Kept apart from spending and income, like coins: a dividend inside a retirement account isn't money to live on.
Only an account's value counts, in Accounts and Where it stands. Nothing here is stored: it is worked out from
what statements and exports say (tables holding and trade).
"""
from datetime import date, timedelta

from .continuity import anchors
from .db import one, rows
from .ingest import reader_for

MEANS = {"buy": "Bought", "sell": "Sold", "income": "Dividends and interest", "deposit": "Put in", "withdrawal": "Taken out", "fee": "Fees", "moved": "Securities moved in or out", "split": "Shares split", "other": "Not known"}
SOURCE = ("SELECT t.*, s.name source, COALESCE(n.account_id, CASE WHEN t.section IS NULL THEN s.account_id END) account_id FROM {} t JOIN source s ON s.id=t.source_id "
          "LEFT JOIN section n ON n.source_id=t.source_id AND n.key=t.section")
apart = lambda a, b: abs((date.fromisoformat(a) - date.fromisoformat(b)).days)


def _weight(t):
    """A printed statement is the fullest, then the broker's export, then what another tool copied."""
    return 0 if reader_for(t["source"]) in ("pdf", "text", "photo") else 2 if t["section"] else 1


def trades(conn, account_id=None):
    """Everything that happened, once, oldest first. The same thing in a second file is recognised by its amount, or its shares, within days."""
    found = [t for t in rows(conn, SOURCE.format("trade")) if t["account_id"] and account_id in (None, t["account_id"])]
    by_source, out = {}, []
    for t in found:
        by_source.setdefault((_weight(t), t["source_id"]), []).append(t)
    for _, mine in sorted(by_source.items(), key=lambda s: s[0]):
        free = {}
        for o in out:
            free.setdefault((o["account_id"], o["amount"] if o["amount"] else (o["symbol"], o["quantity"])), []).append(o)
        for t in sorted(mine, key=lambda t: (t["day"], t["id"])):
            same = free.get((t["account_id"], t["amount"] if t["amount"] else (t["symbol"], t["quantity"])), [])
            twin = min((o for o in same if apart(o["day"], t["day"]) <= 4), key=lambda o: ((o["symbol"] or "") != (t["symbol"] or ""), apart(o["day"], t["day"])), default=None)
            if twin:
                same.remove(twin)                           # each stands for one
            else:
                out.append(t)
    return sorted(out, key=lambda t: (t["day"], t["id"]))


def holdings(conn, account_id):
    """What the latest document that lists holdings says, largest first."""
    found = [p for p in rows(conn, SOURCE.format("holding")) if p["account_id"] == account_id]
    if not found:
        return []
    last = max((p["as_of"], p["source_id"]) for p in found)
    mine = sorted((p for p in found if (p["as_of"], p["source_id"]) == last), key=lambda p: -p["value"])
    whole = sum(p["value"] for p in mine)
    return [{k: p[k] for k in ("symbol", "name", "kind", "quantity", "price", "value", "cost", "as_of", "source_id", "source")} | {
        "gain": p["value"] - p["cost"] if p["cost"] is not None and p["symbol"] != "CASH" else None, "share": round(p["value"] / whole * 100, 1) if whole else None} for p in mine]


def _years(stops, moved, joined):
    """For each year: value at both ends, what was put in and earned, and what the market did. The last only when every day between is covered."""
    out = []
    if not stops:
        first, last = min((t["day"][:4] for t in moved), default=None), max((t["day"][:4] for t in moved), default=None)
    else:
        first, last = min([stops[0]["as_of"][:4]] + [t["day"][:4] for t in moved]), max([stops[-1]["as_of"][:4]] + [t["day"][:4] for t in moved])
    for y in range(int(last), int(first) - 1, -1) if first else []:
        if not any(s["as_of"][:4] == str(y) for s in stops) and not any(t["day"][:4] == str(y) for t in moved):
            continue
        start = next((s for s in reversed(stops) if s["as_of"] <= f"{y - 1}-12-31"), None) or next((s for s in stops if s["as_of"][:4] == str(y)), None)
        end = next((s for s in reversed(stops) if s["as_of"][:4] == str(y)), None)
        year = [t for t in moved if t["day"][:4] == str(y)]
        total = lambda *means: sum(t["amount"] or 0 for t in year if t["means"] in means)
        row = {"year": y, "opening": start and start["amount"], "closing": end and end["amount"], "until": end and end["as_of"], "in": total("deposit"), "out": total("withdrawal"), "income": total("income"), "fees": total("fee"), "moved": total("moved"), "market": None, "whole": False}
        if start and end and start["as_of"] < end["as_of"]:
            span = [k for k, s in enumerate(stops) if start["as_of"] <= s["as_of"] <= end["as_of"]]
            row["whole"] = all(joined[k] for k in span[:-1])
            if row["whole"]:
                here = lambda *means: sum(t["amount"] or 0 for t in moved if t["means"] in means and start["as_of"] < t["day"] <= end["as_of"])
                row["market"] = end["amount"] - start["amount"] - here("deposit", "withdrawal", "income", "fee", "moved")
        out.append(row)
    return out


def overview(conn, today=None):
    today = today or date.today().isoformat()
    out, every = [], trades(conn)
    for a in rows(conn, "SELECT a.id, a.name, a.closed_on, a.access, a.last4, n.name institution FROM account a LEFT JOIN institution n ON n.id=a.institution_id WHERE a.type='investment' AND a.archived=0 ORDER BY n.name, a.name"):
        mine, stops = [t for t in every if t["account_id"] == a["id"]], anchors(conn, a["id"], today)
        # Two balances are joined when one document states both, so everything between them is known. A statement also covers at least the month it ends.
        ends = {}
        for b in rows(conn, "SELECT source_id, as_of FROM balance WHERE account_id=? AND basis='statement' AND status!='rejected' AND source_id IS NOT NULL", a["id"]):
            ends.setdefault(b["source_id"], set()).add(b["as_of"])
        listed = {}
        for t in mine:
            listed.setdefault(t["source_id"], set()).add(t["day"][:7])
        month = lambda x, y: (date.fromisoformat(y) + timedelta(days=1)).day == 1 and date.fromisoformat(x) == date.fromisoformat(y).replace(day=1) - timedelta(days=1)
        joined = [any(y["as_of"] in days and (x["as_of"] in days or month(x["as_of"], y["as_of"]) and y["as_of"][:7] in listed.get(s, ())) for s, days in ends.items())
                  for x, y in zip(stops, stops[1:])] + [False]
        held = holdings(conn, a["id"])
        costs = [p["cost"] for p in held]
        out.append({**a, "holdings": held, "value": stops[-1]["amount"] if stops else None, "as_of": stops[-1]["as_of"] if stops else None, "basis": stops[-1]["basis"] if stops else None,
                    "cost": sum(costs) if costs and all(c is not None for c in costs) else None, "values": [{"day": s["as_of"], "amount": s["amount"]} for s in stops],
                    "years": _years(stops, mine, joined), "gaps": [{"from": x["as_of"], "to": y["as_of"]} for (x, y), ok in zip(zip(stops, stops[1:]), joined) if not ok],
                    "trades": [{k: t[k] for k in ("id", "day", "action", "means", "symbol", "name", "quantity", "price", "fee", "amount", "source_id", "source")} for t in reversed(mine)],
                    "unknown": sorted({" ".join(filter(None, (t["action"], t["name"]))) for t in mine if t["means"] == "other"})})
    waiting = rows(conn, "SELECT DISTINCT s.id, s.name, n.label FROM trade t JOIN source s ON s.id=t.source_id LEFT JOIN section n ON n.source_id=t.source_id AND n.key=t.section WHERE COALESCE(n.account_id, CASE WHEN t.section IS NULL THEN s.account_id END) IS NULL ORDER BY s.name, n.label")
    return {"accounts": out, "means": MEANS, "waiting": waiting}


def within(conn, source_id):
    """What one document says about investments, for its page: [{section, holdings, trades}]."""
    held, done = rows(conn, "SELECT * FROM holding WHERE source_id=? ORDER BY value DESC", source_id), rows(conn, "SELECT * FROM trade WHERE source_id=? ORDER BY day, id", source_id)
    return [{"section": k, "holdings": [p for p in held if p["section"] == k], "trades": [t for t in done if t["section"] == k]} for k in dict.fromkeys(x["section"] for x in [*held, *done])]
