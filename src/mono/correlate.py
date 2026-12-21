"""Decide which claims describe the same real event.

Every match here is a proposal. A claim that matches joins the existing item as
extra evidence, so the event counts once. When a match is plausible but not
strong, the newer item is held out of totals and the user gets a question.
"""
import json
import re
from datetime import date, timedelta
from difflib import SequenceMatcher

from .categories import BANK_NAMES, UNKNOWN, kinds
from .db import insert, now, one, rows, update

BANK_WINDOW = 4          # days between two bank views of one transaction
RECEIPT_WINDOW = 6       # days a purchase can take to post
NOISE = set("pos debit credit card purchase sq tst pp paypal the inc llc co ltd corp store payment checkcard visa recurring "
            "ach web online auth pending www com des id indn ppd".split())
TRANSFER = re.compile(r"\b(transfer|xfer|autopay|auto pay|thank you|epayment|e-payment|card payment|payment received|crd pmt)\b", re.I)
# Which kind of document to believe for each field until the user decides.
PREFER = {"amount": ("bank", "receipt", "shared", "typed"), "date": ("receipt", "bank", "shared", "typed"),
          "merchant": ("receipt", "bank", "shared", "typed"), "account_id": ("bank", "typed", "receipt", "shared")}


def tokens(merchant):
    words = re.findall(r"[a-z']+", re.sub(r"[*#._/-]", " ", merchant.lower()))
    return [w.replace("'", "") for w in words if len(w) > 1 and w not in NOISE]


def merchant_key(merchant):
    return " ".join(tokens(merchant)[:2]) or merchant.lower().strip()


# Words that say how money moved, not who it came from or went to. A name made only of these
# ("Mobile deposit", "Zelle payment") is shared by unrelated items, so a choice for one isn't used for the rest.
GENERAL = set("""mobile remote deposit deposits dep edeposit transfer transfers xfer trnsfr payment payments pmt ach pos debit credit check checks chk
withdrawal withdrawals wdl online atm purchase purchases card recurring zelle venmo cashapp from to ext int internal external web electronic eft
preauthorized preauth direct cash branch counter bill pay share draft misc miscellaneous adjustment visa mastercard dbt crd ref id""".split())


def general(key):
    words = key.split()
    return bool(words) and all(w in GENERAL for w in words)


def similar(a, b):
    """0 to 1. Bank names are truncated and padded, so prefixes count as hits."""
    ta, tb = tokens(a), tokens(b)
    if not ta or not tb:
        return 1.0 if a.strip().lower() == b.strip().lower() else 0.0
    short, long = sorted((ta, tb), key=len)
    hits = sum(any(x == y or (min(len(x), len(y)) >= 4 and (x.startswith(y) or y.startswith(x))) for y in long) for x in short)
    return max(hits / len(short), SequenceMatcher(None, "".join(ta), "".join(tb)).ratio())


def days_apart(a, b):
    return (date.fromisoformat(b[:10]) - date.fromisoformat(a[:10])).days


def load(conn, record_id):
    r = one(conn, "SELECT r.*, s.name source_name FROM record r JOIN source s ON s.id=r.source_id WHERE r.id=?", record_id)
    return {**r, "data": json.loads(r["data"])}


def evidence(conn, item_id, rejected=False):
    found = rows(conn, "SELECT r.*, l.id link_id, l.status link_status, l.reason, s.name source_name, s.kind source_kind, "
                 "s.mime FROM link l JOIN record r ON r.id=l.record_id JOIN source s ON s.id=r.source_id WHERE l.item_id=? "
                 + ("" if rejected else "AND l.status!='rejected' ") + "ORDER BY r.id", item_id)
    return [{**r, "data": json.loads(r["data"]), "locator": json.loads(r["locator"])} for r in found]


OTHER_ACCOUNT = "Belongs to a different account"


def spans(data):
    """The range an amount and a date could be in. Exact values are a range of one."""
    return data.get("amount_range") or [data["amount"]] * 2, data.get("date_range") or [data["date"]] * 2


def is_rough(data):
    return bool(data.get("amount_range") or data.get("date_range"))


