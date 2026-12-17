"""Plain, explainable projections: repeating charges plus typical spending elsewhere."""
from calendar import monthrange
from datetime import date, timedelta
from statistics import median

from .correlate import merchant_key
from .ledger import _items, accounts

# name, shortest gap, longest gap, days per step, calendar months per step
CADENCES = [("weekly", 5, 9, 7, 0), ("every 2 weeks", 12, 16, 14, 0), ("monthly", 26, 35, 30.44, 1),
            ("quarterly", 82, 100, 91.3, 3), ("yearly", 350, 380, 365.25, 12)]


def _add_months(d, n):
    y, m = divmod(d.year * 12 + d.month - 1 + n, 12)
    return y, m + 1


def _occurrence(last, cadence, n, day):
    """The nth one after `last`. Monthly bills step by calendar month, so they never skip or double up."""
    if not cadence[4]:
        return last + timedelta(days=cadence[3] * n)
    y, m = _add_months(last, cadence[4] * n)
    return date(y, m, min(day, monthrange(y, m)[1]))


def recurring(items, newest, patience=1.5):
    groups, found = {}, []
    for i in items:
        groups.setdefault((merchant_key(i["merchant"]), i["amount"] > 0), []).append(i)
    for group in groups.values():
        group.sort(key=lambda i: i["date"])
        if len(group) < 3:
            continue
        days = [date.fromisoformat(i["date"]) for i in group]
        gaps = [(b - a).days for a, b in zip(days, days[1:])]
        cadence = next((c for c in CADENCES if all(c[1] <= g <= c[2] for g in gaps)), None)
        typical = median(i["amount"] for i in group)
        if not cadence or any(abs(i["amount"] - typical) > abs(typical) * .3 for i in group):
            continue
        if (newest - days[-1]).days > cadence[3] * patience:
            continue                                   # it stopped
        found.append({"merchant": group[-1]["merchant"], "category": group[-1]["category"], "cadence": cadence[0],
                      "steps": (days[-1], cadence, max(d.day for d in days) if cadence[4] else 0),
                      "amount": round(typical), "next": _occurrence(days[-1], cadence, 1, max(d.day for d in days)).isoformat(), "seen": len(group),
                      "confirmed": all(i["status"] == "confirmed" for i in group), "item_ids": [i["id"] for i in group]})
    return sorted(found, key=lambda r: r["amount"])


def project(conn, months=6, trust="all", currency="USD", today=None, asset_id=None):
    today = today or date.today()
    start = date(*_add_months(today, -12), 1)
    items = [i for i in _items(conn, start.isoformat(), today.isoformat(), trust, asset_id)
             if i["currency"] == currency and i["category"] != "Transfer"]
    if not items:
        return {"ready": False, "why": "No items to learn from yet.", "recurring": [], "categories": [], "months": []}
    newest = max(date.fromisoformat(i["date"]) for i in items)
    repeats = recurring(items, newest)
    fixed = {i for r in repeats for i in r["item_ids"]}
    first = min(i["date"] for i in items)[:7]
    # Only whole months teach anything: skip the first partial one and the current one.
    history, y_m = [], date.fromisoformat(min(i["date"] for i in items))
    for n in range(1 if y_m.day > 7 else 0, 13):
        y, m = _add_months(y_m, n)
        if (key := f"{y}-{m:02}") >= today.isoformat()[:7] or key > newest.isoformat()[:7]:
            break
        history.append(key)
    cats = {}
    for i in items:
        if i["id"] not in fixed and i["date"][:7] in history:
            cats.setdefault(i["category"], {}).setdefault(i["date"][:7], []).append(i["amount"])
    typical = []
    for cat, by_month in cats.items():
        totals = [sum(by_month.get(m, [])) for m in history]
        typical.append({"category": cat, "expected": round(sum(totals) / len(totals)), "best": max(totals), "worst": min(totals), "months": len(totals)})
    typical.sort(key=lambda c: c["expected"])
    cash = [a for a in accounts(conn, today.isoformat()) if a["type"] in ("checking", "savings", "cash", "credit") and a["currency"] == currency]
    known = [a for a in cash if a["estimate"] is not None]
    opening = sum(a["estimate"] for a in known) if known and not asset_id else None
    out, mid, low, high = [], opening, opening, opening
    for n in range(0, months + 1):
        y, m = _add_months(today, n)
        begin, (ny, nm) = date(y, m, 1), _add_months(today, n + 1)
        end, share = date(ny, nm, 1), 1.0
        if n == 0:                                     # only what's left of this month
            begin = today + timedelta(days=1)
            share = (end - begin).days / (end - date(y, m, 1)).days
        fixed_total = 0
        for r in repeats:
            last, cadence, day = r["steps"]
            n_due = 1
            while (due := _occurrence(last, cadence, n_due, day)) < end:
                fixed_total += r["amount"] if due >= begin else 0
                n_due += 1
        exp, lo, hi = (fixed_total + round(share * sum(c[k] for c in typical)) for k in ("expected", "worst", "best"))
        if opening is not None:
            mid, low, high = mid + exp, low + lo, high + hi
        out.append({"month": f"{y}-{m:02}", "partial": n == 0, "fixed": fixed_total, "expected": exp, "low": lo, "high": hi,
                    "balance": mid, "balance_low": low, "balance_high": high})
    for r in repeats:
        del r["steps"]
    return {"ready": bool(history), "why": None if history else "Needs at least one full calendar month of items.",
            "recurring": repeats, "categories": typical, "months": out, "opening": opening, "learned_from": history, "since": first,
            "missing_accounts": [a["name"] for a in cash if a["estimate"] is None],
            "estimated_accounts": [a["name"] for a in known if a["trust"] != "confirmed"],
            "unconfirmed_share": round(sum(i["status"] != "confirmed" for i in items) / len(items), 2)}
