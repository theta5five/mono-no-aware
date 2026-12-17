"""The review desk: what needs a decision, the documents for it, and the decisions."""
import json
from datetime import date, timedelta

from .assess import assess
from .continuity import findings
from .correlate import evidence, is_rough, load, merchant_key, new_item, refresh
from .db import Conflict, decide, insert, now, one, rows, transaction

FIELDS = ("date", "amount", "merchant", "category", "account_id", "asset_id")


def get_item(conn, item_id):
    item = one(conn, "SELECT * FROM item WHERE id=?", item_id)
    if not item:
        raise Conflict("That item doesn't exist.")
    return {**item, "basis": json.loads(item["basis"])}


def lines_for(conn, item_id):
    """Detail from one document only, so a photo and a PDF of one receipt don't double up."""
    found = rows(conn, "SELECT n.* FROM line n JOIN link l ON l.record_id=n.record_id WHERE l.item_id=? "
                 "AND l.status!='rejected' ORDER BY n.record_id, n.ordinal", item_id)
    groups = {}
    for n in found:
        groups.setdefault(n["record_id"], []).append(n)
    total = (one(conn, "SELECT amount FROM item WHERE id=?", item_id) or {}).get("amount")
    return max(groups.values(), key=lambda g: (sum(n["amount"] for n in g) == total, len(g)), default=[])


def queue(conn):
    today = date.today().isoformat()
    awake = "(snoozed_until IS NULL OR snoozed_until<=?)"
    questions = [{**q, "a": get_item(conn, q["a_id"]), "b": get_item(conn, q["b_id"])}
                 for q in rows(conn, "SELECT * FROM question WHERE status='open' ORDER BY id")]
    asked = {q[k] for q in questions for k in ("a_id", "b_id")}
    items = rows(conn, f"SELECT i.*, (SELECT COUNT(*) FROM link l JOIN record r ON r.id=l.record_id WHERE l.item_id=i.id AND l.status!='rejected' AND r.role!='typed') documents, "
                 f"(SELECT MIN(r.confidence) FROM link l JOIN record r ON r.id=l.record_id WHERE l.item_id=i.id AND l.status!='rejected') confidence "
                 f"FROM item i WHERE status='unconfirmed' AND {awake} ORDER BY ABS(amount) DESC", today)
    added = rows(conn, f"SELECT DISTINCT i.* FROM item i JOIN link l ON l.item_id=i.id WHERE i.status='confirmed' "
                 f"AND l.status='proposed' AND {awake} ORDER BY i.date DESC", today)
    return {
        "findings": findings(conn, today),
        "questions": questions,
        "items": [i for i in items if i["id"] not in asked],
        "new_evidence": added,
        "balances": rows(conn, "SELECT b.*, a.name account, a.currency, s.name source_name FROM balance b JOIN account a ON a.id=b.account_id "
                         "LEFT JOIN source s ON s.id=b.source_id WHERE b.status='unconfirmed' AND b.basis='statement' AND NOT EXISTS (SELECT 1 FROM balance n WHERE "
                         "n.source_id=b.source_id AND n.account_id=b.account_id AND n.as_of>b.as_of) ORDER BY as_of DESC"),
        "trips": rows(conn, "SELECT t.*, s.name source_name, a.name asset FROM trip t JOIN source s ON s.id=t.source_id "
                      "LEFT JOIN asset a ON a.id=t.asset_id WHERE t.status='unconfirmed' ORDER BY started_at DESC"),
        "readings": rows(conn, "SELECT r.*, s.name source_name, a.name asset, a.distance_unit FROM reading r LEFT JOIN source s ON s.id=r.source_id "
                         "LEFT JOIN asset a ON a.id=r.asset_id WHERE r.status='unconfirmed' ORDER BY at DESC"),
        "snoozed": one(conn, "SELECT COUNT(*) n FROM item WHERE status='unconfirmed' AND snoozed_until>?", today)["n"],
    }


def excerpt(text, line_no, around=2):
    all_lines = text.splitlines()
    if not line_no:
        return []
    start = max(0, line_no - 1 - around)
    return [{"n": start + k + 1, "text": l[:300], "hit": start + k + 1 == line_no}
            for k, l in enumerate(all_lines[start:line_no + around])]


