"""Prices: what the same thing cost before and costs now, sales tax inside payments, and inflation for the year ahead.

All of it is worked out from what is here: lines of receipts, bills that keep coming, fill-ups. Nothing changes an item.
Categories stay few; this is the closer look below them.
"""
import re
from collections import defaultdict
from datetime import date

from .categories import kinds
from .correlate import general, merchant_key
from .db import one, rows
from .ledger import _items

TAX = re.compile(r"\btax\b", re.I)
# Things sold in a shop, with sales tax in the price. Left out on purpose: groceries (mostly free of it), fuel (taxed by its own rules),
# services, repairs (only the parts are taxed), and things that are downloaded.
TAXED = {"Home improvement", "Furniture", "Appliances", "Household supplies", "Garden and yard", "Tools", "Home", "Eating out", "Coffee and snacks", "Takeout and delivery", "Alcohol and bars", "Work lunches", "Tires",
         "Toiletries", "Cosmetics", "Shopping", "Clothing and shoes", "Electronics", "Books", "Hobbies", "Sports gear", "Online shopping", "Office supplies", "Pet food", "Pet supplies", "Baby and kids supplies", "Business supplies", "Business equipment"}
ENOUGH = 3                                      # things compared before a year's figure says anything
ANCHOR = 2.5                                    # long-run consumer prices: the ten-year average in the Survey of Professional Forecasters, Philadelphia Fed, November 2026 (2.49)
LOW, HIGH = -2.0, 6.0                          # the year ahead never moves by more than this, in percent


# Inflation

def _index(conn):
    return {r["period"]: r["value"] for r in rows(conn, "SELECT period, value FROM price_index")}


def dearer(conn):
    """A function: how many times what something cost on a day it costs now, by consumer prices. 1 after the last month known.

    A year's average stands for its middle where months are missing, and between two known levels a straight line does.
    Before the first level nothing is known, so the oldest one is used."""
    seen = _index(conn)
    have = {p[:4] for p in seen if len(p) == 7}
    known = sorted([(int(p[:4]) * 12 + int(p[5:]) - 1, v) for p, v in seen.items() if len(p) == 7] + [(int(p) * 12 + 5.5, v) for p, v in seen.items() if len(p) == 4 and p not in have])

    def times(day):
        at = int(day[:4]) * 12 + int(day[5:7]) - 1
        if not known or at >= known[-1][0]:
            return 1.0
        after = next(n for n, (m, _) in enumerate(known) if m >= at)
        (m1, v1), (m2, v2) = known[max(after - 1, 0)], known[after]
        here = v2 if m2 == m1 or after == 0 else v1 + (v2 - v1) * (at - m1) / (m2 - m1)
        return known[-1][1] / here
    return times


def inflation(conn):
    """The rate for the next twelve months, in percent, and where it comes from.

    Inflation is taken to head back to its long-run rate, as central banks and forecasters do: half of what is unusual now
    is still there in the next year, and after that nothing more is added. Prices that fall lower it. It never leaves LOW to HIGH.
    """
    seen = _index(conn)
    months, years = sorted(p for p in seen if len(p) == 7), sorted(p for p in seen if len(p) == 4)
    newest = next((m for m in reversed(months) if f"{int(m[:4]) - 1}{m[4:]}" in seen), None)
    if newest:
        recent, year_ago = (seen[newest] / seen[f"{int(newest[:4]) - 1}{newest[4:]}"] - 1) * 100, newest
    elif len(years) > 1:
        recent, year_ago = (seen[years[-1]] / seen[years[-2]] - 1) * 100, years[-1]
    else:
        return None
    span = [y for y in years if int(y) >= int(years[-1]) - 10] if years else []
    long = ((seen[span[-1]] / seen[span[0]]) ** (1 / (int(span[-1]) - int(span[0]))) - 1) * 100 if len(span) > 1 else recent
    return {"rate": round(min(max((recent + ANCHOR) / 2, LOW), HIGH), 1), "anchor": ANCHOR, "recent": round(recent, 1), "as_of": year_ago, "long": round(long, 1), "years": int(span[-1]) - int(span[0]) if len(span) > 1 else 0}


def ahead(conn):
    """What the forecast uses: the rate worked out here, one the user chose, or none."""
    said = one(conn, "SELECT value FROM preference WHERE key='inflation'")
    known = inflation(conn)
    if said and said["value"] == "off":
        return {"rate": 0, "by": "off", "known": known}
    if said and said["value"] != "auto":
        return {"rate": float(said["value"]), "by": "own", "known": known}
    return {"rate": known["rate"] if known else 0, "by": "auto", "known": known}


# Sales tax

