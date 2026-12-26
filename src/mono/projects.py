"""What money was for, across categories: brewing, for one. Equipment apart from what goes into each batch.

A category says what kind of spending something is and every amount keeps exactly one. A project lies over
them, so the books don't change. A batch takes a part of what was bought, and that gives the cost of one bottle.
"""
from .categories import kinds
from .db import Conflict, one, rows
from .ledger import _items

PARTS = {"equipment": "Equipment", "ingredients": "Ingredients", "packaging": "Bottles, caps and labels", "other": "Other"}
GOODS = ("ingredients", "packaging", "other")   # what a batch uses up. Equipment stays
EQUIPMENT = r"tech|kettle|equipment|keg|ferment(er|or)|pump|chiller|burner|carboy|mill"


def _words(project):
    return [w.strip().lower() for w in project["words"].split(",") if w.strip()]


def overview(conn, project_id):
    import re
    p = one(conn, "SELECT * FROM project WHERE id=?", project_id)
    items = {i["id"]: i for i in _items(conn, "0000", "9999")}
    placed = rows(conn, "SELECT x.*, l.description, l.amount line_amount FROM project_item x LEFT JOIN line l ON l.id=x.line_id WHERE x.project_id=?", project_id)
    uses = rows(conn, "SELECT u.* FROM batch_use u JOIN batch b ON b.id=u.batch_id WHERE b.project_id=?", project_id)
    used, out = {}, []
    for u in uses:
        used[u["project_item_id"]] = used.get(u["project_item_id"], 0) + u["amount"]
    for x in placed:
        if x["item_id"] in items:                               # one rejected or merged since no longer counts
            i = items[x["item_id"]]
            cost = -(x["line_amount"] if x["line_id"] else i["amount"])
            out.append({"id": x["id"], "item_id": i["id"], "line_id": x["line_id"], "date": i["date"], "name": x["description"] or i["merchant"], "merchant": i["merchant"], "category": i["category"], "part": x["part"], "cost": cost, "used": used.get(x["id"], 0), "left": cost - used.get(x["id"], 0) if x["part"] in GOODS else 0, "true": i["true"]})
    out.sort(key=lambda x: (x["date"], x["id"]), reverse=True)
    live = {x["id"]: x for x in out}
    sums = {k: sum(x["cost"] for x in out if x["part"] == k) for k in PARTS}
    batches, equipment = [], sums["equipment"]
    made = rows(conn, "SELECT * FROM batch WHERE project_id=? ORDER BY made_on, id", project_id)
    total = sum(b["units"] or 0 for b in made)
    for b in made:
        mine = [{"id": u["id"], "project_item_id": u["project_item_id"], "amount": u["amount"], "name": live[u["project_item_id"]]["name"], "part": live[u["project_item_id"]]["part"]} for u in uses if u["batch_id"] == b["id"] and u["project_item_id"] in live]
        goods = sum(u["amount"] for u in mine)
        batches.append(b | {"uses": mine, "goods": goods, "each": round(goods / b["units"], 1) if b["units"] else None, "each_all": round(goods / b["units"] + equipment / total, 1) if b["units"] and total else None})
    known, no = {x["item_id"] for x in rows(conn, "SELECT item_id FROM project_item")}, {r["key"] for r in rows(conn, "SELECT key FROM dismissal WHERE key LIKE 'project:%'")}
    words, table = _words(p), kinds(conn)
    offers = [{**{k: i[k] for k in ("id", "date", "amount", "merchant", "category")}, "part": "equipment" if re.search(EQUIPMENT, i["merchant"], re.I) else "ingredients"} for i in items.values()
              if i["amount"] < 0 and table.get(i["category"]) != "transfer" and i["id"] not in known and f"project:{project_id}:{i['id']}" not in no and any(w in i["merchant"].lower() if len(w) > 3 else re.search(rf"\b{re.escape(w)}\b", i["merchant"], re.I) for w in words)]
    years = {}
    for x in out:
        years.setdefault(x["date"][:4], dict.fromkeys(PARTS, 0))[x["part"]] += x["cost"]
    goods = sum(sums[k] for k in GOODS)
    return p | {"parts": PARTS, "goods": list(GOODS), "sums": sums, "total": sum(sums.values()), "items": out, "batches": batches[::-1], "offers": sorted(offers, key=lambda i: i["date"], reverse=True), "units": total,
                "years": [{"year": y, **v, "total": sum(v.values())} for y, v in sorted(years.items(), reverse=True)], "unused": goods - sum(b["goods"] for b in batches),
                "each": round(sum(b["goods"] for b in batches if b["units"]) / total, 1) if total else None, "each_all": round((sum(b["goods"] for b in batches if b["units"]) + equipment) / total, 1) if total else None}


def place(conn, d, project_id, item_id, part, line_id=None):
    if part not in PARTS:
        raise Conflict("Choose equipment, ingredients, packaging or other.")
    if line_id and not one(conn, "SELECT 1 x FROM line n JOIN link l ON l.record_id=n.record_id WHERE n.id=? AND l.item_id=? AND l.status!='rejected'", line_id, item_id):
        raise Conflict("That line isn't on this one's receipt.")
    same = rows(conn, "SELECT * FROM project_item WHERE item_id=?", item_id)
    old = next((x for x in same if x["line_id"] == line_id), None)
    if not old and any((x["line_id"] is None) != (line_id is None) for x in same):
        raise Conflict("Part of this is in a project already. Take that out first, or it would count twice.")
    if old:
        d.update("project_item", old["id"], project_id=project_id, part=part)
        return old["id"]
    return d.insert("project_item", project_id=project_id, item_id=item_id, line_id=line_id, part=part)


def take_out(conn, d, row_id):
    for u in rows(conn, "SELECT id FROM batch_use WHERE project_item_id=?", row_id):
        d.touch("batch_use", u["id"])
    d.touch("project_item", row_id)
    conn.execute("DELETE FROM batch_use WHERE project_item_id=?", (row_id,))
    conn.execute("DELETE FROM project_item WHERE id=?", (row_id,))


def use(conn, d, batch_id, uses):
    """What went into a batch, all of it at once. No more of a purchase can be used than was bought."""
    b = one(conn, "SELECT * FROM batch WHERE id=?", batch_id)
    have = {x["id"]: x for x in overview(conn, b["project_id"])["items"]}
    old = {u["project_item_id"]: u for u in rows(conn, "SELECT * FROM batch_use WHERE batch_id=?", batch_id)}
    for u in uses:
        x = have.get(u["project_item_id"])
        if not x or x["part"] not in GOODS:
            raise Conflict("Only ingredients, packaging and other things that are used up go into a batch.")
        if u["amount"] > x["left"] + old.get(x["id"], {"amount": 0})["amount"]:
            raise Conflict(f"There isn't that much left of {x['name']}.")
    new = {u["project_item_id"]: u["amount"] for u in uses if u["amount"] > 0}
    for k, u in old.items():
        if k not in new:
            d.touch("batch_use", u["id"])
            conn.execute("DELETE FROM batch_use WHERE id=?", (u["id"],))
        elif new[k] != u["amount"]:
            d.update("batch_use", u["id"], amount=new[k])
    for k, amount in new.items():
        if k not in old:
            d.insert("batch_use", batch_id=batch_id, project_item_id=k, amount=amount)
