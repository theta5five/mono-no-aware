"""Which purchases have a receipt, which should have one, and everything that was bought.

Nothing here is stored but the user's own answers: one purchase, a shop or a category that needs a receipt or doesn't. The rest goes by
the category. A receipt is expected where the payment alone doesn't tell what was bought: a hardware shop, an online order, groceries.
It isn't where the payment says it all: a bill, a subscription, a haircut, a tank of fuel.
"""
import json
from collections import defaultdict
from datetime import date, timedelta

from .categories import UNKNOWN, kinds
from .correlate import days_apart, general, merchant_key, similar
from .coverage import stretches
from .db import one, rows
from .ledger import _items
from .prices import TAX

GROUPS = {"Home", "Shopping", "Business", "Pets"}
NAMES = {"Groceries", "Car maintenance", "Car repairs", "Tires", "Medical supplies", "Pharmacy", "Eye care", "Toiletries", "Cosmetics", "Baby and kids supplies", "Outdoors and camping", "Books and materials", "Gifts"}
NOT = {"Business software", "Business travel", "Advertising", "Contractors", "Business fees", "Home services", "Grooming and boarding", "Vet"}
BOOKED = 4                                      # days a card payment usually takes to be booked
RECENT = 90                                     # days in which a receipt is still easy to find
SAYS = {"full": "Receipt, line by line", "lines": "Receipt, but its lines don’t add up", "total": "Receipt with only a total", "missing": "No receipt yet", "none": "None expected"}


def by_default(conn):
    """{category: whether a receipt is expected}, before the user said anything."""
    out = {}
    for c in rows(conn, "SELECT name, parent, kind FROM category"):
        out[c["name"]] = c["kind"] == "expense" and c["name"] not in NOT and (c["name"] in NAMES or (c["parent"] or c["name"]) in GROUPS)
    return out


def shop_key(merchant):
    return merchant_key(merchant)


class Wants:
    """Whether a payment should have a receipt, and why. The narrowest answer of the user goes first."""

    def __init__(self, conn):
        self.said = {(c["about"], c["key"]): bool(c["wants"]) for c in rows(conn, "SELECT about, key, wants FROM receipt_choice")}
        self.usual = by_default(conn)
        self.least = int((one(conn, "SELECT value FROM preference WHERE key='receipt_least'") or {"value": 0})["value"] or 0)

    def __call__(self, i):
        if (x := self.said.get(("item", str(i["id"])))) is not None:
            return x, "you said so for this one"
        if (x := self.said.get(("shop", shop_key(i["merchant"])))) is not None:
            return x, "you said so for this shop"
        if abs(i["amount"]) < self.least:
            return False, "below the amount you chose"
        if (x := self.said.get(("category", i["category"]))) is not None:
            return x, f"you said so for {i['category']}"
        return self.usual.get(i["category"], False), f"{i['category']} {'usually has one' if self.usual.get(i['category']) else 'needs none'}"


def held(conn):
    """{item: its best receipt}: how much of the payment it explains."""
    lines, out = defaultdict(list), {}
    for n in rows(conn, "SELECT record_id, id, description, quantity, amount, category FROM line ORDER BY record_id, ordinal"):
        lines[n["record_id"]].append(n)
    for r in rows(conn, "SELECT l.item_id, r.id, r.data, r.source_id, s.name source, i.amount FROM link l JOIN record r ON r.id=l.record_id JOIN source s ON s.id=r.source_id JOIN item i ON i.id=l.item_id "
                  "WHERE r.role='receipt' AND l.status!='rejected' ORDER BY r.id"):
        mine, data = lines[r["id"]], json.loads(r["data"])
        state = "total" if not mine else "full" if sum(n["amount"] for n in mine) == r["amount"] else "lines"
        found = {"state": state, "source_id": r["source_id"], "source": r["source"], "record_id": r["id"], "lines": mine, **{k: data.get(k) for k in ("order", "card", "job", "place", "refund_of")}}
        was = out.get(r["item_id"])
        if not was or ["total", "lines", "full"].index(state) > ["total", "lines", "full"].index(was["state"]):
            out[r["item_id"]] = found
    return out


