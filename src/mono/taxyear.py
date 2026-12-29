"""One calendar year as a tax return asks about it: what came in, what was sold, what was put in, and what may count against it.

A summary of what is here, not a tax return: which figures count, and for whom, isn't judged. Every figure says what it rests on.
"""
import re
from collections import defaultdict
from datetime import date

from . import car, coins, contributions, investments, prices, regular
from .db import one, rows
from .ledger import _items

CAME = {"Interest earned": "Interest", "Dividends": "Dividends", "Tax refund": "Tax refunds received"}
MAY_COUNT = {
    "Giving": ("Donations",),
    "Health": ("Health insurance", "Dental and vision insurance", "Doctor", "Dentist", "Eye care", "Prescriptions", "Hospital", "Therapy", "Medical supplies", "Health"),
    "Home": ("Property tax", "Mortgage"),
    "Education": ("Tuition", "Books and materials", "Exam and licence fees"),
    "Children": ("Childcare",),
    "Work and business": ("Business supplies", "Business equipment", "Business services", "Self-employment tax"),
    "Taxes paid outside pay": ("Federal tax", "State and local tax", "Tax preparation"),
}
FORM = re.compile(r"\b(w-?2|1099(?:-[a-z]+)?|1098(?:-[a-z])?|1040|5498|1095(?:-[a-z])?)\b", re.I)


def _row(name, amount, sure, says="", go=None, count=None, rough=False):
    """rough: worked out or incomplete, rather than only not proven yet."""
    return {"name": name, "amount": amount, "sure": sure, "says": says, "go": go, "count": count, "rough": rough}


def _summed(name, items, go):
    """Items under one name. Sure only when every one is proven or confirmed."""
    open_ = sum(not i["true"] for i in items)
    return _row(name, sum(i["amount"] for i in items), not open_, f"{open_} of {len(items)} not proven yet" if open_ else "", go, len(items))


def _pay(conn, year):
    slips = [s for s in regular.stubs(conn) if s["date"][:4] == year]
    if not slips:
        return []
    marks, taken = ",".join("?" * len(slips)), defaultdict(int)
    for x in rows(conn, f"SELECT name, amount FROM detail WHERE table_title='Taken off' AND amount IS NOT NULL AND name NOT LIKE '%year to date' AND source_id IN ({marks})", *(s["source_id"] for s in slips)):
        taken[x["name"]] += abs(x["amount"])
    gross, bare = [s["gross"] for s in slips if s["gross"]], sum(not s["gross"] for s in slips)
    first, last = min(s["date"] for s in slips), max(s["date"] for s in slips)
    whole = f"{len(slips)} stubs, paid {first} to {last}" + (f". {bare} without a gross figure" if bare else "")
    return [_row("Gross pay", sum(gross), not bare, whole, ["documents", None], len(slips)), *(_row(k, -v, True, "Taken off on those stubs") for k, v in sorted(taken.items(), key=lambda t: -t[1])),
            _row("Paid out to you", sum(s["net"] for s in slips), True)]


def _sales(conn, year, every):
    out = []
    held = coins.overview(conn)["coins"] if one(conn, "SELECT id FROM coin_move LIMIT 1") else []
    for c in held:
        if g := next((g for g in c["gains"] if str(g["year"]) == year), None):
            if not c["cash"]:
                out.append(_row(f"{c['symbol']} sold or spent, gain", g["gain"], not g["incomplete"], "What some of it cost isn’t known, so the gain isn’t either" if g["incomplete"] else "Oldest coins first", ["crypto", None], rough=g["incomplete"]))
    for c in held:
        if g := next((g for g in c["income"] if str(g["year"]) == year), None):
            out.append(_row(f"{c['symbol']} earned as rewards", g["value"], c["sure"], "At its value on the day", ["crypto", None]))
    for a in rows(conn, "SELECT id, name, pile FROM account WHERE type='investment' AND archived=0 ORDER BY name"):
        mine = [t for t in every if t["account_id"] == a["id"] and t["day"][:4] == year]
        inside = a["pile"] in ("retire", "retirement") or bool(re.search(r"\bira\b|401|403|\broth\b|retirement|\bhsa\b", a["name"], re.I))
        for means, word in (("income", "dividends and interest"), ("sell", "sold, before what it cost")):
            total = sum(t["amount"] or 0 for t in mine if t["means"] == means)
            if total:
                out.append(_row(f"{a['name']}: {word}", total, True, "Inside a retirement account, so usually not on this year’s return" if inside else "The broker’s 1099 has what it cost" if means == "sell" else "", ["investments", None]))
    return out


