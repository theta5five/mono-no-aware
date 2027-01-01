"""What a car really costs: its loan split into principal and interest, fuel, upkeep, and all of it per mile.

Nothing here is a transaction. A photo of an odometer or a gas receipt stays a document; what the user reads
from it is kept beside it, and the payment it belongs to is found by amount and date.
"""
import re
from datetime import date, timedelta

from . import rare
from .continuity import LIVE, odometer
from .db import one, rows
from .ingest.mint import LENT
from .ledger import KM, _items

STARTERS = ("Car", "Car insurance", "Car loan", "Car maintenance", "Car repairs", "Car wash", "Tires", "Registration and DMV", "Fuel", "EV charging", "Roadside assistance")
GROUPS = {"Fuel": "Fuel", "EV charging": "Fuel", "Car maintenance": "Upkeep and repairs", "Car repairs": "Upkeep and repairs", "Tires": "Upkeep and repairs", "Car wash": "Upkeep and repairs",
          "Car insurance": "Insurance", "Roadside assistance": "Insurance", "Registration and DMV": "Registration", "Parking": "Parking and tolls", "Tolls": "Parking and tolls"}
OTHER = re.compile(r"protect|insur|\bfees?\b|\blate\b|warrant|\bgap\b", re.I)      # charged with a loan, but not interest




def mine(conn, asset):
    """Items that belong to it: said on the item, or in one of its categories since it was bought."""
    takes = {c for c in asset["takes"].split("|") if c}
    loans = {a["id"] for a in rows(conn, "SELECT id FROM account WHERE asset_id=?", asset["id"])}
    return [i for i in _items(conn, "0000", "9999") if i["account_id"] not in loans and
            (i["asset_id"] == asset["id"] or (i["asset_id"] is None and i["category"] in takes and i["date"] >= (asset["since"] or "")))]


def _own_part(conn, asset, items):
    """Where the user divided a payment, only the parts that are the car's: gas for the mower isn't."""
    hand = {r["item_id"] for r in rows(conn, "SELECT l.item_id FROM link l JOIN record r ON r.id=l.record_id WHERE l.status!='rejected' AND json_extract(r.locator,'$.split')=1")}
    from .review import lines_for
    takes = {c for c in asset["takes"].split("|") if c}
    others = lambda i: sum(n["amount"] for n in lines_for(conn, i["id"]) if n["category"] and n["category"] != i["category"] and n["category"] not in takes)
    return [i | {"amount": i["amount"] - others(i)} if i["id"] in hand else i for i in items]


def loan(conn, account_id):
    """Every payment split into principal, interest and other charges, and whether it all adds up to the statements.

    A charge belongs to the payment it arrived with or, when it came later, to the next one.
    """
    a = one(conn, "SELECT id, name, closed_on, earlier FROM account WHERE id=?", account_id)
    found = rows(conn, f"SELECT id, date, amount, merchant, category FROM item i WHERE {LIVE} AND account_id=? ORDER BY date, id", account_id)
    stops = rows(conn, "SELECT as_of, amount FROM balance WHERE account_id=? AND status!='rejected' ORDER BY as_of, id", account_id)
    # The name decides before the category: payment protection is often filed under interest, but isn't.
    is_interest = lambda i: not OTHER.search(i["merchant"]) and ("interest" in i["merchant"].lower() or i["category"] == "Interest paid")
    payments, waiting = [], {"interest": 0, "other": 0}
    for day in sorted({i["date"] for i in found}):
        today = [i for i in found if i["date"] == day]
        for i in today:
            if i["amount"] < 0:
                waiting["interest" if is_interest(i) else "other"] -= i["amount"]
        came = [i for i in today if i["amount"] > 0]
        for i in came:
            payments.append({"id": i["id"], "date": day, "paid": i["amount"], **waiting, "principal": i["amount"] - waiting["interest"] - waiting["other"]})
            waiting = {"interest": 0, "other": 0}
    total = {k: sum(p[k] for p in payments) for k in ("paid", "principal", "interest", "other")}
    first, last = (stops[0], stops[-1]) if stops else (None, None)
    out = {"id": a["id"], "name": a["name"], "closed_on": a["closed_on"], "payments": payments, "total": total, "open": sum(waiting.values()), "first": first, "last": last, "agrees": None, "rate": None, "before": None, "earlier": a["earlier"]}
    if first and first["as_of"] != last["as_of"]:
        owed = -first["amount"]
        out["agrees"] = sum(i["amount"] for i in found if first["as_of"] < i["date"] <= last["as_of"]) == last["amount"] - first["amount"]
        for p in payments:                                      # what was still owed after each payment
            if p["date"] > first["as_of"]:
                owed -= p["principal"]
                p["owed"] = max(owed, 0)
        months, left = [p["interest"] / (p["owed"] + p["principal"]) for p in payments if p.get("owed", 0) > 50000 and p["interest"]], 12
        out["rate"] = round(sum(months) / len(months) * left * 100, 1) if len(months) > 2 else None
        early = [i for i in found if i["date"] <= first["as_of"]]
        out["before"] = before(conn, a, out, early)
        if out["before"]:       # those are in it, with the interest their rows leave out
            out["payments"] = [p for p in payments if p["date"] > first["as_of"]]
            out["total"] = {k: sum(p[k] for p in out["payments"]) for k in out["total"]}
    return out


