"""What Social Security might pay in retirement, by the formula in the law. An estimate, not what the agency will decide.

Each year's earnings are raised to the wage level of the last year known, the 35 best make a monthly average, and the formula turns that into
the full amount (20 CFR 404.211 and 404.212). Starting before the full age takes some off, waiting adds some, up to 70 (404.409, 404.410, 404.313).
Everything is in today's money: average wages are taken to rise only as fast as prices, which is careful, since they have mostly risen faster.
Read on 2026-12-27: the 2027 formula, limits and the 2025 wage index in the Federal Register of 2026-10-26 (91 FR 67380); the earlier wage index
and yearly caps in tables that cite the Social Security Administration. The index and the formula agree with each other, which a test holds them to.
"""
import re
from datetime import date

from . import retire
from .db import one, rows
from .regular import stubs

# National average wage index, 1975 on
WAGES = dict(enumerate((8630.92, 9226.48, 9779.44, 10556.03, 11479.46, 12513.46, 13773.10, 14531.34, 15239.24, 16135.07, 16822.51, 17321.82, 18426.51, 19334.04, 20099.55, 21027.98, 21811.60, 22935.42, 23132.67, 23753.53,
                        24705.66, 25913.90, 27426.00, 28861.44, 30469.84, 32154.82, 32921.92, 33252.09, 34064.95, 35648.55, 36952.94, 38651.41, 40405.48, 41334.97, 40711.61, 41673.83, 42979.61, 44321.67, 44888.16, 46481.52,
                        48098.63, 48642.15, 50321.89, 52145.80, 54099.99, 55628.60, 60575.07, 63795.13, 66621.80, 69846.57, 72800.33), 1975))
# The most that counts in a year, in dollars. Earlier years have a lower cap that the app doesn't know, so nothing is cut there.
CAPS = dict(enumerate((68400, 72600, 76200, 80400, 84900, 87000, 87900, 90000, 94200, 97500, 102000, 106800, 106800, 106800, 110100, 113700, 117000, 118500, 118500, 127200, 128400, 132900, 137700, 142800, 147000, 160200, 168600, 176100, 184500, 192300), 1998))
LAST = max(WAGES)
BENDS = (134000, 807700)                       # cents a month, 2027: made from the wage index of LAST
CREDIT = 197000                                # cents earned for one credit in 2027. Four a year at most, forty in all are needed
SHORT = {"year": 2032, "percent": 78}          # Trustees' report of June 2026: when the retirement fund's reserves end, and what income then still pays


def full_age(year):
    """Months of age at which the full amount is paid, by year of birth."""
    if year >= 1960:
        return 67 * 12
    if year >= 1955:
        return 66 * 12 + 2 * (year - 1954)
    return 66 * 12 if year >= 1943 else 65 * 12 + 2 * max(min(year - 1937, 5), 0)


def part(full, start):
    """The share of the full amount paid when it starts at this age, both in months."""
    early, late = max(full - start, 0), max(min(start, 840) - full, 0)
    return 1 - min(early, 36) * 5 / 900 - max(early - 36, 0) * 5 / 1200 + late * 2 / 300


def raised(year, amount):
    """A year's earnings at the wage level of LAST, after the cap. Later years are taken as today's money."""
    amount = min(amount, CAPS.get(year, CAPS[max(CAPS)] if year > max(CAPS) else 10 ** 12) * 100)
    return amount * WAGES[LAST] / WAGES[year] if year in WAGES else amount


def amount(earned):
    """{average, full, credits} from {year: cents earned}: a monthly average of the 35 best, and the full monthly amount."""
    best = sorted((raised(y, a) for y, a in earned.items()), reverse=True)
    average = int(sum(best[:35]) / 420 / 100) * 100
    low, high = BENDS
    full = .9 * min(average, low) + .32 * max(min(average, high) - low, 0) + .15 * max(average - high, 0)
    return {"average": average, "full": int(full / 10 + 1e-6) * 10, "credits": sum(min(int(x / CREDIT), 4) for x in best)}


