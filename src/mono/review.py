"""The review desk: what needs a decision, the documents for it, and the decisions."""
import hashlib
import json
import re
import secrets
from datetime import date, timedelta

from . import closing
from .assess import assess
from .categories import UNKNOWN, kind_of, kinds
from .continuity import findings
from .correlate import OTHER_ACCOUNT, differs, evidence, find_match, general, is_rough, load, merchant_key, move, new_item, place, refresh, release, settle_copies
from .db import Conflict, decide, insert, now, one, rows, transaction, undo, update
from .rules import learn, reasons, recategorise, together
from .trust import accepted, official

FIELDS = ("date", "amount", "merchant", "category", "account_id", "asset_id")


def get_item(conn, item_id):
    item = one(conn, "SELECT * FROM item WHERE id=?", item_id)
    if not item:
        raise Conflict("That item doesn't exist.")
    return {**item, "basis": json.loads(item["basis"])}


def hand_split(conn, item_id):
    return one(conn, "SELECT l.id link_id, l.record_id FROM link l JOIN record r ON r.id=l.record_id WHERE l.item_id=? AND l.status!='rejected' "
               "AND json_extract(r.locator,'$.split')=1 ORDER BY l.id DESC LIMIT 1", item_id)


def divide(conn, item_id, parts):
    """The user says what one amount was made up of. An empty list takes the division away again."""
    item = get_item(conn, item_id)
    said = f"You divided {item['merchant']} into {len(parts)} parts"
    with decide(conn, "edit", said if parts else f"Took the division of {item['merchant']} away") as d:
        divide_in(conn, d, item, parts)


def divide_in(conn, d, item, parts):
    """The same as part of a larger decision."""
    item_id, said = item["id"], f"You divided {item['merchant']} into {len(parts)} parts"
    if item["status"] in ("merged", "rejected"):
        raise Conflict("This item is no longer in use.")
    if any(p["amount"] * item["amount"] <= 0 for p in parts) or abs(sum(p["amount"] for p in parts)) > abs(item["amount"]):
        raise Conflict("The parts have to go the same way as the whole, and can't add up to more.")
    if old := hand_split(conn, item_id):
        d.update("link", old["link_id"], status="rejected", reason="You divided it again")
    if not parts:
        return
    stamp = now()
    source_id = d.insert("source", sha256=hashlib.sha256(f"{said}|{stamp}|{secrets.token_hex(8)}".encode()).hexdigest(), name="Typed by you", mime="text/plain", kind="typed", path="", kept=0,
                         size=len(said), added_at=stamp, occurred_at=item["date"], text=said)
    run = d.insert("analysis", source_id=source_id, reader="you", version=1, ran_at=stamp, status="read")
    data = {k: item[k] for k in ("date", "amount", "merchant", "currency", "account_id", "asset_id")}
    record_id = d.insert("record", source_id=source_id, analysis_id=run, role="typed", locator=json.dumps({"line": 1, "split": 1}), data=json.dumps(data))
    d.insert("link", item_id=item_id, record_id=record_id, status="confirmed", reason="You divided it")
    for n, p in enumerate(parts, start=1):
        d.insert("line", record_id=record_id, ordinal=n, description=p["description"] or p["category"], amount=p["amount"], category=p["category"], status="confirmed")


