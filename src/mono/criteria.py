"""When a document counts as read correctly.

Each criterion is something a careful person would check, answered from the document's own figures or
from the documents beside it, never from how sure a reader felt. Nothing here is stored: a statement
added later can prove an older one, or show that it was wrong.

This is only about dates and amounts. Whether a category is right is a separate question, see check.py.
"""
import json
import re

from .continuity import beside
from .db import rows
from .trust import accepted, official

# key: (what has to be so, how it is found out)
CRITERIA = {
    "read": ("The text could be read", "The file opened and there was text in it, printed or from a photo."),
    "account": ("The account is known", "You or a rule chose it, its number is printed on the document, or its balance continues from the statement before or into the one after."),
    "balances": ("Opening and closing balances were found", "Both are printed on it, each with its day."),
    "rows": ("Its transactions lead from one balance to the other", "The opening balance plus every transaction is the closing balance, to the cent. One missed, doubled or misread amount would break this."),
    "own": ("Its other totals add up", "Totals it prints itself, such as holdings that make up an account’s value, receipt lines that make up the total, or gross pay minus deductions."),
    "beside": ("The statements before and after agree", "It opens with what the one before closed with, and closes with what the next one opens with."),
    "same": ("No other document disagrees", "No other bank document gives another amount for one of its transactions, and none may be a duplicate."),
    "bank": ("A bank statement proves its transactions", "For exports and receipts, which don’t prove themselves: each one lies between two bank balances that add up."),
}
# What must hold for each kind. Everything else on the list may be unknown, but may never be wrong.
NEEDS = {
    "statement": ("A statement with balances", ("read", "account", "balances", "rows"), ("beside", "same", "own")),
    "investment": ("An investment statement", ("read", "account", "own"), ("beside",)),
    "export": ("An export, or a statement without balances", ("read", "account", "bank"), ("same",)),
    "receipt": ("A receipt", ("read", "own or bank"), ("same",)),
    "pay": ("A paycheck stub", ("read", "own"), ()),
}


def explained():
    """The list as the page shows it."""
    part = lambda k: " or ".join(CRITERIA[x][0] for x in k.split(" or "))
    return {"criteria": [{"key": k, "says": a, "how": b} for k, (a, b) in CRITERIA.items()],
            "kinds": [{"name": name, "needs": [part(k) for k in need], "also": [part(k) for k in also]} for name, need, also in NEEDS.values()]}


def judge(conn, only=None):
    """{source_id: {state, says, kind, criteria: [{key, ok, says, why, needed}]}}.

    state: pass, fail, review (nothing is wrong, but something needed isn't known), or none (nothing to judge).
    ok: True, False, or None when nothing tells.
    """
    where, args = ("AND s.id=?", (only,)) if only else ("", ())
    fine, lines, stated, parts, kept, inside = accepted(conn), {}, {}, {}, {}, set()
    for r in rows(conn, "SELECT r.source_id, r.role, COALESCE(json_extract(r.data,'$.posted'), json_extract(r.data,'$.date')) date, json_extract(r.data,'$.amount') amount, json_extract(r.locator,'$.section') part, i.id, i.status, i.held_for "
                  f"FROM record r JOIN source s ON s.id=r.source_id JOIN link l ON l.record_id=r.id AND l.status!='rejected' JOIN item i ON i.id=l.item_id WHERE i.status!='merged' {where}", *args):
        lines.setdefault(r["source_id"], []).append(r)
    for b in rows(conn, f"SELECT b.* FROM balance b JOIN source s ON s.id=b.source_id WHERE b.status!='rejected' {where} ORDER BY b.as_of, b.id", *args):
        stated.setdefault(b["source_id"], []).append(b)
    for p in rows(conn, f"SELECT n.* FROM section n JOIN source s ON s.id=n.source_id WHERE 1 {where} ORDER BY n.id", *args):
        parts.setdefault(p["source_id"], []).append(p)
    for a in rows(conn, f"SELECT a.source_id, a.judged FROM analysis a JOIN source s ON s.id=a.source_id WHERE 1 {where} ORDER BY a.id", *args):
        kept[a["source_id"]] = json.loads(a["judged"] or "{}").get("checks", [])
    for t in ("holding", "trade"):
        inside |= {r["source_id"] for r in rows(conn, f"SELECT DISTINCT t.source_id FROM {t} t")}
    differ = {r["item_id"] for r in rows(conn, "SELECT l.item_id FROM link l JOIN record r ON r.id=l.record_id WHERE l.status!='rejected' AND r.role='bank' "
                                         "GROUP BY l.item_id HAVING COUNT(DISTINCT json_extract(r.data,'$.amount'))>1")}
    last4 = {a["id"]: a["last4"] for a in rows(conn, "SELECT id, last4 FROM account")}
    names = {a["id"]: a["name"] for a in rows(conn, "SELECT id, name FROM account")}
    return {s["id"]: _judge(conn, s, lines.get(s["id"], []), stated.get(s["id"], []), parts.get(s["id"]), kept.get(s["id"], []), s["id"] in inside, fine, differ, last4, names)
            for s in rows(conn, f"SELECT s.* FROM source s WHERE s.kind!='typed' {where}", *args)}


