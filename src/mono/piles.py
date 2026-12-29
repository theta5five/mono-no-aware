"""What the money is for: everyday, emergencies, things to buy, investments, retirement. And what may cost money one day.

A pile is a label on accounts. No money moves, and nothing here changes an item or a balance. How much each pile is meant to hold
follows from the user's own settings; the rest is subtraction. Arithmetic, not advice.

Typical prices were looked up on 2026-12-28. They are averages for the whole country unless they say otherwise, only a start until the user writes their own:
- car: Kelley Blue Book, average paid for a new car in November 2026. coxautoinc.com/insights/nov-2026-atp-report
- how long cars last: iSeeCars 2026. iseecars.com/longest-lasting-cars-study
- land: USDA Land Values 2026 Summary. nass.usda.gov
- home: National Association of Realtors, median existing home in November 2026; Freddie Mac's 30-year rate in December 2026; upkeep from Fannie Mae's rule of 1 to 4% a year
- rent: Zillow, typical asking rent in February 2026
- groceries: USDA food plans, moderate, one man of 20 to 50 (77.50 a week for a woman), as reported by wtop.com in July 2026, times 4.333 weeks
- wedding: The Knot 2026 Real Weddings Study
- child: LendingTree 2026, 18 years with child care; birth: Peterson-KFF, employer plans 2021 to 2023
- college: College Board 2026, in-state public college, tuition, housing, food, books and other costs after grants
- health: healthcare.gov, most a plan can ask of one person in 2027
"""
import json
import re
from datetime import date

from . import contributions, retire, standing, steps
from .db import one, rows
from .plan import goals

LOOKED_UP = "2026-12-28"
PILES = {"everyday": "Everyday money", "emergency": "Emergency fund", "short": "Things to buy", "invest": "Other investments", "retire": "Retirement"}
SPANS = (3, 6, 12)
SOON = 60                   # months. Money needed sooner than this is commonly kept out of the stock market
KINDS = {
    "car": {"name": "Another car", "amount": 5109100, "says": "New cars sold for $51,091 on average in November 2026 (Kelley Blue Book). A used one costs much less.", "takes": []},
    "land": {"name": "My own land", "amount": 7050000, "says": "Five acres at California’s average for farm land, $14,100 an acre; the average in the whole country is $4,500 (USDA, 2026). Small lots, and land with water, power or near a town, can cost many times that.", "takes": []},
    "home": {"name": "Buying a home", "amount": 0, "says": "The median home sold for $409,400 in November 2026 (National Association of Realtors), and 30-year loans cost about 7.2% (Freddie Mac). Many places cost far more. Upkeep is often put at 1 to 4% of the price a year (Fannie Mae).", "takes": ["Rent", "Mortgage", "Home or renters insurance", "Property tax", "Home repairs"]},
    "rent": {"name": "Renting a place", "amount": 379000, "monthly": 189500, "says": "The typical asking rent was $1,895 a month in February 2026 (Zillow). To move in, one month’s deposit and the first month are assumed. Utilities come on top.", "takes": ["Rent"]},
    "groceries": {"name": "All of my own groceries", "monthly": 39700, "says": "USDA’s moderate food plan is about $397 a month for a man of 20 to 50 and $336 for a woman (2026), all meals made at home.", "takes": ["Groceries"]},
    "wedding": {"name": "A wedding", "amount": 3420000, "says": "$34,200 on average for couples married in 2025; a quarter spent $12,000 or less (The Knot).", "takes": []},
    "child": {"name": "A child", "amount": 274300, "monthly": 140500, "months": 216, "says": "About $16,857 a year over 18 years, and more in the first five with child care, about $29,300 (LendingTree, 2026). A birth costs about $2,743 out of pocket with an employer’s plan (Peterson-KFF).", "takes": ["Childcare", "Baby and kids supplies"]},
    "college": {"name": "College for a child", "amount": 8664000, "says": "Four years at a public college in your state, with housing, food and books, after grants: about $21,660 a year in 2026–27 (College Board).", "takes": []},
    "school": {"name": "Education for a better income", "amount": 2458000, "says": "Two years of tuition at a public four-year college in your state, $12,290 a year in 2026–27. A community college was $4,150 a year in 2025–26 (College Board). Say what it could add to your pay, and the page shows how long it takes to earn back.", "takes": []},
    "business": {"name": "A business of my own", "says": "What it costs to begin, what it could bring, and the hours and pay it takes. Try it out under Projects before planning it.", "takes": []},
    "health": {"name": "A year of bad health", "amount": 1200000, "says": "The most a health plan can ask of one person in 2027 is $12,000 (healthcare.gov); your own plan’s limit may be lower. An emergency fund usually covers this.", "takes": []},
}
COIN = re.compile(r"\bUSDC\b|\bUSDT\b|stablecoin", re.I)


