"""Transfers whose other side isn't here, and why: a statement to add, an account the app doesn't know, or nothing that fits.

Money moved between the user's own accounts leaves one and arrives in another, so each transfer should be seen twice. transfers.py
pairs what is the same amount on both sides. Here the rest is looked at again: a payment divided over several loans, money that went
into an investment account, where it is a trade and not an item, the opening of a loan and the older loan it paid off, and then what is still alone. Nothing here is stored.
"""
import re
from collections import Counter, defaultdict
from datetime import date, timedelta
from itertools import combinations

from .categories import kinds
from .correlate import days_apart, general, merchant_key
from .coverage import stretches
from .db import Conflict, one, rows
from .ingest.mint import LENT
from .review import answer_one
from .transfers import BY_NAME

MOVES = {"Transfer", "Between my accounts", "Credit card payment"}        # other transfers, such as cash or money lent, have one side only
INTO = {"Retirement contribution", "Brokerage contribution", "Extra investing on dips"}
DAYS = 5                                        # how far apart the two sides may be
NEAR = 20                                       # the same amount this many days away is shown as a possible other side
REPLACED = 30                                   # days a new loan can take to pay off the one it took the place of
NUMBER = re.compile(r"(?:\b(?:to|from|fr|acct|account|ending(?: in)?)\b[ #:]*|x{2,})(\d{4,})\b", re.I)
COMMON = {"bank", "credit", "union", "card", "services", "financial", "one", "the", "and", "federal", "national", "first", "american", "company",
          "account", "deposit", "rewards", "checking", "savings", "loan", "cash", "brokerage", "simple", "joint", "before", "with", "high", "yield", "usd", "usdc"}


def _words(name):
    return {w for w in re.findall(r"[a-z]{3,}", (name or "").lower()) if w not in COMMON}


def _shift(day, n):
    return (date.fromisoformat(day) + timedelta(days=n)).isoformat()


def _trades(conn):
    """{(account, 1 for money in or -1 for out): {day: amounts}} of investment accounts. Several rows of one day also count together."""
    by_source, out = defaultdict(list), defaultdict(lambda: defaultdict(set))
    for t in rows(conn, "SELECT t.source_id, t.day, t.means, t.amount, COALESCE(n.account_id, s.account_id) account_id FROM trade t JOIN source s ON s.id=t.source_id LEFT JOIN section n ON n.source_id=t.source_id AND n.key=t.section "
                        "WHERE t.means IN ('deposit','withdrawal') AND t.amount!=0"):
        by_source[t["source_id"], t["account_id"], 1 if t["means"] == "deposit" else -1, t["day"]].append(abs(t["amount"]))
    for (_, account, way, day), amounts in by_source.items():
        out[account, way][day] |= {*amounts, sum(amounts)}
    return out


def _divided(outs, arrivals, institution):
    """{item that left: the items it was divided into}: arrivals of one day at one institution that add up to it. All of them, or up to six."""
    days, found, used = defaultdict(list), {}, set()
    for i in arrivals:
        days[i["date"], institution.get(i["account_id"]) or f"account {i['account_id']}"].append(i)
    places = defaultdict(list)
    for (day, place), mine in days.items():
        places[day].append(mine)
    for out in outs:
        for k in sorted(range(-DAYS, DAYS + 1), key=abs):
            for mine in places.get(_shift(out["date"], k), ()):
                free = [i for i in mine if i["id"] not in used and i["amount"] < -out["amount"]][:10]
                fit = next((c for n in (len(free), 2, 3, 4, 5, 6) if n > 1 for c in combinations(free, n) if sum(i["amount"] for i in c) == -out["amount"] and any(i["type"] == "loan" for i in c)), None)
                if fit:
                    found[out["id"]] = fit
                    used |= {i["id"] for i in fit}
                    break
            if out["id"] in found:
                break
    return found


