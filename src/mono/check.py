"""Going through transactions: is the category right?

Whether an amount is right is settled by statements (criteria.py, trust.py) and hardly ever needs the
user. The category is the user's own judgement, so every one is shown until they, or a rule they told
to settle it, have said so. Recent ones come one by one; older ones in groups that share an answer.
"""
import json
from datetime import date, timedelta

from . import review, transfers
from .categories import UNKNOWN, kind_of, kinds
from .correlate import general, merchant_key
from .db import Conflict, decide, one, rows
from .rules import learn, reasons, recategorise
from .trust import accepted

RECENT = 60         # days


def _live(conn):
    return rows(conn, "SELECT i.id, i.date, i.merchant, i.amount, i.currency, i.category, i.basis, i.status, i.approx, i.held_for, i.account_id, a.name account FROM item i LEFT JOIN account a ON a.id=i.account_id "
                "WHERE i.status IN ('confirmed','unconfirmed') ORDER BY i.date DESC, i.id DESC")


def _pairs(conn, by_id):
    out = []
    for q in rows(conn, "SELECT q.id, q.a_id, q.b_id, t.name rule, COALESCE(t.decides,0) decides FROM question q LEFT JOIN transfer_rule t ON t.id=q.rule_id WHERE q.kind='transfer' AND q.status='open'"):
        if q["a_id"] in by_id and q["b_id"] in by_id:
            out.append(q)
    return out


def counts(conn, today=None):
    """What the menu shows: recent things that wait."""
    since = ((date.fromisoformat(today) if today else date.today()) - timedelta(days=RECENT)).isoformat()
    live = _live(conn)
    by_id = {i["id"]: i for i in live}
    pairs = _pairs(conn, by_id)
    in_pair = {x for q in pairs for x in (q["a_id"], q["b_id"])}
    return sum(i["date"] >= since and i["id"] not in in_pair and json.loads(i["basis"]).get("category") not in ("user", "rule") for i in live) + sum(
        not q["decides"] and by_id[q["a_id"]]["date"] >= since for q in pairs)


def overview(conn, source_id=None, checked=False, today=None):
    today = today or date.today().isoformat()
    since = (date.fromisoformat(today) - timedelta(days=RECENT)).isoformat()
    fine, why, table, live = accepted(conn, today), reasons(conn), kinds(conn), _live(conn)
    level = _levels(conn)
    if source_id:
        only = {r["item_id"] for r in rows(conn, "SELECT l.item_id FROM link l JOIN record r ON r.id=l.record_id WHERE l.status!='rejected' AND r.source_id=?", source_id)}
    by_id, amounts, cats = {}, {"total": 0, "statement": 0, "you": 0, "left": 0}, {"total": 0, "you": 0, "rule": 0, "left": 0, "none": 0}
    for i in live:
        basis = json.loads(i.pop("basis"))
        key = merchant_key(i["merchant"])
        i |= {"by": basis.get("category"), "why": why(basis), "proof": fine.get(i["id"]), "true": i["status"] == "confirmed" or i["id"] in fine, "kind": kind_of(table, i["category"], i["amount"]), "key": key, "general": general(key)}
        by_id[i["id"]] = i
    found = _pairs(conn, by_id)
    sure = {x for q in found if q["decides"] for x in (q["a_id"], q["b_id"])}
    waiting = {x for q in found if not q["decides"] for x in (q["a_id"], q["b_id"])}
    for i in live:
        amounts["total"] += 1
        amounts["statement" if i["id"] in fine else "you" if i["status"] == "confirmed" else "left"] += 1
        cats["total"] += 1
        i["done"] = i["by"] in ("user", "rule") or i["id"] in sure
        cats["you" if i["by"] == "user" else "rule" if i["done"] else "left"] += 1
        cats["none"] += not i["done"] and i["category"] == UNKNOWN
    slim = lambda i: {k: i[k] for k in ("id", "date", "merchant", "amount", "currency", "category", "kind", "why", "account", "true", "proof", "status", "approx", "held_for", "done", "general")}
    here = lambda i: i["id"] in only if source_id else i["date"] >= since
    fresh = [slim(i) | {"pair": None} for i in live if here(i) and i["id"] not in waiting and (checked or not i["done"])]
    old, groups = [i for i in live if not i["done"] and i["id"] not in waiting and (source_id or i["date"] < since)], {}
    if not source_id:
        for i in old:
            groups.setdefault((i["key"], i["amount"] > 0, i["category"]), []).append(i)
    pair = lambda q: {"id": q["id"], "a": slim(by_id[q["a_id"]]), "b": slim(by_id[q["b_id"]])}
    ways, types = {}, {a["id"]: a["type"] for a in rows(conn, "SELECT id, type FROM account")}
    for q in found:
        a, b = by_id[q["a_id"]], by_id[q["b_id"]]
        if q["decides"] or (source_id and a["id"] not in only and b["id"] not in only):
            continue
        if here(a) or here(b):
            fresh.append(slim(a) | {"pair": pair(q), "to": b["account"], "from_level": level.get(a["account_id"]), "to_level": level.get(b["account_id"]), "to_type": types.get(b["account_id"]), "rule": q["rule"]})
        else:
            ways.setdefault((a["account_id"], b["account_id"], q["rule"], a["category"]), []).append(q)
    fresh.sort(key=lambda i: (i["date"], i["id"]), reverse=True)
    return {
        "since": since, "amounts": amounts, "categories": cats, "new": fresh,
        "older": sorted(({"name": g[0]["merchant"] if len(g) == 1 else k[0], "example": g[0]["merchant"], "incoming": k[1], "category": k[2], "kind": g[0]["kind"], "why": g[0]["why"], "general": g[0]["general"], "count": len(g), "currency": g[0]["currency"],
                          "total": sum(i["amount"] for i in g), "low": min(abs(i["amount"]) for i in g), "high": max(abs(i["amount"]) for i in g), "first": g[-1]["date"], "last": g[0]["date"], "unproven": sum(not i["true"] for i in g),
                          "accounts": sorted({i["account"] for i in g if i["account"]}), "items": [slim(i) for i in g]} for k, g in groups.items()), key=lambda g: (-g["count"], g["name"])),
        "transfers": sorted(({"from": by_id[q[0]["a_id"]]["account"], "to": by_id[q[0]["b_id"]]["account"], "from_level": level.get(k[0]), "to_level": level.get(k[1]), "rule": k[2], "category": by_id[q[0]["a_id"]]["category"], "kind": by_id[q[0]["a_id"]]["kind"], "to_type": types.get(k[1]), "count": len(q), "currency": by_id[q[0]["a_id"]]["currency"],
                              "total": sum(by_id[x["b_id"]]["amount"] for x in q), "first": min(by_id[x["a_id"]]["date"] for x in q), "last": max(by_id[x["a_id"]]["date"] for x in q),
                              "pairs": sorted((pair(x) for x in q), key=lambda p: p["a"]["date"], reverse=True)} for k, q in ways.items()), key=lambda w: -w["count"]),
    }


