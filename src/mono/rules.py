"""The user's own rules for categories.

Conditions are a tree. A group is {"op": "all" | "any" | "none", "of": [...]}; a condition is
{"field", "test", "values": [...], "not": bool} and holds when any of its values does.

Beside the conditions a rule can expect an amount, learned from the transactions the user said
belong to it. Something that meets the conditions but not the expected amount is "unusual":
shown to the user, not categorised.

Rules only ever set a category. Whether a transaction happened is decided elsewhere.
"""
import json
import re
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date
from statistics import median

from .categories import UNKNOWN, kinds
from .correlate import merchant_key, suggest_category, _chosen
from .db import Conflict, now, one, rows, transaction
from .db import update as plain_update

LIVE = "i.status IN ('confirmed','unconfirmed')"
TESTS = {
    "who": {"contains": "contains", "word": "has the word", "is": "is exactly", "starts": "starts with", "shop": "is the shop", "pattern": "fits the pattern"},
    "amount": {"between": "is", "exact": "is exactly"}, "way": {"is": "is"}, "institution": {"is": "is"}, "account": {"is": "is"}, "document": {"is": "is"}, "asset": {"is": "is"},
    "bank_category": {"is": "is"}, "day": {"between": "is"}, "weekday": {"is": "is"}, "month": {"is": "is"}, "date": {"between": "is"},
    "receipt": {"is": "is"}, "line": {"contains": "contains"}, "note": {"contains": "contains"},
}
CATEGORY = set(TESTS)                                           # what category rules can look at
TEXT = {k: v for k, v in TESTS["who"].items() if k != "shop"}
TESTS |= {"row": TEXT, "heading": TEXT, "kind": {"is": "is"}, "page": TEXT, "part": TEXT, "file": TEXT, "table": TEXT, "table_kind": {"is": "is"}}      # and reading rules, see reading.py
KINDS = {"checking": "checking", "savings": "savings", "credit": "credit card", "loan": "loan"}


def table_kinds():
    from .ingest.structure import KIND_NAMES
    return KIND_NAMES | {"none": "No table"}
LABELS = {"who": "who", "amount": "amount", "way": "money goes", "institution": "institution", "account": "account", "document": "document", "asset": "what it's for",
          "bank_category": "the bank's own category", "day": "day of the month", "weekday": "weekday", "month": "month", "date": "date", "receipt": "receipt", "line": "a receipt line", "note": "your note",
          "row": "the line", "heading": "the heading above", "table": "the table’s title", "table_kind": "kind of table", "kind": "kind of account", "page": "the document", "part": "the account’s part", "file": "the file name"}
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


# Checking what comes in

def clean(node, depth=0, count=None, allowed=CATEGORY):
    """A safe copy of a condition tree, or a Conflict that says what's wrong."""
    count = count if count is not None else [0]
    count[0] += 1
    if depth > 6 or count[0] > 200:
        raise Conflict("That rule is too large. Split it into two.")
    if not isinstance(node, dict):
        raise Conflict("That rule couldn't be understood.")
    if "op" in node:
        if node["op"] not in ("all", "any", "none") or not isinstance(node.get("of"), list):
            raise Conflict("A group needs to be all, any or none.")
        return {"op": node["op"], "of": [clean(n, depth + 1, count, allowed) for n in node["of"]]}
    field, test, values = node.get("field"), node.get("test"), node.get("values")
    if field not in allowed or test not in TESTS[field]:
        raise Conflict("That rule uses something this app doesn't know.")
    if not isinstance(values, list) or not values or len(values) > 500:
        raise Conflict(f"Fill in a value for “{LABELS[field]}”, or remove it.")
    out = []
    for v in values:
        if test == "between":
            low, high = (v if isinstance(v, list) and len(v) == 2 else (None, None))
            kind = str if field == "date" else int
            if (low is None and high is None) or any(x is not None and type(x) is not kind for x in (low, high)):
                raise Conflict(f"Fill in the range for “{LABELS[field]}”.")
            if field == "date":
                for x in (low, high):
                    try:
                        x and date.fromisoformat(x)
                    except ValueError:
                        raise Conflict("That isn't a real date.")
            if field == "day" and not all(x is not None and 1 <= x <= 31 for x in (low, high)):
                raise Conflict("Days run from 1 to 31.")
            if field != "day" and low is not None and high is not None and low > high:
                low, high = high, low
            out.append([low, high])
        elif field in ("who", "bank_category", "line", "note", "row", "heading", "page", "part", "file", "table"):
            v = str(v).strip()[:500]
            if not v:
                continue
            if test == "pattern":
                try:
                    re.compile(v)
                except re.error as e:
                    raise Conflict(f"The pattern “{v}” isn't valid: {e}.")
            out.append(v)
        elif field in ("way", "receipt", "kind", "table_kind"):
            if v not in {"way": ("in", "out"), "receipt": ("yes", "no"), "kind": KINDS, "table_kind": table_kinds()}[field]:
                raise Conflict("That rule couldn't be understood.")
            out.append(v)
        elif type(v) is int:
            out.append(v)
        else:
            raise Conflict("That rule couldn't be understood.")
    if not out:
        raise Conflict(f"Fill in a value for “{LABELS[field]}”, or remove it.")
    return {"field": field, "test": test, "values": out, "not": bool(node.get("not"))}