def bundle(conn, item_id):
    """Everything relevant to one decision, gathered so the user never goes looking."""
    item = get_item(conn, item_id)
    held = evidence(conn, item_id, rejected=True)
    for e in held:
        e["excerpt"] = excerpt(one(conn, "SELECT text FROM source WHERE id=?", e["source_id"])["text"], e["locator"].get("line"))
    active = [e for e in held if e["link_status"] != "rejected"]
    told = [e for e in active if e["role"] == "typed"]
    differs = {}
    for field in ("date", "amount", "merchant"):
        seen = {}
        for e in active:
            seen.setdefault(e["data"][field], []).append(e["source_name"])
        if told and len(active) > len(told) and is_rough(told[0]["data"]):      # a rough figure isn't a rival value
            seen = {v: s for v, s in seen.items() if v not in [e["data"][field] for e in told] or v == item[field]}
        if len(seen) > 1 or (active and item[field] not in seen):
            differs[field] = [{"value": v, "from": s} for v, s in seen.items()]
    d0 = date.fromisoformat(item["date"])
    near = ((d0 - timedelta(days=1)).isoformat(), (d0 + timedelta(days=2)).isoformat())
    mine = {e["source_id"] for e in held}
    key = merchant_key(item["merchant"])
    history = [r for r in rows(conn, "SELECT id,date,amount,currency,merchant,category,status FROM item WHERE id!=? AND status IN "
                               "('confirmed','unconfirmed') ORDER BY date DESC LIMIT 3000", item_id) if merchant_key(r["merchant"]) == key][:6]
    return {
        "item": item, "evidence": held, "assessment": assess(conn, item, held), "differs": differs, "lines": lines_for(conn, item_id), "history": history,
        "related": [s for s in rows(conn, "SELECT id,name,kind,mime,occurred_at,lat,lon FROM source WHERE occurred_at>=? AND occurred_at<? "
                                    "AND kind NOT IN ('statement','typed') ORDER BY occurred_at LIMIT 20", *near) if s["id"] not in mine],
        "trips": rows(conn, "SELECT t.id,t.started_at,t.distance_m,t.status,a.name asset FROM trip t LEFT JOIN asset a ON a.id=t.asset_id "
                      "WHERE started_at>=? AND started_at<? ORDER BY started_at LIMIT 10", *near),
        "observations": rows(conn, "SELECT * FROM observation WHERE item_id=? OR (item_id IS NULL AND about_date=?) ORDER BY id", item_id, item["date"]),
        "questions": rows(conn, "SELECT * FROM question WHERE status='open' AND (a_id=? OR b_id=?)", item_id, item_id),
    }


def _confirm(conn, d, item_id, fields):
    item = get_item(conn, item_id)
    if item["status"] not in ("unconfirmed", "confirmed"):
        raise Conflict("That item was rejected or merged, so it can't be confirmed.")
    if one(conn, "SELECT 1 x FROM question WHERE status='open' AND kind='duplicate' AND b_id=?", item_id):
        raise Conflict("First say whether this is a duplicate.")
    held, basis, values = evidence(conn, item_id), item["basis"], {}
    for f in FIELDS:
        value = fields.get(f, item[f])
        if value != item[f]:
            values[f] = value
        if f in ("date", "amount", "merchant"):
            basis[f] = "document" if any(e["data"].get(f) == value for e in held if e["role"] != "typed") else "user"
        elif value is not None:
            basis[f] = "user"
    still_rough = item["approx"] and all(is_rough(e["data"]) for e in held) and "amount" not in values and "date" not in values
    d.update("item", item_id, **values, approx=int(still_rough), basis=json.dumps(basis), status="confirmed", decided_at=now(), snoozed_until=None)
    for e in held:
        if e["link_status"] == "proposed":
            d.update("link", e["link_id"], status="confirmed")
    for n in lines_for(conn, item_id):
        d.update("line", n["id"], status="confirmed")