def _compare_typed(record, item, held, sim):
    """What the user reported against what a document says, in either arrival order."""
    other = {"amount": item["amount"], "date": item["date"]} if record["role"] == "typed" else record["data"]
    told = record["data"] if record["role"] == "typed" else held[0]["data"] if held else {"amount": item["amount"], "date": item["date"]}
    (low, high), (first, last) = spans(told)
    if not low <= other["amount"] <= high:
        return None
    late = days_apart(last, other["date"])
    early = days_apart(other["date"], first)
    if late > RECEIPT_WINDOW or early > 1:
        return None
    off = max(late, early, 0)
    fits = "it fits the rough amount or date you typed" if is_rough(told) else "same amount as you typed"
    if sim >= .6:
        return "same", .85 - off * .04, f"Similar name, and {fits}"
    if off <= 2 and days_apart(first, last) <= 8:
        return "ask", .3, f"{fits[0].upper() + fits[1:]}, but the names differ"
    return None


def _compare(record, item, held):
    """Return ('same'|'ask', score, reason) or None."""
    d, roles = record["data"], {e["role"] for e in held}
    if any(e["source_id"] == record["source_id"] for e in held):
        return None                                   # one file never lists the same event twice
    if d["currency"] != item["currency"]:
        return None
    if d.get("account_id") and item["account_id"] and d["account_id"] != item["account_id"]:
        return None
    sim = max(similar(d["merchant"], e["data"]["merchant"]) for e in held) if held else similar(d["merchant"], item["merchant"])
    if record["role"] == "typed" or roles <= {"typed"}:
        return None if record["role"] == "typed" and roles <= {"typed"} else _compare_typed(record, item, held, sim)
    same_amount = d["amount"] == item["amount"]
    bankish = record["role"] in ("bank", "shared")
    if bankish and roles & {"bank", "shared"}:
        if not same_amount:
            return None
        for e in held:
            mine, theirs = d.get("fitid"), e["data"].get("fitid")
            if mine and theirs and d.get("account_id") == e["data"].get("account_id"):
                return ("same", 2.0, "The bank gave both the same transaction ID") if mine == theirs else None
        gap = min(abs(days_apart(e["data"]["date"], d["date"])) for e in held if e["role"] in ("bank", "shared"))
        if gap > BANK_WINDOW:
            return None
        when = "same day" if gap == 0 else f"{gap} day(s) apart"
        if sim >= .6:
            return "same", 1 - gap * .1 + sim * .2, f"Same amount and similar name, {when}"
        if gap == 0 or record["role"] == "shared":
            return "ask", .3 + sim * .2, f"Same amount, {when}, but the names differ"
        return None
    # A receipt against a bank row, in either arrival order.
    if record["role"] == "receipt":
        if "receipt" in roles and "bank" not in roles:
            gap = abs(days_apart(item["date"], d["date"]))
            if same_amount and gap == 0 and sim >= .6:
                return "same", .9, "Two receipts with the same shop, day and total"
            return None
        bank_date = min((e["data"]["date"] for e in held if e["role"] in ("bank", "shared")), default=item["date"])
        gap = days_apart(d["date"], bank_date)
    else:
        gap = days_apart(item["date"], d["date"])
    if not -1 <= gap <= RECEIPT_WINDOW:
        return None
    when = "same day" if gap == 0 else f"{abs(gap)} day(s) apart"
    if same_amount and sim >= .6:
        return "same", .9 - abs(gap) * .05 + sim * .1, f"Receipt total equals the bank amount, similar name, {when}"
    if same_amount:
        return "ask", .4 - abs(gap) * .03, f"Same amount, {when}, but the names differ"
    receipt, bank = (d["amount"], item["amount"]) if record["role"] == "receipt" else (item["amount"], d["amount"])
    if receipt < 0 and bank < receipt and bank / receipt <= 1.35 and sim >= .6 and abs(gap) <= 3:
        return "ask", .35, f"Similar name, {when}. The bank amount is higher, which could be a tip"
    return None


def find_match(conn, record, skip=()):
    """The item a record most likely describes, as ((verdict, score, reason), item), or None."""
    d = record["data"]
    # Where the user said "not about this", don't suggest it again. An account mix-up is another matter.
    skip = {*skip, *(l["item_id"] for l in rows(conn, "SELECT item_id FROM link WHERE record_id=? AND status='rejected' AND reason!=?", record["id"], OTHER_ACCOUNT))}
    amounts, (first, last) = spans(d)
    reach = [int(a * f) for a in amounts for f in (.7, 1.4)]
    day = lambda text, n: (date.fromisoformat(text) + timedelta(days=n)).isoformat()
    best = None
    for item in rows(conn, "SELECT * FROM item WHERE status IN ('unconfirmed','confirmed') AND ((date BETWEEN ? AND ? AND amount BETWEEN ? AND ?) "
                     "OR (approx=1 AND date BETWEEN ? AND ?)) ORDER BY id", day(first, -RECEIPT_WINDOW - 2), day(last, RECEIPT_WINDOW + 2),
                     min(reach) - 1, max(reach) + 1, day(first, -40), day(last, 40)):
        if item["id"] in skip:
            continue
        verdict = _compare(record, item, evidence(conn, item["id"]))
        if verdict and (best is None or verdict[1] > best[0][1]):
            best = verdict, item
    return best