def number(conn, key, usual):
    return float((one(conn, "SELECT value FROM preference WHERE key=?", key) or {"value": usual})["value"])


def pile_of(account, ids):
    """Which pile an account belongs to when the user hasn't said. ids: accounts that count for retirement."""
    kind, access = account["type"], account["access"]
    if kind in ("credit", "loan"):
        return "owed"
    if kind == "investment":
        return "retire" if account["id"] in ids or access == "locked" else "invest"
    return "short" if access == "term" else "emergency" if kind == "savings" else "everyday"


def living(conn, currency="USD", today=None):
    """{3, 6, 12: what comes in and what living costs a month}, over that many full months, or as many as there are."""
    return {str(n): v for n, v in standing.costs(conn, currency, today or date.today().isoformat(), SPANS).items()}


def ahead(conn, cost, today=None):
    """What may cost money one day, with what is set aside for it, and what the same things cost now. cost: from living()."""
    today = today or date.today().isoformat()
    held, found = {g["id"]: g for g in goals(conn, today)}, rows(conn, "SELECT * FROM future ORDER BY by IS NULL, by, id")
    for f in found:
        g = held.get(f["goal_id"])
        f |= {"data": json.loads(f["data"]), "takes": KINDS.get(f["kind"], {}).get("takes", []), "set_aside": g["set_aside"] if g and not g["done"] else 0, "goal": g and {k: g[k] for k in ("id", "account_id", "account", "done")}}
        f["in"] = None if not f["by"] else (int(f["by"][:4]) - int(today[:4])) * 12 + int(f["by"][5:7]) - int(today[5:7])
        f["left"] = None if not f["until"] else (int(f["until"][:4]) - int(today[:4])) * 12 + int(f["until"][5:7]) - int(today[5:7])
    return {"things": found, "now": cost["12"]["by"] if cost else {}, "kinds": {k: {"amount": 0, "monthly": 0, "months": None} | v for k, v in KINDS.items()}}


def earns(conn, table, today):
    """{account: percent a year}: interest of the last twelve months, by the average balance of those months. None where neither is known."""
    since, out = f"{int(today[:4]) - 1}{today[4:]}", {}
    if today[5:] == "02-29":
        since = f"{int(today[:4]) - 1}-02-28"
    for a in table:
        if a["type"] in ("checking", "savings", "cash"):
            seen = [v["amount"] for v in a["values"] if v]
            got = one(conn, "SELECT COALESCE(SUM(amount),0) n FROM item WHERE account_id=? AND category='Interest earned' AND date>? AND date<=? AND status IN ('confirmed','unconfirmed') AND held_for IS NULL", a["id"], since, today)["n"]
            usual = sum(seen) / len(seen) if seen else 0
            out[a["id"]] = round(got * 100 / usual * 12 / min(len(seen), 12), 2) if usual > 0 else None
    return out


def moves(piles, room, soonest):
    """[{from, to, amount}]: what lies above what a pile is meant to hold, first to where something is missing, then to what could earn more.

    room: what an IRA still takes, [(year, cents)]. soonest: whether anything is wanted within five years."""
    over = {k: max(piles[k]["have"] - piles[k]["want"], 0) for k in ("everyday", "emergency")}
    short = {k: max(piles[k]["want"] - piles[k]["have"], 0) for k in (("everyday", "emergency", "short") if soonest else ("everyday", "emergency"))}
    out = []
    for source in over:
        for target in short:
            n = min(over[source], short[target])
            if n > 0 and source != target:
                out.append({"from": source, "to": target, "amount": n})
                over[source] -= n
                short[target] -= n
    room = [list(x) for x in room]
    for source in over:
        for r in room:
            n = min(over[source], r[1])
            if n > 0:
                out.append({"from": source, "to": "retire", "year": r[0], "amount": n})
                over[source] -= n
                r[1] -= n
        if over[source] > 0:
            out.append({"from": source, "to": "invest", "amount": over[source]})
    return out, {k: v for k, v in short.items() if v}


