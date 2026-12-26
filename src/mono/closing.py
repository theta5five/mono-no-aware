"""Accounts that closed: which look closed, and what still moves in those the user closed.

Nothing is closed by the app. It only asks, when an account's last statement leaves nothing in it and
something else says it ended: a payoff, a loan with nothing left to pay, or silence while the bank's other accounts go on.
"""
import re
from datetime import date

from .continuity import LIVE, POSTED
from .db import one, rows

ENDS = re.compile(r"\bpay-?off\b(?! excess)|\bpaid in full\b|\b(account|acct|loan) (closed|closing|closure)\b|\bclos(e|ed|ing|ure)( out)?( of)?( the)? (account|acct|withdrawal|transfer)\b", re.I)
QUIET = 45                                                  # days the bank's other statements run on without this one


def suggestions(conn):
    """Open accounts that look closed: [{account_id, name, on, why, source_id, key}]."""
    out = []
    quiet = {r["key"] for r in rows(conn, "SELECT key FROM dismissal WHERE key LIKE 'closing:%'")}
    ends = rows(conn, "SELECT b.account_id, b.as_of, b.amount, b.basis, b.source_id, s.name source, a.institution_id FROM balance b JOIN account a ON a.id=b.account_id "
                "LEFT JOIN source s ON s.id=b.source_id WHERE b.status!='rejected' ORDER BY b.as_of, b.id")
    for a in rows(conn, "SELECT a.*, n.name institution FROM account a LEFT JOIN institution n ON n.id=a.institution_id WHERE a.archived=0 AND a.closed_on IS NULL ORDER BY a.name"):
        mine = [b for b in ends if b["account_id"] == a["id"]]
        if not mine or mine[-1]["basis"] != "statement" or mine[-1]["amount"] or not any(b["amount"] for b in mine):
            continue                                        # something is left in it, or there never was
        last = mine[-1]
        items = rows(conn, f"SELECT i.merchant, i.date, {POSTED} posted FROM item i WHERE {LIVE} AND i.account_id=? ORDER BY posted, i.id", a["id"])
        if any(i["posted"] > last["as_of"] for i in items):
            continue
        since = max((b["as_of"] for b in mine[:-1] if b["amount"]), default="")
        told = next((i for i in reversed(items) if i["posted"] >= since and ENDS.search(i["merchant"]) and not i["merchant"].startswith(("Interest charge on", "Loan fee on"))), None)
        later = max((b["as_of"] for b in ends if a["institution_id"] and b["institution_id"] == a["institution_id"] and b["account_id"] != a["id"]), default=None)
        silent = later and (date.fromisoformat(later) - date.fromisoformat(last["as_of"])).days >= QUIET
        why = [f"{last['source']} leaves {'nothing owed' if a['type'] in ('loan', 'credit') else 'nothing in it'} on {last['as_of']}"]
        if told:
            why.append(f"it says “{told['merchant'].strip(' —-_=|')}” on {told['date']}")
        if silent:
            why.append(f"no statement came since, while others from {a['institution']} run to {later}")
        key = f"closing:{a['id']}:{last['as_of']}"
        if key in quiet or not (told or a["type"] == "loan" or (silent and a["type"] != "credit")):       # an unused card often stands at zero
            continue
        on = told["date"] if told else items[-1]["date"] if items else last["as_of"]
        out.append({"account_id": a["id"], "name": a["name"], "on": min(on, last["as_of"]), "why": why, "source_id": last["source_id"], "key": key})
    return out


def findings(conn):
    for s in suggestions(conn):
        yield {"key": s["key"], "kind": "closing", "account_id": s["account_id"], "on": s["on"], "title": f"Did {s['name']} close?",
               "detail": "It looks closed: " + "; ".join(s["why"]) + ".", "clues": []}
    for a in rows(conn, "SELECT * FROM account WHERE archived=0 AND closed_on IS NOT NULL"):
        after = rows(conn, f"SELECT i.id, i.merchant, i.date, {POSTED} posted FROM item i WHERE {LIVE} AND i.account_id=? AND {POSTED}>? ORDER BY posted, i.id", a["id"], a["closed_on"])
        left = one(conn, "SELECT b.id, b.as_of, s.name FROM balance b LEFT JOIN source s ON s.id=b.source_id WHERE b.account_id=? AND b.status!='rejected' AND b.as_of>? AND b.amount!=0 ORDER BY b.as_of DESC LIMIT 1", a["id"], a["closed_on"])
        if after or left:
            yield {"key": f"closed:{a['id']}:{a['closed_on']}:{after[-1]['id'] if after else ''}:{left['id'] if left else ''}", "kind": "closed", "account_id": a["id"], "title": f"{a['name']} goes on after it closed",
                   "detail": f"You closed it on {a['closed_on']}, but " + " and ".join(filter(None, [f"{len(after)} item(s) in it are later" if after else "", f"{left['name'] or 'a typed balance'} still shows money in it on {left['as_of']}" if left else ""]))
                             + ". Either it is open, it closed later, or these belong to another account.",
                   "clues": [{"item_id": i["id"], "text": f"{i['merchant']} on {i['date']}"} for i in after[:6]]}


def going(conn, repeats, items):
    """The repeating things that can still be expected: not those that last came in an account that closed since."""
    shut = {a["id"]: a["closed_on"] for a in rows(conn, "SELECT id, closed_on FROM account WHERE closed_on IS NOT NULL")}
    whose = {i["id"]: i["account_id"] for i in items}
    return [r for r in repeats if shut.get(whose.get(r["item_ids"][-1]), "9999") > r["next"]]
