"""What was put into IRAs for each tax year, beside the yearly limit, and what proves it.

Three things are compared: the deposits on the broker's statements, the year's total the broker prints itself, and the payments that left
the bank. A deposit counts for the tax year the broker names in its row, else for the year it was made in. Nothing is stored.
Workplace plans (SIMPLE, SEP, 401(k)) have limits of their own and don't count here. A calculator, not tax advice.
"""
import re
from datetime import date

from . import investments
from .db import one, rows

# irs.gov, "Retirement topics - IRA contribution limits" and Publication 590-A: under 50, and what is added from 50 on
LIMITS = {**dict.fromkeys(range(2013, 2019), (550000, 100000)), **dict.fromkeys(range(2019, 2023), (600000, 100000)), 2023: (650000, 100000), 2024: (700000, 100000), 2025: (700000, 100000), 2026: (750000, 110000), 2027: (750000, 110000)}
TAX = 6                                             # percent of what is over, for each year it stays in
OTHER = r"\b(?:simple|sep|rollover|inherited|401|403|457)"
NAMED = r"\b(20\d\d) (?:roth |traditional )?(?:ira )?contribution"
PRINTED = re.compile(r"Contributions\s+applied\s*to\s*year[. ]*((?:\s*\$[\d,]+\.\d\d)+)\s*$", re.I)
apart = investments.apart
month = lambda d: d[:7]


def _iras(conn, every):
    named = {t["account_id"] for t in every if re.search(NAMED, t["name"] or "", re.I)}
    return [a for a in rows(conn, "SELECT id, name FROM account WHERE type='investment' ORDER BY name") if not re.search(OTHER, a["name"], re.I) and (re.search(r"\bira\b", a["name"], re.I) or a["id"] in named)]


def _printed(conn, ids):
    """{tax year: (total, day, source)}: the latest total the broker prints for each year."""
    out = {}
    parts = {(n["source_id"], n["account_id"]) for n in rows(conn, "SELECT source_id, account_id FROM section WHERE account_id IS NOT NULL")}     # one file, several accounts
    for s in rows(conn, "SELECT id, account_id, occurred_at, text FROM source WHERE text LIKE '%ontributions%' AND occurred_at IS NOT NULL ORDER BY occurred_at, id"):
        if s["account_id"] not in ids and not any((s["id"], i) in parts for i in ids):
            continue
        lines = s["text"].splitlines()
        for n, l in enumerate(lines):
            if m := PRINTED.search(l):
                sums = [round(float(x.replace(",", "")) * 100) for x in re.findall(r"[\d,]+\.\d\d", m[1])]
                years = next((y for x in reversed(lines[max(0, n - 8):n]) if re.fullmatch(r"(?:20\d\d\s*)+", x.strip()) and len(y := x.split()) == len(sums)), [])
                out |= {int(y): (v, s["occurred_at"], s["id"]) for y, v in zip(years, sums)}
                break
    return out


def _bank(conn, found):
    """Which deposits were seen leaving another account: each payment stands for one."""
    if not found:
        return {}
    paid = rows(conn, "SELECT i.id, i.date, i.amount FROM item i JOIN account a ON a.id=i.account_id WHERE i.status NOT IN ('rejected','merged') AND i.amount<0 AND a.type IN ('checking','savings') "
                      "AND i.amount IN (%s)" % ",".join(str(-a) for a in {t["amount"] for t in found}))
    out = {}
    for t in found:
        near = [p for p in paid if -p["amount"] == t["amount"] and apart(p["date"], t["day"]) <= 7]
        if near:
            hit = min(near, key=lambda p: apart(p["date"], t["day"]))
            paid.remove(hit)
            out[t["id"]] = hit
    return out


