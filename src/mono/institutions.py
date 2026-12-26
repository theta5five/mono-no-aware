"""Banks, card issuers and the like, and working out which account a document is about."""
import re

from .correlate import days_apart
from .db import insert, one, rows

KNOWN = ["Chase", "Bank of America", "Wells Fargo", "Citibank", "Capital One", "U.S. Bank", "PNC Bank", "Truist", "TD Bank", "Navy Federal Credit Union", "USAA", "Ally Bank",
         "Discover", "American Express", "Charles Schwab", "Fidelity", "Vanguard", "SoFi", "Marcus", "Synchrony", "Barclays", "Huntington", "Fifth Third Bank", "KeyBank",
         "Regions", "Citizens Bank", "M&T Bank", "First Citizens", "California Coast Credit Union", "San Diego County Credit Union", "Mission Federal Credit Union", "Golden 1 Credit Union",
         "SchoolsFirst Federal Credit Union", "BECU", "Alliant Credit Union", "PenFed Credit Union", "State Employees' Credit Union", "First Tech Federal Credit Union", "North Island Credit Union",
         "Chime", "Varo", "Wealthfront", "Betterment", "Robinhood", "E*TRADE", "PayPal", "Venmo", "Apple Card", "Axos Bank", "HSBC", "Santander", "BMO", "Zions Bank", "Frost Bank"]


def get_or_add(conn, name):
    name = re.sub(r"\s+", " ", name or "").strip()[:80]
    if not name:
        return None
    found = one(conn, "SELECT id FROM institution WHERE name=?", name)
    return found["id"] if found else insert(conn, "institution", name=name)


def recognise(conn, text, given=None):
    """The institution a document names. The user's own list first. Only the top of the file counts,
    because a transaction further down can name another bank."""
    if given:
        return get_or_add(conn, given)
    name = _named(conn, text)
    return get_or_add(conn, name) if name else None


def find(conn, text):
    """Like recognise, but only among those already in use, and nothing is added."""
    return (one(conn, "SELECT id FROM institution WHERE name=?", _named(conn, text)) or {}).get("id")


def number_line(text):
    """The words around the account number, as printed near the top."""
    from .ingest.paper import NUMBER
    m = next((m for l in [l for l in text.splitlines() if l.strip()][:14] if (m := NUMBER.search(l))), None)
    return re.sub(r"\s+", " ", m[0]).strip() if m else None


def _named(conn, text):
    top = re.sub(r"\s+", " ", "\n".join(text.splitlines()[:25])).lower()
    mine = [r["name"] for r in rows(conn, "SELECT name FROM institution ORDER BY LENGTH(name) DESC")]
    for name in [*mine, *sorted(KNOWN, key=len, reverse=True)]:
        if re.search(rf"(?<![a-z]){re.escape(name.lower())}(?![a-z])", top):
            return name
    return None


def expect(conn, claims, institution_id=None, kind=None, last4=None, source_id=None, taken=()):
    """The account a set of rows probably belongs to, or None when it isn't clear."""
    every = [a for a in rows(conn, "SELECT * FROM account WHERE archived=0") if a["id"] not in taken]
    every = [a for a in every if not (a["closed_on"] and claims and min(c.date for c in claims) > a["closed_on"])]
    for a in every:                                             # "Savings 7731" tells its number in its name
        a["last4"] = a["last4"] or ((m := re.search(r"(?<!\d)(\d{4})$", a["name"])) and m[1])
    near = [a for a in every if institution_id and a["institution_id"] == institution_id]
    if last4 and len(hit := [a for a in (near or every) if a["last4"] == last4]) == 1:
        return hit[0]["id"]
    if kind == "investment" and not claims:                     # one retirement account says nothing about another
        return None
    pool = [a for a in every if not (last4 and a["last4"] and a["last4"] != last4) and not (
        institution_id and a["institution_id"] and a["institution_id"] != institution_id)]
    # Rows already known from another document say more than any label.
    score = {}
    if claims:
        known = rows(conn, "SELECT i.account_id, i.amount, json_extract(r.data,'$.date') date FROM item i JOIN link l ON l.item_id=i.id AND l.status!='rejected' JOIN record r ON r.id=l.record_id "
                     "WHERE i.account_id IS NOT NULL AND i.status IN ('confirmed','unconfirmed') AND r.role='bank' AND r.source_id IS NOT ?", source_id)
        by_amount = {}
        for k in known:
            by_amount.setdefault(k["amount"], []).append(k)
        for c in claims:
            for account in {k["account_id"] for k in by_amount.get(c.amount, []) if abs(days_apart(k["date"], c.date)) <= 4}:
                score[account] = score.get(account, 0) + 1
    ranked = sorted(((n, a["id"]) for a in pool if (n := score.get(a["id"], 0))), reverse=True)
    if ranked and ranked[0][0] >= max(1, len(claims) * .4) and (len(ranked) == 1 or ranked[0][0] >= ranked[1][0] * 2):
        return ranked[0][1]
    near = [a for a in near if a in pool]
    mine = [a for a in near if not kind or a["type"] == kind] or ([a for a in pool if a["type"] == kind] if kind else [])
    return mine[0]["id"] if len(mine) == 1 else None