def confirm(conn, item_ids, fields=None):
    if fields and len(item_ids) != 1:
        raise Conflict("Values can only be changed one item at a time.")
    first = get_item(conn, item_ids[0])
    label = f"Confirmed {first['merchant']}" if len(item_ids) == 1 else f"Confirmed {len(item_ids)} items"
    with decide(conn, "confirm", label) as d:
        for i in item_ids:
            _confirm(conn, d, i, fields or {})


def set_status(conn, item_id, status):
    item = get_item(conn, item_id)
    if item["status"] == "merged":
        raise Conflict("That item was merged. Undo the merge instead.")
    with decide(conn, status, f"{'Rejected' if status == 'rejected' else 'Reopened'} {item['merchant']}") as d:
        d.update("item", item_id, status=status, decided_at=now())


def snooze(conn, item_id, days):
    item = get_item(conn, item_id)
    with decide(conn, "snooze", f"Put off {item['merchant']} for {days} days") as d:
        d.update("item", item_id, snoozed_until=(date.today() + timedelta(days=days)).isoformat())


def split(conn, link_id):
    """The user says a document is not about this item. It becomes its own item."""
    link = one(conn, "SELECT * FROM link WHERE id=?", link_id)
    if not link or link["status"] == "rejected":
        raise Conflict("That document isn't attached any more.")
    if len(evidence(conn, link["item_id"])) < 2:
        raise Conflict("This is the only document for the item. Reject the item instead.")
    record = load(conn, link["record_id"])
    with decide(conn, "split", f"Separated {record['source_name']} from {get_item(conn, link['item_id'])['merchant']}") as d:
        d.update("link", link_id, status="rejected")
        made = new_item(conn, record, d)
        refresh(conn, link["item_id"], d)
    return made


def answer(conn, question_id, yes):
    q = one(conn, "SELECT * FROM question WHERE id=?", question_id)
    if not q or q["status"] != "open":
        raise Conflict("That question is already answered.")
    a, b = get_item(conn, q["a_id"]), get_item(conn, q["b_id"])
    if any(i["status"] not in ("confirmed", "unconfirmed") for i in (a, b)):
        yes = False                                   # one side is gone, so there is nothing to join
    what = {("duplicate", True): "the same purchase", ("duplicate", False): "two separate purchases",
            ("transfer", True): "a transfer between accounts", ("transfer", False): "not a transfer"}[q["kind"], yes]
    with decide(conn, "answer", f"{a['merchant']} and {b['merchant']}: {what}") as d:
        d.update("question", question_id, status="yes" if yes else "no")
        if q["kind"] == "duplicate" and not yes:
            d.update("item", b["id"], held_for=None)
        elif q["kind"] == "duplicate":
            have = {l["record_id"] for l in rows(conn, "SELECT record_id FROM link WHERE item_id=?", a["id"])}
            for e in evidence(conn, b["id"]):
                if e["id"] not in have:
                    d.insert("link", item_id=a["id"], record_id=e["id"], status="confirmed", reason="You said it's the same purchase")
            for o in rows(conn, "SELECT id FROM observation WHERE item_id=?", b["id"]):
                d.update("observation", o["id"], item_id=a["id"])
            for other in rows(conn, "SELECT id FROM item WHERE held_for=?", b["id"]):
                d.update("item", other["id"], held_for=a["id"])
            for other in rows(conn, "SELECT * FROM question WHERE status='open' AND (a_id=? OR b_id=?)", b["id"], b["id"]):
                side = "a_id" if other["a_id"] == b["id"] else "b_id"
                pair = {"a_id": other["a_id"], "b_id": other["b_id"], side: a["id"]}
                if pair["a_id"] == pair["b_id"] or one(conn, "SELECT 1 x FROM question WHERE kind=? AND a_id=? AND b_id=?",
                                                       other["kind"], pair["a_id"], pair["b_id"]):
                    d.update("question", other["id"], status="no")
                else:
                    d.update("question", other["id"], **pair)
            d.update("item", b["id"], status="merged", merged_into=a["id"], held_for=None, decided_at=now())
            refresh(conn, a["id"], d)
        elif yes:
            for me, other in ((a, b), (b, a)):
                d.update("item", me["id"], pair_id=other["id"], category="Transfer",
                         basis=json.dumps({**me["basis"], "category": "user"}))
        else:
            for i in (a, b):
                if i["status"] == "unconfirmed" and i["category"] == "Transfer":
                    d.update("item", i["id"], category="Uncategorised")


