import random
import re

from mono.categories import RULES
from mono.rules import clean, holds
from mono.starters import conditions

from test_rules import HEAD, leaf, rule


def test_readable_rules_mean_the_same_as_the_patterns():
    """Checked against names built from the patterns themselves, plus near misses."""
    random.seed(3)
    words = sorted({w for _, p, *_ in RULES for w in re.findall(r"[a-z&'-]{2,}", p)})
    names = [f"{a} {b} {random.randint(1, 999)}" for a in words for b in random.sample(words, 2)] + [w + "x" for w in words] + ["x" + w for w in words] + [
        "O'REILLY AUTO", "OREILLY", "U-HAUL", "UHAUL", "AT&T", "T-MOBILE", "CHECK 1201", "CHECK", "UBER EATS", "UBER * EATS", "UBER TRIP", "PAYMENT - THANK YOU", "E*TRADE", "GOOGLE *YT", "UNITED 016", "DISNEY+"]
    for name, pattern, *way in RULES:
        tree = clean(conditions(pattern, *way))
        for n in names:
            want = bool(re.search(pattern, n, re.I))
            got = holds(tree, {"names": {n}, "shops": set(), "way": "in" if way and way[0] > 0 else "out"})
            assert want == got, (name, n)


def test_most_are_plain_words():
    plain = sum("'pattern'" not in str(conditions(p, *w)) for _, p, *w in RULES)
    assert plain > len(RULES) * .6


def get(app):
    return {i["merchant"]: i for i in app.items()}


def starter(app, name):
    return next(r for r in app.get("/api/rules").json() if r["starter"] and r["name"] == name)


def test_every_suggestion_says_where_it_came_from(app, checking):
    app.send_file("a.csv", "Date,Description,Amount,Category\n01/02/2026,CHEVRON 12,-40.00,\n01/03/2026,ZORP 1,-5.00,\n01/04/2026,ZORP 2,-5.00,\n01/05/2026,BLORP,-6.00,Merchandise\n01/06/2026,WIBBLE,-7.00,\n01/07/2026,QUUX,-8.00,\n", account_id=checking)
    app.ok("/api/bulk", {"ids": [get(app)["ZORP 1"]["id"]], "set": {"category": "Gifts"}})
    app.ok("/api/rules", rule("Q", "Games", leaf("who", "contains", "quux")))
    assert {m: (i["category"], i["why"]["says"]) for m, i in get(app).items()} == {
        "CHEVRON 12": ("Fuel", "Starter rule “Fuel”"), "ZORP 1": ("Gifts", "You chose it"), "ZORP 2": ("Gifts", "What you chose for this name before"),
        "BLORP": ("Shopping", "What your bank called it"), "WIBBLE": ("Uncategorised", "Nothing fits it yet"), "QUUX": ("Games", "Your rule “Q”")}
    assert starter(app, "Fuel")["used"] == 1 and "chevron" in starter(app, "Fuel")["words"]


def test_starters_can_be_changed_switched_off_and_undone(app, checking):
    app.send_file("a.csv", HEAD + "01/02/2026,CHEVRON 12,-40.00\n01/03/2026,SAFEWAY,-5.00\n", account_id=checking)
    cats = lambda: {m: i["category"] for m, i in get(app).items()}
    fuel = starter(app, "Fuel")
    app.ok(f"/api/rules/{fuel['id']}/enabled", {"yes": False})
    assert cats() == {"CHEVRON 12": "Uncategorised", "SAFEWAY": "Groceries"}
    app.ok("/api/rules/starters", {"yes": False})
    assert set(cats().values()) == {"Uncategorised"}
    app.ok(f"/api/decisions/{app.get('/api/decisions').json()[0]['id']}/undo")
    app.ok(f"/api/rules/{fuel['id']}/enabled", {"yes": True})
    assert cats() == {"CHEVRON 12": "Fuel", "SAFEWAY": "Groceries"}
    r = app.put(f"/api/rules/{fuel['id']}", json={"name": "Fuel", "category": "Fuel", "conditions": {"op": "all", "of": [leaf("who", "contains", "safeway")]}})
    assert r.status_code == 200 and starter(app, "Fuel")["starter"] == 1 and cats()["CHEVRON 12"] == "Uncategorised"
    assert app.post(f"/api/rules/{fuel['id']}/move", json={"by": -1}).status_code == 409


def test_your_rules_come_first(app, checking):
    app.ok("/api/rules", rule("Mine", "Car", leaf("who", "contains", "chevron")))
    app.send_file("a.csv", HEAD + "01/02/2026,CHEVRON 12,-40.00\n", account_id=checking)
    assert get(app)["CHEVRON 12"]["category"] == "Car"
    app.ok("/api/items", {"date": "2026-01-09", "amount": -900, "merchant": "Starbucks"})
    assert get(app)["Starbucks"]["why"]["says"] == "Starter rule “Coffee and snacks”"


def test_choosing_otherwise_is_remembered_for_that_shop(app, checking):
    app.send_file("a.csv", HEAD + "01/02/2026,CHEVRON 12,-40.00\n01/09/2026,CHEVRON 12,-41.00\n", account_id=checking)
    first = app.items()[0]
    app.ok("/api/bulk", {"ids": [first["id"]], "set": {"category": "Coffee and snacks"}})
    other = app.items()[1]
    assert (other["category"], other["why"]["says"]) == ("Coffee and snacks", "What you chose for this name before")


def test_upgrade_seeds_once_and_follows_renamed_categories(tmp_path):
    import sqlite3
    from mono import categories, db
    path = tmp_path / "x.db"
    old = db.connect(path)
    for n, script in enumerate(db.MIGRATIONS[:6], start=1):
        old.executescript(f"BEGIN;{script.read_text()};PRAGMA user_version={n};COMMIT;")
    categories.seed(old)
    fuel = db.one(old, "SELECT id FROM category WHERE name='Fuel'")["id"]
    with db.decide(old, "edit", "Changed category Fuel") as d:
        d.update("category", fuel, name="Petrol")
    for _ in range(2):
        db.migrate(old)
    names = [r["name"] for r in db.rows(old, "SELECT name FROM rule WHERE starter=1")]
    assert "Petrol" in names and "Fuel" not in names and len(names) == len(set(names)) == len(categories.RULES + categories.MORE_RULES)
