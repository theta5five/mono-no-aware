"""What the user means to do with their money: monthly plans per category, and goals.

Intent is not knowledge. A plan is compared with the items, and never changes them, their
category or any balance. Money set aside for a goal is a label on money in an account.
"""
from datetime import date

from .categories import kinds
from .db import one, rows
from .ledger import _items, accounts, detail_rows


def month_after(month, n=1):
    y, m = divmod(int(month[:4]) * 12 + int(month[5:7]) - 1 + n, 12)
    return f"{y}-{m + 1:02}"


def _spent(conn, start, end, currency, leave=()):
    """{month: {category: {spent, sure}}} down to receipt lines and split parts."""
    table, out = kinds(conn), {}
    for i in _items(conn, start + "-01", end + "-31", by_month=True):
        if i["currency"] != currency or i["id"] in leave:
            continue
        for r in detail_rows(conn, i, table):
            if r["kind"] in ("expense", "debt", "saving"):
                c = out.setdefault(i["counts"][:7], {}).setdefault(r["category"], {"spent": 0, "sure": 0})
                c["spent"] -= r["amount"]
                c["sure"] -= r["amount"] if i["true"] else 0
    return out


def overview(conn, month=None, currency="USD", today=None):
    from .expect import coming
    today = today or date.today().isoformat()
    month = month or today[:7]
    groups = {r["name"]: r["parent"] for r in rows(conn, "SELECT name, parent FROM category")}
    needs = {r["name"]: r["need"] for r in rows(conn, "SELECT name, need FROM category")}
    history = {}
    for b in rows(conn, "SELECT * FROM budget ORDER BY month"):
        history.setdefault(b["category"], []).append(b)
    starts = [h[0]["month"] for h in history.values()]
    first = min([month_after(month, -6), *[max(s, month_after(month, -24)) for s in starts]])
    spent = _spent(conn, first, month, currency)
    from .rare import shares
    leave, spread = shares(conn, currency, today)
    evened = _spent(conn, first, month, currency, leave) if leave else spent      # what is usual counts a part of each rare bill, whenever it was paid
    part = lambda test: -sum(a for c, _, a in spread if test(c))
    inside = lambda category, name: category == name or groups.get(category) == name
    total = lambda m, name, key="spent": sum(v[key] for c, v in spent.get(m, {}).items() if inside(c, name))
    at = lambda name, m: next((b for b in reversed(history.get(name, [])) if b["month"] <= m), None)
    last_day = month_after(month) + "-01"
    ahead = [x for x in coming(conn, month + "-01", last_day, currency, today) if x[1] < last_day]
    earliest = (one(conn, "SELECT MIN(date) d FROM item WHERE status IN ('confirmed','unconfirmed')") or {}).get("d") or today
    full = [m for m in (month_after(month, -n) for n in range(1, 7)) if m > earliest[:7] or (m == earliest[:7] and earliest[8:] <= "07")]
    usual = lambda name: round(sum(v["spent"] for m in full for c, v in evened.get(m, {}).items() if inside(c, name)) / len(full) + part(lambda c: inside(c, name))) if full else None

    lines = []
    for name in history:
        b = at(name, month)
        if not b or b["amount"] is None:
            continue
        carried = 0
        m = max(history[name][0]["month"], first)
        while m < month:
            was = at(name, m)
            carried = carried + was["amount"] - total(m, name) if was and was["amount"] is not None and was["rolls"] else 0
            m = month_after(m)
        if not b["rolls"]:
            carried = 0
        to_come = -sum(a for e, _, a in ahead if e["category"] and inside(e["category"], name) and a < 0)
        used = total(month, name)
        lines.append({"category": name, "group": groups.get(name), "need": needs.get(name, ""), "planned": b["amount"], "rolls": bool(b["rolls"]), "carried": carried, "spent": used, "sure": total(month, name, "sure"),
                      "to_come": to_come, "left": b["amount"] + carried - used - to_come, "usual": usual(name), "since": b["month"]})
    planned = {x["category"] for x in lines}
    covered = lambda c: c in planned or groups.get(c) in planned
    loose = {c for m in [month, *full] for c in spent.get(m, {}) if not covered(c)} | {c for c, _, _ in spread if not covered(c)}
    unplanned = sorted(({"category": c, "group": groups.get(c), "need": needs.get(c, ""), "spent": total_one(spent, month, c), "usual": round(sum(total_one(evened, m, c) for m in full) / len(full) + part(lambda x: x == c)) if full else None, "rare": round(part(lambda x: x == c)), "seen": sum(total_one(spent, m, c) != 0 for m in full)} for c in loose), key=lambda r: -(r["usual"] or r["spent"]))
    top = [x for x in lines if x["group"] not in planned or x["group"] == x["category"]]      # a category inside a planned group is part of that plan
    income = [i for i in _items(conn, month_after(month, -6) + "-01", month + "-31", by_month=True) if i["kind"] == "income" and i["currency"] == currency]
    return {"month": month, "lines": sorted(lines, key=lambda x: (x["group"] or x["category"], x["category"] != (x["group"] or x["category"]), x["category"])), "unplanned": [u for u in unplanned if u["spent"] or u["usual"]],
            "planned": sum(x["planned"] for x in top), "spent": sum(x["spent"] for x in top), "to_come": sum(x["to_come"] for x in top), "spent_outside": sum(u["spent"] for u in unplanned),
            "income": sum(i["amount"] for i in income if i["counts"][:7] == month), "usual_income": round(sum(i["amount"] for i in income if i["counts"][:7] in full) / len(full)) if full else None, "learned_from": len(full),
            "goals": goals(conn, today)}


def total_one(spent, month, category):
    return spent.get(month, {}).get(category, {"spent": 0})["spent"]


def goals(conn, today=None):
    today = today or date.today().isoformat()
    held = {a["id"]: a for a in accounts(conn, today)}
    found, taken = rows(conn, "SELECT g.*, a.name account, a.currency FROM goal g LEFT JOIN account a ON a.id=g.account_id ORDER BY g.done, g.by IS NULL, g.by, g.id"), {}
    for g in found:
        if not g["done"] and g["account_id"]:
            taken[g["account_id"]] = taken.get(g["account_id"], 0) + g["set_aside"]
    for g in found:
        short = max(g["target"] - g["set_aside"], 0)
        months = max((int(g["by"][:4]) - int(today[:4])) * 12 + int(g["by"][5:7]) - int(today[5:7]), 0) if g["by"] else None
        g |= {"short": short, "months": months, "per_month": None if months is None else short if months == 0 else -(-short // months)}
        there = held.get(g["account_id"], {}).get("estimate")
        g["over"] = taken[g["account_id"]] - there if not g["done"] and there is not None and taken.get(g["account_id"], 0) > there else 0
    return found
