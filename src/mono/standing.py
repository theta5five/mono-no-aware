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


def overview(conn, months=12, currency="USD", today=None):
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
    return {"days": days, "accounts": table, "things": things, "sums": sums, "access": ACCESS, "measures": measures(conn, table, currency, today), "aside": put_aside(conn, sorted({d[:7] for d in days}), currency), "crypto": crypto(conn), "other_currencies": sorted({a["currency"] for a in accounts(conn, today)} - {currency})}


def crypto(conn):
    """Other coins are shown apart and are in no total."""
    from .coins import overview as coins
    worth = [c["worth"] for c in coins(conn)["coins"] if not c["cash"] and c["moves"]]
    return sum(w for w in worth if w is not None) if worth else None


def measures(conn, table, currency, today):
    """What living costs, how long the cash lasts, and how much could go elsewhere."""
    earliest = (one(conn, "SELECT MIN(date) d FROM item WHERE status IN ('confirmed','unconfirmed') AND currency=?", currency) or {}).get("d")
    newest = (one(conn, "SELECT MAX(date) d FROM item WHERE status IN ('confirmed','unconfirmed') AND currency=?", currency) or {}).get("d")
    full = [m for m in (month_after(today[:7], -n) for n in range(1, 13)) if earliest and (m > earliest[:7] or (m == earliest[:7] and earliest[8:] <= "07")) and m <= newest[:7]][:3]
    need = {r["name"]: r["need"] for r in rows(conn, "SELECT name, need FROM category")}
    liquid = sum(a["values"][-1]["amount"] for a in table if a["access"] in ("now", "days") and a["values"][-1])
    owed = -sum(min(a["values"][-1]["amount"], 0) for a in table if a["type"] == "credit" and a["values"][-1])
    aside = one(conn, "SELECT COALESCE(SUM(g.set_aside),0) n FROM goal g LEFT JOIN account a ON a.id=g.account_id WHERE g.done=0 AND (a.id IS NULL OR COALESCE(a.access, CASE WHEN a.type IN ('checking','cash') THEN 'now' WHEN a.type='savings' THEN 'days' END) IN ('now','days'))")["n"]
    buffer = buffer_months(conn)
    out = {"months": full, "liquid": liquid, "owed": owed, "set_aside": aside, "buffer_months": buffer, "missing": [a["name"] for a in table if not a["values"][-1]]}
    if not full:
        return out | {"ready": False}
    from .rare import shares
    leave, spread = shares(conn, currency, today)
    kind, parts, rough, n = kinds(conn), {"fixed": 0, "variable": 0, "choice": 0, "unsorted": 0, "debt": 0, "income": 0, "saved": 0}, 0, 0
    for i in _items(conn, full[-1] + "-01", full[0] + "-31", by_month=True):
        if i["currency"] != currency or i["counts"][:7] not in full:
            continue
        n, rough = n + 1, rough + (not i["true"])
        if i["id"] in leave:                           # a bill that comes less often: each month carries its part, below
            continue
        for r in detail_rows(conn, i, kind):
            where = {"income": "income", "debt": "debt", "saving": "saved"}.get(r["kind"]) or (need.get(r["category"]) or "unsorted" if r["kind"] == "expense" else None)
            if where:
                parts[where] += r["amount"] if where == "income" else -r["amount"]
    for category, of, amount in spread:
        parts[{"debt": "debt", "saving": "saved"}.get(of) or need.get(category) or "unsorted"] -= amount * len(full)
    each = {k: round(v / len(full)) for k, v in parts.items()}
    necessary = each["fixed"] + each["variable"] + each["debt"]
    spending = necessary + each["choice"] + each["unsorted"]
    keep = round(necessary * buffer)
    return out | {"ready": True, "each": each, "seldom": round(-sum(a for _, _, a in spread)), "necessary": necessary, "spending": spending, "free": each["income"] - spending, "keep": keep, "spare": liquid - owed - keep - aside,
                  "lasts_necessary": round((liquid - owed) / necessary, 1) if necessary > 0 else None, "lasts_usual": round((liquid - owed) / spending, 1) if spending > 0 else None, "unconfirmed_share": round(rough / n, 2) if n else 0}
