"""What can be taken as true without asking.

Nothing is stored: if a conflict turns up later, the item drops back by itself.

An unconfirmed item is accepted when
  1. it lies between two balances that are both stated by the bank, or by documents marked
     accurate, and everything in between adds up to the cent; or
  2. it is in a coin counted as cash, and what the user counted before and after adds up exactly; or
  3. one of its documents was marked accurate by the user.
It is not accepted while its stretch is off, it may be a duplicate, its documents disagree on
the amount, or it is only a rough entry. One export on its own is never enough.
"""
from datetime import date

from .continuity import LIVE, chain
from .db import once, rows


def official(source):
    """Issued by the bank as a record, rather than an export of rows."""
    from .ingest import reader_for
    return source["kind"] == "statement" and reader_for(source["name"]) in ("pdf", "bank")


def accepted(conn, today=None):
    """{item_id: why} for every item that needs no confirmation."""
    today = today or date.today().isoformat()
    return dict(once(conn, ("accepted", today), lambda: _accepted(conn, today)))


def _accepted(conn, today):
    sources = {s["id"]: s for s in rows(conn, "SELECT id, name, kind, trusted FROM source")}
    held = {}
    for e in rows(conn, "SELECT l.item_id, r.source_id, r.role, json_extract(r.data,'$.amount') amount FROM link l JOIN record r ON r.id=l.record_id WHERE l.status!='rejected'"):
        held.setdefault(e["item_id"], []).append(e)
    items = {i["id"]: i for i in rows(conn, f"SELECT id, amount, approx, status FROM item i WHERE {LIVE}")}
    out, off = {}, set()
    for a in rows(conn, "SELECT id FROM account WHERE archived=0"):
        for seg in chain(conn, a["id"], today):
            if seg["state"] == "gap":
                off |= set(seg["item_ids"])
        for seg in chain(conn, a["id"], today, firm=lambda b: official(sources[b["source_id"]]) or sources[b["source_id"]]["trusted"]):
            if seg["state"] == "proven":
                out |= {i: "The bank's balances before and after it add up" for i in seg["item_ids"]}
    from .coins import proven_items
    out |= {i: "What you counted before and after it adds up" for i in proven_items(conn) if i in items and i not in off}
    for i, docs in held.items():
        if i in items and i not in out and i not in off and any(sources[e["source_id"]]["trusted"] for e in docs):
            out[i] = "It comes from a document you marked as accurate"
    for i in list(out):
        item = items.get(i)
        amounts = {e["amount"] for e in held.get(i, []) if e["role"] == "bank"}
        if not item or item["status"] != "unconfirmed" or item["approx"] or len(amounts | {item["amount"]}) > 1:
            del out[i]
    return out