def _missing(mine, year, first, today):
    """Months of a regular year without a payment. One that slipped a few days into the next month isn't missing."""
    count = lambda m: sum(month(t["day"]) == f"{year}-{m:02}" for t in mine)
    if len(mine) < 6:
        return []
    return [f"{year}-{m:02}" for m in range(1, 13) if month(first) <= f"{year}-{m:02}" < month(today) and not count(m) and not (m < 12 and count(m + 1) > 1 and len({t["amount"] for t in mine if month(t["day"]) == f"{year}-{m + 1:02}"}) == 1)]


def limit(year, born=None):
    """The most for all IRAs together, or None for a year whose limit the app doesn't know."""
    if year not in LIMITS:
        return None
    base, more = LIMITS[year]
    return base + (more if born and year - int(born[:4]) >= 50 else 0)


def overview(conn, today=None):
    today = today or date.today().isoformat()
    this, every = int(today[:4]), investments.trades(conn)
    iras = _iras(conn, every)
    ids = {a["id"] for a in iras}
    put = [t for t in every if t["account_id"] in ids and t["means"] == "deposit" and t["amount"] and re.search("contribution", f"{t['action']} {t['name'] or ''}", re.I)]
    if not put:
        return {"accounts": iras, "years": []}
    plan = one(conn, "SELECT born FROM retirement ORDER BY id DESC LIMIT 1")
    born, printed, bank = plan and plan["born"], _printed(conn, ids), _bank(conn, put)
    by = {}
    for t in put:
        named = re.search(NAMED, t["name"] or "", re.I)
        by.setdefault(int(named[1]) if named else int(t["day"][:4]), []).append({"day": t["day"], "amount": t["amount"], "source_id": t["source_id"], "source": t["source"], "named": bool(named), "bank": bank.get(t["id"])})
    out, over = [], 0
    for year in range(min(by), max(max(by), this) + 1):
        mine, most = by.get(year, []), limit(year, born)
        total, says = sum(t["amount"] for t in mine), printed.get(year)
        row = {"year": year, "total": total, "limit": most, "count": len(mine), "deposits": mine, "seen": sum(bool(t["bank"]) for t in mine), "until": f"{year + 1}-04-15",
               "missing": _missing(mine, year, put[0]["day"], today)}
        if says:
            then = sum(t["amount"] for t in mine if t["day"] <= says[1])
            row["printed"] = {"total": says[0], "as_of": says[1], "source_id": says[2], "agrees": then == says[0], "off": then - says[0]}
        if most:
            room = most - total
            row |= {"over": max(-room, 0), "unused": max(room, 0), "carried": over}
            # What is over stays over until taken out, or until a later year leaves room for it
            over = max(over + total - most, 0)
            row["left"] = over
            so_far = 0
            for t in mine:
                so_far += t["amount"]
                if so_far > most:
                    row["crossed"] = {"day": t["day"], "amount": t["amount"], "before": so_far - t["amount"],
                                      "out_since": -sum(o["amount"] for o in every if o["account_id"] in ids and o["means"] == "withdrawal" and o["amount"] and o["day"] > t["day"])}
                    break
        early = [t for t in mine if t["day"] <= f"{year}-04-15"]
        before = next((y for y in out if y["year"] == year - 1), None)
        if row.get("over") and before and before.get("unused") and early:
            row["early"] = {"amount": sum(t["amount"] for t in early), "count": len(early), "unused": before["unused"]}
        # The usual payment, if one is still to come this year
        last = mine[-3:]
        if year == this and len(last) == 3 and len({t["amount"] for t in last}) == 1 and most:
            due = [f"{year}-{m:02}" for m in range(int(last[-1]["day"][5:7]) + 1, 13)]
            if due:
                then = total + last[0]["amount"] * len(due)
                row["coming"] = {"each": last[0]["amount"], "count": len(due), "total": then, "over": max(row["carried"] + then - most, 0), "without": max(row["carried"] + total - most, 0)}
        out.append(row)
    return {"accounts": iras, "years": out[::-1], "tax": TAX}
