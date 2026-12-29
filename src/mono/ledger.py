"""Reading the books: one set of items at five levels of detail, balances, and things you own."""
import json
from datetime import date

from .categories import kind_of, kinds
from .continuity import LIVE, POSTED, anchors, chain, odometer
from .db import once, one, rows
from .review import lines_for
from .rules import reasons
from .trust import accepted, official

KM = {"mi": 1.609344, "km": 1.0}


def _items(conn, start, end, trust="all", asset_id=None, account_id=None, source_id=None, category=None, find=None, way=None, low=None, high=None, chosen=None, by_month=False):
    """Live items with what they count as (kind) and whether they can be relied on (true).

    counts is the day an item counts for: its date, or with by_month a day in the month a paycheck was earned in.
    """
    from . import regular, transfers
    moved = regular.months(conn) if by_month else {}
    where, args = [LIVE, f"(i.date BETWEEN ? AND ? OR i.id IN ({','.join('?' * len(moved))}))"], [start, end, *moved]
    for column, value in (("asset_id", asset_id), ("account_id", account_id), ("category", category)):
        if value:
            where.append(f"i.{column}=?")
            args.append(value)
    if account_id == 0:
        where.append("i.account_id IS NULL")
    if source_id:
        where.append("EXISTS (SELECT 1 FROM link l JOIN record r ON r.id=l.record_id WHERE l.item_id=i.id AND l.status!='rejected' AND r.source_id=?)")
        args.append(source_id)
    if way in ("in", "out"):
        where.append("i.amount > 0" if way == "in" else "i.amount < 0")
    if low is not None:
        where.append("ABS(i.amount) >= ?")
        args.append(low)
    if high is not None:
        where.append("ABS(i.amount) <= ?")
        args.append(high)
    if chosen in ("yes", "no"):
        where.append(("" if chosen == "yes" else "NOT ") + "COALESCE(json_extract(i.basis,'$.category'),'') IN ('user','rule')")
    if find:
        where.append("i.merchant LIKE ? ESCAPE '\\'")
        args.append("%" + find.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
    found = rows(conn, "SELECT i.*, a.name account, s.name asset, (SELECT COUNT(*) FROM link l JOIN record r ON r.id=l.record_id WHERE l.item_id=i.id "
                 "AND l.status!='rejected' AND r.role!='typed') documents FROM item i LEFT JOIN account a ON a.id=i.account_id LEFT JOIN asset s ON s.id=i.asset_id "
                 f"WHERE {' AND '.join(where)} ORDER BY i.date DESC, i.id DESC", *args)
    for i in found:
        to = moved.get(i["id"])
        i["counts"] = i["date"] if not to else to["due"] if to["due"][:7] == to["month"] else to["month"] + "-01"
        i["counts_for"] = to and to["month"]
    found = [i for i in found if start <= i["counts"] <= end]
    table, fine, why, loans = kinds(conn), accepted(conn), reasons(conn), transfers.covered(conn)
    for i in found:
        i["kind"] = kind_of(table, i["category"], i["amount"])
        i["covered"] = i["kind"] == "expense" and i["amount"] < 0 and any(0 <= (date.fromisoformat(d) - date.fromisoformat(i["date"])).days <= 45 for d in loans.get(i["account_id"], ()))
        if i["covered"]:                               # the loan payment it is part of counts already
            i["kind"] = "transfer"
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
            "rough": any(i.get("approx") for i in group), "unconfirmed_count": sum(not i["true"] for i in group),
            "guessed_count": sum(not i.get("sorted", True) for i in group)}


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


LENSES = ("exact", "cash", "spread")


def as_cash(conn, items):
    """When money leaves or reaches the user's own cash. A card purchase doesn't; paying the card does."""
    types = {a["id"]: a["type"] for a in rows(conn, "SELECT id, type FROM account")}
    other = {i["id"]: i["account_id"] for i in rows(conn, "SELECT id, account_id FROM item")}
    pairs = {q[a]: q[b] for q in rows(conn, "SELECT a_id, b_id FROM question WHERE kind='transfer' AND status IN ('open','yes')") for a, b in (("a_id", "b_id"), ("b_id", "a_id"))}      # also when not answered yet
    out = []
    for i in items:
        if types.get(i["account_id"], "cash") not in ("checking", "savings", "cash"):
            continue
        if i["kind"] == "transfer":
            paid_to = types.get(other.get(i["pair_id"] or pairs.get(i["id"])))
            if i["amount"] > 0 or not (paid_to in ("credit", "loan") or i["category"] == "Credit card payment"):
                continue
            i = i | {"kind": "expense"}
        out.append(i)
    return out


