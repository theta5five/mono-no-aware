"""Coinbase's transaction history as CSV. Reads what is written; coins.py decides what it means."""
import re
from datetime import datetime, timezone

from .base import Parsed

NEEDED = {"timestamp", "transaction type", "asset", "quantity transacted"}
SWAP = re.compile(r"\b(?:bought|sold|converted)\s+([\d.,]+)\s+([A-Z0-9]{2,12})\s+(?:for|to|into|with)\s+[$]?([\d.,]+)\s+([A-Z0-9]{2,12})\b", re.I)


def number(text):
    """'-$1,234.5678' as plain decimal text, or None."""
    m = re.search(r"\d[\d,]*\.?\d*(?:e-?\d+)?|\.\d+", text or "", re.I)
    return ("-" if "-" in text[:m.start()] or text.strip().startswith("(") else "") + m[0].replace(",", "") if m else None


def find(table):
    """The line with the headings, or None when this isn't such a file."""
    return next((n for n, r in enumerate(table[:15]) if NEEDED <= {c.strip().lower() for c in r}), None)


def read_coinbase(table, at, text):
    heads = [c.strip().lower() for c in table[at]]
    where = lambda *starts: next((n for n, h in enumerate(heads) if h.startswith(starts)), None)
    cols = {"id": where("id"), "at": where("timestamp"), "type": where("transaction type"), "coin": where("asset"), "quantity": where("quantity"),
            "price": where("price at", "spot price at"), "subtotal": where("subtotal"), "total": where("total"), "fee": where("fees"), "note": where("notes")}
    out, skipped, found = Parsed("statement", text=text, institution="Coinbase"), 0, []
    for n, row in enumerate(table[at + 1:], start=at + 2):
        if not any(c.strip() for c in row):
            continue
        cell = {k: row[c].strip() if c is not None and c < len(row) else "" for k, c in cols.items()}
        when, quantity = _time(cell["at"]), number(cell["quantity"])
        if not when or not quantity or not cell["type"] or not cell["coin"]:
            skipped += 1
            continue
        size = lambda key: (number(cell[key]) or "").lstrip("-") or None
        found.append({"ref": cell["id"] or f"{when.isoformat()}|{cell['type']}|{quantity}", "at": when, "type": cell["type"], "coin": cell["coin"].upper(), "quantity": quantity.lstrip("-"),
                      "minus": quantity.startswith("-"), "price": size("price"), "value": size("total") or size("subtotal"), "fee": size("fee"), "note": cell["note"], "line": n, "other": None, "way": 0})
    signed = any(m["minus"] for m in found)
    stocks = lambda m: "equity" in m["type"].lower()            # dollars can stand here for stocks alone, and then the bank's still don't
    listed = {m["coin"] for m in found if not stocks(m)}
    for m in list(found):
        swap = SWAP.search(m["note"])
        if signed and stocks(m) and not m["minus"]:
            m["way"] = 1
        swaps = re.search(r"convert|deprecat|upgrade|migrat|stak\w* transfer", m["type"], re.I)
        if signed and (m["minus"] or swaps):
            m["way"] = -1 if m["minus"] else 1
        elif swaps and swap and swap[4].upper() == m["coin"] != swap[2].upper():
            m["way"] = 1                                        # this row is the side that came in
        elif swaps and "stak" in m["type"].lower():             # nothing says which way it went
            m["way"] = 0
        elif swaps:
            m["way"] = 1 if re.search(r"deprecat|upgrade|migrat", m["type"], re.I) and m["coin"] != "ETH2" else -1
        if not swap:
            continue
        have, gave = (swap[1], swap[2].upper()), (swap[3], swap[4].upper())
        quantity, coin = gave if have[1] == m["coin"] else have
        m["other"] = coin
        beside = any(o is not m and o["coin"] == coin and o["type"] == m["type"] and abs((o["at"] - m["at"]).total_seconds()) <= 600 for o in found)
        if coin != m["coin"] and not beside and (coin != "USD" or "USD" in listed):     # dollars straight from a bank never touch Coinbase
            leaves = m["way"] < 0 or re.match(r"sell|sold", m["type"], re.I) or (not m["way"] and re.match(r"sold", swap[0], re.I))
            found.append({**m, "ref": m["ref"], "coin": coin, "quantity": number(quantity), "price": None, "fee": None, "other": m["coin"], "way": 1 if leaves else -1})
    # Two sides of one swap are told by their time. The note can be wrong: "Converted 500 USDC to 490.8 USDC", for XRP.
    for m in found:
        if re.search(r"convert", m["type"], re.I) and m["other"] in (None, m["coin"]):
            sides = [o for o in found if o["type"] == m["type"] and o["coin"] != m["coin"] and o["way"] * m["way"] < 0 and abs((o["at"] - m["at"]).total_seconds()) <= 5]
            if len({o["coin"] for o in sides}) == 1:
                m["other"] = sides[0]["coin"]
        if m["type"].lower() == "receive" and re.search(r"from coinbase (earn|rewards?|referral)", m["note"], re.I):
            m["type"] = "Coinbase Earn"                         # a reward, unlike coins from somewhere else
    out.moves = [{**m, "at": m["at"].isoformat(), "day": m["at"].astimezone().date().isoformat()} for m in found]
    out.occurred_at = max((m["day"] for m in out.moves), default=None)
    out.note = f"{skipped} row(s) had no usable time, type or quantity." if skipped else None
    if not found:
        out.status, out.note = "unread", "It looks like a Coinbase history, but no transactions were found in it."
    return out


def is_statement(text):
    return bool(re.search(r"Transaction History Report for", text) and re.search(r"\bCoinbase\b", text) and re.search(r"Portfolio Summary", text))


def read_statement(text):
    """The PDF of the same history. Its rows are the CSV's without their IDs, so they aren't taken from here, or they would count twice."""
    held = [(m[1], m[2]) for l in text.splitlines() if (m := re.match(r"\s*([A-Z0-9]{2,12})\s+([\d,]*\.?\d+)\s+[\d.,]+ USD/\1\s+[\d.,]+ USD\s*$", l))]
    end = re.search(r"\bTo (\d{4}-\d{2}-\d{2})", text)
    out = Parsed("coins", text=text, institution="Coinbase", occurred_at=end and end[1])
    out.note = (f"It shows what was held on {end[1]}: " + ", ".join(f"{q} {c}" for c, q in held) + ". " if held and end else "") + "Its transactions are taken from Coinbase's CSV instead, where each has an ID."
    return out


def _time(text):
    m = re.match(r"(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}:\d{2})", text)
    return datetime.fromisoformat(f"{m[1]}T{m[2]}").replace(tzinfo=timezone.utc) if m else None