def judge(conn, items):
    """[item + receipt: full, lines, total, missing or none]. Only money spent, and money back from a shop that sent a receipt for it."""
    wants, have, out = Wants(conn), held(conn), []
    for i in items:
        r = have.get(i["id"])
        if not r and (i["amount"] >= 0 or i["kind"] != "expense"):
            continue
        want, why = wants(i)
        out.append({**{k: i[k] for k in ("id", "date", "merchant", "amount", "currency", "category", "account", "account_id", "documents")}, "receipt": r["state"] if r else "missing" if want else "none", "why": why, "paper": r})
    return out


def state_of(conn, item):
    """For the page of one payment: {state, says, why} or None where the question doesn't come up."""
    r, kind = held(conn).get(item["id"]), kinds(conn).get(item["category"])
    if not r and (item["amount"] >= 0 or kind not in ("expense", None)):
        return None
    want, why = Wants(conn)(item)
    state = r["state"] if r else "missing" if want else "none"
    return {"state": state, "says": SAYS[state], "why": why, "shop": shop_key(item["merchant"]), "said": bool(one(conn, "SELECT 1 x FROM receipt_choice WHERE about='item' AND key=?", str(item["id"]))),
            **({k: r[k] for k in ("order", "card", "job", "place")} if r else {})}


def _looked(stretches, day):
    """What can be said about a payment that isn't there: only that it is missing when documents cover the days it would be booked on."""
    days = [(date.fromisoformat(day) + timedelta(days=k)).isoformat() for k in range(BOOKED + 1)]
    if all(any(a <= d <= b for a, b in stretches) for d in days):
        return "A statement for those days is here, but no payment of this amount is on it."
    if any(a <= day <= b for a, b in stretches):
        return "The statement for that day is here without it. It may be on the next one, which isn’t here yet."
    if stretches and day < stretches[0][0]:
        return f"No statement for those days is here yet: the first one here starts on {stretches[0][0]}."
    return "No statement for those days is here yet."


def _alone(conn, mine, every):
    """Receipts no payment was found for, each with payments it could belong to."""
    banked = {r["item_id"] for r in rows(conn, "SELECT DISTINCT l.item_id FROM link l JOIN record r ON r.id=l.record_id WHERE l.status!='rejected' AND r.role IN ('bank','copy')")}
    accounts = rows(conn, "SELECT id, name, last4 FROM account WHERE last4 IS NOT NULL")
    out = []
    for i in mine:
        if not i["paper"] or i["id"] in banked:
            continue
        card = i["paper"]["card"]
        named = [a for a in accounts if card and a["last4"] == card]
        near = [e for e in every if e["id"] in banked and e["amount"] * i["amount"] > 0 and abs(days_apart(i["date"], e["date"])) <= 45
                and (e["amount"] == i["amount"] or (abs(days_apart(i["date"], e["date"])) <= 14 and similar(e["merchant"], i["merchant"]) >= .6))]
        near.sort(key=lambda e: (e["amount"] != i["amount"], abs(days_apart(i["date"], e["date"]))))
        why = (f"Paid with the card ending in {card}" + (f", {named[0]['name']}. " if len(named) == 1 else ", which is none of your accounts here. " if not named else ". ") if card else "")
        if len(named) == 1:
            why += _looked(stretches(conn, named[0]["id"]), i["date"])
        out.append(slim(i) | {"why": why, "near": [{k: e[k] for k in ("id", "date", "merchant", "amount", "account")} for e in near[:3]]})
    return out


def slim(i):
    return {k: v for k, v in i.items() if k != "paper"} | ({k: i["paper"][k] for k in ("source_id", "source", "order", "job", "place")} if i["paper"] else {})


def tally(found):
    """How complete it is: of what should have a receipt, how much has one."""
    out = {"wanted": 0, "have": 0, "wanted_amount": 0, "have_amount": 0, "none": 0, "full": 0}
    for i in found:
        if i["receipt"] == "none":
            out["none"] += 1
            continue
        out["wanted"] += 1
        out["wanted_amount"] += abs(i["amount"])
        if i["receipt"] != "missing":
            out["have"] += 1
            out["have_amount"] += abs(i["amount"])
            out["full"] += i["receipt"] == "full"
    return out