def leaves(node):
    return [x for n in node["of"] for x in leaves(n)] if "op" in node else [node]


def clean_expected(e):
    mode = (e or {}).get("mode", "any")
    if mode not in ("any", "fixed", "percent", "spread"):
        raise Conflict("Unknown kind of expected amount.")
    out = {"mode": mode}
    if mode == "any":
        return out
    for k in ("low", "high"):
        if e.get(k) is not None:
            out[k] = abs(int(e[k]))
    if "low" in out and "high" in out and out["low"] > out["high"]:
        out["low"], out["high"] = out["high"], out["low"]
    if mode == "fixed":
        if "low" not in out and "high" not in out:
            raise Conflict("Fill in the expected amount.")
        return out
    size = float(e.get("percent" if mode == "percent" else "times") or 0)
    if not 0 <= size <= (500 if mode == "percent" else 20):
        raise Conflict("That allowance is out of range.")
    out["percent" if mode == "percent" else "times"] = size
    out["follow"] = bool(e.get("follow"))
    return out


# Testing

def contexts(conn, ids=None):
    """Everything rules can look at, for all live items, keyed by id."""
    out = {}
    for i in rows(conn, f"SELECT i.*, a.institution_id FROM item i LEFT JOIN account a ON a.id=i.account_id WHERE {LIVE} ORDER BY i.date DESC, i.id DESC"):
        day = date.fromisoformat(i["date"])
        out[i["id"]] = {"id": i["id"], "item": i, "names": {i["merchant"]}, "shops": {merchant_key(i["merchant"])}, "amount": abs(i["amount"]), "way": "in" if i["amount"] > 0 else "out",
                        "account": {i["account_id"] or 0}, "institution": {i["institution_id"]} - {None}, "document": set(), "asset": {i["asset_id"] or 0}, "bank_category": set(), "day": day.day,
                        "weekday": day.weekday(), "month": day.month, "date": i["date"], "receipt": "no", "lines": [], "notes": []}
    for r in rows(conn, "SELECT l.item_id, r.source_id, r.role, json_extract(r.data,'$.merchant') who, json_extract(r.data,'$.category') cat, s.institution_id inst FROM link l JOIN record r ON "
                  "r.id=l.record_id JOIN source s ON s.id=r.source_id WHERE l.status!='rejected'"):
        if c := out.get(r["item_id"]):
            c["names"].add(r["who"])
            c["shops"].add(merchant_key(r["who"]))
            c["document"].add(r["source_id"])
            if r["inst"]:
                c["institution"].add(r["inst"])
            if r["cat"]:
                c["bank_category"].add(r["cat"].lower())
            if r["role"] == "receipt":
                c["receipt"] = "yes"
    for n in rows(conn, "SELECT l.item_id, n.description FROM line n JOIN link l ON l.record_id=n.record_id WHERE l.status!='rejected'"):
        if c := out.get(n["item_id"]):
            c["lines"].append(n["description"].lower())
    for o in rows(conn, "SELECT item_id, text FROM observation WHERE item_id IS NOT NULL"):
        if c := out.get(o["item_id"]):
            c["notes"].append(o["text"].lower())
    return out if ids is None else {i: out[i] for i in ids if i in out}


def _within(x, pair, wraps=False):
    low, high = pair
    if wraps and low > high:                                    # the 28th to the 3rd
        return x >= low or x <= high
    return (low is None or x >= low) and (high is None or x <= high)


