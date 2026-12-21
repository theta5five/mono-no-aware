"""Rules for reading documents: what isn't a transaction, which way money went, whose statement it is.

They use the same condition trees as category rules (rules.py), but look at print instead of items:
a row rule sees one dated line, a document rule sees the whole text.

A rule is a strong hint, not proof. What is printed beyond doubt wins: a sign, or a running balance
that moves by exactly that amount. If the statement only adds up with the direction its layout
suggested, the balances win. Everything a rule did is recorded with the reading and shown.
"""
import json
import re
from functools import lru_cache

from . import institutions, rules
from .db import insert, now, one, rows

ROW = {"row", "heading", "amount", "institution", "kind", "table", "table_kind"}
DOCUMENT = {"page", "part", "file"}
DOES = {"skip": "it isn’t a transaction", "in": "money comes in", "out": "money goes out", "keep": "read it as usual", "belongs": "it belongs to"}
squeeze = lambda text: re.sub(r"\s+", " ", text or "").strip()


def starters():
    """(name, what it does, pattern, words that rule it out, kinds of account it isn't for)."""
    from .ingest.paper import CLOSING, DAILY, OPENING
    undone = ["return", "revers", "reject", "correct", "adjust", "fee"]
    return [
        ("Rows in summaries, fee lists and year-to-date tables", "skip", None, [], []),
        ("Opening balance lines", "skip", OPENING.pattern, [], []),
        ("Closing balance lines", "skip", CLOSING.pattern, [], []),
        ("Daily balance lines", "skip", DAILY.pattern, [], []),
        ("Totals", "skip", r"^(sub)?total\b(?! wine)", [], []),
        ("Credit limits and available credit", "skip", r"\b(credit|cash advance|overdraft|spending) limit\b|credit access line|\bavailable (credit|balance|cash|for cash)|\bcredit available", [], []),
        ("Minimum payments and due dates", "skip", r"\bminimum payment\b|\bpayment due( date)?\b|\b(amount|balance) (past )?due\b|\bpast due\b", [], []),
        ("Interest rates and averages", "skip", r"\bannual percentage (rate|yield)|\bap[ry]\b|average (daily|collected|ledger) balance|balance subject to|year[- ]to[- ]date", [], []),
        ("Deposits", "in", r"\b(mobile|remote|atm|direct|check|cash|counter|branch|edeposit|online) (check )?deposit\b|\bdir(ect)? dep\b|\bedeposit\b", undone, ["credit", "loan"]),
        ("Interest and dividends earned", "in", r"\binterest (paid|payment|earned|credit)\b|\bdividends? (paid|earned|credit)\b", undone, ["credit", "loan"]),
        ("Refunds", "in", r"\brefund\b|\b(purchase|merchandise) return\b", ["fee for"], []),
        ("Withdrawals", "out", r"\bwithdrawal\b|\bcash withdrwl?\b", ["return", "revers", "correct", "refund"], ["credit", "loan"]),
        ("Card purchases and bill payments", "out", r"\b(purchase authorized|(debit )?card purchase|pos (debit|purchase)|recurring payment|bill pa(y|yment|yt))\b", ["return", "revers", "refund", "credit", "reject"], ["credit", "loan"]),
        ("Account fees", "out", r"\b(service|maintenance|overdraft|atm|nsf|wire|transaction|stop payment|returned item) (fee|charge)\b", ["refund", "revers", "rebate", "waive", "credit"], []),
    ]


def _starter(name, does, pattern, without, kinds):
    leaf = lambda field, test, values, no=False: {"field": field, "test": test, "values": values, "not": no}
    if pattern is None:                              # by the kind of table the row stands in
        from .ingest.structure import SKIPPED
        return {"name": name, "does": does, "conditions": {"op": "all", "of": [leaf("table_kind", "is", list(SKIPPED))]}}
    return {"name": name, "does": does, "conditions": {"op": "all", "of": [leaf("row", "pattern", [pattern]), *([leaf("row", "contains", without, True)] if without else []),
                                                                         *([leaf("kind", "is", kinds, True)] if kinds else [])]}}


NEW_IN = {12: {"Rows in summaries, fee lists and year-to-date tables"}}


def seed(conn, only=None):
    """Starter rules. After an upgrade, `only` names the ones that are new, put at the place they have in the list."""
    for n, s in enumerate(starters(), start=1):
        s = _starter(*s)
        if only is not None and s["name"] not in only:
            continue
        if only is not None:
            conn.execute("UPDATE reading_rule SET position=position+1 WHERE starter=1 AND position>=?", (n,))
        insert(conn, "reading_rule", name=s["name"], does=s["does"], conditions=json.dumps(s["conditions"]), starter=1, position=n, created_at=now())


