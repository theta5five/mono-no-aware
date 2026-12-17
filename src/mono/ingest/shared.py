"""Bundles from another person's instance. Their confirmation is never yours."""
import json

from .base import Claim, Parsed, parse_date

FORMAT = "mono-share/1"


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
                                       "currency": str(i.get("currency") or "")[:3]}))
    return out