def settle(conn, table, row_id, accept, **changes):
    """Confirm or reject a statement balance, trip or reading."""
    if table not in ("balance", "trip", "reading"):
        raise Conflict("Unknown kind of entry.")
    if not one(conn, f"SELECT id FROM {table} WHERE id=?", row_id):
        raise Conflict("That entry doesn't exist.")
    with decide(conn, "confirm" if accept else "rejected", f"{'Confirmed' if accept else 'Rejected'} a {table}") as d:
        d.update(table, row_id, status="confirmed" if accept else "rejected", **changes)


def remove_source(conn, settings, source_id, never_again=False):
    """Take back a wrong upload. Refused once the user has confirmed anything from it.

    never_again keeps only the file's fingerprint, so it is recognised and skipped next time.
    """
    src = one(conn, "SELECT * FROM source WHERE id=?", source_id)
    if not src:
        raise Conflict("That document doesn't exist.")
    with transaction(conn):
        items = rows(conn, "SELECT DISTINCT i.id,i.status,(SELECT COUNT(*) FROM link x JOIN record y ON y.id=x.record_id WHERE "
                     "x.item_id=i.id AND y.source_id!=?) others FROM item i JOIN link l ON l.item_id=i.id JOIN record r ON "
                     "r.id=l.record_id WHERE r.source_id=?", source_id, source_id)
        settled = any(i["status"] != "unconfirmed" for i in items) or any(
            one(conn, f"SELECT 1 x FROM {t} WHERE source_id=? AND status='confirmed'", source_id) for t in ("balance", "trip", "reading"))
        if settled or one(conn, "SELECT 1 x FROM link l JOIN record r ON r.id=l.record_id WHERE r.source_id=? AND l.status!='proposed'", source_id):
            raise Conflict("You've already made decisions using this document, so it stays. Undo those first.")
        only = [i["id"] for i in items if not i["others"]]
        for i in only:
            if one(conn, "SELECT 1 x FROM question WHERE status!='open' AND (a_id=? OR b_id=?)", i, i) or \
               one(conn, "SELECT 1 x FROM observation WHERE item_id=?", i):
                raise Conflict("You've answered questions or written notes about items from this document. Undo those first.")
        conn.execute("DELETE FROM line WHERE record_id IN (SELECT id FROM record WHERE source_id=?)", (source_id,))
        conn.execute("DELETE FROM link WHERE record_id IN (SELECT id FROM record WHERE source_id=?)", (source_id,))
        for i in only:
            for q in rows(conn, "SELECT * FROM question WHERE kind='transfer' AND (a_id=? OR b_id=?)", i, i):
                other = q["b_id"] if q["a_id"] == i else q["a_id"]
                conn.execute("UPDATE item SET category='Uncategorised' WHERE id=? AND status='unconfirmed'", (other,))
            conn.execute("DELETE FROM question WHERE a_id=? OR b_id=?", (i, i))
            conn.execute("UPDATE item SET held_for=NULL WHERE held_for=?", (i,))
            conn.execute("DELETE FROM item WHERE id=?", (i,))
        for t in ("record", "analysis", "balance", "trip", "reading", "point", "location"):
            conn.execute(f"DELETE FROM {t} WHERE source_id=?", (source_id,))
        conn.execute("DELETE FROM source WHERE id=?", (source_id,))
        for i in items:
            if i["others"]:
                refresh(conn, i["id"])
        if never_again and not one(conn, "SELECT id FROM ignored WHERE sha256=?", src["sha256"]):
            insert(conn, "ignored", sha256=src["sha256"], name=src["name"], at=now())
    if src["kept"] and src["path"]:                     # files left in place are never touched
        (settings.data_dir / src["path"]).unlink(missing_ok=True)
