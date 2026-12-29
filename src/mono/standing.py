"""Where the money is, at the end of each month and now. From the March 2026 snapshot idea.

Nothing is stored: a month-end balance is the nearest known balance, moved by the items in
between, forwards or backwards. Each figure says what it rests on, and what is missing.
"""
from datetime import date, timedelta

from .categories import kinds
from .continuity import LIVE, POSTED, anchors
from .db import one, rows
from .ledger import _items, accounts, detail_rows
from .plan import month_after
from .transfers import put_aside
from .trust import accepted

ACCESS = {"now": "Use right away", "days": "A few days away", "term": "Locked until a date", "invested": "Invested", "locked": "Retirement and long term", "owed": "Owed"}
BY_TYPE = {"checking": "now", "cash": "now", "savings": "days", "investment": "invested", "credit": "owed", "loan": "owed"}


def buffer_months(conn):
    return float((one(conn, "SELECT value FROM preference WHERE key='buffer_months'") or {"value": "3"})["value"])


class History:
    """One account's known balances and its items, to work out any day."""

    def __init__(self, conn, account_id, today, fine):
        self.stops = anchors(conn, account_id, today)
        self.items = rows(conn, f"SELECT i.id, i.amount, i.status, {POSTED} posted FROM item i WHERE {LIVE} AND account_id=?", account_id)
        self.first, self.fine = min((i["posted"] for i in self.items), default=None), fine

    def at(self, day):
        """(amount, sure) or None. Looking back past the first item would be a guess, so it isn't done."""
        before = [s for s in self.stops if s["as_of"] <= day]
        if before:
            stop, sign = before[-1], 1
            between = [i for i in self.items if stop["as_of"] < i["posted"] <= day]
        elif self.stops and self.first and self.first <= day:
            stop, sign = self.stops[0], -1
            between = [i for i in self.items if day < i["posted"] <= stop["as_of"]]
        else:
            return None
        sure = stop["basis"] == "statement" and all(i["status"] == "confirmed" or i["id"] in self.fine for i in between)
        return stop["amount"] + sign * sum(i["amount"] for i in between), sure


def month_ends(today, n):
    this = today[:7]
    return [(date.fromisoformat(month_after(this, 1 - k) + "-01") - timedelta(days=1)).isoformat() for k in range(n, 0, -1)]


def overview(conn, months=12, currency="USD", today=None, spans=(3,)):
    today, fine = today or date.today().isoformat(), accepted(conn)
    now_ = [a for a in accounts(conn, today) if a["currency"] == currency]
    access = {a["id"]: a["access"] or BY_TYPE[a["type"]] for a in rows(conn, "SELECT id, access, type FROM account")}
    days = [d for d in month_ends(today, months) if d < today] + [today]
    table = []
    for a in now_:
        if a["closed_on"] and a["closed_on"] < days[0]:
            continue
        h = History(conn, a["id"], today, fine)
        table.append({"id": a["id"], "name": a["name"], "institution": a["institution"], "type": a["type"], "access": access[a["id"]], "values": [v and {"amount": v[0], "sure": v[1]} for v in ((0, True) if a["closed_on"] and d >= a["closed_on"] else h.at(d) for d in days)]})
    things = []
    for s in rows(conn, "SELECT * FROM asset ORDER BY name"):
        told = rows(conn, "SELECT * FROM asset_value WHERE asset_id=? ORDER BY as_of, id", s["id"])
        value = lambda d: next(({"amount": t["amount"], "sure": False, "as_of": t["as_of"]} for t in reversed(told) if t["as_of"] <= d), None)
        things.append({"id": s["id"], "name": s["name"], "values": [value(d) for d in days]})
    sums = []
    for n, d in enumerate(days):
        tiers = {k: 0 for k in ACCESS}
        for a in table:
            if a["values"][n]:
                tiers[a["access"]] += a["values"][n]["amount"]
        owned = sum(t["values"][n]["amount"] for t in things if t["values"][n])
        sums.append({"day": d, "tiers": tiers, "things": owned, "total": sum(tiers.values()) + owned, "missing": [a["name"] for a in table if not a["values"][n]],
                     "sure": all(a["values"][n] and a["values"][n]["sure"] for a in table) and not owned})
    return {"days": days, "accounts": table, "things": things, "sums": sums, "access": ACCESS, "measures": measures(conn, table, currency, today, spans), "aside": put_aside(conn, sorted({d[:7] for d in days}), currency), "crypto": crypto(conn), "other_currencies": sorted({a["currency"] for a in accounts(conn, today)} - {currency})}


def crypto(conn):
    """Other coins are shown apart and are in no total."""
    from .coins import overview as coins
    worth = [c["worth"] for c in coins(conn)["coins"] if not c["cash"] and c["moves"]]
    return sum(w for w in worth if w is not None) if worth else None