def overview(conn, currency="USD", today=None):
    """For Review: what still lacks a receipt, receipts that need a look, and how complete each year is."""
    today = today or date.today().isoformat()
    since = (date.fromisoformat(today) - timedelta(days=RECENT)).isoformat()
    every = [i for i in _items(conn, "0000", "9999") if i["currency"] == currency]
    found = judge(conn, every)
    years, missing, old = defaultdict(list), [i for i in found if i["receipt"] == "missing"], {}
    for i in found:
        years[i["date"][:4]].append(i)
    for i in missing:
        if i["date"] < since:
            old.setdefault((shop_key(i["merchant"]), i["category"]), []).append(i)
    wants, spent = Wants(conn), defaultdict(lambda: [0, 0, 0])
    for i in found:
        s = spent[i["category"]]
        s[0], s[1], s[2] = s[0] + 1, s[1] + abs(i["amount"]), s[2] + (i["paper"] is not None)
    table = [{"category": c, "count": n, "amount": a, "have": k, "wants": wants.said.get(("category", c), wants.usual.get(c, False)), "usual": wants.usual.get(c, False), "said": ("category", c) in wants.said} for c, (n, a, k) in spent.items()]
    shops = [{"key": k, "wants": v} for (about, k), v in sorted(wants.said.items()) if about == "shop"]
    return {"since": since, "least": wants.least, "all": tally(found), "years": [{"year": y, **tally(v)} for y, v in sorted(years.items(), reverse=True)],
            "recent": [slim(i) for i in missing if i["date"] >= since],
            "older": sorted(({"shop": k[0], "general": general(k[0]), "name": g[0]["merchant"], "category": k[1], "count": len(g), "total": sum(i["amount"] for i in g), "first": g[-1]["date"], "last": g[0]["date"], "items": [slim(i) for i in g]} for k, g in old.items()), key=lambda g: g["total"]),
            "alone": _alone(conn, found, every), "off": [slim(i) for i in found if i["receipt"] in ("lines", "total")],
            "categories": sorted(table, key=lambda c: (not c["wants"], -c["amount"])), "shops": shops}


def recent(conn, today=None):
    """How many purchases of the last weeks lack one, for the tab in Review."""
    today = today or date.today().isoformat()
    return sum(i["receipt"] == "missing" for i in judge(conn, _items(conn, (date.fromisoformat(today) - timedelta(days=RECENT)).isoformat(), today)))


def purchases(conn, currency="USD", start="0000", end="9999", find=None, category=None, show="bought"):
    """Everything bought, a line for each thing where a receipt lists them, one line for the payment where none does.

    Each thing carries its share of the sales tax, by price: a receipt doesn't always say which things were taxed.
    """
    every = [i for i in _items(conn, start, end) if i["currency"] == currency]
    found, out = judge(conn, every), []
    for i in found:
        base = {"item_id": i["id"], "date": i["date"], "merchant": i["merchant"], "receipt": i["receipt"], **({"source_id": i["paper"]["source_id"], "job": i["paper"]["job"], "place": i["paper"]["place"]} if i["paper"] else {})}
        lines = i["paper"]["lines"] if i["paper"] else []
        tax, things = sum(n["amount"] for n in lines if TAX.search(n["description"])), [n for n in lines if not TAX.search(n["description"])]
        whole, left = sum(n["amount"] for n in things), tax
        for k, n in enumerate(things):
            share = left if k == len(things) - 1 else round(tax * n["amount"] / whole) if whole else 0
            left -= share
            out.append(base | {"what": n["description"], "quantity": n["quantity"], "each": round(n["amount"] / n["quantity"]) if n["quantity"] else None, "price": n["amount"], "tax": share, "total": n["amount"] + share, "category": n["category"] or i["category"]})
        if rest := i["amount"] - whole - tax:
            out.append(base | {"what": None, "quantity": None, "each": None, "price": rest, "tax": None, "total": rest, "category": i["category"]})
    word = (find or "").lower().strip()
    fits = [r for r in out if (not word or any(word in (r.get(k) or "").lower() for k in ("what", "merchant", "category", "job", "place"))) and (not category or r["category"] == category)
            and (show == "all" or (r["receipt"] != "none" if show == "bought" else bool(r["what"]) if show == "listed" else r["receipt"] == "missing"))]
    listed = [r for r in fits if r["what"]]
    return {"rows": fits[:1000], "count": len(fits), "listed": len(listed), "total": sum(r["total"] for r in fits), "listed_total": sum(r["total"] for r in listed), "tax": sum(r["tax"] or 0 for r in listed),
            "coverage": tally(found), "years": sorted({i["date"][:4] for i in rows(conn, "SELECT date FROM item WHERE status IN ('confirmed','unconfirmed') AND amount<0")}, reverse=True), "categories": sorted({r["category"] for r in out if r["category"] != UNKNOWN})}