def lines_for(conn, item_id):
    """Detail from one document only, so a photo and a PDF of one receipt don't double up."""
    found = rows(conn, "SELECT n.* FROM line n JOIN link l ON l.record_id=n.record_id WHERE l.item_id=? "
                 "AND l.status!='rejected' ORDER BY n.record_id, n.ordinal", item_id)
    groups = {}
    for n in found:
        groups.setdefault(n["record_id"], []).append(n)
    if by_hand := hand_split(conn, item_id):             # what the user divided goes before what a receipt lists
        return groups.get(by_hand["record_id"], [])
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
    fine = accepted(conn, today)
    added = rows(conn, f"SELECT DISTINCT i.* FROM item i JOIN link l ON l.item_id=i.id WHERE i.status='confirmed' "
                 f"AND l.status='proposed' AND {awake} ORDER BY i.date DESC", today)
    return {
        "findings": findings(conn, today),
        "questions": questions,
        "items": [i for i in items if i["id"] not in asked and i["id"] not in fine],
        "new_evidence": added,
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
    from .regular import about
    judged = assess(conn, item, held)
    if rule := item["basis"].get("rule"):
        item["rule"] = one(conn, "SELECT id, name FROM rule WHERE id=?", rule)
    item["why"] = reasons(conn)(item["basis"])
    item |= {"accepted": judged["accepted"], "true": item["status"] == "confirmed" or bool(judged["accepted"]),
             "kind": kind_of(kinds(conn), item["category"], item["amount"])}
    return {
        "item": item, "regular": about(conn, item_id), "activity": one(conn, "SELECT a.id, a.name FROM item_activity x JOIN activity a ON a.id=x.activity_id WHERE x.item_id=?", item_id), "activities": rows(conn, "SELECT id, name FROM activity WHERE kind NOT IN ('home','sleep') ORDER BY position, id"), "evidence": held, "assessment": judged, "differs": differs, "lines": lines_for(conn, item_id), "divided": bool(hand_split(conn, item_id)), "history": history,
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
        elif value is not None and (f != "category" or f in fields or basis.get(f) == "user"):
            basis[f] = "user"                          # a suggestion nobody looked at stays a suggestion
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
        if fields and "category" in fields:
            learn(conn, d, first, fields["category"])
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
        recategorise(conn, d)
    return made


def answer(conn, question_id, yes):
    q = one(conn, "SELECT * FROM question WHERE id=?", question_id)
    if not q or q["status"] != "open":
        raise Conflict("That question is already answered.")
    a, b = get_item(conn, q["a_id"]), get_item(conn, q["b_id"])
    what = {("duplicate", True): "the same purchase", ("duplicate", False): "two separate purchases",
            ("transfer", True): "a transfer between accounts", ("transfer", False): "not a transfer"}[q["kind"], yes]
    with decide(conn, "answer", f"{a['merchant']} and {b['merchant']}: {what}") as d:
        answer_one(conn, d, question_id, yes)


def answer_one(conn, d, question_id, yes):
    q = one(conn, "SELECT * FROM question WHERE id=?", question_id)
    if not q or q["status"] != "open":
        raise Conflict("That question is already answered.")
    a, b = get_item(conn, q["a_id"]), get_item(conn, q["b_id"])
    if any(i["status"] not in ("confirmed", "unconfirmed") for i in (a, b)):
        yes = False                                   # one side is gone, so there is nothing to join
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
        table = kinds(conn)
        loan = one(conn, "SELECT 1 x FROM account WHERE id=? AND type='loan'", b["account_id"])
        for me, other in ((a, b), (b, a)):
            d.update("item", me["id"], pair_id=other["id"], category=one(conn, "SELECT category c FROM item WHERE id=?", me["id"])["c"] if table.get(me["category"]) == "transfer" or (me is a and loan and table.get(me["category"]) == "debt") else "Between my accounts",
                     basis=json.dumps({**me["basis"], "category": "user"}))
    else:
        for i in (a, b):
            if i["status"] == "unconfirmed" and kinds(conn).get(i["category"]) in ("transfer", "debt") and i["basis"].get("category") != "user":
                d.update("item", i["id"], category=UNKNOWN)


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
    if one(conn, "SELECT 1 x FROM fill WHERE source_id=? OR dash_id=?", source_id, source_id):
        raise Conflict("A fill-up was read from this document, so it stays. Take the fill-up away first.")
    with transaction(conn):
        items = rows(conn, "SELECT DISTINCT i.id,i.status,(SELECT COUNT(*) FROM link x JOIN record y ON y.id=x.record_id WHERE "
                     "x.item_id=i.id AND y.source_id!=?) others FROM item i JOIN link l ON l.item_id=i.id JOIN record r ON "
                     "r.id=l.record_id WHERE r.source_id=?", source_id, source_id)
        for i in items:                                     # left out by the app, not by the user
            if i["status"] == "rejected" and one(conn, "SELECT 1 x FROM item WHERE id=? AND decided_at IS NULL AND json_extract(basis,'$.left_out')=1", i["id"]):
                i["status"] = "unconfirmed"
        settled = any(i["status"] != "unconfirmed" for i in items) or any(
            one(conn, f"SELECT 1 x FROM {t} WHERE source_id=? AND status='confirmed'", source_id) for t in ("balance", "trip", "reading"))
        if settled or one(conn, "SELECT 1 x FROM link l JOIN record r ON r.id=l.record_id WHERE r.source_id=? AND l.status!='proposed'", source_id):
            raise Conflict("You've already made decisions using this document, so it stays. Undo those first.")
        only = [i["id"] for i in items if not i["others"]]
        for i in only:
            if one(conn, "SELECT 1 x FROM question WHERE status IN ('yes','no') AND (a_id=? OR b_id=?)", i, i) or \
               one(conn, "SELECT 1 x FROM observation WHERE item_id=?", i):
                raise Conflict("You've answered questions or written notes about items from this document. Undo those first.")
        conn.execute("DELETE FROM line WHERE record_id IN (SELECT id FROM record WHERE source_id=?)", (source_id,))
        conn.execute("DELETE FROM link WHERE record_id IN (SELECT id FROM record WHERE source_id=?)", (source_id,))
        for i in only:
            for q in rows(conn, "SELECT * FROM question WHERE kind='transfer' AND status!='gone' AND (a_id=? OR b_id=?)", i, i):
                other = q["b_id"] if q["a_id"] == i else q["a_id"]
                conn.execute("UPDATE item SET category='Uncategorised' WHERE id=? AND status='unconfirmed'", (other,))
            conn.execute("DELETE FROM question WHERE a_id=? OR b_id=?", (i, i))
            conn.execute("UPDATE item SET held_for=NULL WHERE held_for=?", (i,))
            conn.execute("DELETE FROM rule_member WHERE item_id=?", (i,))
            conn.execute("DELETE FROM item WHERE id=?", (i,))
        for t in ("record", "section", "correction", "region", "analysis", "detail", "balance", "trip", "reading", "point", "location", "coin_move", "holding", "trade"):
            conn.execute(f"DELETE FROM {t} WHERE source_id=?", (source_id,))
        conn.execute("DELETE FROM source WHERE id=?", (source_id,))
        for i in items:
            if i["others"]:
                refresh(conn, i["id"])
        settle_copies(conn)
        if never_again and not one(conn, "SELECT id FROM ignored WHERE sha256=?", src["sha256"]):
            insert(conn, "ignored", sha256=src["sha256"], name=src["name"], at=now())
    if src["kept"] and src["path"]:                     # files left in place are never touched
        (settings.data_dir / src["path"]).unlink(missing_ok=True)


def bulk(conn, item_ids, values, and_confirm=False):
    """Change many items at once. Setting a category or account says nothing about whether they happened."""
    items = [get_item(conn, i) for i in dict.fromkeys(item_ids)]
    if any(i["status"] in ("merged", "rejected") for i in items):
        raise Conflict("Some of these were rejected or merged. Clear the selection and try again.")
    words = {"category": "category", "account_id": "account", "asset_id": "what it was for"}
    what = " and ".join(words[k] for k in values) or "nothing"
    with decide(conn, "edit", f"Set {what} on {len(items)} item(s)" if values else f"Confirmed {len(items)} items") as d:
        for i in items:
            if "category" in values:
                learn(conn, d, i, values["category"])
            if values:
                d.update("item", i["id"], **values, basis=json.dumps(i["basis"] | {k: "user" for k in values}))
            if and_confirm:
                _confirm(conn, d, i["id"], {})
        if "category" in values:
            recategorise(conn, d)


def to_sort(conn, show="category", source_id=None, account_id=None):
    """Items to go through one by one."""
    fine, where, args = accepted(conn), ["i.status IN ('confirmed','unconfirmed')"], []
    if source_id:
        where.append("EXISTS (SELECT 1 FROM link l JOIN record r ON r.id=l.record_id WHERE l.item_id=i.id AND l.status!='rejected' AND r.source_id=?)")
        args.append(source_id)
    if account_id:
        where.append("i.account_id=?")
        args.append(account_id)
    if show == "category":
        where.append("COALESCE(json_extract(i.basis,'$.category'),'') NOT IN ('user','rule')")
    found = rows(conn, f"SELECT i.*, a.name account FROM item i LEFT JOIN account a ON a.id=i.account_id WHERE {' AND '.join(where)} ORDER BY i.date DESC, i.id DESC", *args)
    if show == "unconfirmed":
        found = [i for i in found if i["status"] == "unconfirmed" and i["id"] not in fine]
    why = reasons(conn)
    for i in found:
        i["why"] = why(i["basis"])
        i |= {"accepted": fine.get(i["id"]), "key": merchant_key(i["merchant"]) + ("+" if i["amount"] > 0 else "-"), "basis": json.loads(i["basis"]), "general": general(merchant_key(i["merchant"]))}
    return found


# Documents

def badges(conn):
    """{source_id: (state, words)} for the list of documents. See criteria.py."""
    from .criteria import judge
    return {i: (v["state"], v["says"]) for i, v in judge(conn).items()}


def _claims(conn, source_id):
    return rows(conn, "SELECT r.id record_id, l.id link_id, l.item_id FROM record r JOIN link l ON l.record_id=r.id WHERE r.source_id=? AND l.status!='rejected'", source_id)


def set_account(conn, settings, source_id, account_id, key=None, guessed=False, follow=True):
    """Say which account a document, or one part of it, belongs to. Items, balances and matches follow."""
    from .ingest import about, original, reread
    src = one(conn, "SELECT * FROM source WHERE id=?", source_id)
    account = one(conn, "SELECT * FROM account WHERE id=?", account_id)
    with transaction(conn):
        if key:
            part = one(conn, "SELECT * FROM section WHERE source_id=? AND key=?", source_id, key)
            if not part:
                raise Conflict("That part of the document isn't there any more. Reload the page.")
            before = part["account_id"]
            update(conn, "section", part["id"], account_id=account_id, expected=int(guessed))
            if part["last4"] and not account["last4"]:
                update(conn, "account", account_id, last4=part["last4"])
            conn.execute("UPDATE balance SET account_id=? WHERE source_id=? AND section=?", (account_id, source_id, key))
        else:
            before = src["account_id"]
            if not guessed and not account["last4"] and src["kind"] == "statement" and (digits := about(src)["last4"]):
                update(conn, "account", account_id, last4=digits)
            update(conn, "source", source_id, account_id=account_id, expected=int(guessed))
            conn.execute("UPDATE balance SET account_id=? WHERE source_id=?", (account_id, source_id))
        if src["institution_id"] and not account["institution_id"]:
            update(conn, "account", account_id, institution_id=src["institution_id"])
        for c in _claims(conn, source_id):
            record, item = load(conn, c["record_id"]), get_item(conn, c["item_id"])
            if key and json.loads(record["locator"]).get("section") != key:
                continue
            conn.execute("UPDATE record SET data=? WHERE id=?", (json.dumps(record["data"] | {"account_id": account_id}), c["record_id"]))
            others = [e for e in evidence(conn, item["id"]) if e["source_id"] != source_id]
            if any(differs(conn, account_id, e["data"].get("account_id")) for e in others):
                update(conn, "link", c["link_id"], status="rejected", reason=OTHER_ACCOUNT)
                place(conn, c["record_id"])
                refresh(conn, item["id"])
                continue
            if item["account_id"] in (None, before) or item["basis"].get("account_id") != "user":
                update(conn, "item", item["id"], account_id=account_id)
            if not others and item["status"] == "unconfirmed":      # it may now match something it couldn't before
                found = find_match(conn, load(conn, c["record_id"]), skip=(item["id"],))
                if found and found[0][0] == "same":
                    move(conn, c["link_id"], c["record_id"], one(conn, "SELECT * FROM item WHERE id=?", item["id"]), found[1], found[0][2])
        release(conn)
        settle_copies(conn)
        recategorise(conn)
        insert(conn, "decision", at=now(), action="edit", summary=f"{src['name']}{', ' + part['label'] if key else ''} belongs to {account['name']}", changes="[]")
    if src["kind"] != "typed" and original(conn, settings, src):     # the kind of account can change how a file reads
        try:
            reread(conn, settings, source_id)
        except Conflict:
            pass
    if not guessed and follow:
        with together(conn):
            _place_others(conn, settings)


def _place_others(conn, settings):
    """With one document placed, others are often clear too: same last digits, or the same rows."""
    from .ingest import about
    from .ingest.base import Claim
    from .institutions import expect
    for s in rows(conn, "SELECT * FROM source s WHERE kind='statement' AND account_id IS NULL"):
        parts = rows(conn, "SELECT * FROM section WHERE source_id=?", s["id"])
        told = [(json.loads(r["data"]), json.loads(r["locator"]).get("section")) for r in rows(
            conn, "SELECT r.data, r.locator FROM record r JOIN link l ON l.record_id=r.id AND l.status!='rejected' WHERE r.source_id=?", s["id"])]
        for p in parts or [{"key": None, "account_id": None, **about(s)}]:
            if p["account_id"]:
                continue
            claims = [Claim("bank", t["date"], t["amount"], t["merchant"]) for t, key in told if key == p["key"]]
            account = expect(conn, claims, s["institution_id"], None if any(t.get("tracker") for t, _ in told) else p["type"], p["last4"], s["id"], [x["account_id"] for x in parts if x["account_id"]])
            if account:
                set_account(conn, settings, s["id"], account, p["key"], guessed=True)
                p["account_id"] = account


def set_pages(conn, settings, source_id, pages):
    """The user says which page is about which account: {page: account id, or 0 for no transactions}."""
    from .ingest import reread
    old = one(conn, "SELECT page_map FROM source WHERE id=?", source_id)["page_map"]
    update(conn, "source", source_id, page_map=json.dumps(pages) if pages else None)
    try:
        return reread(conn, settings, source_id)
    except Conflict:
        update(conn, "source", source_id, page_map=old)
        raise


def set_trusted(conn, source_id, trusted):
    src = one(conn, "SELECT * FROM source WHERE id=?", source_id)
    with decide(conn, "edit", f"Marked {src['name']} as {'accurate' if trusted else 'not checked'}") as d:
        d.update("source", source_id, trusted=int(trusted))


def set_balances(conn, source_id, stated, key=None):
    """The user reads the balances off the statement when the app couldn't, or got them wrong."""
    src = one(conn, "SELECT * FROM source WHERE id=?", source_id)
    account = one(conn, "SELECT account_id a FROM section WHERE source_id=? AND key=?", source_id, key)["a"] if key else src["account_id"]
    with decide(conn, "edit", f"Set the balances stated by {src['name']}") as d:
        for b in rows(conn, "SELECT * FROM balance WHERE source_id=? AND status!='rejected'", source_id):
            if not key or b["section"] == key or (b["section"] is None and b["account_id"] == account):
                d.update("balance", b["id"], status="rejected")
        for as_of, amount in stated:
            d.insert("balance", account_id=account, as_of=as_of, amount=amount, basis="statement", source_id=source_id, section=key,
                     status="confirmed", created_at=now())


def document(conn, settings, source_id):
    """What one document adds, what it confirms, and whether it adds up, account by account."""
    from . import patterns, regions
    from .continuity import LIVE, POSTED, beside
    from .ingest import original
    src = one(conn, "SELECT s.*, n.name institution FROM source s LEFT JOIN institution n ON n.id=s.institution_id WHERE s.id=?", source_id)
    fine, text = accepted(conn), src["text"].splitlines()
    found = rows(conn, "SELECT i.id, i.date, i.merchant, i.amount, i.currency, i.category, json_extract(i.basis,'$.category') category_by, i.basis, i.status, i.approx, i.held_for, json_extract(r.data,'$.date') doc_date, COALESCE(json_extract(r.data,'$.posted'), json_extract(r.data,'$.date')) counted, "
                 "json_extract(r.data,'$.amount') doc_amount, json_extract(r.data,'$.merchant') doc_merchant, json_extract(r.data,'$.direction_guessed') unsure, json_extract(r.locator,'$.line') line, "
                 "COALESCE(json_extract(r.locator,'$.part'),0) part, json_extract(r.locator,'$.page') page, json_extract(r.locator,'$.added') added, json_extract(r.locator,'$.box') box, json_extract(r.locator,'$.section') section, r.role, r.confidence, "
                 "(SELECT GROUP_CONCAT(DISTINCT s2.name) FROM link l2 JOIN record r2 ON r2.id=l2.record_id JOIN source s2 ON s2.id=r2.source_id WHERE l2.item_id=i.id AND l2.status!='rejected' AND r2.source_id!=r.source_id) also "
                 "FROM record r JOIN link l ON l.record_id=r.id AND l.status!='rejected' JOIN item i ON i.id=l.item_id WHERE r.source_id=? AND i.status!='merged' ORDER BY doc_date, r.id", source_id)
    why = reasons(conn)
    for i in found:
        i["box"] = json.loads(i["box"]) if i["box"] else None
        i["accepted"], i["why"] = fine.get(i["id"]), why(i.pop("basis"))
        i["written"] = re.sub(r"\s+", " ", text[i["line"] - 1]).strip()[:240] if i["line"] and i["line"] <= len(text) else None
    ruled = json.loads((one(conn, "SELECT applied FROM analysis WHERE source_id=? ORDER BY id DESC LIMIT 1", source_id) or {"applied": "[]"})["applied"])
    titles = {r["id"]: r["name"] for r in rows(conn, "SELECT id, name FROM reading_rule")}
    ruled = [{**a, "name": titles.get(a["rule"], "a rule since deleted"), "gone": a["rule"] not in titles} for a in ruled]
    way = {a["line"]: a for a in ruled if a["does"] in ("in", "out")}
    for i in found:
        i["way_by"] = way.get(i["line"]) if not i["added"] and way.get(i["line"], {}).get("amount") == abs(i["doc_amount"]) else None
    every = rows(conn, "SELECT * FROM balance WHERE source_id=? AND status!='rejected' ORDER BY as_of", source_id)
    parts = rows(conn, "SELECT * FROM section WHERE source_id=? ORDER BY id", source_id)
    single = not parts
    if single:
        parts = [{"key": None, "label": None, "account_id": src["account_id"], "expected": src["expected"]}]
    from . import investments
    from .criteria import judge
    inside = {x["section"]: x for x in investments.within(conn, source_id)}
    sections, ending = [], closing.suggestions(conn)
    for p in parts:
        account = one(conn, "SELECT id, name, type, currency, closed_on FROM account WHERE id=?", p["account_id"]) or {}
        mine = found if single else [i for i in found if i["section"] == p["key"]]
        stated = every if single else [b for b in every if b["section"] == p["key"] or (b["section"] is None and b["account_id"] and b["account_id"] == p["account_id"])]
        out = {**{k: p[k] for k in ("key", "label", "account_id", "expected")}, "account": account.get("name"), "account_type": account.get("type"), "currency": account.get("currency"), "closed_on": account.get("closed_on"),
               "closing": next((c for c in ending if c["account_id"] == p["account_id"] and c["source_id"] == source_id), None),
               "new_name": p["label"], "investing": inside.get(p["key"]), "items": mine, "stated": stated, "check": None, "elsewhere": [], "clues": [], "beside": {"before": None, "after": None}}
        if stated and p["account_id"] and src["kind"] == "statement":
            out["beside"] = beside(conn, p["account_id"], source_id, stated[0] if len(stated) > 1 else None, stated[-1])
        if len(stated) >= 2 and not out["investing"]:          # what investments are worth also moves by itself
            start, end = stated[0], stated[-1]
            total = sum(i["doc_amount"] for i in mine if start["as_of"] < i["counted"] <= end["as_of"])
            out["check"] = {"from": start["as_of"], "to": end["as_of"], "opening": start["amount"], "closing": end["amount"], "rows": total, "off": end["amount"] - start["amount"] - total}
            if p["account_id"]:
                here = {i["id"] for i in mine}
                out["elsewhere"] = [i for i in rows(conn, f"SELECT i.id, i.date, i.merchant, i.amount, i.currency, i.status, i.approx, {POSTED} posted FROM item i WHERE {LIVE} AND i.account_id=? "
                                                    "ORDER BY posted", p["account_id"]) if start["as_of"] < i["posted"] <= end["as_of"] and i["id"] not in here]
            if out["check"]["off"]:
                out["clues"] = _clues(src["text"], out["check"]["off"], mine, out["elsewhere"], {i["line"] for i in found}, [a for a in ruled if a["does"] == "skip" and (single or a["key"] == p["key"])])
        sections.append(out)
    pages = 0
    if src["mime"] == "application/pdf" and (path := original(conn, settings, src)):
        from .locate import page_count
        try:
            pages = page_count(str(path), src["sha256"])
        except Exception:
            pages = 0
    figures = rows(conn, "SELECT * FROM detail WHERE source_id=? ORDER BY line, id", source_id)
    for out in sections:
        out["details"] = [f for f in figures if single or f["section"] == out["key"]]
    tables, judged = _judged(conn, src, sections, found)
    if not judged and (inside or any(i["role"] == "copy" for i in found)):      # exports have no page to show, but do say what proves them
        from .ingest import judged as kept
        proof = kept(conn, source_id).get("checks", [])
    else:
        proof = []
    return {"source": {k: src[k] for k in ("id", "name", "kind", "mime", "note", "status", "trusted", "kept", "occurred_at", "institution", "read_as")}, "judged": judged, "proof": proof, "reading": judge(conn, source_id).get(source_id), "official": official(src), "sections": sections, "pages": pages,
            "details": [f for f in figures if not single and f["section"] not in {p["key"] for p in parts}], "tables": tables,
            "left_out": [a for a in ruled if a["does"] == "skip"], "identified": [a for a in ruled if a["does"] == "belongs"],
            "page_map": json.loads(src["page_map"] or "{}"), "pictures": src["mime"] == "application/pdf" or src["mime"].startswith("image/"),
            "corrections": one(conn, "SELECT COUNT(*) n FROM correction WHERE source_id=?", source_id)["n"], "boxes": len(regions.load(conn, source_id)),
            "could_follow": [s["id"] for s in patterns.siblings(conn, src["institution_id"], source_id)[2]] if judged and judged["proven"] and src["kind"] == "statement" else []}


def _judged(conn, src, sections, found):
    """The tables in the text, and what the document was taken for: {kind, name, why, by, others, checks, proven}."""
    from .ingest import judged, reader_for, what
    from .ingest.structure import in_text
    if reader_for(src["name"]) not in ("pdf", "text", "photo"):
        return [], None
    kept, every = judged(conn, src["id"]), in_text([src["text"]])[0]
    tables = [{k: t[k] for k in ("title", "kind", "kind_name", "why", "first", "last", "checks")} | {"columns": [{k: c.get(k) for k in ("name", "role", "why")} for c in t["columns"]], "rows": len(t["lines"])} for t in every]
    wrong = json.loads(src["not_as"] or "[]")
    guesses = kept.get("guesses") or what.guess(src["text"], every, wrong=wrong)
    checks = kept["checks"] if "checks" in kept else [c for t in every if t["kind"] == "transactions" for c in t["checks"]]
    if src["kind"] == "statement":                          # worked out from what stands now, since rows may have been corrected or balances typed in
        ends = [{"ok": not x["check"]["off"], "says": (f"{x['label']}: " if x["label"] and len(sections) > 1 else "") + ("The rows lead from the opening to the closing balance" if not x["check"]["off"] else f"The rows miss the closing balance by {abs(x['check']['off']) / 100:,.2f}")} for x in sections if x["check"]]
        if ends and all(c["ok"] for c in ends):
            checks = [c for c in checks if c["ok"] or not c.get("table")]
        for x in sections:
            for side, mine, theirs in (("before", "opening", "closed"), ("after", "closing", "opened")):
                if (b := x["beside"][side]) and b["agrees"] is not None:
                    ends.append({"ok": b["agrees"], "says": (f"{x['label']}: " if x["label"] and len(sections) > 1 else "") + (f"Its {mine} balance is what {b['name']} {theirs} with" if b["agrees"] else
                                 f"{b['name']} {theirs} with {abs(b['amount']) / 100:,.2f}, not with the {mine} balance stated here")})
        checks = ends + [c for c in checks if "closing balance" not in c["says"] or (c["ok"] is None and not ends)]
    elif src["kind"] == "paystub" and (net := (kept.get("pay") or {}).get("net")):
        when = kept["pay"].get("date")
        paid = when and one(conn, "SELECT i.id, i.date, i.merchant, a.name account FROM item i LEFT JOIN account a ON a.id=i.account_id WHERE i.amount=? AND i.status IN ('confirmed','unconfirmed') "
                            "AND ABS(julianday(i.date)-julianday(?))<=7 ORDER BY ABS(julianday(i.date)-julianday(?)) LIMIT 1", net, when, when)
        checks = checks + [{"ok": True, "says": f"{paid['merchant']} brought in exactly the net pay on {paid['date']}" + (f", in {paid['account']}" if paid["account"] else ""), "item_id": paid["id"]} if paid else
                           {"ok": None, "says": f"No deposit of {net / 100:,.2f} near that date is among your items yet"}]
        from .regular import about
        if paid and (pay := about(conn, paid["id"])) and pay["due"]:
            checks.append({"ok": True, "says": f"It proves the paycheck due {pay['due']}" + (f" from {pay['employer']}" if pay["employer"] else "") + f", found by the rule “{pay['rule']}”", "item_id": paid["id"]})
    checks = list({c["says"]: c for c in checks}.values())
    mine = next((g for g in guesses if g["kind"] == src["kind"]), None)
    said = bool(src["read_as"])
    return tables, {"kind": src["kind"], "name": what.KINDS.get(src["kind"], src["kind"].capitalize()), "why": ["you said so"] if said else mine["why"] if mine else [], "by": "you" if said else "app",
                    "others": [g for g in guesses if g["kind"] != src["kind"] and (g["score"] > 1 or g["kind"] == "document" or g["wrong"])], "ruled_out": wrong, "checks": checks,
                    "proven": False if any(c["ok"] is False for c in checks) else True if any(c["ok"] for c in checks) else None}


def _clues(text, off, found, elsewhere, read_lines, left_out=()):
    """What could explain why a statement's rows miss its closing balance, best guess first."""
    from .ingest.base import cents
    from .ingest.paper import AMOUNT, CLOSING, DATE, DAY, OPENING
    out = []
    for i in found:
        if -i["doc_amount"] == off and i["line"] is not None and not i["added"]:
            out.append({"kind": "extra", "line": i["line"], "part": i["part"], "amount": i["doc_amount"], "date": i["doc_date"], "merchant": i["doc_merchant"]})
        if -2 * i["doc_amount"] == off:
            out.append({"kind": "turn", "line": i["line"], "part": i["part"], "amount": -i["doc_amount"], "date": i["doc_date"], "merchant": i["doc_merchant"]})
    for i in elsewhere:
        if i["amount"] == off:
            out.append({"kind": "add", "line": None, "amount": i["amount"], "date": i["posted"], "merchant": i["merchant"], "text": "It's in this account for these dates, but wasn't found on the statement"})
    for a in left_out:
        if a["amount"] == abs(off):
            out.append({**a, "kind": "ruled", "amount": off, "merchant": a["text"]})
    read_lines = read_lines | {a["line"] for a in left_out}
    dated = []
    for n, l in enumerate(text.splitlines(), start=1):
        figures = [abs(cents(x) or 0) for x in re.findall(AMOUNT, l)]
        if n in read_lines or not figures or OPENING.search(l) or CLOSING.search(l):
            continue
        clue = {"kind": "line", "line": n, "amount": off if abs(off) in figures else None, "text": re.sub(r"\s+", " ", l).strip()[:160]}
        if clue["amount"]:
            out.append(clue)
        elif re.match(rf"\s*(?:{DAY}|{DATE.pattern})", l) and re.search(r"[A-Za-z]{3}", l):
            dated.append(clue)
    return out[:8] + dated[:12]


def correct(conn, settings, source_id, line, part, data):
    """Fix one row of a reading, or add one it missed. Kept apart from the reading, and applied every time."""
    from .ingest import reread
    if line is not None:
        old = one(conn, "SELECT data FROM correction WHERE source_id=? AND line=? AND part=?", source_id, line, part)
        data = data if data.get("skip") or not old else json.loads(old["data"]) | data
        data.pop("skip", None) if len(data) > 1 else None
        conn.execute("DELETE FROM correction WHERE source_id=? AND line=? AND part=?", (source_id, line, part))
    insert(conn, "correction", source_id=source_id, line=line, part=part, data=json.dumps(data), at=now())
    return reread(conn, settings, source_id)


def read_as(conn, settings, source_id, kind):
    """The user says what a document is. None lets the print decide again, and forgets what was ruled out."""
    from .ingest import reread
    from .ingest.what import KINDS
    src = one(conn, "SELECT name, read_as, not_as FROM source WHERE id=?", source_id)
    if src["read_as"] != kind or src["not_as"]:
        with decide(conn, "edit", f"Said {src['name']} is {'read by the app' if kind is None else 'nothing to count' if kind == 'document' else 'a ' + KINDS[kind].lower()}") as d:
            d.update("source", source_id, read_as=kind, not_as=None)
    return reread(conn, settings, source_id)


def not_that(conn, settings, source_id):
    """The user says the present guess is wrong, without saying what it is: rule it out and guess again."""
    from .ingest import reread
    from .ingest.what import KINDS
    src = one(conn, "SELECT name, kind, not_as FROM source WHERE id=?", source_id)
    kind = src["kind"] if src["kind"] in KINDS else "document"
    wrong = [*json.loads(src["not_as"] or "[]"), kind]
    if not set(KINDS) - {"document"} - set(wrong):
        raise Conflict("Every kind has been ruled out. Choose one from the list, or let the app decide again.")
    with decide(conn, "edit", f"Said {src['name']} isn't a {KINDS[kind].lower()}") as d:
        d.update("source", source_id, read_as=None, not_as=json.dumps(sorted(set(wrong))))
    return reread(conn, settings, source_id)


def draw(conn, settings, source_id, values, region_id=None):
    """Keep a box the user drew or corrected, and read the document again with it. It takes the place of any box that was there."""
    from .ingest import reread
    from .regions import same_place
    there = [r for r in rows(conn, "SELECT * FROM region WHERE source_id=? AND page=? ORDER BY id", source_id, values["page"]) if r["id"] != region_id and same_place({**r, "box": json.loads(r["box"])}, values)]
    name = one(conn, "SELECT name FROM source WHERE id=?", source_id)["name"]
    values = values | {"box": json.dumps(values["box"]), "columns": json.dumps(values["columns"]) if values["columns"] else None, "at": now()}
    with decide(conn, "edit", f"Marked a table on page {values['page']} of {name}") as d:
        if not region_id and there:
            region_id = there.pop()["id"]
        for r in there:
            d.touch("region", r["id"])
            conn.execute("DELETE FROM region WHERE id=?", (r["id"],))
        if region_id:
            d.update("region", region_id, **values)
        else:
            region_id = d.insert("region", source_id=source_id, **values)
    try:
        return reread(conn, settings, source_id) | {"id": region_id}
    except Conflict:
        undo(conn, d.id)
        raise


def undraw(conn, settings, region):
    """Go back to what the app makes of that place."""
    from .ingest import reread
    from .regions import same_place
    boxed = {**region, "box": json.loads(region["box"])}
    with decide(conn, "edit", f"Took back a marked table on page {region['page']}") as d:
        for r in rows(conn, "SELECT * FROM region WHERE source_id=? AND page=?", region["source_id"], region["page"]):
            if r["id"] == region["id"] or same_place({**r, "box": json.loads(r["box"])}, boxed):      # copies under it go too
                d.touch("region", r["id"])
                conn.execute("DELETE FROM region WHERE id=?", (r["id"],))
    return reread(conn, settings, region["source_id"])


def account_details(conn, account_id):
    """Figures its statements state, apart from transactions, each with how it changed from one statement to the next."""
    found = rows(conn, "SELECT d.*, s.name source_name, s.occurred_at, (SELECT MAX(b.as_of) FROM balance b WHERE b.source_id=d.source_id AND b.status!='rejected' "
                 "AND (d.section IS NULL OR b.section=d.section)) closing FROM detail d JOIN source s ON s.id=d.source_id LEFT JOIN section c ON c.source_id=d.source_id AND c.key=d.section "
                 "WHERE COALESCE(c.account_id, CASE WHEN d.section IS NULL THEN s.account_id END)=?", account_id)
    named = {}
    for f in found:
        f["as_of"] = f["closing"] or (f["occurred_at"] or "")[:10]
        named.setdefault((f["name"].lower(), f["subject"].lower()), []).append(f)
    out = []
    for (_, _), seen in named.items():
        seen.sort(key=lambda f: (f["as_of"], f["id"]), reverse=True)
        history, last = [], None
        for f in seen:                                     # one figure per statement date
            if last != f["as_of"]:
                history.append({k: f[k] for k in ("value", "amount", "kind", "as_of", "source_id", "source_name", "line", "page", "table_title")})
                last = f["as_of"]
        out.append({"name": seen[0]["name"], "subject": seen[0]["subject"], "kind": seen[0]["kind"], "latest": history[0], "history": history,
                    "changed": len({h["value"] for h in history}) > 1})
    return sorted(out, key=lambda e: (e["kind"] != "percent", e["name"].lower()))
