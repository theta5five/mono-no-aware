"""Which step of the well-known saving guides you are on, filled in from what is here. Worked out anew each time; only answers are stored.

A comparison with published rules of thumb, not advice. Each step says what it rests on. Where no record can tell, it asks, and until
then it says so instead of guessing. Looked up on 2026-12-27:
- The Money Guy Show, Financial Order of Operations: moneyguy.com/guide/foo. When a loan counts as high-interest, by age: 6% in your
  twenties, 5% in your thirties, 4% in your forties, any student loan from 50 on; card debt always.
- Ramsey Solutions, The 7 Baby Steps: ramseysolutions.com/dave-ramsey-7-baby-steps
- Fidelity, 60/30/10 + 15: fidelity.com/viewpoints/personal-finance/spending-and-saving
- Limits a year: irs.gov
"""
import re
from datetime import date, timedelta

from . import contributions, retire, standing
from .db import one, rows
from .ledger import _items
from .retire import months_between

SIMPLE = {2024: 1600000, 2025: 1650000, 2026: 1700000, 2027: 1750000}
PLAN401 = {2024: 2300000, 2025: 2350000, 2026: 2450000}
HSA = {2026: (440000, 875000), 2027: (450000, 900000)}          # for one person, for a family
STARTER = 100000                                                # Ramsey's first step
ASKS = {
    "deductible": {"kind": "money", "ask": "The highest deductible on your insurance: car, health, renters or home"},
    "match": {"kind": "percent", "ask": "Up to what percent of your pay your employer matches", "help": "A SIMPLE IRA usually matches up to 3%."},
    "hsa": {"kind": "choice", "ask": "Whether your health plan lets you use an HSA", "options": [["no", "No"], ["self", "Yes, for me"], ["family", "Yes, for a family"]]},
    "children": {"kind": "choice", "ask": "Whether you save for a child’s education", "options": [["no", "No"], ["yes", "Yes"]]},
    "home": {"kind": "choice", "ask": "Whether you have a mortgage", "options": [["no", "No"], ["yes", "Yes"], ["paid", "My home is paid off"]]},
}
DONE, PART, NOT, ASK, SKIP = "done", "part", "not", "ask", "skip"


def cash(v):
    return f"${v / 100:,.0f}"


def answers(conn):
    return {r["key"]: r["value"] for r in rows(conn, "SELECT key, value FROM step_answer")}


def high_rate(age):
    """From what yearly rate The Money Guy Show counts a loan as high-interest debt."""
    return 6 if age is None or age < 30 else 5 if age < 40 else 4 if age < 50 else 0


def debts(conn, told, table, today):
    """What is owed on loans, with the yearly rate the interest charged comes to, and cards that charge interest."""
    since, out = (date.fromisoformat(today) - timedelta(days=100)).isoformat(), []
    for a in table:
        if a["type"] not in ("loan", "credit"):
            continue
        charged = [-r["amount"] for r in rows(conn, "SELECT amount FROM item WHERE account_id=? AND category='Interest paid' AND amount<0 AND date>? AND status IN ('confirmed','unconfirmed') AND held_for IS NULL ORDER BY date DESC", a["id"], since)]
        owed = max(-a["values"][-1]["amount"], 0) if a["values"][-1] else 0
        if a["type"] == "credit":
            if owed:
                out.append({"id": a["id"], "name": a["name"], "type": "credit", "owed": owed, "rate": None, "carried": bool(charged), "by": None})
        elif owed:
            said = told.get(f"rate:{a['id']}")
            rate = float(said) if said else round(sum(charged) / len(charged) * 1200 / owed, 1) if charged else None
            out.append({"id": a["id"], "name": a["name"], "type": "loan", "owed": owed, "rate": rate, "by": "you" if said else "interest" if charged else None, "carried": False, "home": bool(re.search(r"mortgage|\bhome\b|house", a["name"], re.I))})
    return out


