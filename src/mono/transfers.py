"""Money moved between the user's own accounts: the rules that find it, and where it went.

A rule looks for the same amount leaving one account and arriving in another. What it finds is a
question for the user, unless the rule was told to settle them. Nothing about the amounts changes.
"""
import re

from .categories import kinds
from .correlate import days_apart
from .db import Conflict, one, rows
from .db import insert as plain_insert, update as plain_update

TYPES = {"checking": "checking", "savings": "savings", "cash": "cash", "credit": "credit card", "loan": "loan", "investment": "investment"}


def load(conn):
    return rows(conn, "SELECT * FROM transfer_rule ORDER BY position, id")


def words_of(text):
    return [w for w in (re.sub(r"\s+", " ", x).strip().lower() for x in text.split(",")) if w]


GENERAL = "Debt payments"
BY_NAME = (("Mortgage", r"mortgage|home|house|heloc"), ("Car loan", r"auto|car|vehicle|truck|motorcycle"), ("Student loan", r"student|education"), ("Personal loan", r"personal|signature"))


def side(table, category, account, arriving):
    """The category one side gets. A loan payment is a payment where the money leaves, and only money moved where it arrives.

    The general "Debt payments" becomes the one that fits the loan's name.
    """
    if table.get(category) != "debt":
        return category
    if arriving:
        return "Between my accounts"
    if category == GENERAL:
        return next((name for name, words in BY_NAME if table.get(name) == "debt" and re.search(rf"\b({words})\b", account or "", re.I)), category)
    return category


def says(rule):
    """The rule in words."""
    place = lambda t: f"a {TYPES[t]} account" if t in ("checking", "savings", "investment") else f"a {TYPES[t]}" if t in ("credit", "loan") else "cash" if t else "any of my accounts"
    words = words_of(rule["words"])
    return f"The same amount leaves {place(rule['from_type'])} and arrives in {'another' if not rule['to_type'] else place(rule['to_type'])} within {rule['days']} day{'s' if rule['days'] != 1 else ''}" + (
        f", and one of the two names has {', '.join(f'“{w}”' for w in words[:-1])}{' or ' if len(words) > 1 else ''}“{words[-1]}”" if words else "")


def find(conn, d=None, again=False):
    """Ask about every pair a rule finds. `again`: look at the ones still open once more, after the rules changed."""
    insert = d.insert if d else lambda t, **v: plain_insert(conn, t, **v)
    update = d.update if d else lambda t, i, **v: plain_update(conn, t, i, **v)
    known = {(q["a_id"], q["b_id"]): q for q in rows(conn, "SELECT * FROM question WHERE kind='transfer'")}
    live = rows(conn, "SELECT i.id, i.date, i.amount, i.currency, i.merchant, i.account_id, i.status, a.type, a.name account FROM item i JOIN account a ON a.id=i.account_id WHERE i.status IN ('unconfirmed','confirmed') AND i.pair_id IS NULL")
    here = {i["id"] for i in live}
    for k, q in known.items():                                  # one side was rejected or read anew since
        if q["status"] == "open" and not set(k) <= here:
            update("question", q["id"], status="gone")
            q["status"] = "gone"
    open_ = {k for k, q in known.items() if q["status"] == "open"}
    busy = {i for k, q in known.items() if q["status"] in ("yes", "no") or (q["status"] == "open" and not again) for i in k}
    kept, table = set(), kinds(conn)
    for rule in (r for r in load(conn) if r["enabled"]):
        words = words_of(rule["words"])
        pattern = re.compile(rf"\b({'|'.join(map(re.escape, words))})\b", re.I) if words else None
        told, arrivals = {}, {}
        for i in live:
            told[i["id"]] = not pattern or bool(pattern.search(i["merchant"]))
            if i["amount"] > 0 and rule["to_type"] in (None, i["type"]):
                arrivals.setdefault((i["amount"], i["currency"]), []).append(i)
        fits = lambda out, i: (i["account_id"] != out["account_id"] and rule["from_type"] in (None, out["type"]) and rule["to_type"] in (None, i["type"])
                               and abs(days_apart(out["date"], i["date"])) <= rule["days"] and (told[out["id"]] or told[i["id"]]))
        pairs, by_id = [], {i["id"]: i for i in live}
        for a, b in open_ if again else ():                     # what was found before stays together while a rule still finds it
            if a in by_id and b in by_id and not {a, b} & busy and by_id[a]["amount"] == -by_id[b]["amount"] and fits(by_id[a], by_id[b]):
                pairs.append((by_id[a], by_id[b]))
                busy |= {a, b}
        for out in (i for i in live if i["amount"] < 0 and i["id"] not in busy and rule["from_type"] in (None, i["type"])):
            options = [i for i in arrivals.get((-out["amount"], out["currency"]), []) if i["id"] not in busy and fits(out, i)]
            if options:
                pairs.append((out, min(options, key=lambda i: abs(days_apart(out["date"], i["date"])))))
                busy |= {i["id"] for i in pairs[-1]}
        for out, arrive in pairs:
            pair = out["id"], arrive["id"]
            kept.add(pair)
            reason = f"The same amount left one account and arrived in another within {rule['days']} days"
            if not (old := known.get(pair)):
                insert("question", kind="transfer", a_id=pair[0], b_id=pair[1], reason=reason, rule_id=rule["id"])
            elif old["status"] != "open" or old["rule_id"] != rule["id"] or old["reason"] != reason:
                update("question", old["id"], status="open", reason=reason, rule_id=rule["id"])
            for i in (out, arrive):
                now = one(conn, "SELECT category, json_extract(basis,'$.category') by_ FROM item WHERE id=?", i["id"])
                new = side(table, rule["category"], arrive["account"], i is arrive)
                if i["status"] == "unconfirmed" and now["by_"] != "user" and now["category"] != new and table.get(new) in ("transfer", "debt"):
                    update("item", i["id"], category=new)
    if again:
        for k in open_ - kept:
            update("question", known[k]["id"], status="gone")


