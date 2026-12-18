"""Reading the books: one set of items at five levels of detail, balances, and things you own."""
import json
from datetime import date

from .categories import kind_of, kinds
from .continuity import LIVE, POSTED, anchors, chain, odometer
from .db import one, rows
from .review import lines_for
from .rules import reasons
from .trust import accepted, official

KM = {"mi": 1.609344, "km": 1.0}


def _items(conn, start, end, trust="all", asset_id=None, account_id=None, source_id=None, category=None, find=None):
    """Live items with what they count as (kind) and whether they can be relied on (true)."""
    where, args = [LIVE, "i.date BETWEEN ? AND ?"], [start, end]
    for column, value in (("asset_id", asset_id), ("account_id", account_id), ("category", category)):
        if value:
            where.append(f"i.{column}=?")
            args.append(value)
    if account_id == 0:
        where.append("i.account_id IS NULL")
    if source_id:
        where.append("EXISTS (SELECT 1 FROM link l JOIN record r ON r.id=l.record_id WHERE l.item_id=i.id AND l.status!='rejected' AND r.source_id=?)")
        args.append(source_id)
    if find:
        where.append("i.merchant LIKE ? ESCAPE '\\'")
        args.append("%" + find.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
    found = rows(conn, "SELECT i.*, a.name account, s.name asset, (SELECT COUNT(*) FROM link l JOIN record r ON r.id=l.record_id WHERE l.item_id=i.id "
                 "AND l.status!='rejected' AND r.role!='typed') documents FROM item i LEFT JOIN account a ON a.id=i.account_id LEFT JOIN asset s ON s.id=i.asset_id "
                 f"WHERE {' AND '.join(where)} ORDER BY i.date DESC, i.id DESC", *args)
    table, fine, why = kinds(conn), accepted(conn), reasons(conn)
    for i in found:
        i["kind"] = kind_of(table, i["category"], i["amount"])
        i["accepted"] = fine.get(i["id"])
        i["true"] = i["status"] == "confirmed" or bool(i["accepted"])
        i["why"] = why(i["basis"])
        i["sorted"] = json.loads(i["basis"]).get("category") in ("user", "rule")
    return [i for i in found if i["true"]] if trust == "confirmed" else found


def _sum(group):
    """A refund in an expense category lowers spending; it isn't income."""
    of = lambda *k: sum(i["amount"] for i in group if i["kind"] in k)
    return {"total": sum(i["amount"] for i in group), "confirmed": sum(i["amount"] for i in group if i["true"]),
            "out": -of("expense", "debt"), "in": of("income"), "saved": -of("saving"), "count": len(group),
            "rough": any(i.get("approx") for i in group), "unconfirmed_count": sum(not i["true"] for i in group)}


def detail_rows(conn, item, table=None):
    """An item's receipt lines plus whatever the receipt doesn't explain, so levels always add up."""
    base = {k: item[k] for k in ("date", "merchant", "currency", "status", "approx", "true", "kind", "accepted")} | {"item_id": item["id"]}
    lines = lines_for(conn, item["id"])
    out = [{**base, "id": n["id"], "description": n["description"], "quantity": n["quantity"], "amount": n["amount"],
            "category": n["category"] or item["category"], "kind": (table or {}).get(n["category"]) or item["kind"]} for n in lines]
    if rest := item["amount"] - sum(n["amount"] for n in lines):
        out.append({**base, "id": None, "description": "Not itemised" if lines else item["merchant"], "quantity": None,
                    "amount": rest, "category": item["category"]})
    return out


def explore(conn, level, start, end, trust="all", currency="USD", **only):
    everything, table = _items(conn, start, end, trust, **only), kinds(conn)
    items = [i for i in everything if i["currency"] == currency]
    if level == "month":
        groups = {}
        for i in items:
            if i["kind"] != "transfer":
                groups.setdefault(i["date"][:7], []).append(i)
        data = [{"month": k, **_sum(g)} for k, g in sorted(groups.items(), reverse=True)]
    elif level == "category":                          # receipt lines can carry their own category
        groups = {}
        for i in items:
            for r in detail_rows(conn, i, table):
                groups.setdefault(r["category"], []).append(r)
        parents = {r["name"]: r for r in rows(conn, "SELECT name, parent, need FROM category")}
        data = sorted(({"category": k, "group": (parents.get(k) or {}).get("parent") or k, "need": (parents.get(k) or {}).get("need", ""),
                        "kind": kind_of(table, k, sum(r["amount"] for r in g)), **_sum(g)} for k, g in groups.items()), key=lambda r: r["total"])
    elif level == "line":
        data = [r for i in items for r in detail_rows(conn, i, table)]
    else:
        data = items
    money_items = [i for i in items if i["kind"] != "transfer"]
    return {"level": level, "rows": data, "summary": _sum(money_items), "currency": currency,
            "other_currencies": sorted({i["currency"] for i in everything} - {currency}),
            "held": one(conn, "SELECT COUNT(*) n FROM item i WHERE held_for IS NOT NULL AND status='unconfirmed' AND date BETWEEN ? AND ?", start, end)["n"]}


def accounts(conn, today=None):
    """Best current figure for each account, and exactly what it rests on.

    Anchor = the latest balance, statement or typed. A typed one only wins while
    nothing from a document is as recent; it never becomes a transaction.
    """
    today = today or date.today().isoformat()
    out, fine = [], accepted(conn, today)
    for a in rows(conn, "SELECT a.*, n.name institution FROM account a LEFT JOIN institution n ON n.id=a.institution_id WHERE archived=0 ORDER BY n.name IS NULL, n.name, a.name"):
        history = rows(conn, "SELECT b.*, s.name source_name FROM balance b LEFT JOIN source s ON s.id=b.source_id WHERE b.account_id=? "
                       "AND b.status!='rejected' ORDER BY as_of DESC, basis='statement' DESC, b.id DESC", a["id"])
        usable = anchors(conn, a["id"], today)
        anchor = usable[-1] if usable else None
        since = rows(conn, f"SELECT id,amount,status,approx FROM item i WHERE {LIVE} AND account_id=? AND {POSTED}>? AND {POSTED}<=?", a["id"],
                     anchor["as_of"] if anchor else "", today)
        moved = sum(i["amount"] for i in since)
        told_by = anchor and anchor["source_id"] and one(conn, "SELECT name, kind, trusted FROM source WHERE id=?", anchor["source_id"])
        firm = bool(anchor and anchor["basis"] == "statement" and (anchor["status"] == "confirmed" or official(told_by) or told_by["trusted"])
                    and all(i["status"] == "confirmed" or i["id"] in fine for i in since))
        last = one(conn, "SELECT MAX(date) d FROM item WHERE account_id=?", a["id"])["d"]
        out.append({**{k: a[k] for k in ("id", "name", "type", "currency", "last4", "institution")}, "anchor": anchor, "since_count": len(since),
                    "since_amount": moved, "estimate": anchor["amount"] + moved if anchor else None,
                    "trust": "none" if not anchor else "confirmed" if firm else "estimate" if anchor["basis"] == "manual" or any(i["approx"] for i in since) else "unconfirmed",
                    "last_activity": last, "history": history[:12],
                    "chain": [{k: s[k] for k in ("state", "count", "moved", "expected", "gap")} | {
                        e: {k: s[e][k] for k in ("as_of", "amount", "basis", "source_name")} for e in ("from", "to")} for s in chain(conn, a["id"], today)][::-1][:24]})
    return out


def assets(conn):
    out = []
    for a in rows(conn, "SELECT * FROM asset ORDER BY name"):
        items = [i for i in _items(conn, "0000", "9999", asset_id=a["id"]) if i["kind"] != "transfer"]
        cats, months = {}, {}
        for i in items:
            cats.setdefault(i["category"], []).append(i)
            months.setdefault(i["date"][:7], []).append(i)
        odo = odometer(conn, a["id"])
        per = None
        if len(odo) >= 2 and odo[-1]["value"] > odo[0]["value"]:
            span = [i for i in items if odo[0]["at"][:10] < i["date"] <= odo[-1]["at"][:10]]
            distance = (odo[-1]["value"] - odo[0]["value"]) / KM[a["distance_unit"]]
            if span:
                per = {"distance": round(distance), "cents": round(-sum(i["amount"] for i in span) / distance, 1),
                       "confirmed": all(i["true"] for i in span) and odo[0]["status"] == odo[-1]["status"] == "confirmed"}
        trips = rows(conn, "SELECT id,started_at,ended_at,distance_m,data,status FROM trip WHERE asset_id=? AND status!='rejected' ORDER BY started_at DESC LIMIT 100", a["id"])
        out.append({**a, "summary": _sum(items), "categories": sorted(({"category": k, **_sum(g)} for k, g in cats.items()), key=lambda r: r["total"]),
                    "months": [{"month": k, **_sum(g)} for k, g in sorted(months.items())][-12:], "cost_per_distance": per, "odometer": odo[-10:],
                    "trips": [{**t, "data": json.loads(t["data"])} for t in trips]})
    return out
