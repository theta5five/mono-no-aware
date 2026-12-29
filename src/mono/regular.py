"""Regular payments and paychecks: which transaction is the one that was due, who it is from, and what proves it.

A rule finds at most one transaction for each day something is due. Anything beyond that is never
counted along by itself: the user says whether it is a bonus, a correction or something else.
Paycheck stubs prove a match when their net pay is exactly the deposit. Matches are worked out each time.
"""
import json
import re
from datetime import date, timedelta
from statistics import median

from . import wages
from .db import Conflict, once, one, rows

SAID = ("yes", "no", "bonus", "correction")
BONUS = "Bonus or commission"
NEAR = 1                                        # days off that still speak for a schedule


def words_of(text):
    return [w for w in (re.sub(r"\s+", " ", x).strip().lower() for x in (text or "").split(",")) if w]


def load(conn, rule_id=None):
    return rows(conn, "SELECT r.id rule_id, r.words, r.early, r.late, r.employer_id, r.decides, r.enabled, r.learns, p.name employer, (SELECT cutoffs FROM pay_plan WHERE regular_id=r.id) cutoffs, (SELECT lag FROM pay_plan WHERE regular_id=r.id) lag, e.*, a.name account FROM regular r JOIN expectation e ON e.id=r.expectation_id "
                "LEFT JOIN employer p ON p.id=r.employer_id LEFT JOIN account a ON a.id=e.account_id WHERE r.id=? OR ? IS NULL ORDER BY r.id", rule_id, rule_id)


def named(e, item):
    """The right words, direction, currency and account."""
    if item["currency"] != e["currency"] or (item["amount"] > 0) != (e["amount"] > 0) or (e["account_id"] and item["account_id"] != e["account_id"]):
        return False
    text = re.sub(r"\s+", " ", item["merchant"]).lower()
    return any(w in text for w in words_of(e["words"]))


def _usual(e, amount):
    return e["low"] is None or e["low"] <= amount <= e["high"]


def could(e, item):
    """Close enough in size to be asked about: from 60% of the lowest to one and a half times the highest."""
    if not named(e, item):
        return False
    ends = sorted(abs(x) for x in ((e["low"], e["high"]) if e["low"] is not None else (e["amount"], e["amount"])))
    return ends[0] * .6 <= abs(item["amount"]) <= ends[1] * 1.5


def _off(a, b):
    return (date.fromisoformat(a) - date.fromisoformat(b)).days


def stubs(conn):
    """Every paycheck stub with a net pay: [{source_id, name, net, gross, date, text}]"""
    return [dict(s) for s in once(conn, "stubs", lambda: _stubs(conn))]


def _stubs(conn):
    out = []
    for s in rows(conn, "SELECT s.id, s.name, s.text, a.judged FROM source s JOIN analysis a ON a.id=(SELECT MAX(id) FROM analysis WHERE source_id=s.id) WHERE s.kind='paystub'"):
        pay = json.loads(s["judged"] or "{}").get("pay") or {}
        if pay.get("net") and pay.get("date"):
            out.append({"source_id": s["id"], "name": s["name"], "net": pay["net"], "gross": pay.get("gross"), "date": pay["date"], "text": re.sub(r"\s+", " ", s["text"] or "").lower()})
    return out


def _proofs(e, items, papers, others=()):
    """{item id: stub} where the net pay is exactly the deposit. Each stub speaks for one deposit."""
    out, left = {}, []
    for s in sorted(papers, key=lambda s: s["date"]):
        if any(o.lower() in s["text"] for o in others) and not (e.get("employer") and e["employer"].lower() in s["text"]):
            continue                                            # it names somebody else
        same = [i for i in items if i["id"] not in out and i["amount"] == s["net"] and -5 <= _off(i["date"], s["date"]) <= 14]
        paper = {k: v for k, v in s.items() if k != "text"} | {"agrees": True, "names": bool(e.get("employer")) and e["employer"].lower() in s["text"]}
        if same:
            out[min(same, key=lambda i: abs(_off(i["date"], s["date"])))["id"]] = paper
        else:
            left.append(paper | {"agrees": False})
    return out, left