def overview(conn, currency="USD", today=None):
    today = today or date.today().isoformat()
    stands, r = standing.overview(conn, 12, currency, today, SPANS), retire.overview(conn, today)
    m, plan, told = stands["measures"], r["plan"], {a["id"]: a["pile"] for a in rows(conn, "SELECT id, pile FROM account")}
    ids = {int(x) for x in plan["accounts"].split("|") if x} if plan else set()
    if plan and not ids:
        ids = {a["id"] for a in r["accounts"]}
    cost, saving = m["living"], goals(conn, today)
    rate, future, piles = earns(conn, stands["accounts"], today), ahead(conn, cost, today), {k: {"key": k, "name": n, "have": 0, "accounts": []} for k, n in PILES.items()}
    aside = {}
    for g in saving:
        if not g["done"] and g["set_aside"]:
            aside.setdefault(g["account_id"], []).append(g)
    unknown, owed, closed = [], 0, {a["id"] for a in rows(conn, "SELECT id FROM account WHERE closed_on IS NOT NULL")}
    for a in stands["accounts"]:
        if a["id"] in closed:
            continue
        where, now = pile_of(a, ids), a["values"][-1]
        if where != "owed" and told.get(a["id"]):
            where = told[a["id"]]
        if not now:
            unknown.append(a["name"])
            continue
        if where == "owed":
            owed += max(-now["amount"], 0) if a["type"] == "credit" else 0
            continue
        amount = now["amount"]
        line = {"id": a["id"], "name": a["name"], "sure": now["sure"], "rate": rate.get(a["id"]), "chosen": bool(told.get(a["id"])), "insured": not COIN.search(a["name"]), "cash": a["type"] != "investment"}
        for g in aside.get(a["id"], []) if where != "short" else []:
            part = min(g["set_aside"], max(amount, 0))
            piles["short"]["accounts"].append(line | {"amount": part, "goal": g["name"]})
            piles["short"]["have"] += part
            amount -= part
        piles[where]["accounts"].append(line | {"amount": amount})
        piles[where]["have"] += amount
    for g in aside.get(None, []):                          # set aside without saying where: from the emergency fund, as nothing else says
        part = min(g["set_aside"], max(piles["emergency"]["have"], 0))
        piles["short"]["accounts"].append({"id": None, "name": "No account said", "goal": g["name"], "amount": part, "rate": None, "sure": False, "chosen": False, "insured": True, "cash": True})
        piles["short"]["have"] += part
        piles["emergency"]["have"] -= part
        piles["emergency"]["accounts"].append({"id": None, "name": f"Set aside for {g['name']}", "amount": -part, "rate": None, "sure": False, "chosen": False, "insured": True, "cash": True})
    piles["everyday"]["have"] -= owed
    everyday, buffer = number(conn, "everyday_months", "1"), m["buffer_months"]
    planned = [f for f in future["things"] if f["likely"] == "plan" and f["amount"] and f["in"] is not None and f["in"] <= SOON]
    linked = {f["goal_id"] for f in future["things"]}
    loose = [g for g in saving if not g["done"] and g["id"] not in linked and (g["months"] is None or g["months"] <= SOON)]
    ready = m.get("ready")
    wants = {"everyday": round(m["spending"] * everyday) if ready else None, "emergency": round(m["necessary"] * buffer) if ready else None, "short": sum(f["amount"] for f in planned) + sum(g["target"] for g in loose)}
    for k, p in piles.items():
        cash = [a for a in p["accounts"] if a["rate"] is not None and a["amount"] > 0]
        total = sum(a["amount"] for a in cash)
        p |= {"want": wants.get(k), "rate": round(sum(a["rate"] * a["amount"] for a in cash) / total, 2) if total else None}
    year = int(today[:4])
    ira = next((y for y in contributions.overview(conn, today)["years"] if y["year"] == year), None)
    # The limit may also be used up by pay: more than was earned can't go in. That is left to the user.
    # In December the next year's is only days away, so it is named too.
    room = [(year, max((contributions.limit(year, plan["born"] if plan else None) or 0) - (ira["total"] if ira else 0), 0))] + ([(year + 1, contributions.limit(year + 1, plan["born"] if plan else None) or 0)] if today[5:7] == "12" else [])
    go, missing = moves(piles, room, bool(planned or loose)) if ready else ([], {})
    best = max((a for p in piles.values() for a in p["accounts"] if a["rate"] and a["insured"] and a["cash"]), key=lambda a: a["rate"], default=None)
    slow = [{"id": a["id"], "name": a["name"], "amount": a["amount"], "rate": a["rate"] or 0, "more": round(a["amount"] * (best["rate"] - (a["rate"] or 0)) / 100)} for a in piles["emergency"]["accounts"] + piles["short"]["accounts"]
            if best and a["id"] and a["cash"] and a["id"] != best["id"] and a["amount"] > 0 and best["rate"] - (a["rate"] or 0) >= .5]
    return {"piles": list(piles.values()), "owed": owed, "loans": [d for d in steps.debts(conn, steps.answers(conn), stands["accounts"], today) if d["type"] == "loan"], "unknown": unknown, "crypto": stands["crypto"], "ready": bool(ready), "everyday_months": everyday, "buffer_months": buffer,
            "necessary": m.get("necessary"), "spending": m.get("spending"), "room": room, "moves": go, "missing": missing, "best": best and {k: best[k] for k in ("id", "name", "rate")}, "slow": slow, "growth": r.get("growth"), "living": cost, "ahead": future, "cars": cars(conn),
            "accounts": [{"id": a["id"], "name": a["name"]} for a in stands["accounts"] if a["id"] not in closed and a["type"] not in ("credit", "loan")]}