class Book:
    """The rules in force for one document, in the order they are tried."""

    def __init__(self, every, find=None, given=None):
        self.rows = [r for r in every if r["does"] != "belongs"]
        self.documents = [r for r in every if r["does"] == "belongs"]
        self.find, self.given, self.institution = find, given, given

    def begin(self, text, name):
        """Work out the bank first, so that rules for one bank's rows can be used."""
        self.institution = self.given or self.owner(text, None, name)[0] or (self.find(text) if self.find else None)

    def row(self, context):
        c = {**context, "institution": {self.institution} - {None}}
        return next((r for r in self.rows if rules.holds(r["conditions"], c)), None)

    def owner(self, text, part, name):
        """(institution, account, rule ids) that document rules give. `part` is the text about one account."""
        page = squeeze(text)
        c = {"page": page, "part": page if part is None else squeeze(part), "file": name}
        fit = [r for r in self.documents if rules.holds(r["conditions"], c)]
        bank, account = next((r for r in fit if r["institution_id"]), None), next((r for r in fit if r["account_id"]), None)
        return bank and bank["institution_id"], account and account["account_id"], {r["id"] for r in (bank, account) if r}


@lru_cache(1)
def default():
    """Without a database the starter rules apply as they came."""
    return Book([{"id": None, **_starter(*s)} for s in starters()])


def load(conn, rule_id=None):
    found = rows(conn, "SELECT * FROM reading_rule WHERE id=? OR ? IS NULL ORDER BY starter, position, id", rule_id, rule_id)
    return [{**r, "conditions": json.loads(r["conditions"])} for r in found]


def book(conn, given=None, every=None):
    return Book([r for r in (load(conn) if every is None else every) if r["enabled"]], lambda text: institutions.find(conn, text), given)


# Checking and describing

def clean(conn, name, does, conditions, institution_id, account_id):
    from .db import Conflict
    if does not in DOES:
        raise Conflict("Choose what the rule does.")
    tree = rules.clean(conditions, allowed=DOCUMENT if does == "belongs" else ROW)
    if "op" not in tree or not rules.leaves(tree):
        raise Conflict("Add at least one condition. Without one, the rule would fit everything.")
    if does != "belongs":
        institution_id = account_id = None
    elif not institution_id and not account_id:
        raise Conflict("Choose the institution or the account it belongs to.")
    elif account_id and not institution_id:
        institution_id = one(conn, "SELECT institution_id i FROM account WHERE id=?", account_id)["i"]
    return {"name": name.strip(), "does": does, "conditions": tree, "institution_id": institution_id, "account_id": account_id}


def effect(rule, known):
    if rule["does"] != "belongs":
        return DOES[rule["does"]]
    return "it belongs to " + ", ".join(filter(None, [known["account"].get(rule["account_id"]) if rule["account_id"] else None, known["institution"].get(rule["institution_id"]) or rule.get("bank")]))


def overview(conn):
    known, used = rules.names(conn), {}
    for a in rows(conn, "SELECT source_id, applied FROM analysis a WHERE applied!='[]' AND id=(SELECT MAX(id) FROM analysis b WHERE b.source_id=a.source_id)"):
        for x in json.loads(a["applied"]):
            u = used.setdefault(x["rule"], [0, set()])
            u[0] += 1
            u[1].add(a["source_id"])
    return [{**r, "words": rules.words(r["conditions"], known), "then": effect(r, known), "used": used.get(r["id"], [0])[0], "documents": len(used.get(r["id"], [0, ()])[1])} for r in load(conn)]


# Trying a rule on what is already here

def documents(conn):
    return rows(conn, "SELECT s.*, a.type FROM source s LEFT JOIN account a ON a.id=s.account_id WHERE s.kind='statement' AND s.text!='' ORDER BY COALESCE(s.occurred_at,'') DESC, s.id DESC")


def _printed(source):
    from .ingest import reader_for
    return reader_for(source["name"]) in ("pdf", "text")


def _again(conn, settings, source, every):
    """Read the stored text with these rules. Quick, since the file itself isn't opened."""
    from .ingest.paper import read_accounts
    b = book(conn, source["institution_id"], every)
    return read_accounts([source["text"]], settings.date_order, source["type"], source["name"], rules=b)


_seen = {}


def printed_rows(conn, settings, source):
    """Every dated row with an amount, whatever rules made of it. Kept in memory while nothing changes."""
    key = source["id"], hash(source["text"]), source["type"]
    if key not in _seen:
        if len(_seen) > 3000:
            _seen.clear()
        found = _again(conn, settings, source, None)
        _seen[key] = found.seen if found else []
    return _seen[key]


def _parts(conn, source):
    lines = source["text"].splitlines()
    return [(s, "\n".join(lines[s["first_line"] - 1:s["last_line"]]) if s["first_line"] else source["text"]) for s in rows(conn, "SELECT * FROM section WHERE source_id=?", source["id"])]


def touches(conn, settings, rule, source):
    """What in one document this rule's conditions fit: rows, or the texts of its accounts."""
    if rule["does"] != "belongs":
        if not _printed(source):
            return []
        return [r for r in printed_rows(conn, settings, source) if rules.holds(rule["conditions"], {**r, "institution": {source["institution_id"]} - {None}})]
    page, c = squeeze(source["text"]), []
    for s, text in _parts(conn, source) or [(None, None)]:
        if rules.holds(rule["conditions"], {"page": page, "part": squeeze(text) if s else page, "file": source["name"]}):
            c.append(s or {"key": None, "label": None, "account_id": source["account_id"], "expected": source["expected"]})
    return c