def match(e, items, answers=None, papers=(), today=None, others=(), placed=None):
    """({due: {item, how, stub, days}}, [extras], [stubs without a deposit]).

    how: usual, stub (proven by one), yes (the user said so), unusual (another amount than usual).
    placed: {item id: the payday the user chose for it}, however far off.
    """
    from .expect import due_dates
    today, answers = today or date.today().isoformat(), answers or {}
    mine = [i for i in items if named(e, i) and i["date"] <= today]
    income = e["amount"] > 0
    proof, left = _proofs(e, mine, papers, others) if income and papers else ({}, [])
    pay = wages.learn(e, [i for i in mine if answers.get(i["id"]) in (None, "yes")], today, earlier=False) if income and e.get("learns") else None
    if pay and pay["steps"]:
        return _by_level(e, mine, answers, proof, left, placed or {}, pay, today)
    can = [i for i in mine if answers.get(i["id"]) == "yes" or (i["id"] not in answers and (i["id"] in proof or could(e, i)))]
    dues = due_dates(e, "0000", (date.fromisoformat(today) + timedelta(days=e["early"])).isoformat())
    sure = lambda i: answers.get(i["id"]) == "yes" or i["id"] in proof
    by_day = {}
    for i in can:
        by_day.setdefault(i["date"], []).append(i)
    pairs = []
    for due in dues:
        for n in range(-e["early"], e["late"] + 1):
            for i in by_day.get((date.fromisoformat(due) + timedelta(days=n)).isoformat(), []):
                pairs.append((not (sure(i) or _usual(e, i["amount"])), abs(n), abs(i["amount"] - e["amount"]), due, i["id"], n, i))
    slots, used, days = {}, set(), set(dues)
    for i in can:
        due = (placed or {}).get(i["id"])
        if answers.get(i["id"]) == "yes" and due in days and due not in slots:
            used.add(i["id"])
            slots[due] = {"item": i, "days": _off(i["date"], due), "stub": proof.get(i["id"]), "how": "yes"}
    for unusual, _, _, due, item_id, n, i in sorted(pairs, key=lambda p: p[:5]):
        if due in slots or item_id in used:
            continue
        used.add(item_id)
        slots[due] = {"item": i, "days": n, "stub": proof.get(item_id), "how": "yes" if answers.get(item_id) == "yes" else "stub" if item_id in proof else "unusual" if unusual else "usual"}
    for i in (i for i in can if answers.get(i["id"]) == "yes" and i["id"] not in used):      # the user's word reaches further than the usual days
        free = min((d for d in dues if d not in slots and abs(_off(i["date"], d)) <= 31), key=lambda d: abs(_off(i["date"], d)), default=None)
        if free:
            used.add(i["id"])
            slots[free] = {"item": i, "days": _off(i["date"], free), "stub": proof.get(i["id"]), "how": "yes"}
    for s in list(left):                                        # a stub for a payday whose deposit was another amount
        near = min((d for d in slots if not slots[d]["stub"] and abs(_off(d, s["date"])) <= 4), key=lambda d: abs(_off(d, s["date"])), default=None)
        if near:
            slots[near]["stub"] = s
            left.remove(s)
    start = (date.fromisoformat(e["first"]) - timedelta(days=e["early"])).isoformat()
    extras = [i for i in can if i["id"] not in used and i["id"] not in answers and start <= i["date"] <= ((e["until"] and (date.fromisoformat(e["until"]) + timedelta(days=e["late"])).isoformat()) or today)]
    return slots, extras, left