def _levels(conn):
    from .standing import ACCESS, BY_TYPE
    return {a["id"]: ACCESS[a["access"] or BY_TYPE[a["type"]]] for a in rows(conn, "SELECT id, type, access FROM account")}


def settle(conn, item_ids, category=None):
    """The user says these categories are right as they are, or gives one for all of them. Nothing is said about the amounts."""
    items = [review.get_item(conn, i) for i in dict.fromkeys(item_ids)]
    if any(i["status"] in ("merged", "rejected") for i in items):
        raise Conflict("Some of these were rejected or merged. Load the page again.")
    if not category and any(i["category"] == UNKNOWN for i in items):
        raise Conflict("Some of these have no category yet. Choose one first.")
    n, first = len(items), items[0]
    with decide(conn, "edit", f"{first['merchant'] if n == 1 else f'{n} items'}: {'category set to ' + category if category else 'category is right'}") as d:
        for i in items:
            learn(conn, d, i, category or i["category"])
            basis = {k: v for k, v in i["basis"].items() if k not in ("rule", "why")} | {"category": "user"}
            d.update("item", i["id"], category=category or i["category"], basis=json.dumps(basis))
        recategorise(conn, d)


def reopen(conn, item_id):
    """Not checked after all: the rules work it out again."""
    item = review.get_item(conn, item_id)
    with decide(conn, "edit", f"{item['merchant']}: category to be checked again") as d:
        d.update("item", item_id, basis=json.dumps(item["basis"] | {"category": "suggested"}))
        recategorise(conn, d)


def answer(conn, question_ids, yes, category=None):
    """The same answer to many transfers, as one decision. category: what the side the money left counts as."""
    if category:
        kind = kinds(conn).get(category)
        if not yes or kind not in ("transfer", "debt"):
            raise Conflict("Choose a category that counts as a transfer or a debt payment. Otherwise the same money would count twice.")
        if kind == "debt" and any((one(conn, "SELECT a.type FROM question q JOIN item i ON i.id=q.b_id JOIN account a ON a.id=i.account_id WHERE q.id=?", q) or {}).get("type") != "loan" for q in question_ids):
            raise Conflict("A debt payment has to arrive in a loan.")
    n = len(question_ids)
    with decide(conn, "answer", f"{n} transfer{'s' if n != 1 else ''}: {category or ('yes' if yes else 'no')}") as d:
        for q in question_ids:
            review.answer_one(conn, d, q, yes)
            if category:
                d.update("item", one(conn, "SELECT a_id FROM question WHERE id=?", q)["a_id"], category=category)
        recategorise(conn, d)