def from_stubs(conn):
    """{year: (gross, count)} for years whose paycheck stubs run from January to December without a gap."""
    by = {}
    for s in stubs(conn):
        if s["gross"]:
            by.setdefault(s["date"][:4], []).append((date.fromisoformat(s["date"]), s["gross"]))
    out = {}
    for y, mine in by.items():
        days = [date(int(y), 1, 1)] + sorted(d for d, _ in mine) + [date(int(y), 12, 31)]
        if max((b - a).days for a, b in zip(days, days[1:])) <= 35:
            out[int(y)] = (sum(g for _, g in mine), len(mine))
    return out


def overview(conn, today=None):
    today = today or date.today().isoformat()
    said = {r["key"][7:]: r["value"] for r in rows(conn, "SELECT key, value FROM preference WHERE key LIKE 'social.%'")}
    r = retire.overview(conn, today)
    plan, income, this = r["plan"], r.get("income"), int(today[:4])
    if not plan or not income:
        return {"plan": plan, "need": "income" if plan else "plan"}
    born, stop = plan["born"], round(plan["age"] * 12)
    birth = int(born[:4]) * 12 + int(born[5:7]) - 1
    begun = int(said["begun"]) if said.get("begun") else int(born[:4]) + 22
    typed = {e["year"]: e["amount"] for e in rows(conn, "SELECT year, amount FROM earning")}
    slips = from_stubs(conn)
    known = {y: v for y, (v, _) in slips.items() if y < this} | typed
    levels = {y: raised(y, v) for y, v in known.items() if v} | {this: raised(this, known.get(this) or income)}
    years = []
    for y in range(min([begun] + list(typed)), this + 1):
        if y in known:
            years.append({"year": y, "amount": known[y], "by": "you" if y in typed else "stubs", "count": slips[y][1] if y in slips else 0})
        elif y == this:
            years.append({"year": y, "amount": income, "by": "income"})
        else:                                       # as far above or below average pay as in the nearest year that is known
            near = min(levels, key=lambda k: (abs(k - y), -k))
            years.append({"year": y, "amount": round(levels[near] * (WAGES.get(y, WAGES[LAST]) / WAGES[LAST])) if y >= begun else 0, "by": "guess"})
    for y in years:
        y["raised"] = round(raised(y["year"], y["amount"]))
    past = {y["year"]: y["amount"] for y in years}

    def until(end):
        """Earnings when work goes on, at today's pay, up to this age in months."""
        last, spare = divmod(birth + end, 12)
        return past | {y: income for y in range(this + 1, last)} | ({last: income * spare / 12} if last > this and spare else {})

    full, ages = full_age(int(born[:4])), []
    for age in range(62, 71):
        if birth + age * 12 <= int(today[:4]) * 12 + int(today[5:7]) - 1:
            continue
        a = amount(until(min(stop, age * 12)))
        paid = int(a["full"] * part(full, age * 12) / 100 + 1e-6) * 100 if a["credits"] >= 40 else 0
        ages.append({"age": age, "monthly": paid, "part": round(part(full, age * 12) * 100, 1), "full": a["full"], "by": {str(k): paid * 12 * (k - age) for k in (80, 85, 90)}, **{k: a[k] for k in ("average", "credits")}})
    claim = int(said["claim"]) if said.get("claim") else min(max(round(plan["age"]), 62), 70)
    return {"plan": plan, "need": None, "income": income, "years": years, "ages": ages, "claim": claim, "share": float(said.get("share") or 100), "begun": begun, "begun_by": "you" if said.get("begun") else None, "full_age": full, "short": SHORT, "formula": LAST + 2,
            "worked": sum(1 for v in until(stop).values() if v), "stop": plan["age"]}


def read_statement(text):
    """{year: cents} from lines such as "2019 $41,200 $41,200" or "2019: 41,200". The first amount counts; lines for several years together are left out."""
    out, left = {}, []
    for line in text.splitlines():
        if not line.strip():
            continue
        m = re.match(r"\s*((?:19|20)\d\d)(?!\s*[-–]\s*(?:19|20)\d\d)\b[\s:,;|]*\$?\s*(\d[\d,]*(?:\.\d\d)?)(?![\d,])", line)
        if m:
            out[int(m[1])] = round(float(m[2].replace(",", "")) * 100)
        else:
            left.append(line.strip())
    return out, left