def cars(conn):
    """What is known of each car's distance: the last reading, and how far it goes in a year."""
    from .car import KM, readings
    out = []
    for a in rows(conn, "SELECT * FROM asset WHERE kind='car' ORDER BY name"):
        seen, unit = readings(conn, a), KM[a["distance_unit"]]
        days = (date.fromisoformat(seen[-1]["at"]) - date.fromisoformat(seen[0]["at"])).days if len(seen) > 1 else 0
        out.append({"id": a["id"], "name": a["name"], "unit": a["distance_unit"], "since": a["since"], "last": seen and {"at": seen[-1]["at"], "far": round(seen[-1]["km"] / unit)} or None,
                    "a_year": round((seen[-1]["km"] - seen[0]["km"]) / unit / days * 365) if days >= 60 else None})
    return out


def ventures(conn, currency="USD", today=None):
    """What is needed to judge an idea that might earn money: the ideas kept, what an hour of work pays now, and the money there is for it.

    An idea is a row of `future` of the kind business: `amount` is the money it takes at its lowest point, `monthly` what it takes each month if it runs at a loss.
    What it might earn is in no projection, as nothing has been earned yet."""
    today = today or date.today().isoformat()
    d, said = overview(conn, currency, today), one(conn, "SELECT rate FROM pay_plan WHERE rate IS NOT NULL LIMIT 1")
    r, plan = retire.overview(conn, today), one(conn, "SELECT * FROM retirement ORDER BY id DESC LIMIT 1")
    income = plan["income"] if plan and plan["income"] else None
    idle = sum(m["amount"] for m in d["moves"] if m["to"] in ("invest", "retire"))
    return {"ideas": [f for f in d["ahead"]["things"] if f["kind"] == "business" and f["likely"] != "no"], "wage": said["rate"] if said else round(income / 2080) if income else None, "wage_by": "time" if said else "income" if income else None,
            "match": retire.choices(conn, today).get("match_pct", 0) if plan else 0, "growth": r.get("growth") or 7, "inflation": plan["inflation"] if plan else 3, "ready": d["ready"], "idle": idle,
            "free": (d["living"].get("12") or {}).get("free"), "planned": [{k: f[k] for k in ("name", "amount", "set_aside", "in", "left", "monthly", "takes")} for f in d["ahead"]["things"] if f["likely"] == "plan" and f["kind"] != "business"], "now": d["ahead"]["now"]}