def _by_level(e, mine, answers, proof, left, placed, pay, today):
    """Like match, but each payday has its own usual amount: what its workdays brought at the pay of that time."""
    from .expect import due_dates
    dues, by_day, slots, used, pairs, near = due_dates(e, "0000", (date.fromisoformat(today) + timedelta(days=e["early"])).isoformat()), {}, {}, set(), [], set()
    want = {d: wages.expected(pay, d) for d in dues}
    sure = lambda i: answers.get(i["id"]) == "yes" or i["id"] in proof
    how = lambda i: "yes" if answers.get(i["id"]) == "yes" else "stub" if i["id"] in proof else None
    can = [i for i in mine if i["id"] not in answers or answers[i["id"]] == "yes"]
    for i in can:
        by_day.setdefault(i["date"], []).append(i)
        due = placed.get(i["id"])
        if answers.get(i["id"]) == "yes" and due in want and due not in slots:
            used.add(i["id"])
            slots[due] = {"item": i, "days": _off(i["date"], due), "stub": proof.get(i["id"]), "how": "yes"}
    for due in dues:
        amount, low, high = want[due]
        for n in range(-e["early"], e["late"] + 1):
            for i in by_day.get((date.fromisoformat(due) + timedelta(days=n)).isoformat(), []):
                if sure(i) or wages.REACH[0] * amount <= i["amount"] <= wages.REACH[1] * amount:
                    near.add(i["id"])
                    pairs.append((not sure(i) and not low <= i["amount"] <= high, abs(n) > 5, abs(i["amount"] - amount), abs(n), due, i["id"], n, i))
    for odd, _, _, _, due, item_id, n, i in sorted(pairs, key=lambda p: p[:6]):
        if due not in slots and item_id not in used:
            used.add(item_id)
            slots[due] = {"item": i, "days": n, "stub": proof.get(item_id), "how": how(i) or ("unusual" if odd else "usual")}
    for i in (i for i in can if answers.get(i["id"]) == "yes" and i["id"] not in used):
        free = min((d for d in dues if d not in slots and abs(_off(i["date"], d)) <= 31), key=lambda d: abs(_off(i["date"], d)), default=None)
        if free:
            used.add(i["id"])
            slots[free] = {"item": i, "days": _off(i["date"], free), "stub": proof.get(i["id"]), "how": "yes"}
    for s in list(left):
        close = min((d for d in slots if not slots[d]["stub"] and abs(_off(d, s["date"])) <= 4), key=lambda d: abs(_off(d, s["date"])), default=None)
        if close:
            slots[close]["stub"] = s
            left.remove(s)
    for due, x in slots.items():
        x["want"], x["low"], x["high"] = want[due]
        x["workdays"] = pay["span"][due][2] if due in pay["span"] else None
    return slots, [i for i in can if i["id"] in near and i["id"] not in used and i["id"] not in answers], left


def raises(conn, e, items, today=None):
    """The pay steps of a rule, and the paychecks from before it begins that look like the same pay."""
    answers = _answers(conn, e["rule_id"]) if e.get("rule_id") else {}
    mine = [i for i in items if named(e, i) and answers.get(i["id"]) in (None, "yes")]
    if e["amount"] <= 0:
        return None
    all_ = wages.learn(e, mine, today)
    before = [d for d in all_["checks"] if d < e["first"]]
    now_ = wages.learn(e, mine, today, earlier=False) if e.get("learns") else all_
    return {"steps": now_["steps"], "earlier": {"count": len(before), "first": min(before), "last": max(before), "steps": all_["steps"]} if len(before) >= 2 else None}


def _answers(conn, rule_id):
    return {a["item_id"]: a["said"] for a in rows(conn, "SELECT item_id, said FROM regular_answer WHERE regular_id=?", rule_id)}


def _placed(conn, rule_id):
    return {a["item_id"]: a["due"] for a in rows(conn, "SELECT item_id, due FROM regular_answer WHERE regular_id=? AND due IS NOT NULL", rule_id)}


def _others(conn, employer_id):
    return [p["name"] for p in rows(conn, "SELECT name FROM employer WHERE id IS NOT ?", employer_id)]


def run(conn, e, items=None, today=None, papers=None):
    from .expect import _items
    items = _items(conn) if items is None else items
    return match(e, items, _answers(conn, e["rule_id"]) if e.get("rule_id") else {}, stubs(conn) if papers is None else papers, today, _others(conn, e["employer_id"]), _placed(conn, e["rule_id"]) if e.get("rule_id") else None)