def costs(conn, currency, today, spans=(3,)):
    """{span: what comes in and what living costs a month} over so many full months before today, or as many as there are. Empty: not one full month yet.

    by: what each category of spending takes a month, debts included."""
    earliest = (one(conn, "SELECT MIN(date) d FROM item WHERE status IN ('confirmed','unconfirmed') AND currency=?", currency) or {}).get("d")
    newest = (one(conn, "SELECT MAX(date) d FROM item WHERE status IN ('confirmed','unconfirmed') AND currency=?", currency) or {}).get("d")
    every = [m for m in (month_after(today[:7], -n) for n in range(1, 13)) if earliest and (m > earliest[:7] or (m == earliest[:7] and earliest[8:] <= "07")) and m <= newest[:7]][:max(spans)]
    if not every:
        return {}
    from .rare import shares
    leave, spread = shares(conn, currency, today)
    need, kind, months = {r["name"]: r["need"] for r in rows(conn, "SELECT name, need FROM category")}, kinds(conn), {m: {"parts": {}, "by": {}, "n": 0, "rough": 0} for m in every}
    where = lambda of, category: {"income": "income", "debt": "debt", "saving": "saved"}.get(of) or (need.get(category) or "unsorted" if of == "expense" else None)
    for i in _items(conn, every[-1] + "-01", every[0] + "-31", by_month=True):
        if i["currency"] != currency or i["counts"][:7] not in months:
            continue
        m = months[i["counts"][:7]]
        m["n"], m["rough"] = m["n"] + 1, m["rough"] + (not i["true"])
        if i["id"] in leave:                           # a bill that comes less often: each month carries its part, below
            continue
        for r in detail_rows(conn, i, kind):
            if part := where(r["kind"], r["category"]):
                m["parts"][part] = m["parts"].get(part, 0) + (r["amount"] if part == "income" else -r["amount"])
                if part not in ("income", "saved"):
                    m["by"][r["category"]] = m["by"].get(r["category"], 0) - r["amount"]
    out = {}
    for span in spans:
        full = every[:span]
        parts, by = {k: sum(months[m]["parts"].get(k, 0) for m in full) for k in ("fixed", "variable", "choice", "unsorted", "debt", "income", "saved")}, {}
        for m in full:
            for c, v in months[m]["by"].items():
                by[c] = by.get(c, 0) + v
        for category, of, amount in spread:
            part = {"debt": "debt", "saving": "saved"}.get(of) or need.get(category) or "unsorted"
            parts[part] -= amount * len(full)
            if part != "saved":
                by[category] = by.get(category, 0) - amount * len(full)
        each = {k: round(v / len(full)) for k, v in parts.items()}
        necessary = each["fixed"] + each["variable"] + each["debt"]
        spending, n = necessary + each["choice"] + each["unsorted"], sum(months[m]["n"] for m in full)
        out[span] = {"months": full, "each": each, "seldom": round(-sum(a for _, _, a in spread)), "necessary": necessary, "spending": spending, "free": each["income"] - spending, "by": {c: round(v / len(full)) for c, v in by.items()},
                     "unconfirmed_share": round(sum(months[m]["rough"] for m in full) / n, 2) if n else 0}
    return out


def measures(conn, table, currency, today, spans=(3,)):
    """What living costs, how long the cash lasts, and how much could go elsewhere. spans: 3 months, and others to have beside it under `living`."""
    liquid = sum(a["values"][-1]["amount"] for a in table if a["access"] in ("now", "days") and a["values"][-1])
    owed = -sum(min(a["values"][-1]["amount"], 0) for a in table if a["type"] == "credit" and a["values"][-1])
    aside = one(conn, "SELECT COALESCE(SUM(g.set_aside),0) n FROM goal g LEFT JOIN account a ON a.id=g.account_id WHERE g.done=0 AND (a.id IS NULL OR COALESCE(a.access, CASE WHEN a.type IN ('checking','cash') THEN 'now' WHEN a.type='savings' THEN 'days' END) IN ('now','days'))")["n"]
    buffer = buffer_months(conn)
    every = costs(conn, currency, today, spans)
    found = every.get(3)
    out = {"months": found["months"] if found else [], "liquid": liquid, "owed": owed, "set_aside": aside, "buffer_months": buffer, "missing": [a["name"] for a in table if not a["values"][-1]]}
    if not found:
        return out | {"ready": False, "living": {}}
    necessary, spending = found["necessary"], found["spending"]
    keep = round(necessary * buffer)
    return out | {k: v for k, v in found.items() if k != "by"} | {"ready": True, "living": {str(n): v for n, v in every.items()} if len(spans) > 1 else {}, "keep": keep, "spare": liquid - owed - keep - aside,
                  "lasts_necessary": round((liquid - owed) / necessary, 1) if necessary > 0 else None, "lasts_usual": round((liquid - owed) / spending, 1) if spending > 0 else None}