def _rates(conn):
    out = defaultdict(list)
    for r in rows(conn, "SELECT place, since, rate FROM tax_rate ORDER BY since"):
        out[r["place"]].append((r["since"], r["rate"]))
    return [(p, re.compile(rf"\b{re.escape(p)}\b", re.I), steps) for p, steps in sorted(out.items(), key=lambda x: -len(x[0]))]


def _rate_on(steps, day):
    return next((r for since, r in reversed(steps) if since <= day), None)


def taxes(conn):
    """Sales tax inside payments, by year and place. From the receipt when there is one, otherwise worked out from the place's rate that day."""
    rates, usual = _rates(conn), one(conn, "SELECT value FROM preference WHERE key='tax_place'")
    named = {p.lower(): (p, steps) for p, _, steps in rates}
    read, lined = defaultdict(int), {}
    for r in rows(conn, "SELECT l.item_id, n.record_id, n.description, n.amount, r.data FROM line n JOIN link l ON l.record_id=n.record_id JOIN record r ON r.id=n.record_id WHERE l.status!='rejected' AND r.role='receipt'"):
        lined[r["item_id"]] = lined.get(r["item_id"]) or '"adds_up": true' in r["data"]
        if TAX.search(r["description"]):
            read[r["item_id"]] += r["amount"]
    no = {r["key"] for r in rows(conn, "SELECT key FROM dismissal WHERE key LIKE 'notax:%'")}
    found, unknown, cities = [], {"count": 0, "amount": 0}, None
    for i in _items(conn, "0000", "9999"):
        if i["id"] in read or lined.get(i["id"]):
            if read.get(i["id"]):
                place = next((p for p, pat, _ in rates if pat.search(i["merchant"])), None)
                found.append((i, place or "Place not known", -read[i["id"]], None, "receipt"))
            continue
        if i["category"] not in TAXED or f"notax:{i['id']}" in no:
            continue
        place, steps = next(((p, s) for p, pat, s in rates if pat.search(i["merchant"])), (None, None))
        by = "name"
        if not place and named:                         # the shop's city, even where this payment doesn't write it
            if cities is None:
                from . import bought
                cities = {x["id"]: x["city"].split(",")[0].lower() for x in bought.everything(conn)[0] if x["city"] and x["how"] == "there"}
            if cities.get(i["id"]) in named:
                (place, steps), by = named[cities[i["id"]]], "shop"
        if not place and usual and usual["value"].lower() in named:
            (place, steps), by = named[usual["value"].lower()], "usual"
        rate = _rate_on(steps, i["date"]) if place else None
        if rate is None:
            if i["amount"] < 0:                         # money back isn't something to find a rate for
                unknown = {"count": unknown["count"] + 1, "amount": unknown["amount"] - i["amount"]}
            continue
        found.append((i, place, round(-i["amount"] * rate / (100 + rate)), rate, by))
    years, places = {}, {}
    for i, place, tax, rate, by in found:
        y = years.setdefault(i["date"][:4], {"year": i["date"][:4], "read": 0, "worked_out": 0, "count": 0})
        y["read" if by == "receipt" else "worked_out"] += tax
        y["count"] += 1
        p = places.setdefault(place, {"place": place, "tax": 0, "spent": 0, "count": 0})
        p["tax"], p["spent"], p["count"] = p["tax"] + tax, p["spent"] - i["amount"], p["count"] + 1
    return {"years": sorted(years.values(), key=lambda y: y["year"], reverse=True), "places": sorted(places.values(), key=lambda p: -p["tax"]), "unknown": unknown, "usual": usual and usual["value"], "taxed": sorted(TAXED),
            "items": [{"id": i["id"], "date": i["date"], "merchant": i["merchant"], "category": i["category"], "amount": i["amount"], "place": place, "tax": tax, "rate": rate, "by": by} for i, place, tax, rate, by in found[:200]],
            "rates": rows(conn, "SELECT id, place, since, rate FROM tax_rate ORDER BY place, since")}


# Prices

def _thing(text):
    """The name of a thing on a receipt, without its numbers: 'KROGER MLK 2% 0011110' and 'Kroger mlk 2%' are the same."""
    return " ".join(w for w in re.sub(r"[^a-z0-9%. ]", " ", text.lower()).split() if not re.fullmatch(r"[\d.]{4,}", w))


def _steady(paid):
    """Whether what was paid is a price that sometimes changes, and not an amount that is different each time."""
    return sum(abs(a - b) > 1 for a, b in zip(paid, paid[1:])) <= len(paid) / 4