def overview(conn):
    used = {}
    for q in rows(conn, "SELECT rule_id, status, COUNT(*) n FROM question WHERE kind='transfer' GROUP BY 1, 2"):
        used.setdefault(q["rule_id"], {})[q["status"]] = q["n"]
    return [{**r, "says": says(r), "open": used.get(r["id"], {}).get("open", 0), "yes": used.get(r["id"], {}).get("yes", 0)} for r in load(conn)]


def check(conn, values):
    kind = kinds(conn).get(values["category"])
    if kind == "debt" and values["to_type"] != "loan":
        raise Conflict("A debt payment has to arrive in a loan. Choose “A loan” for where it arrives.")
    if kind not in ("transfer", "debt"):
        raise Conflict("Choose a category that counts as a transfer. Otherwise the same money would count twice.")
    if values["from_type"] and values["from_type"] == values["to_type"] == "credit":
        raise Conflict("Money can’t be moved from one card to another this way.")
    return values | {"words": ", ".join(words_of(values["words"]))}


def covered(conn):
    """{loan account id: [days a payment to it arrived]} where the payment itself counts as money out.

    What the loan charges in between, such as interest, is part of the next payment and isn't counted again.
    """
    out = {}
    for r in rows(conn, "SELECT b.account_id, b.date FROM question q JOIN item a ON a.id=q.a_id JOIN item b ON b.id=q.b_id JOIN account t ON t.id=b.account_id JOIN category c ON c.name=a.category "
                  "WHERE q.kind='transfer' AND q.status IN ('open','yes') AND t.type='loan' AND c.kind='debt' ORDER BY b.date"):
        out.setdefault(r["account_id"], []).append(r["date"])
    return out


# Where the money went

def paired(conn):
    """{item_id: (other item id, settled)} for transfers found and not turned down."""
    out = {}
    for q in rows(conn, "SELECT q.a_id, q.b_id, q.status, COALESCE(t.decides,0) decides FROM question q LEFT JOIN transfer_rule t ON t.id=q.rule_id WHERE q.kind='transfer' AND q.status IN ('open','yes')"):
        sure = q["status"] == "yes" or bool(q["decides"])
        out[q["a_id"]], out[q["b_id"]] = (q["b_id"], sure), (q["a_id"], sure)
    return out


def put_aside(conn, months, currency="USD"):
    """How much moved from everyday money to each level of availability, and back: {levels, unknown}.

    Between two known accounts, the accounts say which level it is. Money that left for a place that isn't
    here, such as a retirement plan, goes by its category. Plus is put aside, minus was taken back.
    """
    from .standing import ACCESS, BY_TYPE
    account = {a["id"]: {"name": a["name"], "level": a["access"] or BY_TYPE[a["type"]]} for a in rows(conn, "SELECT id, name, type, access FROM account")}
    category = {c["name"]: c for c in rows(conn, "SELECT name, kind, access FROM category")}
    pairs, sums, unknown, to_check = paired(conn), {}, {}, {}
    everyday = lambda level: level in ("now", "owed")

    def add(level, name, month, amount, sure):
        sums.setdefault((level, name), {}).setdefault(month, [0, 0])
        sums[level, name][month][0] += amount
        sums[level, name][month][1] += not sure
    for i in rows(conn, "SELECT id, date, amount, category, account_id, json_extract(basis,'$.category') by_ FROM item WHERE status IN ('confirmed','unconfirmed') AND held_for IS NULL AND currency=? AND substr(date,1,7)>=?", currency, min(months)):
        month, here, c = i["date"][:7], account.get(i["account_id"]), category.get(i["category"]) or {}
        if month not in months:
            continue
        own = here and here["level"]
        if i["id"] in pairs:
            if own and not everyday(own):
                add(own, here["name"], month, i["amount"], pairs[i["id"]][1])
            continue
        if not (c.get("access") or c.get("kind") == "saving" or i["category"] == "Between my accounts"):
            continue
        sure = i["by_"] in ("user", "rule")
        if own and not everyday(own):
            add(own, here["name"], month, i["amount"], sure)
        if c.get("access") and c["access"] != own:
            add(c["access"], i["category"], month, -i["amount"], sure)
        elif not c.get("access") and (not own or everyday(own)):
            u = unknown.setdefault(month, [0, 0])
            u[0], u[1] = u[0] - i["amount"], u[1] + 1
    levels = []
    for key, name in ACCESS.items():
        places = [{"name": n, "values": [v.get(m, [0, 0])[0] for m in months], "total": sum(x[0] for x in v.values()), "unchecked": sum(x[1] for x in v.values())} for (l, n), v in sums.items() if l == key]
        if places and not everyday(key):
            levels.append({"key": key, "name": name, "places": sorted(places, key=lambda p: -abs(p["total"])), "values": [sum(p["values"][n] for p in places) for n in range(len(months))], "total": sum(p["total"] for p in places)})
    return {"months": months, "levels": levels, "unknown": {"values": [unknown.get(m, [0, 0])[0] for m in months], "count": sum(u[1] for u in unknown.values()), "total": sum(u[0] for u in unknown.values())}}