def facts(conn, currency, today):
    stands = standing.overview(conn, 1, currency, today)
    told, m, r = answers(conn), stands["measures"], retire.overview(conn, today)
    plan, year = r["plan"], int(today[:4])
    age = months_between(plan["born"] + "-01", today) // 12 if plan else None
    income = r.get("income") or r["came"] or None
    ira = next((y for y in contributions.overview(conn, today)["years"] if y["year"] == year), None)
    work = r["workplace"]
    slip = bool(r["odd"] and r["odd"]["yearly"])                 # a year's amount written as a month's: the statements are used instead
    this = _items(conn, f"{year}-01-01", today)
    hsa = -sum(i["amount"] for i in this if i["category"] == "HSA contribution")
    spare = max(m["liquid"] - m["owed"], 0)
    return {"told": told, "m": m, "retire": r, "age": age, "income": income, "ira": ira, "work": work, "hsa": hsa, "cash": spare, "debts": debts(conn, told, stands["accounts"], today), "year": year, "today": today,
            "need": m.get("necessary"), "take_home": (m.get("each") or {}).get("income"), "saving": r["seen"] + (work["monthly"] if slip else r["unseen"]), "slip": slip, "gross": bool(plan and plan["income"]),
            "college": any(i["category"] == "College savings" for i in this), "mortgage": told.get("home") or ("yes" if one(conn, "SELECT 1 x FROM item WHERE category='Mortgage' AND amount<0 AND date>? AND status IN ('confirmed','unconfirmed')", f"{year - 1}-01-01") else None)}


def step(title, state, says, have=None, target=None, ask=(), go=None):
    return {"title": title, "state": state, "says": says, "have": have, "target": target, "ask": list(ask), "go": go}


def _reach(title, have, target, says, more="", **k):
    if have >= target:
        return step(title, DONE, says, have, target, **k)
    return step(title, PART if have > 0 else NOT, f"{says} {cash(target - have)} to go.{more}", have, target, **k)


def _fund(title, f, low, high, go="standing"):
    if not f["need"]:
        return step(title, ASK, "Living costs aren’t known yet. They need at least a full month of transactions.", go=go)
    a, b = f["need"] * low, f["need"] * high
    says = f"{low} to {high} months of necessary spending is {cash(a)} to {cash(b)}. You have {cash(f['cash'])} within reach after the cards are paid, which is {f['cash'] / f['need']:.1f} months."
    return step(title, DONE if f["cash"] >= a else PART if f["cash"] else NOT, says + (" That is past the upper end." if f["cash"] > b else ""), f["cash"], a, go=go)


def _debt(title, f, picked, none, go="accounts"):
    if not picked:
        return step(title, DONE, none, go=go)
    owed = sum(d["owed"] for d in picked)
    return step(title, NOT, f"{cash(owed)} left: " + ", ".join(f"{d['name']} {cash(d['owed'])}" + (f" at {d['rate']}%" if d["rate"] is not None else "") for d in picked) + ".", go=go)


def _share(title, f, percent):
    if not f["income"]:
        return step(title, ASK, "Your income isn’t known yet. Write it under Retirement.", go="retire")
    have, want = f["saving"], round(f["income"] * percent / 1200)
    says = f"You save {cash(have)} a month, {have * 1200 / f['income']:.0f}% of {'your income' if f['gross'] else 'what came in, which is after tax'}. {percent}% is {cash(want)}."
    says += " The amount from your pay is taken from the plan’s statements, as the one typed under Retirement looks like a year’s." if f["slip"] else ""
    return step(title, DONE if have >= want else PART if have else NOT, says, have, want, go="retire")


def _college(title, f):
    said = f["told"].get("children")
    if said == "no":
        return step(title, SKIP, "You said there is no child’s education to save for.", ask=["children"])
    if f["college"]:
        return step(title, PART, "Payments into college savings are here this year. How much is enough depends on the child’s age and the school.", ask=["children"])
    return step(title, NOT if said else ASK, "Nothing went into college savings this year." if said else "No payments into college savings are here. Say whether this is one of your steps.", ask=["children"])


def _home(title, f):
    has = f["mortgage"]
    if has in ("no", "paid"):
        return step(title, DONE if has == "paid" else SKIP, "Your home is paid off." if has == "paid" else "You said you have no mortgage.", ask=["home"])
    return step(title, NOT if has else ASK, "A mortgage is still being paid." if has else "No mortgage payment is here. Say whether you have one.", ask=["home"])