def _put_in(conn, year, slips):
    out = [_row(f"{x['name']}, from pay", -x["amount"], True, "From your stubs", ["retire", None]) for x in slips if x["amount"] < 0 and re.search(r"ira|401|403|retire|pension|hsa", x["name"], re.I)]
    y = next((y for y in contributions.overview(conn)["years"] if str(y["year"]) == year), None)
    if y and y["count"]:
        out.append(_row("IRA contributions for this year", y["total"], y["seen"] == y["count"], f"{y['seen']} of {y['count']} also seen at the bank" + (f". Yearly limit {y['limit'] / 100:,.0f}" if y["limit"] else ""), ["steps", None], y["count"]))
    return out


def overview(conn, year=None, today=None):
    today = today or date.today().isoformat()
    found = [i for i in _items(conn, "0000", "9999") if i["currency"]]
    years = sorted({i["date"][:4] for i in found} | {s["date"][:4] for s in regular.stubs(conn)}, reverse=True)
    if not years:
        return {"years": [], "year": None, "parts": [], "forms": []}
    if year not in years:                           # last year until its return is due with all extensions, then this one
        year = next((y for y in years if y < today[:4]), years[0]) if today[5:] < "10-16" else years[0]
    mine, by = [i for i in found if i["date"][:4] == year], defaultdict(list)
    loans = {a["id"]: a["name"] for a in rows(conn, "SELECT id, name FROM account WHERE type='loan'")}
    for i in mine:
        if i["account_id"] not in loans:
            by[i["category"]].append(i)
    go = lambda category: ["ledger", {"category": category, "year": int(year)}]
    slips = _pay(conn, year)
    if by.get("Pay"):                               # what the bank got, beside the stubs: it shows when some of those are missing
        n, have = len(by["Pay"]), slips[0]["count"] if slips else 0
        slips.append(_summed("Pay as it arrived at your bank", by["Pay"], go("Pay")) | {"says": f"{n} deposits, after taxes" + (f", but only {have} stub{'s' if have != 1 else ''}, so the figures above are too low" if 0 < have < n else "" if have else ". No stubs for this year, so what was taken off isn’t known")})
    came = [_summed(word, by[c], go(c)) for c, word in CAME.items() if by.get(c)]
    against = [_summed(c, by[c], go(c)) | {"group": g} for g, names in MAY_COUNT.items() for c in names if by.get(c)]
    for a, name in loans.items():
        l = car.loan(conn, a)
        interest = sum(p["interest"] for p in l["payments"] if p["date"][:4] == year)
        guessed = sum(p["interest"] for p in (l["before"] or {}).get("payments", []) if p["date"][:4] == year)
        if interest or guessed:
            against.append(_row(f"{name}: interest paid", -(interest + guessed), not guessed and l["agrees"] is True, "Partly worked out, not from statements" if guessed else "" if l["agrees"] else "The statements don’t cover every payment", ["loan", a], rough=bool(guessed)) | {"group": "Loans"})
    tax = next((y for y in prices.taxes(conn)["years"] if y["year"] == year), None)
    if tax:
        against.append(_row("Sales tax", -(tax["read"] + tax["worked_out"]), not tax["worked_out"], "Mostly worked out from each place’s rate" if tax["worked_out"] else "From receipts", ["prices", None], rough=bool(tax["worked_out"])) | {"group": "Taxes paid outside pay"})
    forms = [{"id": s["id"], "name": s["name"], "form": (m := FORM.search(f"{s['name']} {(s['text'] or '')[:3000]}")) and m[1].upper()} for s in rows(conn, "SELECT id, name, text FROM source WHERE kind='tax' AND substr(occurred_at,1,4)=? ORDER BY name", year)]
    parts = [("pay", "Pay", "From your paycheck stubs. The W-2 from your employer has the final figures.", slips), ("came", "Interest, dividends and refunds", "As they arrived in your accounts.", came),
             ("sold", "Investments and crypto", "", _sales(conn, year, investments.trades(conn))), ("put", "Put into retirement", "", _put_in(conn, year, slips)),
             ("against", "What may count against it", "Kinds of spending a return can ask about. Whether they count for you depends on rules this page doesn’t judge.", against)]
    none = sum(i["amount"] < 0 for i in by.get("Uncategorised", []))
    return {"years": years, "year": year, "over": year < today[:4], "parts": [{"key": k, "title": t, "note": n, "rows": r} for k, t, n, r in parts if r], "forms": forms, "uncategorised": none}