def found(conn):
    """{item id: {rule, category, settled, how}} for rules.recategorise. Extras aren't in it until the user says what they are."""
    out, every = {}, [e for e in load(conn) if e["enabled"]]
    if not every:
        return out
    from .expect import _items
    items, papers, known = _items(conn), stubs(conn), {c["name"] for c in rows(conn, "SELECT name FROM category")}
    for e in every:
        slots, _, _ = run(conn, e, items, papers=papers)
        for x in slots.values():
            if e["category"] in known:
                out.setdefault(x["item"]["id"], {"rule": e["rule_id"], "category": e["category"], "how": x["how"], "settled": x["how"] == "yes" or bool(e["decides"] and x["how"] != "unusual")})
        for i, said in _answers(conn, e["rule_id"]).items():
            category = BONUS if said == "bonus" and BONUS in known else e["category"]
            if (said in ("bonus", "correction") or (said == "yes" and i not in out)) and category in known:
                out[i] = {"rule": e["rule_id"], "category": category, "how": said, "settled": True}
    return out


def months(conn):
    """{item id: {month, due, rule}} for pay that counts for another month than the one it arrived in.

    A paycheck counts for the month most workdays of its pay period are in, or, when nothing is known about
    the period, for the month of its payday. The item's own date, and with it every balance, stays as it is.
    """
    every = [e for e in load(conn) if e["enabled"] and e["amount"] > 0]
    if not every:
        return {}
    from .expect import _items
    from .hours import periods
    items, papers, out = _items(conn), stubs(conn), {}
    plan = {p["regular_id"]: p for p in rows(conn, "SELECT * FROM pay_plan WHERE regular_id IS NOT NULL")}
    for e in every:
        slots = {due: x["item"] for due, x in run(conn, e, items, papers=papers)[0].items() if x["how"] != "unusual"}
        placed, by_id = _placed(conn, e["rule_id"]), {i["id"]: i for i in items}
        paid = [(i, due) for due, i in slots.items()] + [(by_id[i], placed[i]) for i, said in _answers(conn, e["rule_id"]).items() if said == "correction" and i in placed and i in by_id]
        if not paid:
            continue
        p, for_ = plan.get(e["rule_id"]), {}
        if p:
            dues = [due for _, due in paid]
            for_ = {x["payday"]: _most(x["first"], x["last"]) for x in periods(e, p["cutoffs"], p["lag"], min(dues), max(dues))}
        for i, due in paid:
            if (month := for_.get(due, due[:7])) != i["date"][:7]:
                out[i["id"]] = {"month": month, "due": due, "rule": e["name"]}
    return out


def _most(first, last):
    """The month with most of the workdays. The later one when it is a tie."""
    day, count = date.fromisoformat(first), {}
    while day.isoformat() <= last:
        count[day.isoformat()[:7]] = count.get(day.isoformat()[:7], 0) + (day.weekday() < 5)
        day += timedelta(days=1)
    return max(count, key=lambda m: (count[m], m))