def moneyguy(f):
    told, year = f["told"], f["year"]
    line, need = high_rate(f["age"]), told.get("deductible")
    out = [_reach("Deductibles covered", f["cash"], int(need), f"Your highest deductible is {cash(int(need))}. You have {cash(f['cash'])} within reach.", ask=["deductible"]) if need else
           step("Deductibles covered", ASK, f"You have {cash(f['cash'])} within reach. Write your highest insurance deductible to compare.", ask=["deductible"])]
    w, most = f["work"], float(told["match"]) if told.get("match") else 3 if f["work"] and f["work"]["simple"] else None
    if not w:
        out.append(step("Employer match", ASK, "No payments from your pay into a workplace plan are here. Its statements fill this in.", ask=["match"], go="investments"))
    elif not most or not f["income"]:
        out.append(step("Employer match", ASK, f"Your employer put in {cash(w['employer'])} over 12 months, beside {cash(w['own'])} of yours. How far the match goes isn’t known.", ask=["match"]))
    else:
        share, says = w["own"] * 100 / f["income"], f"Over 12 months {cash(w['own'])} came out of your pay and your employer added {cash(w['employer'])}. Yours is {w['own'] * 100 / f['income']:.1f}% of income; the match is taken to end at {most:g}%{'' if told.get('match') else ', as SIMPLE IRAs usually do'}."
        out.append(step("Employer match", DONE if share >= most * .95 else PART if w["employer"] else NOT, says, w["own"], round(f["income"] * most / 100), ask=["match"], go="investments"))
    loans = [d for d in f["debts"] if d["type"] == "loan" and not d.get("home")]
    bad, blank = [d for d in f["debts"] if d["carried"] or (d["type"] == "loan" and not d.get("home") and d["rate"] is not None and d["rate"] >= line)], [d for d in loans if d["rate"] is None]
    cards = [d for d in f["debts"] if d["type"] == "credit" and not d["carried"]]
    note = f" At your age the show counts loans from {line}% on." if f["age"] is not None else " The show’s line depends on your age, which goes under Retirement. Until then 6% is used."
    high = _debt("High-interest debt", f, bad, "No card charged interest in the last 100 days" + (f"; the {cash(sum(c['owed'] for c in cards))} on cards now is taken to be paid in full" if cards else "") + ("." if not loans else f", and no loan costs {line}% or more a year." if not blank else "."))
    if blank and not bad:
        high |= {"state": ASK, "says": f"The rate of {', '.join(d['name'] for d in blank)} isn’t known."}
    out.append(high | {"says": high["says"] + note, "ask": [f"rate:{d['id']}" for d in loans]})
    out.append(_fund("Emergency reserves", f, 3, 6))
    ira, room, hsa = f["ira"], contributions.limit(year), told.get("hsa")
    if ira and ira["limit"]:
        put, room = ira["total"], ira["limit"]
        says = f"{cash(put)} of {cash(room)} went into IRAs for {year}."
    else:
        put, says = 0, f"No payments into an IRA for {year} are here." + (f" The limit is {cash(room)}." if room else "")
    full = room and put >= room * .99
    if hsa in ("self", "family") and year in HSA:
        top = HSA[year][hsa == "family"]
        full, says = full and f["hsa"] >= top * .99, says + f" {cash(f['hsa'])} of {cash(top)} went into an HSA."
        put, room = put + f["hsa"], (room or 0) + top
    out.append(step("Roth IRA and HSA", DONE if full else PART if put else NOT, says + ("" if hsa else " Say whether an HSA is open to you."), put, room, ask=["hsa"], go="investments"))
    top = (SIMPLE if w and w["simple"] else PLAN401).get(year)
    if w and top:
        out.append(step("Max out the workplace plan", DONE if w["own_year"] >= top * .99 else PART if w["own_year"] else NOT, f"{cash(w['own_year'])} of your own pay went in this year. The limit for a {'SIMPLE IRA' if w['simple'] else '401(k)'} under 50 is {cash(top)}, without the employer’s part.", w["own_year"], top, go="investments"))
    else:
        out.append(step("Max out the workplace plan", ASK, "No workplace plan’s statements for this year are here." if not w else f"The limit for {year} isn’t known to the app yet.", go="investments"))
    out.append(_share("Hyper-accumulation: 25% of income", f, 25))
    out.append(_college("Prepaid future expenses", f))
    low = [d for d in loans if d not in bad]
    last = _debt("Low-interest debt", f, low, "No other loans are here.")
    if f["mortgage"] == "yes":
        last |= {"state": NOT, "says": last["says"] + " The mortgage belongs here too."}
    out.append(last | {"ask": ["home"]})
    return out