def things(conn):
    """Everything bought more than once whose price can be compared, the largest spending first."""
    out, groups = [], defaultdict(list)
    receipts = rows(conn, "SELECT n.description, n.quantity, n.amount, i.id item_id, i.date, i.merchant, i.category FROM line n JOIN link l ON l.record_id=n.record_id JOIN record r ON r.id=n.record_id JOIN item i ON i.id=l.item_id "
                    "WHERE l.status!='rejected' AND r.role='receipt' AND i.merged_into IS NULL AND i.status!='rejected' AND n.amount<0 ORDER BY i.date")
    for r in receipts:
        if not TAX.search(r["description"]) and len(name := _thing(r["description"])) > 2:
            groups[merchant_key(r["merchant"]), name].append((r["date"], -r["amount"] / (r["quantity"] or 1), -r["amount"], r))
    for (shop, name), found in groups.items():
        if len({f[0] for f in found}) > 1:
            out.append(_row(found[0][3]["description"], found[0][3]["merchant"], "receipt", [(d, p) for d, p, _, _ in found], sum(s for _, _, s, _ in found), found[-1][3]["item_id"]))
    for a in rows(conn, "SELECT id, name FROM asset"):
        found = rows(conn, "SELECT at, gallons, amount FROM fill WHERE asset_id=? AND amount>0 ORDER BY at", a["id"])
        if len(found) > 1:
            out.append(_row("Fuel, per gallon", a["name"], "fuel", [(f["at"][:10], f["amount"] / f["gallons"]) for f in found], sum(f["amount"] for f in found), None))
    table, bills = kinds(conn), defaultdict(list)
    for i in _items(conn, "0000", "9999"):
        if i["amount"] < 0 and i["category"] != "Uncategorised" and table.get(i["category"]) == "expense" and not general(key := merchant_key(i["merchant"])):
            bills[key].append(i)
    for group in bills.values():
        group.sort(key=lambda i: (i["date"], i["id"]))
        paid, seldom = [round(-i["amount"] / max(i["covers"] or 1, 1)) for i in group], any((i["covers"] or 1) > 1 for i in group)
        if len(group) > 1 if seldom else len(group) > 3 and _steady(paid):
            out.append(_row(group[-1]["merchant"], group[-1]["category"], "bill", [(i["date"], p) for i, p in zip(group, paid)], -sum(i["amount"] for i in group), group[-1]["id"], months=group[-1]["covers"]))
    return sorted(out, key=lambda t: -t["spent"])


def _row(name, where, by, seen, spent, item_id, months=None):
    steps = []
    for day, price in seen:
        if not steps or abs(price - steps[-1]["price"]) >= .5:
            steps.append({"on": day, "price": round(price, 1)})
    years = defaultdict(list)
    for day, price in seen:
        years[day[:4]].append(price)
    first, last = seen[0], seen[-1]
    span = (date.fromisoformat(last[0]) - date.fromisoformat(first[0])).days / 365.25
    change = (last[1] / first[1] - 1) * 100
    return {"name": name, "where": where, "by": by, "first": round(first[1], 1), "first_on": first[0], "last": round(last[1], 1), "last_on": last[0], "change": round(change, 1), "a_year": round(((last[1] / first[1]) ** (1 / span) - 1) * 100, 1) if span >= 1 else None,
            "steps": steps[-12:], "years": {y: sum(v) / len(v) for y, v in years.items()}, "spent": spent, "times": len(seen), "item_id": item_id, "months": months}


def _between(seen, a, b):
    """How much prices in the country rose from one year to the next. A year that isn't over is compared by the months it has."""
    if a in seen and b in seen:
        return (seen[b] / seen[a] - 1) * 100
    both = [m for p in seen if len(p) == 7 and p[:4] == b and f"{a}{(m := p[4:])}" in seen]
    return (sum(seen[b + m] for m in both) / sum(seen[a + m] for m in both) - 1) * 100 if len(both) > 5 else None


def index(conn, found):
    """How prices of the things you keep buying moved from year to year, each weighed by what you spent on it, beside prices in the country."""
    seen, out = _index(conn), []
    every = sorted({y for t in found for y in t["years"]})
    for a, b in zip(every, every[1:]):
        both = [t for t in found if a in t["years"] and b in t["years"]]
        if int(b) != int(a) + 1 or not both:
            continue
        weight = sum(t["spent"] for t in both)
        if (country := _between(seen, a, b)) is not None:
            country = round(country, 1)
        own = (sum(t["spent"] * t["years"][b] / t["years"][a] for t in both) / weight - 1) * 100
        out.append({"year": b, "own": round(own, 1) if len(both) >= ENOUGH else None, "things": len(both), "country": country})
    return out[::-1]


def overview(conn):
    found = things(conn)
    return {"things": [{k: v for k, v in t.items() if k != "years"} for t in found[:300]], "index": index(conn, found), "taxes": taxes(conn), "inflation": ahead(conn), "newest": max((p for p in _index(conn) if len(p) == 7), default=None),
            "receipts": one(conn, "SELECT COUNT(DISTINCT record_id) n FROM line")["n"]}