def _judge(conn, s, mine, stated, parts, checks, investing, fine, differ, last4, names):
    out = {}
    say = lambda key, ok, why: out.__setitem__(key, {"key": key, "ok": ok, "says": CRITERIA[key][0], "why": why})
    if s["status"] == "unread":
        say("read", False, s["note"] or "No text was found in it")
        return _verdict("export", out, "Couldn’t be read")
    say("read", True, None)
    many, parts = len(parts or []) > 1, parts or [{"key": None, "label": None, "account_id": s["account_id"], "expected": s["expected"], "last4": None}]
    split = [(p, [r for r in mine if p["key"] is None or r["part"] == p["key"]],
              [b for b in stated if p["key"] is None or b["section"] == p["key"] or (b["section"] is None and b["account_id"] and b["account_id"] == p["account_id"])]) for p in parts]
    label = lambda p, text: f"{p['label']}: {text}" if many and p["label"] else text
    own = [c for c in checks if c["ok"] is not None and "closing balance" not in c["says"]]

    if s["kind"] == "receipt" or any(r["role"] == "receipt" for r in mine):
        if own:
            say("own", all(c["ok"] for c in own), "; ".join(c["says"] for c in own))
        say("bank", *_bank(mine, fine))
        say("same", *_same(mine, differ))
        good = out["bank"]["ok"] or (own and out["own"]["ok"])
        return _verdict("receipt", out, None if good else "Only the receipt says so", good)
    if s["kind"] != "statement":
        if not own:
            return {"state": "none", "says": "Nothing to check", "kind": None, "criteria": []}
        say("own", all(c["ok"] for c in own), "; ".join(c["says"] for c in own))
        return _verdict("pay", out, "Its totals don’t add up")

    whole = [len(ends) > 1 for _, _, ends in split]
    kind = "investment" if investing else "statement" if stated and any(whole) else "export"
    if not mine and not stated and not investing:
        return {"state": "none", "says": "Nothing to check", "kind": None, "criteria": []}
    met, meets = [], []                                                  # how each part fits with the statements beside it
    for p, _, ends in split:
        n = beside(conn, p["account_id"], s["id"], ends[0] if len(ends) > 1 else None, ends[-1]) if p["account_id"] and ends else {"before": None, "after": None}
        met.append([x for x in n.values() if x and x["agrees"] is not None])
        meets.append(any(x["agrees"] for x in met[-1]))
    known = []
    for (p, rows_, ends), m in zip(split, meets):
        number = last4.get(p["account_id"])
        printed = number and (p["last4"] == number or re.search(rf"(?i)(account|acct|card|ending|number|x|\*|loan)[^\n]{{0,60}}(?<!\d){number}(?!\d)", "\n".join((s["text"] or "").splitlines()[:60])))
        known.append((False, label(p, "no account chosen yet")) if not p["account_id"] else (True, label(p, "you or a rule chose it")) if not p["expected"] else
                     (True, label(p, f"the number ending in {number} is on it")) if printed else (True, label(p, "its balance continues from the statement beside it")) if m else
                     (None, label(p, f"probably {names.get(p['account_id'])}, but nothing on it says so")))
    unknown = [k for k in known if not k[0]]
    say("account", False if any(k[0] is False for k in known) else None if unknown else True, "; ".join(k[1] for k in unknown or known))
    if out["account"]["ok"] is False:                                    # nothing wrong with the reading, only not said yet
        out["account"]["ok"] = None
    if kind == "statement":
        lacking = [label(p, "only one was found" if ends else "none was found") for p, _, ends in split if len(ends) < 2]
        say("balances", None if lacking else True, "; ".join(lacking) or " to ".join(e["as_of"] for e in (stated[0], stated[-1])))
        off, outside, n = [], 0, 0
        for p, rows_, ends in split:
            if len(ends) < 2:
                continue
            first, last = ends[0], ends[-1]
            within = [r for r in rows_ if first["as_of"] < r["date"] <= last["as_of"]]
            miss, n, outside = last["amount"] - first["amount"] - sum(r["amount"] for r in within), n + len(within), outside + len(rows_) - len(within)
            if miss:
                off.append(label(p, f"they miss it by {abs(miss) / 100:,.2f}"))
        say("rows", False if off else None if outside else True, "; ".join(off) or (f"{outside} dated outside the statement’s period, so not covered by its balances" if outside else f"{n} transaction{'s' if n != 1 else ''}, to the cent"))
    if kind != "statement" and not investing:
        say("bank", *_bank(mine, fine))
    elif kind == "statement" and mine and not s["trusted"] and not _bank(mine, fine)[0] and all(out[k]["ok"] for k in ("account", "balances", "rows")):
        # The amounts have the last word: "Read correctly" never stands beside an amount that isn't proven.
        say("bank", None, _bank(mine, fine)[1] if official(s) else "It’s a kind of file anyone could have typed. If it came from your bank, mark it as accurate")
    if own:
        bad = [c["says"] for c in own if not c["ok"]]
        # A table's columns can be seen wrong while the balances prove the rows. The reader leaves those out already.
        say("own", not bad, "; ".join(bad or [c["says"] for c in own[:4]]))
    if stated:
        near = [x for m in met for x in m]
        wrong = [x for x in near if not x["agrees"]]
        say("beside", False if wrong else True if near else None, "; ".join(f"{x['name']} has {x['amount'] / 100:,.2f} on {x['as_of']}" for x in wrong) or (", ".join(x["name"] for x in near) if near else "No statement right before or after it has been added"))
    if mine:
        say("same", *_same(mine, differ))
    return _verdict(kind, out, None, s["trusted"] and not any(c["ok"] is False for c in out.values()) or None, bool(s["trusted"]))