def detail(conn, e, today=None, items=None, papers=None, fine=None):
    """What a rule, saved or not, finds: each day it was due, what came, and what is over."""
    from .expect import _items, due_dates
    today = today or date.today().isoformat()
    items = _items(conn) if items is None else items
    from .trust import accepted
    fine = accepted(conn) if fine is None else fine
    _slim = lambda i: {k: i[k] for k in ("id", "date", "amount", "merchant", "currency", "category", "status")} | {"true": i["id"] in fine or i["status"] == "confirmed"}
    slots, extras, left = run(conn, e, items, today, papers)
    newest = max((i["date"] for i in items if not e["account_id"] or i["account_id"] == e["account_id"]), default="")
    dues = []
    for due in due_dates(e, "0000", today):
        x = slots.get(due)
        waiting = (date.fromisoformat(due) + timedelta(days=e["late"])).isoformat() >= min(today, newest or today)
        dues.append({"due": due, "how": x["how"] if x else "waiting" if waiting else "missing", "days": x["days"] if x else None, "item": _slim(x["item"]) if x else None, "stub": x["stub"] if x else None, **({k: x[k] for k in ("want", "low", "high", "workdays")} if x and "want" in x else {})})
    said = _answers(conn, e["rule_id"]) if e.get("rule_id") else {}
    placed = {x["item"]["id"] for x in slots.values()}
    where = _placed(conn, e["rule_id"]) if e.get("rule_id") else {}
    asked = {i["id"] for i in extras}
    start = (date.fromisoformat(e["first"]) - timedelta(days=e["early"])).isoformat()
    others = [_slim(i) for i in items if e["amount"] > 0 and i["id"] not in said and i["id"] not in placed and i["id"] not in asked and named(e, i) and start <= i["date"] <= min(today, e["until"] or today)]
    more = [_slim(i) | {"said": said[i["id"]], "due": where.get(i["id"])} for i in items if said.get(i["id"]) in ("yes", "bonus", "correction") and i["id"] not in placed]
    return {"dues": dues[::-1], "extras": [_slim(i) for i in extras][::-1], "more": more[::-1], "others": others[::-1], "stubs": left, "pay": raises(conn, e, items, today),
            "count": {"due": len(dues), "came": len(slots), "proven": sum(bool(x["stub"] and x["stub"]["agrees"]) for x in slots.values()), "missing": sum(d["how"] == "missing" for d in dues), "ask": sum(x["how"] == "unusual" for x in slots.values()) + len(extras)}}


def says(e):
    from .expect import EVERY
    money = lambda c: f"${abs(c) / 100:,.0f}" if e["currency"] == "USD" and c % 100 == 0 else f"{abs(c) / 100:,.2f}"
    spell = lambda n: "the last day" if n >= 31 else f"the {n}{'th' if 10 < n < 14 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"
    days = f", on {' and '.join(spell(int(n)) for n in e['days'].split(','))}" if e["every"] == "twice" and e["days"] else ""
    shift = {"before": ", or the workday before a weekend", "after": ", or the workday after a weekend"}.get(e["shift"], "")
    span = f", usually {money(min(abs(e['low']), abs(e['high'])))} to {money(max(abs(e['low']), abs(e['high'])))}" if e["low"] is not None else f", about {money(e['amount'])}"
    return f"{' or '.join(f'“{w}”' for w in words_of(e['words']))} {EVERY[e['every']][0]}{days}{shift}{span}"


def overview(conn, today=None):
    from .expect import _items, due_dates
    today = today or date.today().isoformat()
    items, papers, out, people = _items(conn), stubs(conn), [], {p["id"]: {**p, "rules": [], "years": {}} for p in rows(conn, "SELECT id, name FROM employer ORDER BY name")}
    from .trust import accepted
    fine = accepted(conn)
    for e in load(conn):
        d = detail(conn, e, today, items, papers, fine)
        after = (date.fromisoformat(today) + timedelta(days=1)).isoformat()
        out.append({**e, "says": says(e), "count": d["count"], "next": next(iter(due_dates(e, after, (date.fromisoformat(today) + timedelta(days=370)).isoformat())), None), "last": next((x["item"] for x in d["dues"] if x["item"]), None)})
        if e["employer_id"] in people:
            p = people[e["employer_id"]]
            p["rules"].append(e["name"])
            for i, kind, proven, on in [(x["item"], "pay", bool(x["stub"] and x["stub"]["agrees"]), x["due"]) for x in d["dues"] if x["item"]] + [(i, i["said"], False, i["due"] or i["date"]) for i in d["more"]]:
                y = p["years"].setdefault(on[:4], {"year": on[:4], "pay": 0, "total": 0, "bonus": 0, "correction": 0, "proven": 0})
                y["total"] += i["amount"]
                y["proven"] += proven
                y["pay" if kind == "yes" else kind] += 1 if kind in ("pay", "yes") else i["amount"]
    return {"rules": out, "proposals": propose(conn, today, items), "employers": [{**p, "years": sorted(p["years"].values(), key=lambda y: y["year"], reverse=True)} for p in people.values() if p["rules"]]}