def _holds(leaf, c):
    field, test, values = leaf["field"], leaf["test"], leaf["values"]
    if field in ("who", "row", "heading", "page", "part", "file", "table"):
        names = [n.lower() for n in (c["names"] if field == "who" else [c[field] or ""])]
        if test == "word":
            return any(re.search(rf"(?<!\w){re.escape(v.lower())}(?!\w)", n) for v in values for n in names)
        if test == "shop":
            return bool(c["shops"] & set(values))
        if test == "pattern":
            return any(re.search(v, n, re.I) for v in values for n in names)
        check = {"contains": lambda v, n: v in n, "is": lambda v, n: v == n.strip(), "starts": lambda v, n: n.startswith(v)}[test]
        return any(check(v.lower(), n) for v in values for n in names)
    if field == "amount":
        return any(_within(c["amount"], v) for v in values) if test == "between" else c["amount"] in values
    if field in ("day", "date"):
        return any(_within(c[field], v, field == "day") for v in values)
    if field in ("line", "note"):
        return any(v.lower() in t for v in values for t in c[field + "s"])
    if field == "bank_category":
        return bool(c[field] & {v.lower() for v in values})
    have = c[field]
    return bool(have & set(values)) if isinstance(have, set) else have in values


def holds(node, c):
    if "op" in node:
        results = (holds(n, c) for n in node["of"])
        return all(results) if node["op"] == "all" else any(results) if node["op"] == "any" else not any(results)
    return _holds(node, c) != node.get("not", False)


