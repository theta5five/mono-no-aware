"""Accounts that belong together: one that went on somewhere else, and several that are really one thing.

A loan refinanced or a retirement account moved to another firm is a chain: each account names the one that took its place.
Student loans or a ladder of certificates are a family, by the name the user gives it or by how their own names start.
The app only suggests a chain; the user links it.
"""
import re
from collections import defaultdict
from datetime import date

from .continuity import LIVE
from .db import Conflict, one, rows

SAME = {"car": "auto", "vehicle": "auto", "home": "mortgage", "cds": "cd", "certificates": "cd", "certificate": "cd"}
PURPOSE = {"roth", "simple", "sep", "traditional", "rollover", "401k", "403b", "hsa", "529", "brokerage", "auto", "student", "mortgage", "boat", "personal"}
apart = lambda a, b: (date.fromisoformat(b) - date.fromisoformat(a)).days


def words(name):
    return [SAME.get(w, w) for w in re.findall(r"[a-z0-9]+", name.lower().replace("(", " "))]


def spans(conn):
    """{account_id: (first day, last day)} on which anything is known of it."""
    out = {}
    for sql in (f"SELECT i.account_id a, MIN(i.date) x, MAX(i.date) y FROM item i WHERE {LIVE} AND i.account_id IS NOT NULL GROUP BY 1",
                "SELECT COALESCE(n.account_id, CASE WHEN t.section IS NULL THEN s.account_id END) a, MIN(t.day) x, MAX(t.day) y FROM trade t JOIN source s ON s.id=t.source_id LEFT JOIN section n ON n.source_id=t.source_id AND n.key=t.section GROUP BY 1",
                "SELECT account_id a, MIN(as_of) x, MAX(as_of) y FROM balance WHERE status!='rejected' AND account_id IS NOT NULL GROUP BY 1"):
        for r in rows(conn, sql):
            if r["a"] and r["x"]:
                had = out.get(r["a"], (r["x"], r["y"]))
                out[r["a"]] = (min(had[0], r["x"]), max(had[1], r["y"]))
    return out


def _named(accounts):
    """{account_id: family}: what the user said, else the start that several names of one type share: “Student loan”, “CD”."""
    out, starts = {}, defaultdict(list)
    for a in accounts:
        if a["family"] is not None:
            out[a["id"]] = a["family"].strip() or None
            continue
        w = words(a["name"])
        if w and w[0] == "cd":
            starts[a["type"], "cd"].append((a["id"], "Certificates of deposit"))
        elif len(w) > 1 and w[0] in PURPOSE and w[1] in ("loan", "ira"):
            starts[a["type"], w[0], w[1]].append((a["id"], " ".join(re.findall(r"[A-Za-z0-9]+", a["name"])[:2])))
    for some in starts.values():
        if len(some) > 1:
            out |= {i: some[0][1] for i, _ in some}
    return out


def about(conn):
    """{account_id: {moved_to, family, family_set, set, first, last}}. Accounts with the same `set` stand together."""
    accounts, seen = rows(conn, "SELECT id, name, type, family, moved_to FROM account WHERE archived=0 ORDER BY id"), spans(conn)
    by, family = {a["id"]: a for a in accounts}, _named(accounts)
    head = {a["id"]: a["id"] for a in accounts}

    def top(i):
        while head[i] != i:
            i = head[i]
        return i
    for a in accounts:
        if a["moved_to"] in by:
            head[top(a["id"])] = top(a["moved_to"])
    first = {}
    for i, name in family.items():
        if name:
            head[top(i)] = top(first.setdefault(name.lower(), i))
    return {i: {"moved_to": a["moved_to"] if a["moved_to"] in by else None, "family": family.get(i), "family_set": a["family"], "set": top(i), "first": seen.get(i, (None,))[0], "last": seen.get(i, (None, None))[1]} for i, a in by.items()}


def sets(conn):
    """[{name, ids}] for accounts that stand together, two or more."""
    out, names = defaultdict(list), {a["id"]: a["name"] for a in rows(conn, "SELECT id, name FROM account")}
    every = about(conn)
    for i, a in every.items():
        out[a["set"]].append(i)
    return [{"name": next((every[i]["family"] for i in ids if every[i]["family"]), None) or names[next((i for i in ids if not every[i]["moved_to"]), ids[0])], "ids": ids, "set": k} for k, ids in out.items() if len(ids) > 1]


def link(conn, d, account_id, to, on=None):
    """Say that an account went on in another one. A closed day already set stays."""
    seen, at = {account_id}, to
    while at:
        if at in seen:
            raise Conflict("These accounts would then each follow the other. Remove the other link first.")
        seen.add(at)
        at = one(conn, "SELECT moved_to m FROM account WHERE id=?", at)["m"]
    shut = one(conn, "SELECT closed_on c FROM account WHERE id=?", account_id)["c"]
    d.update("account", account_id, moved_to=to, **({"closed_on": on} if to and on and not shut else {}))


def moves(conn, today=None):
    """Accounts that ended just as another of the same kind and purpose began: [{account_id, to, on, why, key}]."""
    today, out = today or date.today().isoformat(), []
    quiet, seen = {r["key"] for r in rows(conn, "SELECT key FROM dismissal WHERE key LIKE 'moved:%'")}, spans(conn)
    accounts = [a for a in rows(conn, "SELECT * FROM account WHERE archived=0 AND type IN ('loan','investment','savings','checking') ORDER BY id") if a["id"] in seen]
    for a in accounts:
        first, last = seen[a["id"]]
        ended = min(a["closed_on"] or last, last)
        mine = PURPOSE & set(words(a["name"]))
        if a["moved_to"] or not mine or apart(ended, today) < 60:
            continue
        found = [b for b in accounts if b["id"] != a["id"] and b["type"] == a["type"] and b["currency"] == a["currency"] and b["moved_to"] != a["id"] and mine & set(words(b["name"]))
                 and -45 <= apart(ended, seen[b["id"]][0]) <= 200 and seen[b["id"]][1] > last]
        if len(found) != 1 or (key := f"moved:{a['id']}:{found[0]['id']}") in quiet:
            continue
        b = found[0]
        out.append({"account_id": a["id"], "name": a["name"], "to": b["id"], "to_name": b["name"], "on": a["closed_on"] or last, "key": key,
                    "why": [f"nothing happened in {a['name']} after {last}", f"{b['name']} began on {seen[b['id']][0]}"]})
    return out