def about(conn, item_id):
    """What an item's own page says about it, and the paydays it could be for."""
    if not one(conn, "SELECT 1 x FROM regular"):
        return None
    from .expect import _items
    items, offer = _items(conn), None
    item = next((i for i in items if i["id"] == item_id), None)
    for e in load(conn) if item else ():
        if not named(e, item):
            continue
        d, moved = detail(conn, e, items=items, fine={}), months(conn).get(item_id)
        base = {"rule_id": e["rule_id"], "rule": e["name"], "employer": e["employer"], "income": e["amount"] > 0, "month": moved and moved["month"],
                "paydays": [{"due": x["due"], "taken": x["item"]["date"] if x["item"] and x["item"]["id"] != item_id else None} for x in d["dues"] if -40 <= _off(item["date"], x["due"]) <= 370]}
        for x in d["dues"]:
            if x["item"] and x["item"]["id"] == item_id:
                return base | {"due": x["due"], "how": x["how"], "stub": x["stub"]}
        for i in d["more"]:
            if i["id"] == item_id:
                return base | {"due": i["due"], "how": i["said"], "stub": None}
        if any(i["id"] == item_id for i in d["extras"]):
            return base | {"due": None, "how": "extra", "stub": None}
        offer = offer or base | {"due": None, "how": "no" if _answers(conn, e["rule_id"]).get(item_id) == "no" else "none", "stub": None}
    return offer


def answer(conn, d, rule_id, item_ids, said, due=None):
    """due: the payday it was for, for a regular one or a correction. None: worked out from the dates."""
    if due:
        from .expect import due_dates
        e = load(conn, rule_id)[0]
        if said not in ("yes", "correction") or len(set(item_ids)) != 1:
            raise Conflict("A payday can be chosen for one regular payment or one correction at a time.")
        if due not in due_dates(e, due, due):
            raise Conflict("Nothing was due on that day.")
        if said == "yes" and one(conn, "SELECT 1 x FROM regular_answer WHERE regular_id=? AND due=? AND said='yes' AND item_id!=?", rule_id, due, item_ids[0]):
            raise Conflict("You already said another one was for that payday.")
    for i in dict.fromkeys(item_ids):
        old = one(conn, "SELECT id FROM regular_answer WHERE regular_id=? AND item_id=?", rule_id, i)
        if old and said is None:
            d.touch("regular_answer", old["id"])
            conn.execute("DELETE FROM regular_answer WHERE id=?", (old["id"],))
        elif old:
            d.update("regular_answer", old["id"], said=said, due=due)
        elif said:
            d.insert("regular_answer", regular_id=rule_id, item_id=i, said=said, due=due)


def drop(conn, d, expectation_id):
    """Takes the rule beside an expectation away, with its answers. The expectation itself is the caller's."""
    for r in rows(conn, "SELECT id FROM regular WHERE expectation_id=?", expectation_id):
        for p in rows(conn, "SELECT id FROM pay_plan WHERE regular_id=?", r["id"]):
            d.update("pay_plan", p["id"], regular_id=None)
        d.touch("regular", r["id"])
        for a in rows(conn, "SELECT id FROM regular_answer WHERE regular_id=?", r["id"]):
            d.touch("regular_answer", a["id"])
        conn.execute("DELETE FROM regular_answer WHERE regular_id=?", (r["id"],))
        conn.execute("DELETE FROM regular WHERE id=?", (r["id"],))


def employer(conn, d, name, before=None):
    """The one with that name, or a new one. A name only one rule uses is corrected in place."""
    from .db import now
    if not (name := (name or "").strip()):
        return None
    if known := one(conn, "SELECT id, name FROM employer WHERE name=? COLLATE NOCASE", name):
        if known["name"] != name:
            d.update("employer", known["id"], name=name)
        return known["id"]
    if before and one(conn, "SELECT COUNT(*) n FROM regular WHERE employer_id=?", before)["n"] == 1:
        d.update("employer", before, name=name)
        return before
    return d.insert("employer", name=name, created_at=now())


# Proposing