def _opened(alone, accounts):
    """Rows by which a loan began, which have no other side: the lender pays the seller. And what a new loan paid on the one it took the place of."""
    began = {i["id"]: i for i in alone if i["type"] == "loan" and i["amount"] < 0 and LENT.search(i["merchant"])}
    out = set(began)
    for new in began.values():
        before = [i for i in alone if i["amount"] > 0 and i["type"] == "loan" and accounts[i["account_id"]]["moved_to"] == new["account_id"] and i["currency"] == new["currency"]
                  and -DAYS <= days_apart(new["date"], i["date"]) <= REPLACED and -new["amount"] / 2 <= i["amount"] <= -new["amount"]]
        if before:
            out.add(max(before, key=lambda i: i["amount"])["id"])
    return out


def find(conn):
    """{both: how many have both sides, divided, invested, opened, groups: [those that have one, by what is missing]}"""
    table, accounts = kinds(conn), {a["id"]: a for a in rows(conn, "SELECT a.id, a.name, a.type, a.last4, a.closed_on, a.moved_to, a.institution_id, n.name institution FROM account a LEFT JOIN institution n ON n.id=a.institution_id WHERE a.archived=0")}
    every = [i | {"type": accounts[i["account_id"]]["type"], "account": accounts[i["account_id"]]["name"]} for i in
             rows(conn, "SELECT id, date, merchant, amount, currency, category, account_id, pair_id FROM item WHERE status IN ('confirmed','unconfirmed') AND held_for IS NULL AND amount!=0 AND account_id IS NOT NULL ORDER BY date, id") if i["account_id"] in accounts]
    by_id, other = {i["id"]: i for i in every}, {}
    for q in rows(conn, "SELECT a_id, b_id FROM question WHERE kind='transfer' AND status IN ('open','yes')"):
        other[q["a_id"]], other[q["b_id"]] = q["b_id"], q["a_id"]
    other |= {i["id"]: i["pair_id"] for i in every if i["pair_id"]}
    moves = [i for i in every if i["type"] != "investment" and (i["category"] in MOVES or table.get(i["category"]) in ("debt", "saving"))]
    alone = [i for i in moves if i["id"] not in other]

    trades, invested = _trades(conn), set()
    for i in alone:
        way = 1 if i["amount"] < 0 else -1
        if any(w == way and any(abs(i["amount"]) in days.get(_shift(i["date"], k), ()) for k in range(-DAYS, DAYS + 1)) for (_, w), days in trades.items()):
            invested.add(i["id"])
    alone = [i for i in alone if i["id"] not in invested]
    opened = _opened(alone, accounts)
    alone = [i for i in alone if i["id"] not in opened]
    divided = _divided([i for i in alone if i["amount"] < 0], [i for i in alone if i["amount"] > 0], {k: a["institution_id"] for k, a in accounts.items()})
    parts = {i["id"] for fit in divided.values() for i in fit}
    alone = [i for i in alone if i["id"] not in divided and i["id"] not in parts]

    usual, payer = defaultdict(Counter), defaultdict(Counter)          # where money of this name went before, and who pays this account
    for i in every:
        if (o := by_id.get(other.get(i["id"]))) and o["account_id"] != i["account_id"]:
            usual[i["account_id"], merchant_key(i["merchant"]), i["amount"] > 0][o["account_id"]] += 1
            if i["amount"] > 0 and i["type"] in ("credit", "loan"):
                payer[i["account_id"]][o["account_id"]] += 1
    spans = {a: stretches(conn, a) for a in accounts}

    def places(i):
        """(accounts the other side could be in, the number of an account that isn't here)"""
        if (m := NUMBER.search(i["merchant"])) and i["category"] in MOVES:
            tail = m[1][-4:]
            return [a for a in accounts if accounts[a]["last4"] == tail and a != i["account_id"]], tail
        key, leaving = merchant_key(i["merchant"]), i["amount"] < 0
        kind = {"credit"} if leaving and i["category"] == "Credit card payment" else {"loan"} if leaving and table.get(i["category"]) == "debt" else {"investment"} if leaving and i["category"] in INTO else {"investment", "savings"} if leaving and table.get(i["category"]) == "saving" else set()
        fits = lambda a: a != i["account_id"] and (not kind or accounts[a]["type"] in kind) and (leaving or accounts[a]["type"] not in ("credit", "loan"))
        if not general(key) and (known := [a for a, _ in usual[i["account_id"], key, not leaving].most_common() if a in accounts and fits(a)]):
            beside = [a for a in accounts if a not in known and accounts[a]["type"] == "loan" and accounts[a]["institution_id"] and any(accounts[k]["type"] == "loan" and accounts[k]["institution_id"] == accounts[a]["institution_id"] for k in known)]
            return known + beside, None                             # one payment can go to several loans of one lender
        said = _words(i["merchant"])
        for said_by in ("institution", "name"):
            if named := [a for a in accounts if fits(a) and said & _words(accounts[a][said_by])]:
                return named, None
        if kind == {"loan"}:
            words = next((w for name, w in BY_NAME if name == i["category"]), None)
            return [a for a in accounts if fits(a) and words and re.search(rf"\b({words})\b", accounts[a]["name"], re.I)], None
        if not leaving and payer[i["account_id"]]:
            return [payer[i["account_id"]].most_common(1)[0][0]], None
        return [], None

    def here(a, i):
        days = range(DAYS) if i["amount"] < 0 else range(-DAYS + 1, 1)
        return all(any(x <= _shift(i["date"], k) <= y for x, y in spans[a]) for k in days)

    free, near, taken = defaultdict(list), {}, set()
    for j in every:
        if j["id"] not in other and j["id"] not in invested and j["id"] not in opened and j["id"] not in parts and j["id"] not in divided:
            free[j["amount"], j["currency"]].append(j)
    no = {frozenset((q["a_id"], q["b_id"])) for q in rows(conn, "SELECT a_id, b_id FROM question WHERE kind='transfer' AND status='no'")}
    groups = {}
    for i in alone:
        if i["id"] in taken:
            continue
        mine, number = places(i)
        fit = [j for j in free[-i["amount"], i["currency"]] if j["id"] not in taken and j["account_id"] != i["account_id"] and abs(days_apart(i["date"], j["date"])) <= NEAR and frozenset((i["id"], j["id"])) not in no
               and (not number or not mine or j["account_id"] in mine) and (j["category"] in MOVES or table.get(j["category"]) in ("debt", "saving") or j["category"] == "Uncategorised")]
        if fit:
            j = min(fit, key=lambda j: (mine and j["account_id"] not in mine, abs(days_apart(i["date"], j["date"]))))
            taken |= {i["id"], j["id"]}
            near[i["id"]] = j
            a, b = (i, j) if i["amount"] < 0 else (j, i)
            k = ("near", a["id"], b["id"])
        else:
            open_ = [a for a in mine if not accounts[a]["closed_on"] or accounts[a]["closed_on"] >= _shift(i["date"], -DAYS)] or mine
            k = ("unmatched", i["account_id"], tuple(a for a in open_ if here(a, i)), i["amount"] > 0) if any(here(a, i) for a in open_) else ("paper", tuple(sorted(open_))) if open_ else ("number", number, accounts[i["account_id"]]["institution_id"]) if number else ("unknown", i["account_id"], merchant_key(i["merchant"]), i["amount"] > 0)
        groups.setdefault(k, []).append(i)

    slim = lambda i: {k: i[k] for k in ("id", "date", "merchant", "amount", "currency", "category", "account")}
    names = lambda ids: " or ".join(accounts[a]["name"] for a in ids)
    out = []
    for k, mine in groups.items():
        state, first, last = k[0], mine[0]["date"], mine[-1]["date"]
        g = {"state": state, "count": len(mine), "first": first, "last": last, "items": [slim(i) for i in reversed(mine)], "account_ids": [], "months": [],
             "out": -sum(i["amount"] for i in mine if i["amount"] < 0), "in": sum(i["amount"] for i in mine if i["amount"] > 0), "currency": mine[0]["currency"]}
        if state == "near":
            i, j = mine[0], near[mine[0]["id"]]
            a, b = (i, j) if i["amount"] < 0 else (j, i)
            n = abs(days_apart(a["date"], b["date"]))
            g |= {"name": f"{a['account']} → {b['account']}", "why": f"The same amount, {n} day{'s' if n != 1 else ''} apart. " + ("No rule pairs sides this far apart" if n > DAYS else "Neither name says it is a transfer, or no rule covers it"), "items": [slim(a), slim(b)]}
        elif state == "unmatched":
            g |= {"name": f"{names(k[2])} → {mine[0]['account']}" if k[3] else f"{mine[0]['account']} → {names(k[2])}", "account_ids": list(k[2]),
                  "why": f"The records of {names(k[2])} are here for these days, but hold no such amount within {DAYS} days"}
        elif state == "paper":
            g |= {"name": names(k[1]), "account_ids": list(k[1]), "months": sorted({i["date"][:7] for i in mine}), "why": "No statement or export of it covers these days yet"}
        elif state == "number":
            bank = accounts[mine[0]["account_id"]]["institution"]
            g |= {"name": f"Account ending in {k[1]}" + (f", likely at {bank}" if bank else ""), "months": sorted({i["date"][:7] for i in mine}), "why": "It isn’t one of your accounts here. Its number is printed in the transfer"}
        else:
            g |= {"name": mine[-1]["merchant"], "why": f"{'Came into' if k[3] else 'Left'} {mine[0]['account']}. The name doesn’t say which account is the other side, and none here fits"}
        g["key"] = "lone:" + ":".join(str(x) for x in (*k[:3], *k[3:])) + f":{mine[-1]['id']}"
        out.append(g)
    order = {"near": 0, "unmatched": 1, "paper": 2, "number": 3, "unknown": 4}
    out.sort(key=lambda g: g["last"], reverse=True)
    out.sort(key=lambda g: order[g["state"]])
    return {"total": len(moves), "both": len(moves) - len(alone), "divided": len(divided), "invested": len(invested), "opened": len(opened), "groups": out}