def as_spread(conn, items, start, end):
    """Share an amount over the months it is for, from its own month on. The parts add up to the cent."""
    from .expect import covers
    by_rule, out = covers(conn), []
    for i in items:
        n = i["covers"] or by_rule.get(i["id"], 1)
        for k in range(n):
            y, m = divmod(int(i["counts"][:4]) * 12 + int(i["counts"][5:7]) - 1 + k, 12)
            day = i["counts"] if k == 0 else f"{y}-{m + 1:02}-01"
            if start <= day <= end:
                part = lambda cents: cents * (k + 1) // n - cents * k // n
                out.append(i | {"date": i["date"] if k == 0 else day, "counts": day, "share": (k, n), "amount": part(i["amount"])})
    return out


def explore(conn, level, start, end, trust="all", currency="USD", lens="exact", **only):
    if lens == "spread":                               # what was paid up to a year earlier can still count
        back = f"{int(start[:4]) - 3:04}{start[4:]}" if start[:4] > "0003" else start
        end = min(end, f"{date.today().isoformat()[:7]}-31")
        everything = _items(conn, back, end, trust, by_month=True, **only)
        whole = {i["id"]: i for i in everything}
        everything = as_spread(conn, everything, start, end)
    else:
        everything = _items(conn, start, end, trust, by_month=lens != "cash", **only)      # cash: the day it really came
        everything = as_cash(conn, everything) if lens == "cash" else everything
    table = kinds(conn)
    items = [i for i in everything if i["currency"] == currency]

    def detail(i):
        if "share" not in i or i["share"][1] == 1:
            return detail_rows(conn, i, table) if i["kind"] != "expense" or table.get(i["category"]) != "transfer" else [i]
        k, n = i["share"]
        return [r | {"amount": r["amount"] * (k + 1) // n - r["amount"] * k // n} for r in detail_rows(conn, whole[i["id"]], table)]
    if level == "month":
        groups = {}
        for i in items:
            if i["kind"] != "transfer":
                groups.setdefault(i["counts"][:7], []).append(i)
        data = [{"month": k, **_sum(g)} for k, g in sorted(groups.items(), reverse=True)]
    elif level == "category":                          # receipt lines can carry their own category
        groups = {}
        for i in (i for i in items if not i["covered"]):
            for r in detail(i):
                groups.setdefault(r["category"], []).append(r)
        parents = {r["name"]: r for r in rows(conn, "SELECT name, parent, need FROM category")}
        data = sorted(({"category": k, "group": (parents.get(k) or {}).get("parent") or k, "need": (parents.get(k) or {}).get("need", ""),
                        "kind": kind_of(table, k, sum(r["amount"] for r in g)), **_sum(g)} for k, g in groups.items()), key=lambda r: r["total"])
    elif level == "line":
        data = [r for i in items for r in detail_rows(conn, i, table)]
    else:
        data = items
    money_items = [i for i in items if i["kind"] != "transfer"]
    return {"level": level, "rows": data, "summary": _sum(money_items), "currency": currency, "lens": lens,
            "other_currencies": sorted({i["currency"] for i in everything} - {currency}),
            "held": one(conn, "SELECT COUNT(*) n FROM item i WHERE held_for IS NOT NULL AND status='unconfirmed' AND date BETWEEN ? AND ?", start, end)["n"]}


def accounts(conn, today=None):
    """Best current figure for each account, and exactly what it rests on.

    Anchor = the latest balance, statement or typed. A typed one only wins while
    nothing from a document is as recent; it never becomes a transaction.
    """
    today = today or date.today().isoformat()
    return [dict(a) for a in once(conn, ("accounts", today), lambda: _accounts(conn, today))]


def _accounts(conn, today):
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
        held = anchor["amount"] + moved if anchor else None
        closed = bool(a["closed_on"] and a["closed_on"] <= today)
        out.append({**{k: a[k] for k in ("id", "name", "type", "currency", "last4", "institution", "access", "closed_on")}, "anchor": anchor, "since_count": len(since),
                    "since_amount": moved, "estimate": 0 if closed else held, "held": held,
                    "trust": "confirmed" if closed else "none" if not anchor else "confirmed" if firm else "estimate" if anchor["basis"] == "manual" or any(i["approx"] for i in since) else "unconfirmed",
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
                    "trips": [{**t, "data": json.loads(t["data"])} for t in trips],
                    "values": rows(conn, "SELECT id, as_of, amount, note FROM asset_value WHERE asset_id=? ORDER BY as_of DESC, id DESC", a["id"])})
    return out