def mark(conn, settings, *versions):
    """Documents that a changed rule concerns are to be read again. Returns their ids."""
    out = []
    for s in documents(conn):
        if any(v and v["enabled"] and touches(conn, settings, v, s) for v in versions):
            conn.execute("UPDATE analysis SET stale=1 WHERE id=(SELECT MAX(id) FROM analysis WHERE source_id=?)", (s["id"],))
            out.append(s["id"])
    return out


def adds_up(parsed):
    """True or False, or None when it doesn't state both balances."""
    if not parsed or not parsed.balances:
        return None
    answer = None
    for key in {b["account_key"] for b in parsed.balances}:
        ends = [b["amount"] for b in parsed.balances if b["account_key"] == key]
        if len(ends) == 2:
            fits = ends[1] - ends[0] == sum(c.amount for c in parsed.claims if c.account_key == key)
            answer = fits if answer is None else answer and fits
    return answer


def preview(conn, settings, draft, limit=200):
    """What the rule fits in the documents already here, and whether statements would still add up."""
    known, every = rules.names(conn), load(conn)
    old = next((r for r in every if r["id"] == draft["id"]), None)
    changed = [{**(old or {"starter": 0}), **draft, "enabled": 1} if r is old else r for r in every] if old else [{**draft, "starter": 0, "enabled": 1}, *every]
    if old and draft["does"] != old["does"] and (draft["does"] == "belongs") != (old["does"] == "belongs"):
        changed = [{**draft, "starter": 0, "enabled": 1}, *[r for r in every if r is not old]]
    listed, files, better, worse, tried = [], 0, [], [], 0
    for s in documents(conn):
        fit = touches(conn, settings, draft, s)
        if not fit:
            continue
        files += 1
        if draft["does"] == "belongs":
            for p in fit:
                now_, then = known["account"].get(p["account_id"]) if p["account_id"] else None, known["account"].get(draft["account_id"]) if draft["account_id"] else None
                listed.append({"source_id": s["id"], "name": s["name"], "text": p["label"] or "", "now": now_ or known["institution"].get(s["institution_id"]) or "Not known", "then": then or known["institution"].get(draft["institution_id"]) or draft.get("bank"),
                               "kept": bool(p["account_id"] and not p["expected"] and draft["account_id"] and p["account_id"] != draft["account_id"])})
            continue
        listed += [{"source_id": s["id"], "name": s["name"], "line": r["line"], "date": r["date"], "text": r["row"], "heading": r["heading"], "amount": r["amount"]} for r in fit]
        own = one(conn, "SELECT 1 x FROM correction WHERE source_id=?", s["id"]) or json.loads(s["page_map"] or "{}")
        if not own and tried < 40:                              # the user's own corrections would make this comparison wrong
            tried += 1
            before, after = adds_up(_again(conn, settings, s, every)), adds_up(_again(conn, settings, s, changed))
            (better if after and before is False else worse if before and not after else []).append(s["name"])
    return {"matches": listed[:limit], "count": len(listed), "documents": files, "better": better, "worse": worse, "words": rules.words(draft["conditions"], known), "then": effect(draft, known)}


# Starting a rule from something on a document

def draft(conn, settings, source_id, line=None, section=None):
    source = next((s for s in documents(conn) if s["id"] == source_id), None)
    leaf = lambda field, value: {"field": field, "test": "contains", "values": [value], "not": False}
    blank = {"name": "", "does": "skip", "conditions": {"op": "all", "of": [{"field": "row", "test": "contains", "values": [], "not": False}]}, "institution_id": None, "account_id": None, "enabled": 1}
    if not source:
        return blank
    if line is not None:
        row = next((r for r in printed_rows(conn, settings, source) if r["line"] == line), None)
        if not row:
            return blank
        words_ = []                                             # up to the first word that changes each time
        for w in row["row"].split():
            if re.search(r"\d", w) or len(words_) == 5:
                if words_:
                    break
                continue
            words_.append(w)
        phrase = " ".join(words_) or row["row"]
        return {**blank, "name": phrase.title()[:60], "conditions": {"op": "all", "of": [leaf("row", phrase)]}}
    part = next(((s, t) for s, t in _parts(conn, source) if s["key"] == section), (None, source["text"]))
    number = institutions.number_line(part[1])
    bank = one(conn, "SELECT name FROM institution WHERE id=?", source["institution_id"])
    of = [leaf("page", bank["name"])] if bank and bank["name"].lower() in squeeze(source["text"]).lower() else []
    of.append(leaf("part", number) if number else {**leaf("page", ""), "values": []})
    account = part[0]["account_id"] if part[0] else source["account_id"]
    name = one(conn, "SELECT name FROM account WHERE id=?", account) or bank
    return {**blank, "name": f"{name['name']} statements" if name else "", "does": "belongs", "conditions": {"op": "all", "of": of}, "institution_id": source["institution_id"], "account_id": account}