def overview(conn, today=None):
    today = today or date.today().isoformat()
    found, off = find(conn), {r["key"]: r["until"] for r in rows(conn, "SELECT key, until FROM snooze")}
    quiet = lambda g: g["key"] in off and (off[g["key"]] is None or off[g["key"]] > today)
    return found | {"groups": [g for g in found["groups"] if not quiet(g)], "quiet": [g for g in found["groups"] if quiet(g)]}


def join(conn, d, a_id, b_id):
    """The user says these two are the sides of one transfer, whatever the rules say."""
    a, b = (one(conn, "SELECT id, amount, currency, account_id, pair_id, status FROM item WHERE id=?", i) for i in (a_id, b_id))
    if not a or not b or any(i["status"] not in ("confirmed", "unconfirmed") or i["pair_id"] for i in (a, b)):
        raise Conflict("One of these is already part of a transfer, or is gone. Load the page again.")
    if a["amount"] != -b["amount"] or a["currency"] != b["currency"] or a["account_id"] == b["account_id"]:
        raise Conflict("The two sides of a transfer have the same amount and are in different accounts.")
    a, b = (a, b) if a["amount"] < 0 else (b, a)
    if one(conn, "SELECT id FROM question WHERE kind='transfer' AND status='open' AND (a_id IN (?,?) OR b_id IN (?,?))", a["id"], b["id"], a["id"], b["id"]):
        raise Conflict("One of these waits for an answer about another transfer. Answer that first.")
    old = one(conn, "SELECT id FROM question WHERE kind='transfer' AND a_id=? AND b_id=?", a["id"], b["id"])
    if old:
        d.update("question", old["id"], status="open")
    else:
        d.insert("question", kind="transfer", a_id=a["id"], b_id=b["id"], reason="You said these are the two sides of one transfer")
        old = one(conn, "SELECT id FROM question WHERE kind='transfer' AND a_id=? AND b_id=?", a["id"], b["id"])
    answer_one(conn, d, old["id"], True)