def _round(cents, up):
    step = 10000 if abs(cents) >= 100000 else 1000
    return -(-cents // step) * step if up else cents // step * step


def propose(conn, today=None, items=None):
    """Pay that comes twice a month and has no rule yet, with everything about it worked out. The user decides."""
    from .categories import kinds
    from .correlate import merchant_key
    from .expect import _items, due_dates, fits, load as expected
    today = today or date.today().isoformat()
    items = _items(conn) if items is None else items
    if not items:
        return []
    newest = min(max(i["date"] for i in items), today)
    since = (date.fromisoformat(newest) - timedelta(days=365)).isoformat()
    groups, mine, out = {}, expected(conn), []
    mine += [e for e in load(conn) if not e["enabled"]]
    no = {r["key"] for r in rows(conn, "SELECT key FROM dismissal WHERE key LIKE 'regular:%'")}
    table = kinds(conn)
    paired = {r["i"] for r in rows(conn, "SELECT a_id i FROM question WHERE kind='transfer' AND status IN ('open','yes') UNION SELECT b_id FROM question WHERE kind='transfer' AND status IN ('open','yes')")}
    own = lambda i: i["id"] in paired or table.get(i["category"]) == "transfer"        # money moved between the user's accounts isn't pay
    for i in items:
        if i["amount"] > 0 and not own(i):
            groups.setdefault((merchant_key(i["merchant"]), i["account_id"], i["currency"]), []).append(i)
    for (key, account_id, currency), some in groups.items():
        lately = [i for i in some if since <= i["date"] <= newest]
        if len(lately) < 16 or f"regular:{key}" in no or any(named(e, lately[-1]) if e.get("words") else fits(e, lately[-1]) for e in mine):
            continue
        mid = int(median(i["amount"] for i in lately))
        base = {"name": "Paycheck", "words": key, "every": "twice", "currency": currency, "account_id": account_id, "amount": mid, "low": int(mid * .75), "high": int(mid * 1.25), "until": None, "early": 4, "late": 10, "first": since, "employer_id": None, "employer": None}
        fit = [i for i in lately if _usual(base, i["amount"])]
        days = {i["date"] for i in fit}
        best = None
        for a in range(1, 16):
            for shift in ("before", "after", None):
                e = base | {"days": f"{a},{31 if a == 15 else a + 15}", "shift": shift}
                dues = due_dates(e, since, newest)
                hits = sum(any((date.fromisoformat(d) + timedelta(days=n)).isoformat() in days for n in range(-NEAR, NEAR + 1)) + ((d in days) * .5) for d in dues)
                if dues and (not best or hits / len(dues) > best[0]):
                    best = hits / len(dues), e, len(dues)
        slots, _, _ = match(best[1], lately, today=newest)
        if best[0] < .8 or len(slots) < .85 * best[2]:
            continue
        came = sorted(x["item"]["amount"] for x in slots.values())
        e = best[1] | {"amount": int(median(came)), "low": _round(came[len(came) // 10], False), "high": _round(came[-1 - len(came) // 10], True)}
        # Back to where this pay began: until two paydays in a row are missing or it was clearly less.
        far = match(e | {"first": some[0]["date"]}, some, today=newest)[0]
        first, missed = since, 0
        for due in reversed(due_dates(e | {"first": some[0]["date"]}, "0000", newest)):
            if due in far and far[due]["item"]["amount"] >= e["low"] * .85:
                first, missed = due, 0
            else:
                missed += 1
                if missed > 1:
                    break
        e["first"] = first
        named_so = {}
        for i in some:                                          # the category the user gave these before
            if (i["category"] or "Uncategorised") != "Uncategorised":
                named_so[i["category"]] = named_so.get(i["category"], 0) + 1
        account = one(conn, "SELECT name FROM account WHERE id=?", account_id) if account_id else None
        e |= {"category": max(named_so, key=named_so.get) if named_so else "Pay", "decides": 0, "enabled": 1, "learns": 1, "account": account and account["name"], "key": f"regular:{key}"}
        slots, extras, _ = match(e, some, today=newest)
        out.append(e | {"says": says(e), "count": {"due": len(due_dates(e, "0000", newest)), "came": len(slots), "ask": sum(x["how"] == "unusual" for x in slots.values()) + len(extras)}})
    return out