def ramsey(f):
    loans = [d for d in f["debts"] if (d["type"] == "loan" and not d.get("home")) or d["carried"]]
    return [_reach("$1,000 starter emergency fund", f["cash"], STARTER, f"You have {cash(f['cash'])} within reach."),
            _debt("Pay off all debt except the house, smallest first", f, sorted(loans, key=lambda d: d["owed"]), "No loans, and no card that charges interest."),
            _fund("3 to 6 months of expenses", f, 3, 6), _share("15% of household income for retirement", f, 15), _college("Children’s college", f), _home("Pay off the home early", f),
            step("Build wealth and give", SKIP, "Comes after all the others. There is nothing to measure.")]


def fidelity(f):
    m, got = f["m"], f["take_home"]
    if not got or got <= 0:
        return [step("60/30/10 of take-home pay", ASK, "Income of the last full months isn’t known yet.", go="standing")]
    each = m["each"]
    must, nice = m["necessary"], each["choice"] + each["unsorted"]
    line = lambda title, v, p, under: step(title, DONE if (v <= got * p / 100 if under else v >= got * p / 100) else PART if v > 0 and not under else NOT, f"{cash(v)} a month, {v * 100 / got:.0f}% of take-home pay. The guide says {'at most' if under else 'at least'} {p}%, {cash(got * p / 100)}.", v, round(got * p / 100), go="standing")
    return [line("Must-haves: up to 60%", must, 60, True), line("Nice-to-haves: up to 30%", nice, 30, True), line("Near-term savings: 10%", max(got - must - nice - max(f["retire"]["seen"], 0), 0), 10, False) | {"note": "What is left after spending and investing"}, _share("Retirement: 15% before tax", f, 15)]


def sizes(f):
    """What different sources call enough for emergencies."""
    n, need = f["need"], f["told"].get("deductible")
    out = [{"who": "Ramsey, to start with", "says": "$1,000", "amount": STARTER}]
    if need:
        out.append({"who": "The Money Guy Show, to start with", "says": "Your highest deductible", "amount": int(need)})
    if n:
        out += [{"who": "The Money Guy Show, Ramsey, Fidelity", "says": "3 months", "amount": n * 3}, {"who": "The same, on one income or with varying pay", "says": "6 months", "amount": n * 6},
                {"who": "Suze Orman", "says": "8 months, better 12", "amount": n * 8}, {"who": "Your own choice", "says": f"{f['m']['buffer_months']:g} months", "amount": round(n * f["m"]["buffer_months"])}]
    return [x | {"months": round(x["amount"] / n, 1) if n else None, "there": f["cash"] >= x["amount"]} for x in sorted(out, key=lambda x: x["amount"])]


def overview(conn, currency="USD", today=None):
    today = today or date.today().isoformat()
    f = facts(conn, currency, today)
    guides = [{"key": "moneyguy", "name": "The Money Guy Show", "what": "Financial Order of Operations", "url": "https://moneyguy.com/guide/foo/", "ordered": True, "steps": moneyguy(f)},
              {"key": "ramsey", "name": "Dave Ramsey", "what": "The 7 Baby Steps", "url": "https://www.ramseysolutions.com/dave-ramsey-7-baby-steps", "ordered": True, "steps": ramsey(f)},
              {"key": "fidelity", "name": "Fidelity", "what": "60/30/10 of take-home pay, and 15% before tax", "url": "https://www.fidelity.com/viewpoints/personal-finance/spending-and-saving", "ordered": False, "steps": fidelity(f)}]
    for g in guides:
        g["at"] = next((n for n, s in enumerate(g["steps"]) if s["state"] in (PART, NOT)), None) if g["ordered"] else None
    asks = ASKS | {f"rate:{d['id']}": {"kind": "percent", "ask": f"The yearly rate of {d['name']}", "help": f"The interest charged comes to about {d['rate']}%." if d["by"] == "interest" else None} for d in f["debts"] if d["type"] == "loan"}
    return {"guides": guides, "sizes": sizes(f), "cash": f["cash"], "need": f["need"], "missing": f["m"]["missing"], "months": f["m"]["months"], "seldom": f["m"].get("seldom"), "asks": asks, "answers": f["told"], "debts": f["debts"]}


def check(key, value):
    """The stored form of an answer, or ValueError."""
    kind = "percent" if key.startswith("rate:") else ASKS[key]["kind"]
    if kind == "choice":
        if value not in [o[0] for o in ASKS[key]["options"]]:
            raise ValueError
        return value
    n = float(value)
    if not 0 <= n <= (100 if kind == "percent" else 10 ** 9):
        raise ValueError
    return str(int(n)) if kind == "money" else f"{n:g}"