def expected_range(expected, history, on):
    """(low, high) in cents expected on a day, from [(day, size)] the user confirmed. None for either end means open.

    percent: the past year's smallest and largest, with that much more allowed either way.
    spread:  the same, widened by so many times the difference between them.
    follow:  if amounts moved over the last year, the same move may happen again each year ahead.
    """
    mode = expected["mode"]
    if mode == "any":
        return None, None
    if mode == "fixed" or not history:
        return expected.get("low"), expected.get("high")
    on = date.fromisoformat(on)
    history = sorted((date.fromisoformat(d), a) for d, a in history)
    near = [a for d, a in history if abs((on - d).days) <= 365] or [a for _, a in sorted(history, key=lambda h: abs((on - h[0]).days))[:3]]
    low, high = min(near), max(near)
    if mode == "percent":
        low, high = low * (1 - expected["percent"] / 100), high * (1 + expected["percent"] / 100)
    else:
        delta = high - low
        low, high = low - delta * expected["times"], high + delta * expected["times"]
    last = history[-1][0]
    if expected.get("follow") and on > last:
        move = yearly_move(history)
        years = -(-(on - last).days // 365)
        low, high = low + min(0, move) * years, high + max(0, move) * years
    return max(0, round(low)), round(high)


def yearly_move(history):
    """How much the usual amount changed from one year to the next. 0 until there are two years to compare."""
    last = history[-1][0]
    recent = [a for d, a in history if (last - d).days < 365]
    before = [a for d, a in history if 365 <= (last - d).days < 730]
    return round(median(recent) - median(before)) if recent and before else 0


def load(conn, rule_id=None):
    found = rows(conn, "SELECT * FROM rule WHERE id=? OR ? IS NULL ORDER BY starter, position, id", rule_id, rule_id)
    said = {}
    for m in rows(conn, "SELECT * FROM rule_member"):
        said.setdefault(m["rule_id"], {})[m["item_id"]] = bool(m["belongs"])
    return [{**r, "conditions": json.loads(r["conditions"]), "expected": json.loads(r["expected"]), "said": said.get(r["id"], {})} for r in found]


def evaluate(rule, every):
    """{item_id: 'belongs' | 'matches' | 'unusual' | 'excluded'} for one rule."""
    history = _history(rule, every)
    return {i: state for i, c in every.items() if (state := state_of(rule, history, c))}


def _history(rule, every):
    return [(every[i]["date"], every[i]["amount"]) for i, yes in rule["said"].items() if yes and i in every]


def state_of(rule, history, c):
    if c["id"] in rule["said"]:
        return "belongs" if rule["said"][c["id"]] else "excluded"
    if leaves(rule["conditions"]) and holds(rule["conditions"], c):
        return "matches" if _within(c["amount"], expected_range(rule["expected"], history, c["date"])) else "unusual"
    return None


# Putting categories on items

_later = ContextVar("later", default=False)


@contextmanager
def together(conn):
    """Many documents one after another: the categories are worked out once, at the end, instead of after each."""
    if _later.get():
        yield
        return
    mark = _later.set(True)
    try:
        yield
    finally:
        _later.reset(mark)
        with transaction(conn):
            recategorise(conn)


def recategorise(conn, writer=None):
    """Work out every category the user didn't choose, and note why.

    In order: rules for one regular payment, the user's other rules, transfers, what they chose for that shop before, the starter rules, the bank's own name for it.
    """
    if not writer and _later.get():
        return
    every, active = contexts(conn), [r for r in load(conn) if r["enabled"]]
    chosen, taken = _chosen(conn), {}
    for rule in (r for r in active if not r["starter"]):
        for i, state in evaluate(rule, every).items():
            if state in ("belongs", "matches"):
                taken.setdefault(i, rule)
    starters = [(r, _history(r, every), r["expected"]["mode"] == "any" and all(l["field"] in ("who", "way") for l in leaves(r["conditions"]))) for r in active if r["starter"]]
    known = {r["name"] for r in rows(conn, "SELECT name FROM category")}
    seen = {}                                                   # most shops come back often, so remember the answer

    def fits(r, history, plain, c):
        if not plain or c["id"] in r["said"]:
            return state_of(r, history, c) in ("belongs", "matches")
        key = r["id"], c["way"], frozenset(c["names"])
        if key not in seen:
            seen[key] = state_of(r, history, c) == "matches"
        return seen[key]
    from .transfers import side
    table = kinds(conn)
    paired = {q[k]: q | {"category": side(table, q["category"], q["loan"], k == "b_id")} for q in rows(conn, "SELECT q.a_id, q.b_id, q.rule_id, t.decides, t.category, n.name loan FROM question q LEFT JOIN transfer_rule t ON t.id=q.rule_id LEFT JOIN item b ON b.id=q.b_id LEFT JOIN account n ON n.id=b.account_id WHERE q.kind='transfer' AND q.status IN ('open','yes')") for k in ("a_id", "b_id")}
    from .coins import CATEGORY as COINS, paid
    bought = paid(conn)
    from .regular import found
    regular = found(conn)
    told = {}
    for r in rows(conn, "SELECT l.item_id, r.data FROM link l JOIN record r ON r.id=l.record_id WHERE l.status!='rejected' ORDER BY json_extract(r.data,'$.category') IS NOT NULL"):
        told[r["item_id"]] = r["data"]
    from .correlate import _tracked
    names, copied = _tracked(conn), {}
    for r in rows(conn, "SELECT l.item_id, r.data FROM link l JOIN record r ON r.id=l.record_id WHERE l.status!='rejected' AND r.role='copy'"):
        copied[r["item_id"]] = json.loads(r["data"])
    put = writer.update if writer else lambda t, i, **v: plain_update(conn, t, i, **v)
    for i, c in every.items():
        item = c["item"]
        basis = json.loads(item["basis"])
        if basis.get("category") not in ("suggested", "rule"):
            continue
        rule, new, values = taken.get(i), {k: v for k, v in basis.items() if k not in ("rule", "why", "found_by", "how")}, {}
        new["category"] = "suggested"
        if i in regular:                                        # the most specific: this very payday
            rule, is_ = None, regular[i]
            category = is_["category"]
            new |= {"category": "rule" if is_["settled"] else "suggested", "why": "regular", "found_by": is_["rule"], "how": is_["how"]}
        elif not rule and i in paired:
            pair = paired[i]
            category, new["why"], new["found_by"] = pair["category"] or item["category"], "transfer", pair["rule_id"]
            if pair["decides"]:
                new["category"] = "rule"
        elif not rule and i in bought and COINS in known:
            category, new["why"] = COINS, "coins"
        elif not rule:
            def first():
                nonlocal rule
                rule = next((r for r, history, plain in starters if fits(r, history, plain, c)), None)
                return rule and rule["category"]
            category, new["why"] = suggest_category(conn, {**json.loads(told.get(i, "{}")), **{k: v for k, v in copied.get(i, {}).items() if k in ("tracker", "category")}, "merchant": item["merchant"], "amount": item["amount"]}, chosen, first, names)
        if rule:
            category = rule["category"]
            new |= {"category": "rule" if rule["decides"] else "suggested", "rule": rule["id"], "why": "rule"}
            if rule["asset_id"] and not item["asset_id"]:
                values["asset_id"], new["asset_id"] = rule["asset_id"], "rule"
        if basis.get("asset_id") == "rule" and "asset_id" not in values and (not rule or rule["asset_id"] != item["asset_id"]):
            values["asset_id"] = rule["asset_id"] if rule else None
            if not values["asset_id"]:
                new.pop("asset_id", None)
        if category != item["category"]:
            values["category"] = category
        if new != basis:
            values["basis"] = json.dumps(new)
        if values:
            put("item", i, **values)


def reasons(conn):
    """A function that says where an item's category came from, as {"says", "rule"}."""
    known = {r["id"]: r for r in rows(conn, "SELECT id, name, starter FROM rule")}
    pairs = {r["id"]: r["name"] for r in rows(conn, "SELECT id, name FROM transfer_rule")}
    regular = {r["id"]: r["name"] for r in rows(conn, "SELECT r.id, e.name FROM regular r JOIN expectation e ON e.id=r.expectation_id")}

    def why(basis):
        basis = json.loads(basis) if isinstance(basis, str) else basis
        if basis.get("category") == "user":
            return {"says": "You chose it", "rule": None}
        if r := known.get(basis.get("rule")):
            return {"says": f"{'Starter' if r['starter'] else 'Your'} rule “{r['name']}”", "rule": r["id"]}
        if basis.get("why") == "regular" and basis.get("found_by") in regular:
            more = {"unusual": ", though not its usual amount", "stub": ", proven by a paycheck stub", "bonus": ": you said it’s a bonus", "correction": ": you said it’s a correction"}.get(basis.get("how"), "")
            return {"says": f"Regular rule “{regular[basis['found_by']]}”{more}", "rule": None, "regular": basis["found_by"]}
        if basis.get("why") == "transfer" and basis.get("found_by") in pairs:
            return {"says": f"Transfer rule “{pairs[basis['found_by']]}”", "rule": None, "transfer": True}
        if basis.get("why") == "shop":
            return {"says": "What you chose for this name before", "rule": None, "shop": True}
        return {"says": { "bank": "What your bank called it", "receipt": "The receipt lists gallons", "mint": "What you had it as in Mint",
                         "transfer": "Looks like a transfer between your accounts", "coins": "It paid for crypto in your Coinbase history"}.get(basis.get("why"), "Nothing fits it yet"), "rule": None}
    return why


def say(conn, d, rule_id, item_ids, belongs):
    """Record the user's answer. None takes it back."""
    for i in item_ids:
        old = one(conn, "SELECT * FROM rule_member WHERE rule_id=? AND item_id=?", rule_id, i)
        if old and belongs is None:
            d.touch("rule_member", old["id"])
            conn.execute("DELETE FROM rule_member WHERE id=?", (old["id"],))
        elif old:
            d.update("rule_member", old["id"], belongs=int(belongs))
        elif belongs is not None:
            d.insert("rule_member", rule_id=rule_id, item_id=i, belongs=int(belongs))


def learn(conn, d, item, category):
    """Choosing a category for an item a rule was used on is an answer about that rule."""
    if item["basis"].get("why") == "regular" and one(conn, "SELECT id FROM regular WHERE id=?", item["basis"].get("found_by")):
        from .regular import answer
        from .categories import kinds
        table = kinds(conn)
        if table.get(category) != table.get(item["category"]):        # another name for income is still that paycheck
            answer(conn, d, item["basis"]["found_by"], [item["id"]], "no")
        elif item["basis"].get("how") == "unusual":
            answer(conn, d, item["basis"]["found_by"], [item["id"]], "yes")
        return
    rule_id = item["basis"].get("rule")
    if rule_id and (rule := one(conn, "SELECT category FROM rule WHERE id=?", rule_id)):
        say(conn, d, rule_id, [item["id"]], rule["category"] == category)


# In words

def names(conn):
    table = lambda sql: {r["id"]: r["name"] for r in rows(conn, sql)}
    return {"institution": table("SELECT id, name FROM institution"), "account": {0: "not set"} | table("SELECT id, name FROM account"),
            "document": table("SELECT id, name FROM source"), "asset": {0: "nothing in particular"} | table("SELECT id, name FROM asset")}


def _range(v, show=str):
    low, high = v
    return f"{show(low)} or more" if high is None else f"up to {show(high)}" if low is None else show(low) if low == high else f"{show(low)} to {show(high)}"


def words(node, known, top=True):
    if "op" in node:
        joint = " and " if node["op"] == "all" else " or "
        inner = joint.join(words(n, known, top and len(node["of"]) == 1) for n in node["of"]) or "nothing yet"
        return f"none of ({inner})" if node["op"] == "none" else inner if top or len(node["of"]) < 2 else f"({inner})"
    f, t, vs = node["field"], node["test"], node["values"]
    show = {"amount": lambda v: _range(v, lambda x: f"{x / 100:,.2f}") if t == "between" else f"{v / 100:,.2f}", "day": _range, "date": _range, "weekday": lambda v: WEEKDAYS[v % 7], "month": lambda v: MONTHS[(v - 1) % 12],
            "way": lambda v: v, "receipt": lambda v: "attached" if v == "yes" else "missing", "kind": KINDS.get, "table_kind": lambda v: table_kinds().get(v, v).lower()}.get(f) or (
                (lambda v: known[f].get(v, "something removed")) if f in known else lambda v: f"“{v}”")
    verb = TESTS[f][t]
    if node.get("not"):
        verb = {"contains": "doesn't contain", "starts with": "doesn't start with", "has the word": "doesn't have the word", "fits the pattern": "doesn't fit the pattern"}.get(verb, verb.replace("is", "is not", 1))
    shown = [show(v) for v in vs[:6]] + ([f"{len(vs) - 6} more"] if len(vs) > 6 else [])
    return f"{LABELS[f]} {verb} {' or '.join(shown)}".replace("money goes is not in", "money doesn't go in").replace("money goes is not out", "money doesn't go out").replace("money goes is ", "money goes ")


def expected_words(expected, history, today=None):
    if expected["mode"] == "any":
        return None
    low, high = expected_range(expected, history, today or date.today().isoformat())
    how = {"fixed": "", "percent": f", allowing {expected.get('percent', 0):g}% either way", "spread": f", allowing {expected.get('times', 0):g} times the usual spread"}[expected["mode"]]
    if low is None and high is None:
        return "Learns the amount from the transactions you say belong" + how
    text = f"Expects {_range((low, high), lambda x: f'{x / 100:,.2f}')} now{how}"
    ordered = sorted((date.fromisoformat(d), a) for d, a in history)
    if expected.get("follow") and ordered:
        move = yearly_move(ordered)
        text += f". It {'rose' if move > 0 else 'fell'} by {abs(move) / 100:,.2f} in the last year, so the same again is allowed" if move else ". No yearly change seen so far"
    return text


def overview(conn):
    every, known, out, taken = contexts(conn), names(conn), [], {}
    used = {r["rule"]: r["n"] for r in rows(conn, f"SELECT json_extract(i.basis,'$.rule') rule, COUNT(*) n FROM item i WHERE {LIVE} GROUP BY 1")}
    for r in load(conn):
        if r["starter"]:                                        # many, so only what they are used for now
            out.append({k: r[k] for k in ("id", "name", "enabled", "starter", "position", "conditions", "expected", "category", "asset_id", "decides")} | {
                "words": words(r["conditions"], known), "expects": expected_words(r["expected"], _history(r, every)), "used": used.get(r["id"], 0)})
            continue
        states = evaluate(r, every)
        count = lambda s: sum(v == s for v in states.values())
        first = {i for i, s in states.items() if s in ("belongs", "matches")}
        shadowed = len(first & taken.keys()) if r["enabled"] else 0
        if r["enabled"]:
            taken |= {i: r["id"] for i in first if i not in taken}
        history = [(every[i]["date"], every[i]["amount"]) for i, yes in r["said"].items() if yes and i in every]
        out.append({k: r[k] for k in ("id", "name", "enabled", "starter", "position", "conditions", "expected", "category", "asset_id", "decides")} | {
            "words": words(r["conditions"], known), "expects": expected_words(r["expected"], history), "belongs": count("belongs"), "matches": count("matches"),
            "unusual": count("unusual"), "excluded": count("excluded"), "shadowed": shadowed})
    return out


def preview(conn, draft, limit=300):
    """What a rule would do, before it is saved."""
    every, known = contexts(conn), names(conn)
    states = evaluate(draft, every)
    history = [(every[i]["date"], every[i]["amount"]) for i, yes in draft["said"].items() if yes and i in every]
    others = {}
    for r in load(conn):
        if r["enabled"] and not r["starter"] and r["id"] != draft.get("id") and (draft.get("position") is None or draft.get("starter") or r["position"] < draft["position"]):
            for i, s in evaluate(r, every).items():
                if s in ("belongs", "matches") and i in states:
                    others.setdefault(i, r["name"])
    order = {"unusual": 0, "matches": 1, "belongs": 2, "excluded": 3}
    accounts = known["account"]
    listed = [{k: every[i]["item"][k] for k in ("id", "date", "merchant", "amount", "currency", "category")} | {
        "state": s, "account": accounts.get(every[i]["item"]["account_id"]), "other_rule": others.get(i),
        "own_category": json.loads(every[i]["item"]["basis"]).get("category") == "user"} for i, s in states.items()]
    listed.sort(key=lambda i: order[i["state"]])
    return {"items": listed[:limit], "counts": {s: sum(v == s for v in states.values()) for s in order}, "words": words(draft["conditions"], known),
            "expects": expected_words(draft["expected"], history)}


# Narrowing to what belongs, and drafting from a selection

def _phrase(group):
    """The longest run of text that every one of these names shares, cut back to whole words."""
    texts = [sorted(c["names"], key=len)[0].lower() for c in group]
    base, best = min(texts, key=len), ""
    for a in range(len(base)):
        for b in range(len(base), a + len(best), -1):
            if all(base[a:b] in t for t in texts):
                best = base[a:b]
                break
    if not best:
        return None
    start = base.index(best)
    if start and base[start - 1].isalnum() and best[0].isalnum():
        best = re.sub(r"^\w+", "", best)
    end = base.index(best) + len(best) if best else 0
    if best and end < len(base) and base[end].isalnum() and best[-1].isalnum():
        best = re.sub(r"\w+$", "", best)
    best = re.sub(r"^[\W_]+|[\s#*.,/&-]+$", "", best)
    return best if len(re.findall(r"[a-z]", best)) >= 3 else None


def _arc(days):
    """The shortest stretch of the month holding all these days; it may run past the end."""
    marks = sorted(set(days))
    if len(marks) == 1:
        return marks[0], marks[0]
    gaps = [((marks[(k + 1) % len(marks)] - d) % 31, k) for k, d in enumerate(marks)]
    _, k = max(gaps)
    return marks[(k + 1) % len(marks)], marks[k]


def aspects(group):
    """The tightest condition on each aspect that still holds for every one of these items."""
    leaf = lambda field, test, values: {"field": field, "test": test, "values": values, "not": False}
    out = {}
    if phrase := _phrase(group):
        out["who"] = leaf("who", "contains", [phrase])
    shops = sorted({merchant_key(c["item"]["merchant"]) for c in group})
    if not phrase and len(shops) <= 40:
        out["who"] = leaf("who", "shop", shops)
    sizes = sorted({c["amount"] for c in group})
    out["amount"] = leaf("amount", "between", [[sizes[0], sizes[-1]]])
    if len({c["way"] for c in group}) == 1:
        out["way"] = leaf("way", "is", [group[0]["way"]])
    if all(len(c["account"]) == 1 for c in group):
        out["account"] = leaf("account", "is", sorted({a for c in group for a in c["account"]}))
    if all(c["institution"] for c in group):
        out["institution"] = leaf("institution", "is", sorted({a for c in group for a in c["institution"]}))
    low, high = _arc([c["day"] for c in group])
    if (high - low) % 31 <= 15:
        out["day"] = leaf("day", "between", [[low, high]])
    for field, most in (("weekday", 4), ("month", 4)):
        seen = sorted({c[field] for c in group})
        if len(seen) <= most:
            out[field] = leaf(field, "is", seen)
    return out


def refinements(conn, rule):
    """For each aspect: what it is now, what it could narrow to, and which undecided matches that would drop."""
    every, known = contexts(conn), names(conn)
    group = [every[i] for i, yes in rule["said"].items() if yes and i in every]
    if len(group) < 2:
        raise Conflict("Mark at least two transactions as belonging to this rule first. It narrows to what they have in common.")
    waiting = {i for i, s in evaluate(rule, every).items() if s in ("matches", "unusual")}
    out = []
    for field, leaf in aspects(group).items():
        tighter = narrowed(rule["conditions"], {field: leaf})
        if tighter == rule["conditions"]:
            continue
        here = [l for l in _top(rule["conditions"]) if l.get("field") == field and not l.get("not")]
        out.append({"field": field, "label": {"way": "whether it comes in or goes out"}.get(field, LABELS[field]), "now": " and ".join(words(l, known) for l in here) or None, "then": words(leaf, known),
                    "drops": sum(not holds(tighter, every[i]) for i in waiting)})
    return {"from": len(group), "options": out}


def _top(tree):
    return tree["of"] if tree["op"] == "all" else []


def narrowed(tree, chosen):
    """Replace the plain top-level conditions on these aspects. Everything else the user wrote stays."""
    of = [n for n in tree["of"] if n.get("field") not in chosen or n.get("not")] if tree["op"] == "all" else [tree]
    return {"op": "all", "of": [*of, *chosen.values()]}


def draft(conn, ids):
    """A rule that holds for exactly these items, using as few conditions as it can."""
    every = contexts(conn)
    group, rest = [every[i] for i in ids if i in every], [c for i, c in every.items() if i not in set(ids)]
    if not group:
        raise Conflict("Select some transactions first.")
    options = aspects(group)
    who = options.pop("who", None)
    sizes = sorted({c["amount"] for c in group})
    if len(sizes) <= 12:
        options["amounts"] = {"field": "amount", "test": "exact", "values": sizes, "not": False}
    used = [who] if who else []
    strays = [c for c in rest if all(holds(l, c) for l in used)]
    while strays and options:
        key = min(options, key=lambda k: sum(holds(options[k], c) for c in strays))
        leaf = options.pop(key)
        left = [c for c in strays if holds(leaf, c)]
        if len(left) < len(strays):
            used, strays = [*used, leaf], left
    if strays:                                                  # still more than asked for: name the shops to leave out
        mine = {s for c in group for s in c["shops"]}
        others = sorted({s for c in strays for s in c["shops"]} - mine)
        if others and len(others) <= 40:
            leaf = {"field": "who", "test": "shop", "values": others, "not": True}
            left = [c for c in strays if holds(leaf, c)]
            if len(left) < len(strays):
                used, strays = [*used, leaf], left
    out_of = lambda conditions: [c["id"] for c in rest if all(holds(l, c) for l in conditions)]
    if who in used and who["test"] == "contains":                # a store number only if it's needed to keep others out
        words_, most = who["values"][0].split(), len(out_of(used))
        while len(words_) > 1 and re.search(r"\d", words_[-1]):
            words_.pop()
        shorter = {**who, "values": [re.sub(r"[\W_]+$", "", " ".join(words_))]}
        if len(re.findall(r"[a-z]", shorter["values"][0])) >= 3 and len(out_of([shorter if l is who else l for l in used])) == most:
            used, who = [shorter if l is who else l for l in used], shorter
    for leaf in list(used):                                     # drop any that turned out not to be needed
        without = [l for l in used if l is not leaf]
        if leaf is not who and without and len(out_of(without)) <= len(strays):
            used = without
    if not used:                                                # there is nothing else to tell apart
        used = [{"field": "way", "test": "is", "values": sorted({c["way"] for c in group}), "not": False}]
        strays = [c for c in rest if holds(used[0], c)]
    chosen = [c["item"]["category"] for c in group if c["item"]["category"] != UNKNOWN]
    category = max(set(chosen), key=chosen.count) if chosen else None
    title = who["values"][0].title() if who and who["test"] == "contains" else category or "New rule"
    return {"name": title, "conditions": {"op": "all", "of": used}, "expected": {"mode": "any"}, "category": category, "belong": [c["id"] for c in group],
            "exclude": out_of(used)}


def save(conn, d, values, rule_id=None):
    values = {**values, "conditions": json.dumps(values["conditions"]), "expected": json.dumps(values["expected"])}
    if rule_id:
        d.update("rule", rule_id, **values)
        return rule_id
    last = one(conn, "SELECT COALESCE(MAX(position),0) p FROM rule WHERE starter=0")["p"]
    return d.insert("rule", **values, position=last + 1, created_at=now())


# Remembered for each name

def shops(conn):
    """Every name a category is remembered for, or was until the user said otherwise."""
    from .correlate import general
    found = {}
    for r in rows(conn, "SELECT merchant, category, amount, decided_at, date FROM item WHERE json_extract(basis,'$.category')='user' AND category!=? "
                  "AND status IN ('confirmed','unconfirmed') ORDER BY decided_at, id", UNKNOWN):
        k = merchant_key(r["merchant"]), r["amount"] > 0
        e = found.setdefault(k, {"key": k[0], "incoming": k[1], "example": r["merchant"], "choices": 0, "chosen": None, "said": None})
        e["choices"] += 1
        e["chosen"], e["last"] = r["category"], (r["decided_at"] or r["date"])[:10]
    for s in rows(conn, "SELECT * FROM shop_choice"):
        k = s["key"], bool(s["incoming"])
        found.setdefault(k, {"key": k[0], "incoming": k[1], "example": k[0], "choices": 0, "chosen": None})["said"] = s["category"] or ""
    used = {}
    for i in rows(conn, "SELECT merchant, amount FROM item WHERE status IN ('confirmed','unconfirmed') AND json_extract(basis,'$.why')='shop' AND json_extract(basis,'$.category')='suggested'"):
        k = merchant_key(i["merchant"]), i["amount"] > 0
        used[k] = used.get(k, 0) + 1
    out = []
    for k, e in found.items():
        e["general"] = general(k[0])
        said = e.get("said")
        e["category"] = said if said else None if said == "" else None if e["general"] else e["chosen"]
        e["state"] = "yours" if said else "off" if said == "" else "general" if e["general"] else "choices"
        e["used"] = used.get(k, 0)
        out.append(e)
    return sorted(out, key=lambda e: (e["state"] == "off", e["key"]))


def say_shop(conn, key, incoming, category, back=False):
    """Use this category for the name from now on (category), stop using one (None), or go back to the last choice (back)."""
    from .db import decide
    old = one(conn, "SELECT * FROM shop_choice WHERE key=? AND incoming=?", key, int(incoming))
    label = f"{'Went back to your choices' if back else 'Stopped using a category' if category is None else f'Set {category}'} for “{key}”"
    with decide(conn, "edit", label) as d:
        if back:
            if old:
                d.touch("shop_choice", old["id"])
                conn.execute("DELETE FROM shop_choice WHERE id=?", (old["id"],))
        elif old:
            d.update("shop_choice", old["id"], category=category)
        else:
            d.insert("shop_choice", key=key, incoming=int(incoming), category=category, created_at=now())
        recategorise(conn, d)
