"""Bundles from another person's instance. Their confirmation is never yours."""
import json
import secrets

from ..db import now, one
from .base import Claim, Parsed, parse_date

FORMAT = "mono-share/1"


def name_of(conn, item_id):
    """The name an item carries when shared: made up once and kept, and it says nothing about the item."""
    old = one(conn, "SELECT uid FROM shared_item WHERE item_id=?", item_id)
    if not old:
        old = {"uid": secrets.token_hex(12)}
        conn.execute("INSERT INTO shared_item (item_id, uid, first_at) VALUES (?,?,?)", (item_id, old["uid"], now()))
    return old["uid"]


def read_shared(text) -> Parsed | None:
    try:
        bundle = json.loads(text)
    except ValueError:
        return None
    if not isinstance(bundle, dict) or bundle.get("format") != FORMAT:
        return None
    sender = str(bundle.get("from", "someone"))[:60]
    out = Parsed("shared", text=json.dumps(bundle, indent=1), note=f"Shared by {sender}. Unconfirmed until you check it.")
    for i in bundle.get("items", []):
        when = parse_date(i.get("date"))
        if not when or type(i.get("amount")) is not int:
            continue
        lines = [{"description": str(l.get("description", ""))[:200], "quantity": None, "amount": l["amount"]}
                 for l in i.get("lines", []) if type(l.get("amount")) is int]
        out.claims.append(Claim("shared", when, i["amount"], str(i.get("merchant", "Unknown"))[:80], lines=lines,
                                extra={"category": str(i.get("category") or "")[:60], "from": sender,
                                       **{f"shared_{k}": str(i[k])[:60] for k in ("id", "known") if i.get(k)}, "currency": str(i.get("currency") or "")[:3]}))
    return out