def place(conn, record_id, writer=None) -> bool:
    """Attach a record to the item it describes, or make a new one. True if it matched."""
    add = writer.insert if writer else lambda t, **v: insert(conn, t, **v)
    record = load(conn, record_id)
    best = find_match(conn, record)
    if best and best[0][0] == "same":
        conn.execute("DELETE FROM link WHERE item_id=? AND record_id=? AND status='rejected'", (best[1]["id"], record_id))
        add("link", item_id=best[1]["id"], record_id=record_id, reason=best[0][2])
        refresh(conn, best[1]["id"], writer)
        return True
    item_id = new_item(conn, record, writer)
    # A rough report could fit many purchases, so it gets one question at a time.
    if best and not (best[1]["approx"] and one(conn, "SELECT 1 x FROM question WHERE status='open' AND a_id=?", best[1]["id"])):
        add("question", kind="duplicate", a_id=best[1]["id"], b_id=item_id, reason=best[0][2])
        (writer.update if writer else lambda t, i, **v: update(conn, t, i, **v))("item", item_id, held_for=best[1]["id"])
    return False


def move(conn, link_id, record_id, item, target, reason):
    """Hand a record from an item nothing else supports to the one it really describes."""
    conn.execute("DELETE FROM link WHERE item_id=? AND record_id=? AND status='rejected'", (target["id"], record_id))
    update(conn, "link", link_id, item_id=target["id"], reason=reason)
    mine, theirs = json.loads(item["basis"]), json.loads(target["basis"])
    if mine.get("category") == "user" and theirs.get("category") != "user":
        update(conn, "item", target["id"], category=item["category"], basis=json.dumps(theirs | {"category": "user"}))
    conn.execute("UPDATE observation SET item_id=? WHERE item_id=?", (target["id"], item["id"]))
    conn.execute("UPDATE question SET status='no' WHERE status='open' AND (a_id=? OR b_id=?)", (item["id"], item["id"]))
    conn.execute("UPDATE item SET held_for=NULL WHERE held_for=?", (item["id"],))
    update(conn, "item", item["id"], status="merged", merged_into=target["id"], held_for=None)
    refresh(conn, target["id"])


def release(conn):
    """Items set aside as possible duplicates, whose accounts turn out to differ, are separate after all."""
    for b in rows(conn, "SELECT b.id, b.held_for FROM item b JOIN item a ON a.id=b.held_for WHERE a.account_id<>b.account_id"):
        conn.execute("UPDATE question SET status='no' WHERE status='open' AND kind='duplicate' AND a_id=? AND b_id=?", (b["held_for"], b["id"]))
        update(conn, "item", b["id"], held_for=None)


def settle_place(conn, record_id):
    """After a record changed: is it still on the right item?"""
    link = one(conn, "SELECT * FROM link WHERE record_id=? AND status!='rejected'", record_id)
    record, item = load(conn, record_id), one(conn, "SELECT * FROM item WHERE id=?", link["item_id"])
    others = [e for e in evidence(conn, item["id"]) if e["source_id"] != record["source_id"]]
    banks, account = [e for e in others if e["role"] == "bank"], record["data"].get("account_id")
    if not others and item["status"] == "unconfirmed" and item["account_id"] != account and json.loads(item["basis"]).get("account_id") != "user":
        update(conn, "item", item["id"], account_id=account)
        item["account_id"] = account
    elsewhere = account and any(e["data"].get("account_id") not in (None, account) for e in others)
    if elsewhere or (banks and all(e["data"]["amount"] != record["data"]["amount"] for e in banks)):
        update(conn, "link", link["id"], status="rejected", reason="Read differently now, so it no longer fits")
        place(conn, record_id)
        refresh(conn, item["id"])
    elif not others and item["status"] == "unconfirmed":
        found = find_match(conn, record, skip=(item["id"],))
        if found and found[0][0] == "same":
            move(conn, link["id"], record_id, item, found[1], found[0][2])


