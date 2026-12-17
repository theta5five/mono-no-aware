"""How good is what we know, field by field?

Sure, exact and complete are separate questions and are never blended into one score.
Levels are spaced so a new one can go in between without renumbering (35 already does).
Nothing here is stored: it is worked out from the evidence each time, so it can't go stale.
A task says what it needs; this says whether the item is good enough for that task.
"""
from .categories import UNKNOWN, kinds
from .continuity import proven_items
from .correlate import days_apart, evidence, similar
from .prefs import prefs
from .trust import accepted

SURE = {0: "Not known", 10: "You said so", 15: "Sources disagree", 20: "Hard to read", 30: "One source",
        35: "You confirmed it, no document", 40: "Separate sources agree", 45: "Accepted: the bank's records add up", 50: "You confirmed it, with a document"}
EXACT = {10: "Rough", 20: "Within a few days", 50: "Exact"}

# field: (how sure, how exact). Being exact only matters for amounts and dates.
PURPOSES = {
    "budget": ("Budgeting", {"amount": (10, 10), "date": (10, 10), "category": (10, 0)}),
    "account": ("Checking an account", {"amount": (30, 50), "date": (30, 50), "account": (30, 0)}),
    "tax": ("Taxes or a claim", {"amount": (45, 50), "date": (45, 50), "merchant": (35, 0), "category": (35, 0), "receipt": (30, 0)}),
}
NAMES = {"amount": "amount", "date": "date", "merchant": "who", "category": "category", "account": "account", "receipt": "receipt", "asset": "what it was for"}


def origin(e):
    """Copies of one original are one source. Three photos of a receipt don't make it three times as true."""
    d = e["data"]
    return {"receipt": "receipt", "typed": "you", "shared": f"shared:{d.get('from')}"}.get(e["role"], f"bank:{d.get('account_id')}")


def _agree(field, a, b):
    if field == "amount":
        return a == b
    return similar(a, b) >= .6 if field == "merchant" else abs(days_apart(a, b)) <= 6    # posting can lag a purchase


def assess(conn, item, held=None):
    held = evidence(conn, item["id"]) if held is None else [e for e in held if e["link_status"] != "rejected"]
    wants, docs = prefs(conn), [e for e in held if e["role"] != "typed"]
    confirmed, out, why = item["status"] == "confirmed", {}, accepted(conn).get(item["id"])
    proven = item["account_id"] and any(e["role"] == "bank" for e in docs) and item["id"] in proven_items(conn, item["account_id"])
    for f in ("amount", "date", "merchant"):
        backing = [e for e in docs if _agree(f, e["data"][f], item[f])]
        origins = {origin(e) for e in backing}
        if confirmed:
            sure = 50 if backing else 35
        elif not docs:
            sure = 10
        elif why and len(backing) == len(docs):
            sure = 45
        elif len(backing) < len(docs):
            sure = 15
        elif len(origins) > 1 or (f == "amount" and proven):
            sure = 40
        else:
            sure = 20 if max(e["confidence"] for e in backing) < .7 else 30
        exact = 50
        told = [e["data"] for e in held if e["role"] == "typed"]
        if not docs and item["approx"] and told:
            span = told[0].get(f"{f}_range")
            exact = 50 if not span else 10 if f == "amount" or days_apart(*span) > 8 else 20
        out[f] = {"state": "known", "sure": sure, "exact": exact if f != "merchant" else None, "sources": len(origins)}
    known = item["category"] != UNKNOWN
    by_user = item["basis"].get("category") in ("user", "rule")
    out["category"] = {"state": "known" if known else "unknown", "sure": 0 if not known else 35 if by_user else 10}
    given = any(e["data"].get("account_id") == item["account_id"] for e in docs)
    out["account"] = ({"state": "known", "sure": 50 if confirmed and given else 30 if given else 35 if confirmed else 10} if item["account_id"] else
                      {"state": "unknown" if wants["account"] else "not wanted", "sure": 0})
    receipts = [e for e in docs if e["role"] == "receipt"]
    if item["amount"] > 0 or kinds(conn).get(item["category"]) == "transfer":
        out["receipt"] = {"state": "not needed", "sure": 0}
    else:
        out["receipt"] = {"state": "known" if receipts else "unknown" if wants["receipt"] else "not wanted", "sure": 30 if receipts else 0}
    out["asset"] = {"state": "known", "sure": 35} if item["asset_id"] else {"state": "unknown" if wants["asset"] else "not wanted", "sure": 0}
    for name, f in out.items():
        f["says"] = "The account balance proves it" if name == "amount" and f["sure"] == 40 and f["sources"] < 2 else SURE[f["sure"]] if f["state"] == "known" else {"unknown": "Not known yet", "not wanted": "Left out on purpose", "not needed": "Not needed"}[f["state"]]
        f["exact_says"] = EXACT.get(f.get("exact"))
    return {"fields": out, "independent_sources": len({origin(e) for e in docs}), "balance_proves": bool(proven), "accepted": why,
            "enough_for": [sufficient(out, p) for p in PURPOSES]}


def sufficient(fields, purpose):
    """Compare field by field with what the task needs. Every shortfall is named."""
    title, needs = PURPOSES[purpose]
    short = []
    for f, (sure, exact) in needs.items():
        have = fields[f]
        if have["state"] == "not needed":
            continue
        if have["state"] != "known":
            short.append(f"{NAMES[f]} is missing")
        elif have["sure"] < sure:
            short.append(f"{NAMES[f]} isn't confirmed" if sure > 30 else f"{NAMES[f]} is uncertain")
        elif (have.get("exact") or 50) < exact:
            short.append(f"{NAMES[f]} is only rough")
    return {"purpose": purpose, "title": title, "enough": not short, "short": short}


def graph(conn, item_id):
    """The path from each file to this item, as nodes and edges. Derived from the tables, which stay in charge."""
    from .db import one
    item = one(conn, "SELECT id, merchant, status FROM item WHERE id=?", item_id)
    nodes, edges = {f"item:{item_id}": {"type": "item", "label": item["merchant"], "status": item["status"]}}, []
    for e in evidence(conn, item_id, rejected=True):
        run = one(conn, "SELECT * FROM analysis WHERE id=?", e["analysis_id"]) or {}
        ids = [f"{k}:{v}" for k, v in (("artifact", e["source_id"]), ("analysis", e["analysis_id"]), ("evidence", e["id"]), ("assertion", e["id"]))]
        nodes |= {ids[0]: {"type": "artifact", "label": e["source_name"], "kind": e["source_kind"]},
                  ids[1]: {"type": "analysis", "label": run.get("reader") or "first version", "version": run.get("version"), "ran_at": run.get("ran_at")},
                  ids[2]: {"type": "evidence", "label": f"line {e['locator'].get('line')}" if e["locator"].get("line") else "whole file", "at": e["locator"]},
                  ids[3]: {"type": "assertion", "origin": "reported" if e["role"] == "typed" else "shared" if e["role"] == "shared" else "observed",
                           "says": {k: e["data"].get(k) for k in ("date", "amount", "merchant")}, "confidence": e["confidence"]}}
        edges += [{"from": a, "to": b, "type": t} for a, b, t in zip(ids, ids[1:], ("examined by", "located", "states"))]
        edges.append({"from": ids[3], "to": f"item:{item_id}", "type": "supports", "status": e["link_status"], "reason": e["reason"]})
    return {"nodes": [{"id": k, **v} for k, v in nodes.items()], "edges": list({json_key(x): x for x in edges}.values())}


def json_key(edge):
    return (edge["from"], edge["to"], edge["type"])