def _bank(mine, fine):
    left = sum(r["status"] == "unconfirmed" and r["id"] not in fine for r in mine)
    return (True, "All of them") if mine and not left else (None, f"{left} of {len(mine)} aren’t between two proven balances yet" if mine else "No transactions")


def _same(mine, differ):
    n, held = sum(r["id"] in differ for r in mine), sum(bool(r["held_for"]) for r in mine)
    said = [f"{n} with another amount elsewhere"] * bool(n) + [f"{held} may be a duplicate"] * bool(held)
    return (False if n else None, "; ".join(said)) if said else (True, None)


SHORT = {"read": "Couldn’t be read", "account": "Which account?", "balances": "Balances not found", "rows": "Doesn’t add up", "own": "Its totals don’t add up", "beside": "Doesn’t fit the next statement", "same": "Another document disagrees",
         "bank": "Not proven yet"}


def _verdict(kind, out, says, settled=None, vouched=False):
    needed = {x for k in NEEDS[kind][1] for x in k.split(" or ")}
    listed = [c | {"needed": c["key"] in needed or c["key"] == "bank"} for c in out.values()] if kind != "receipt" else [c | {"needed": c["key"] in needed} for c in out.values()]
    wrong, open_ = [c for c in listed if c["ok"] is False], [c for c in listed if c["needed"] and c["ok"] is None]
    if wrong:
        state, text = "fail", says if len(wrong) == 1 and says else SHORT[wrong[0]["key"]]
    elif settled:
        state, text = "pass", "You marked it as accurate" if vouched and open_ else "Read correctly"
    elif settled is None and not open_:
        state, text = "pass", "Read correctly"
    else:
        state, text = "review", says or SHORT[open_[0]["key"]] if open_ else says or "Not proven yet"
    return {"state": state, "says": text, "kind": NEEDS[kind][0], "criteria": listed}
