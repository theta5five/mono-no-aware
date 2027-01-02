"""What is worth knowing without asking: a bill or pay that didn't come, statements that should be out by now, backups that
stopped, and figures that ship with the app and have grown old. Nothing is stored but what the user put off.

Each reminder has a key made from what it is about, so one that was put off comes back only when something new happened.
"""
from datetime import date, timedelta

from . import backups, coverage, expect, limits, prices, social
from .db import now, one, rows
from .piles import LOOKED_UP as PRICES_ON

LATE_FOR = 60                                       # days after which a payment that never came is history, not news
RATES_ON = "2026-12-26"                             # when the sales tax rates that ship with the app were read (migration 21)


def _late(conn, today):
    since = (date.fromisoformat(today) - timedelta(days=LATE_FOR)).isoformat()
    for e, series in expect.follow(conn, today):
        gone = [x for x in series if x["state"] == "late" and x["due"] >= since]
        if gone and not e.get("ended"):
            x, many = gone[-1], len(gone) > 1
            what = "hasn’t arrived" if e["amount"] > 0 else "wasn’t paid, or was paid under another name"
            yield {"key": f"late:{e['id']}:{x['due']}", "kind": "late", "amount": x["amount"], "currency": e["currency"], "text": f"{e['name']} was expected on {x['due']} and {what}",
                   "says": f"{len(gone)} dates passed without it. If it ended, say so there" if many else "Your bank’s file reaches past that day", "go": ["ahead", None]}


def _papers(conn, today):
    """Statements that should be out by now and aren't here, for Review, New. Accounts that share a statement share a line."""
    due, gaps, never = {}, [], []
    for a in coverage.coverage(conn, {}, date.fromisoformat(today))["accounts"]:
        if a["due"]:
            due.setdefault((a["latest"], a["due"][-1]["label"]), []).append(a)
        if a["gaps"]:
            g = a["gaps"]
            gaps.append({"key": f"gaps:{a['id']}:{g[-1]}", "kind": "gaps", "account_ids": [a["id"]], "name": a["name"], "count": len(g),
                         "says": "Older ones, between others that are here: " + ", ".join(g[-6:]) + (f" and {len(g) - 6} before" if len(g) > 6 else "")})
        for why in dict.fromkeys(q["why"] for q in a["quiet"]):
            q = [x["label"] for x in a["quiet"] if x["why"] == why]
            never.append({"key": f"never:{a['id']}:{q[-1]}", "kind": "never", "account_ids": [a["id"]], "name": a["name"], "count": len(q), "says": f"{', '.join(q)}. {why}"})
    for (_, label), mine in due.items():
        days, n = mine[0]["due"], len(mine[0]["due"])
        fresh = (date.fromisoformat(today) - date.fromisoformat(days[-1]["day"])).days < 7
        yield {"key": f"due:{'-'.join(str(a['id']) for a in mine)}:{label}", "kind": "due", "account_ids": [a["id"] for a in mine], "name": " and ".join(a["name"] for a in mine), "count": n, "day": days[-1]["day"],
               "says": (f"Should have closed around {days[-1]['day']}" if n == 1 else "Should be out by now: " + ", ".join(x["label"] for x in days[-6:]) + (f" and {n - 6} before" if n > 6 else ""))
               + (". A new one can take a few days to appear at the bank" if fresh else "")}
    yield from gaps + never


def aged(conn, today):
    """Figures that ship with the app and change every year. Named once they are really out of date, with what still rests on them."""
    year, day = int(today[:4]), date.fromisoformat(today)
    old = lambda on, days: (day - date.fromisoformat(on)).days > days
    if max(limits.SIMPLE) < year:
        yield {"key": f"old:limits:{year}", "text": f"The IRS limits for {year} aren’t in the app yet", "says": f"Retirement and Saving steps know them up to {max(limits.SIMPLE)}. An update of the app brings them", "go": ["steps", None]}
    if social.LAST + 2 < year:
        yield {"key": f"old:social:{year}", "text": f"Social Security is still worked out with the figures for {social.LAST + 2}", "says": "Its limits and wage index change each January. The estimate stays close, but is a little low", "go": ["social", None]}
    if one(conn, "SELECT id FROM future LIMIT 1") and old(PRICES_ON, 400):
        yield {"key": f"old:typical:{PRICES_ON}", "text": "The typical prices of big purchases are over a year old", "says": f"Looked up on {PRICES_ON}. Your own figures are always better", "go": ["piles", None]}
    newest = max((p for p in prices._index(conn) if len(p) == 7), default=None)
    if newest and old(f"{newest}-28", 100):
        yield {"key": f"old:cpi:{newest}", "text": f"Consumer prices are known only up to {newest}", "says": "The forecast adds inflation from them. Add a newer figure on that page", "go": ["prices", None]}
    if old(RATES_ON, 400) and not one(conn, "SELECT id FROM tax_rate WHERE since>?", RATES_ON):
        yield {"key": f"old:rates:{RATES_ON}", "text": "Sales tax rates were last looked up over a year ago", "says": f"On {RATES_ON}. Cities change them in January, April, July and October", "go": ["prices", None]}


def overview(conn, settings, today=None):
    today = today or date.today().isoformat()
    found = [*_late(conn, today)]
    if problem := backups.stale(settings, conn):
        found.append({"key": f"backup:{today[:7]}", "kind": "backup", "text": problem, "says": "Copies are how you get back from a mistake or a broken disk", "go": ["settings", None]})
    found += [{"kind": "old", **a} for a in aged(conn, today)]
    papers = [*_papers(conn, today)]
    off = {r["key"]: r["until"] for r in rows(conn, "SELECT key, until FROM snooze")}
    quiet = lambda x: x["key"] in off and (off[x["key"]] is None or off[x["key"]] > today)
    split = lambda found: {"now": [x for x in found if not quiet(x)], "quiet": [x | {"until": off[x["key"]]} for x in found if quiet(x)]}
    return split(found) | {"papers": split(papers)}


def put_off(conn, d, key, days):
    until = None if days is None else (date.today() + timedelta(days=days)).isoformat()
    old = one(conn, "SELECT id FROM snooze WHERE key=?", key)
    d.update("snooze", old["id"], until=until) if old else d.insert("snooze", key=key, until=until)