def owed(conn, account_id, today=None):
    """A loan as it stands: what is owed now, what is usually paid a month, and its rate. For working out what paying more would do."""
    today, l = today or date.today().isoformat(), loan(conn, account_id)
    last, months = l["last"], {}
    now = max(-last["amount"] - sum(p["principal"] for p in l["payments"] if p["date"] > last["as_of"]), 0) if last else None
    for p in l["payments"]:
        months[p["date"][:7]] = months.get(p["date"][:7], 0) + p["paid"]
    usual = sorted(v for m, v in sorted((m, v) for m, v in months.items() if m < today[:7])[-6:])
    return {**{k: l[k] for k in ("id", "name", "closed_on", "rate", "agrees")}, "owed": now, "as_of": max([last["as_of"]] + [p["date"] for p in l["payments"]]) if last else None, "usual": usual[len(usual) // 2] if usual else None}


def _days(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def before(conn, account, known, early=()):
    """What payments from before the first statement went to, worked out from the balance that statement starts with.

    early: rows of the loan itself from that time, such as copies in Mint. They go before payments found in the bank by the
    user's words, which fill in the rest. When the lending is among them, the loan is followed forwards from it, and how close
    that comes to the first statement says how good it is (`off`). Otherwise it is worked out backwards. Interest is never
    listed in such rows, so it follows from the rate of the statements that are here. A month without a payment, in a row of
    monthly ones, is taken to be missing from the bank's statements, not from the loan. All of it is an estimate.
    """
    words = [w.strip().lower() for w in account["earlier"].split(",") if w.strip()]
    first, paid = known["first"], [p for p in known["payments"] if p.get("owed") is not None]
    if not first or len(paid) < 3 or not (words or early):
        return None
    lent = next((i for i in early if i["amount"] < 0 and LENT.search(i["merchant"])), None)
    charged = [(i["date"], -i["amount"]) for i in early if i["amount"] < 0 and i is not lent]
    own = [(i["date"], i["amount"], i["id"]) for i in early if i["amount"] > 0]
    sent = [(i["date"], -i["amount"], i["id"]) for i in rows(conn, f"SELECT id, date, amount, merchant FROM item i WHERE {LIVE} AND amount<0 AND date<=? AND (account_id IS NULL OR account_id!=?) ORDER BY date, id", first["as_of"], account["id"])
            if any(w in i["merchant"].lower() for w in words)]
    if own:
        lags = sorted(n for o in own if (n := min((_days(s[0], o[0]) for s in sent if 0 <= _days(s[0], o[0]) <= 10), default=None)) is not None)
        lag = lags[len(lags) // 2] if lags else 0               # the bank's day comes before the loan's
        sent = [((date.fromisoformat(d) + timedelta(days=lag)).isoformat(), a, i) for d, a, i in sent if not -20 <= _days(own[0][0], d) <= _days(own[0][0], own[-1][0]) + 10]
    sent = sorted((s for s in own + sent if s[0] <= first["as_of"] and (not lent or s[0] > lent["date"])), key=lambda s: s[:2])
    if not sent:
        return None
    weight = sum((p["owed"] + p["principal"]) * _days(q["date"], p["date"]) for q, p in zip(paid, paid[1:]))
    rate = sum(p["interest"] for p in paid[1:]) / weight if weight else 0
    extra = sum(p["other"] for p in paid[1:]) / max(sum(p["owed"] for p in paid[:-1]), 1)
    gaps = [_days(a[0], b[0]) for a, b in zip(sent, sent[1:])]
    monthly, whole = bool(gaps) and 26 <= sorted(gaps)[len(gaps) // 2] <= 35, sent[:1]
    for a, b in zip(sent, sent[1:]):
        n = 1
        while monthly and _days((due := rare.after(date.fromisoformat(a[0]), n).isoformat()), b[0]) > 20:
            whole.append((due, a[1], None))
            n += 1
        whole.append(b)
    out, off = [], None

    def other(start, since, day):
        """What else was charged in a stretch: as listed, or the usual part of what was owed."""
        listed = [a for d, a in charged if since < d <= day]
        return sum(listed) if listed else round(start * extra) if _days(since, day) > 20 else 0
    if lent:
        owed, since = -lent["amount"], lent["date"]
        for day, amount, item_id in whole:
            interest, more = round(owed * rate * _days(since, day)), other(owed, since, day)
            owed, since = owed + interest + more - amount, day
            out.append({"id": item_id, "date": day, "paid": amount, "interest": interest, "other": more, "principal": amount - interest - more, "owed": owed})
        ends = first["as_of"][:8] + "20" < since < first["as_of"] and first["as_of"][8:] >= "28"      # charged at the month's end, before the next payment
        off = owed + (round(owed * extra) if ends else 0) + first["amount"]
        opened = -lent["amount"]
    else:
        owed = -first["amount"]
        for k in range(len(whole) - 1, -1, -1):
            day, amount, item_id = whole[k]
            gone = _days(whole[k - 1][0], day) if k else 30
            start = (owed + amount) / (1 + rate * gone + (extra if gone > 20 else 0))
            interest, more = round(start * rate * gone), round(start * extra) if gone > 20 else 0
            out.append({"id": item_id, "date": day, "paid": amount, "interest": interest, "other": more, "principal": amount - interest - more, "owed": round(owed)})
            owed = start
        out.reverse()
        opened = round(owed)
    return {"payments": out, "opened": opened, "on": lent and lent["date"], "off": off, "own": len(own), "assumed": sum(p["id"] is None for p in out), "total": {k: sum(p[k] for p in out) for k in ("paid", "principal", "interest", "other")}}


def fills(conn, asset, items):
    """Every fill-up with its payment, and the use since the last full one."""
    out, near = rows(conn, "SELECT f.*, s.name source, s.kind source_kind FROM fill f LEFT JOIN source s ON s.id=f.source_id WHERE f.asset_id=? ORDER BY f.at, f.id", asset["id"]), []
    by_source = {}
    for r in rows(conn, f"SELECT r.source_id, i.id, i.date, i.amount, i.merchant FROM record r JOIN link l ON l.record_id=r.id JOIN item i ON i.id=l.item_id WHERE l.status!='rejected' AND {LIVE}"):
        by_source.setdefault(r["source_id"], r)
    every = {i["id"]: i for i in items}
    used, burnt, last = set(), 0, None
    for f in out:
        f["item"] = every.get(f["item_id"]) or by_source.get(f["source_id"])
        if f["item"] is None and f["amount"]:
            near = [i for i in items if i["id"] not in used and i["amount"] == -f["amount"] and -1 <= (date.fromisoformat(i["date"]) - date.fromisoformat(f["at"][:10])).days <= 6]
            f["item"] = min(near, key=lambda i: i["date"], default=None)
        if f["item"]:
            used.add(f["item"]["id"])
            f["item"] = {k: f["item"][k] for k in ("id", "date", "amount", "merchant")}
            f["amount"] = f["amount"] or -f["item"]["amount"]
        f["price"] = round(f["amount"] / f["gallons"], 1) if f["amount"] else None
        f["distance"] = f["use"] = None
        burnt += f["gallons"]
        if f["whole"] and f["odometer_km"]:
            if last and f["odometer_km"] > last:
                f["distance"] = (f["odometer_km"] - last) / KM[asset["distance_unit"]]
                f["use"] = round(f["distance"] / burnt, 1)
                f["distance"] = round(f["distance"])
            last, burnt = f["odometer_km"], 0
    return out


def readings(conn, asset):
    """Odometer readings, those from fill-ups included, oldest first."""
    own = [{"id": r["id"], "at": r["at"][:10], "km": r["value"], "source_id": r["source_id"], "by": "reading"} for r in odometer(conn, asset["id"])]
    own += [{"id": f["id"], "at": f["at"][:10], "km": f["odometer_km"], "source_id": f["dash_id"] or f["source_id"], "by": "fill"} for f in rows(conn, "SELECT * FROM fill WHERE asset_id=? AND odometer_km IS NOT NULL", asset["id"])]
    return sorted(own, key=lambda r: (r["at"], r["km"]))


def _at(seen, day):
    """What the odometer stood at on a day, between two readings. None outside them."""
    before, after = [r for r in seen if r["at"] <= day], [r for r in seen if r["at"] >= day]
    if not before or not after:
        return None
    a, b = before[-1], after[0]
    days = (date.fromisoformat(b["at"]) - date.fromisoformat(a["at"])).days
    return a["km"] if not days else a["km"] + (b["km"] - a["km"]) * (date.fromisoformat(day) - date.fromisoformat(a["at"])).days / days


def overview(conn, asset, today=None):
    today = today or date.today().isoformat()
    items = [i for i in _own_part(conn, asset, mine(conn, asset)) if i["amount"] and i["kind"] != "income"]
    loans = [loan(conn, a["id"]) for a in rows(conn, "SELECT id FROM account WHERE asset_id=? ORDER BY id", asset["id"])]
    every = lambda l: l["payments"] + (l["before"] or {"payments": []})["payments"]
    known, costs = {p["id"] for l in loans for p in every(l)} - {None}, []
    worked_out = {p["id"] for l in loans if l["before"] for p in l["before"]["payments"]}
    items = [i for i in items if i["id"] not in worked_out]
    paid_into = {}
    for q in rows(conn, "SELECT a_id, b_id FROM question WHERE kind='transfer' AND status IN ('open','yes')"):
        paid_into |= {q["a_id"]: q["b_id"], q["b_id"]: q["a_id"]}
    days = {(p["date"], p["paid"]) for l in loans for p in every(l)}
    spans = [(min(p["date"] for p in every(l)), max(p["date"] for p in every(l))) for l in loans if every(l)]
    unsplit = 0
    for i in items:
        if i["category"] in ("Car loan", "Mortgage", "Debt payments", "Interest paid"):
            if paid_into.get(i["id"]) in known or i["pair_id"] in known or (i["date"], -i["amount"]) in days or (i["amount"] < 0 and any(a <= i["date"] <= b for a, b in spans)):
                continue                                        # counted from the loan itself, split
            unsplit -= i["amount"]
            costs.append((i["date"], "Loan payments, split not known", -i["amount"]))
        else:
            costs.append((i["date"], GROUPS.get(i["category"], i["category"]), -i["amount"]))
    for l in loans:
        for p in (p for p in every(l) if p["id"]):
            costs += [(p["date"], "Loan principal", p["principal"]), (p["date"], "Loan interest", p["interest"])] + ([(p["date"], "Loan insurance and fees", p["other"])] if p["other"] else [])
    seen, filled = readings(conn, asset), fills(conn, asset, items)
    alone = [f for f in filled if f["amount"] and not f["item"]]        # paid in cash, or its statement isn't here yet
    costs += [(f["at"][:10], "Fuel", f["amount"]) for f in alone]
    unit, years, sums = KM[asset["distance_unit"]], {}, {}
    for day, group, amount in costs:
        years.setdefault(day[:4], {})[group] = years.setdefault(day[:4], {}).get(group, 0) + amount
        sums[group] = sums.get(group, 0) + amount
    per = None
    if len(seen) > 1 and seen[-1]["km"] > seen[0]["km"]:
        far = (seen[-1]["km"] - seen[0]["km"]) / unit
        within, lasts = {}, {i: b["months"] for b in rare.bills(conn, None, today) for i in b["item_ids"]}
        spread = {(i["date"], GROUPS.get(i["category"], i["category"]), -i["amount"]): m for i in items if (m := i["covers"] or lasts.get(i["id"]) or 1) > 1}
        for day, group, amount in costs:
            if seen[0]["at"] < day <= seen[-1]["at"] and (day, group, amount) not in spread:
                within[group] = within.get(group, 0) + amount
        for (day, group, amount), months in spread.items():     # a bill for a year belongs to all the days it pays for
            begin, end = date.fromisoformat(day), rare.after(date.fromisoformat(day), months)
            shared = (min(end, date.fromisoformat(seen[-1]["at"])) - max(begin, date.fromisoformat(seen[0]["at"]))).days
            if shared > 0:
                within[group] = within.get(group, 0) + round(amount * shared / (end - begin).days)
        running = sum(v for k, v in within.items() if k != "Loan principal")
        per = {"from": seen[0]["at"], "to": seen[-1]["at"], "distance": round(far), "groups": {k: round(v / far, 1) for k, v in within.items()}, "all": round(sum(within.values()) / far, 1), "running": round(running / far, 1),
               "a_year": round(far / max((date.fromisoformat(seen[-1]["at"]) - date.fromisoformat(seen[0]["at"])).days, 1) * 365)}
    distances = {}
    for y in years:
        a, b = _at(seen, max(f"{y}-01-01", seen[0]["at"])) if seen else None, _at(seen, min(f"{y}-12-31", seen[-1]["at"])) if seen else None
        if a is not None and b is not None and b > a and seen[0]["at"][:4] <= y <= seen[-1]["at"][:4]:
            distances[y] = round((b - a) / unit)
    good = [f for f in filled if f["use"]]
    gallons = sum(f["gallons"] for f in filled if f["amount"])
    return {**{k: asset[k] for k in ("id", "name", "kind", "distance_unit", "since")}, "takes": [c for c in asset["takes"].split("|") if c], "loans": loans, "unsplit": unsplit, "alone": {"count": len(alone), "amount": sum(f["amount"] for f in alone)},
            "groups": sorted(sums, key=lambda g: -sums[g]), "sums": sums, "years": [{"year": y, "groups": g, "total": sum(g.values()), "distance": distances.get(y)} for y, g in sorted(years.items(), reverse=True)],
            "per": per, "fills": filled[::-1], "use": round(sum(f["distance"] for f in good) / sum(f["distance"] / f["use"] for f in good), 1) if good else None, "price": round(sum(f["amount"] for f in filled if f["amount"]) / gallons, 1) if gallons else None,
            "readings": [r | {"value": round(r["km"] / unit)} for r in seen][::-1], "count": len(items), "values": rows(conn, "SELECT id, as_of, amount, note FROM asset_value WHERE asset_id=? ORDER BY as_of DESC, id DESC", asset["id"])}


def photos(conn):
    """Photos and receipts that could be a gas receipt or an odometer and that nothing was read from yet, newest first."""
    import json
    done = {r["source_id"] for t in ("fill", "reading") for r in rows(conn, f"SELECT source_id FROM {t} WHERE source_id IS NOT NULL AND asset_id IS NOT NULL")} | {r["dash_id"] for r in rows(conn, "SELECT dash_id FROM fill WHERE dash_id IS NOT NULL")} | {int(r["key"].split(":")[1]) for r in rows(conn, "SELECT key FROM dismissal WHERE key LIKE 'carphoto:%'")}
    out = []
    for s in rows(conn, "SELECT id, name, kind, occurred_at, added_at, text, lat FROM source WHERE kind IN ('photo','receipt') ORDER BY COALESCE(occurred_at, added_at) DESC"):
        if s["id"] in done:
            continue
        text, record = s["text"] or "", one(conn, "SELECT data FROM record WHERE source_id=? AND role='receipt' LIMIT 1", s["id"])
        data = json.loads(record["data"]) if record else {}
        gallons = data.get("gallons") or (float(g[1] or g[2]) if (g := re.search(r"(\d+\.\d{2,3})\s*(?:gal|gallons)\b|\b(?:gallons|gal)\b\.?:?\s*(\d+\.\d{2,3})", text, re.I)) else None)
        fuel = bool(gallons or re.search(r"\b(unleaded|regular unl|diesel|pump ?#?|price/gal|fuel|chevron|shell|arco|76|mobil|exxon|costco gas)\b", text, re.I))
        numbers = [int(n.replace(",", "")) for n in re.findall(r"(?<![\d.$/-])(\d{2,3},\d{3}|\d{4,6})(?![\d./-])", text)]
        far = next((n for n in numbers if 1000 <= n <= 400000), None)
        if s["kind"] == "receipt" and not fuel:
            continue
        out.append({"id": s["id"], "name": s["name"], "at": (data.get("date") or s["occurred_at"] or s["added_at"])[:10], "dated": bool(data.get("date") or s["occurred_at"]), "guess": "fuel" if fuel else "odometer", "gallons": gallons, "amount": -data["amount"] if data.get("amount") else None, "odometer": None if fuel else far})
    return out


def payments_near(conn, day, amount=None):
    """Payments from the days around, the same amount first. For tying a receipt to what the bank says."""
    found = rows(conn, f"SELECT i.id, i.date, i.amount, i.merchant, i.category FROM item i WHERE {LIVE} AND i.amount<0 AND ABS(julianday(i.date)-julianday(?))<=6", day)
    return sorted(found, key=lambda i: (amount is None or -i["amount"] != amount, i["category"] != "Fuel", abs((date.fromisoformat(i["date"]) - date.fromisoformat(day)).days), i["id"]))[:12]