def new_item(conn, record, writer=None):
    add = writer.insert if writer else lambda t, **v: insert(conn, t, **v)
    d = record["data"]
    category, by = suggest_category(conn, d)[0], "reported" if record["role"] == "typed" else "document"
    item_id = add("item", approx=int(is_rough(d)), amount=d["amount"], currency=d["currency"], date=d["date"], merchant=d["merchant"],
                  category=category, account_id=d.get("account_id"), asset_id=d.get("asset_id"), created_at=now(),
                  basis=json.dumps({"amount": by, "date": by, "merchant": by, "category": "suggested"}))
    add("link", item_id=item_id, record_id=record["id"], reason="You typed this in" if by == "reported" else "First document to mention it")
    return item_id


def _chosen(conn):
    """The category the user last picked for each shop, and which way the money went."""
    picked = {}
    for r in conn.execute("SELECT merchant, category, amount FROM item WHERE json_extract(basis,'$.category')='user' AND category!=? "
                          "AND status IN ('confirmed','unconfirmed') ORDER BY decided_at, id", (UNKNOWN,)):
        key = merchant_key(r["merchant"])
        if not general(key):
            picked[key, r["amount"] > 0] = r["category"]
    for s in conn.execute("SELECT key, incoming, category FROM shop_choice"):      # what the user said, in Rules
        if s["category"] is None:
            picked.pop((s["key"], bool(s["incoming"])), None)
        else:
            picked[s["key"], bool(s["incoming"])] = s["category"]
    return picked


def suggest_category(conn, d, picked=None, starter=None):
    """(category, why) when no rule of the user's own fits: their choice for this shop, a starter rule, the bank's name for it.

    starter() gives the category of the first starter rule that fits. Rules need the finished item,
    so for a brand-new one they are applied a moment later, by rules.recategorise.
    """
    picked = _chosen(conn) if picked is None else picked
    if own := picked.get((merchant_key(d["merchant"]), d["amount"] > 0)):
        return own, "shop"
    if d.get("gallons") and "Fuel" in kinds(conn):
        return "Fuel", "receipt"
    if starter and (found := starter()):
        return found, "rule"
    given = (d.get("category") or "").strip()
    known = {n.lower(): n for n in kinds(conn)}
    name = BANK_NAMES.get(given.lower()) or known.get(given.lower()) or given or UNKNOWN
    return name, "bank" if name != UNKNOWN else "none"


def refresh(conn, item_id, writer=None):
    """Re-pick working values for an unconfirmed item. Confirmed items never change here."""
    item = one(conn, "SELECT * FROM item WHERE id=?", item_id)
    if item["status"] != "unconfirmed":
        return
    basis, held, values = json.loads(item["basis"]), evidence(conn, item_id), {}
    for field, order in PREFER.items():
        if basis.get(field) == "user":
            continue
        for role in order:
            found = next((e["data"][field] for e in held if e["role"] == role and e["data"].get(field) is not None), None)
            if found is not None:
                values[field] = found
                if field in basis:
                    basis[field] = "reported" if role == "typed" else "document"
                break
    if values:
        values |= {"basis": json.dumps(basis), "approx": int(all(is_rough(e["data"]) for e in held))}
        (writer.update if writer else lambda t, i, **v: update(conn, t, i, **v))("item", item_id, **values)


def find_transfers(conn):
    """Money leaving one account and arriving in another is not spending."""
    live = rows(conn, "SELECT * FROM item WHERE status IN ('unconfirmed','confirmed') AND pair_id IS NULL AND account_id IS NOT NULL")
    asked = {(q["a_id"], q["b_id"]) for q in rows(conn, "SELECT a_id,b_id FROM question WHERE kind='transfer'")}
    busy = {i for pair in asked for i in pair}
    arrivals = {}
    for i in live:
        if i["amount"] > 0:
            arrivals.setdefault((i["amount"], i["currency"]), []).append(i)
    for out in (i for i in live if i["amount"] < 0 and i["id"] not in busy):
        options = [i for i in arrivals.get((-out["amount"], out["currency"]), []) if i["id"] not in busy
                   and i["account_id"] != out["account_id"] and abs(days_apart(out["date"], i["date"])) <= 5
                   and (TRANSFER.search(out["merchant"]) or TRANSFER.search(i["merchant"]))]
        if not options:
            continue
        arrive = min(options, key=lambda i: abs(days_apart(out["date"], i["date"])))
        busy |= {out["id"], arrive["id"]}
        insert(conn, "question", kind="transfer", a_id=out["id"], b_id=arrive["id"],
               reason="The same amount left one account and arrived in another within 5 days")
        for i in (out, arrive):
            if i["status"] == "unconfirmed":
                update(conn, "item", i["id"], category="Between my accounts")
