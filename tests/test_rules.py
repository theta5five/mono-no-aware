import pytest

from mono.rules import clean, expected_range, holds, leaves, words

HEAD = "Date,Description,Amount\n"


def leaf(field, test, *values, no=False):
    return {"field": field, "test": test, "values": list(values), "not": no}


def group(op, *of):
    return {"op": op, "of": list(of)}


def rule(name="R", category="Hobbies", *of, **more):
    return {"name": name, "category": category, "conditions": group("all", *of), **more}


@pytest.fixture
def bank(app, checking):
    """Two accounts at two institutions."""
    app.patch(f"/api/accounts/{checking}", json={"name": "Checking", "type": "checking", "institution": "First Bank"})
    other = app.ok("/api/accounts", {"name": "Card", "type": "checking", "institution": "Second Bank"})["id"]
    app.send_file("a.csv", HEAD + "01/03/2026,ZORP GYM 12,-30.00\n02/03/2026,ZORP GYM 12,-30.00\n02/10/2026,ZORP CAFE,-6.00\n02/11/2026,QUUX LTD,-30.00\n02/12/2026,QUUX LTD,30.00\n", account_id=checking)
    app.send_file("b.csv", HEAD + "01/05/2026,ZORP GYM 99,-45.00\n02/28/2026,ZORP MERCH,-12.00\n", account_id=other)
    return {"checking": checking, "card": other}


def hits(app, *of, **more):
    r = app.ok("/api/rules/preview", {"conditions": group("all", *of), **more})
    return sorted((i["merchant"], i["amount"]) for i in r["items"] if i["state"] == "matches")


def test_every_aspect_and_is_not(app, bank):
    assert len(hits(app, leaf("who", "contains", "zorp"))) == 5
    assert hits(app, leaf("who", "contains", "gym", "merch"), leaf("amount", "between", [1000, 3500])) == [("ZORP GYM 12", -3000), ("ZORP GYM 12", -3000), ("ZORP MERCH", -1200)]
    assert hits(app, leaf("who", "contains", "quux"), leaf("way", "is", "in")) == [("QUUX LTD", 3000)]
    inst = {i["name"]: i["id"] for i in app.get("/api/status").json()["institutions"]}
    assert len(hits(app, leaf("institution", "is", inst["Second Bank"]))) == 2
    assert len(hits(app, leaf("account", "is", bank["card"], no=True), leaf("who", "contains", "gym"))) == 2
    assert hits(app, leaf("day", "between", [27, 3]), leaf("month", "is", 2)) == [("ZORP GYM 12", -3000), ("ZORP MERCH", -1200)]
    assert hits(app, leaf("who", "pattern", r"gym \d9$")) == [("ZORP GYM 99", -4500)]
    assert len(hits(app, leaf("date", "between", ["2026-02-01", None]), leaf("weekday", "is", 1, 5))) == 3


def test_nested_ifs(app, bank):
    tree = group("all", leaf("who", "contains", "zorp"), group("any", leaf("amount", "exact", 600), group("all", leaf("account", "is", bank["card"]), group("none", leaf("who", "contains", "merch")))))
    r = app.ok("/api/rules/preview", {"conditions": tree})
    assert sorted(i["merchant"] for i in r["items"]) == ["ZORP CAFE", "ZORP GYM 99"]
    assert r["words"] == "who contains “zorp” and (amount is exactly 6.00 or (account is Card and none of (who contains “merch”)))"


def test_bad_rules_are_refused(app, bank):
    for bad in (group("all"), group("all", leaf("who", "pattern", "(")), group("all", leaf("amount", "between", [None, None])), group("all", leaf("nope", "is", 1)), {"op": "all", "of": [{}]}):
        assert app.post("/api/rules", json={"name": "x", "category": "Fuel", "conditions": bad}).status_code == 409, bad
    deep = leaf("who", "contains", "a")
    for _ in range(9):
        deep = group("all", deep)
    assert app.post("/api/rules/preview", json={"conditions": deep}).status_code == 409


def test_rules_set_categories_in_order_and_can_be_switched_copied_undone(app, bank):
    cats = lambda: {i["merchant"]: i["category"] for i in app.items()}
    before = cats()
    a = app.ok("/api/rules", rule("Gym", "Fitness and gym", leaf("who", "contains", "gym")))["id"]
    b = app.ok("/api/rules", rule("Zorp", "Hobbies", leaf("who", "contains", "zorp"), decides=True))["id"]
    assert cats() | {"QUUX LTD": ""} == {"ZORP GYM 12": "Fitness and gym", "ZORP GYM 99": "Fitness and gym", "ZORP CAFE": "Hobbies", "ZORP MERCH": "Hobbies", "QUUX LTD": ""}
    assert {i["merchant"] for i in app.items() if i["sorted"]} == {"ZORP CAFE", "ZORP MERCH"}            # only the rule that decides
    assert {i["status"] for i in app.items()} == {"unconfirmed"}
    assert [r["shadowed"] for r in app.get("/api/rules").json() if not r["starter"]] == [0, 3]
    app.ok(f"/api/rules/{b}/move", {"by": -1})
    assert cats()["ZORP GYM 12"] == "Hobbies"
    app.ok(f"/api/rules/{b}/enabled", {"yes": False})
    assert cats()["ZORP GYM 12"] == "Fitness and gym" and cats()["ZORP CAFE"] == before["ZORP CAFE"]
    c = app.ok(f"/api/rules/{a}/duplicate")["id"]
    copy = next(r for r in app.get("/api/rules").json() if r["id"] == c)
    assert copy["name"] == "Gym (copy)" and not copy["enabled"] and copy["words"] == "who contains “gym”"
    app.delete(f"/api/rules/{a}")
    assert cats()["ZORP GYM 12"] == before["ZORP GYM 12"]
    app.ok(f"/api/decisions/{app.get('/api/decisions').json()[0]['id']}/undo")
    assert cats()["ZORP GYM 12"] == "Fitness and gym" and sum(not r["starter"] for r in app.get("/api/rules").json()) == 3


def test_rules_cover_files_added_later_but_never_your_own_choice(app, bank):
    mine = next(i for i in app.items() if i["merchant"] == "ZORP CAFE")
    app.ok("/api/bulk", {"ids": [mine["id"]], "set": {"category": "Gifts"}})
    app.ok("/api/rules", rule("Zorp", "Hobbies", leaf("who", "contains", "zorp")))
    app.send_file("c.csv", HEAD + "03/03/2026,ZORP NEW,-8.00\n", account_id=bank["checking"])
    cats = {i["merchant"]: i["category"] for i in app.items()}
    assert cats["ZORP NEW"] == "Hobbies" and cats["ZORP CAFE"] == "Gifts"


def test_choosing_a_category_answers_the_rule(app, bank):
    r = app.ok("/api/rules", rule("Zorp", "Hobbies", leaf("who", "contains", "zorp")))["id"]
    ids = {i["merchant"]: i["id"] for i in app.items()}
    app.ok("/api/bulk", {"ids": [ids["ZORP CAFE"]], "set": {"category": "Hobbies"}})
    app.ok("/api/bulk", {"ids": [ids["ZORP MERCH"]], "set": {"category": "Gifts"}})
    o = app.get("/api/rules").json()[0]
    assert (o["belongs"], o["excluded"], o["matches"]) == (1, 1, 3)
    app.ok(f"/api/rules/{r}/members", {"ids": [ids["ZORP MERCH"]], "belongs": None})
    assert app.get("/api/rules").json()[0]["matches"] == 4


def test_refine_narrows_only_what_was_picked(app, bank):
    r = app.ok("/api/rules", rule("Zorp", "Hobbies", leaf("who", "contains", "zorp"), leaf("amount", "between", [100, 99999])))["id"]
    assert app.get(f"/api/rules/{r}/refine").status_code == 409
    gym = [i["id"] for i in app.items() if i["merchant"] == "ZORP GYM 12"]
    app.ok(f"/api/rules/{r}/members", {"ids": gym, "belongs": True})
    options = {o["field"]: o for o in app.get(f"/api/rules/{r}/refine").json()["options"]}
    assert options["amount"]["now"] == "amount is 1.00 to 999.99" and options["amount"]["then"] == "amount is 30.00" and options["amount"]["drops"] == 3
    assert options["who"]["then"] == "who contains “zorp gym 12”" and options["account"]["now"] is None
    app.ok(f"/api/rules/{r}/refine", {"fields": ["amount"]})
    o = app.get("/api/rules").json()[0]
    assert o["words"] == "who contains “zorp” and amount is 30.00" and (o["belongs"], o["matches"]) == (2, 0)


def test_rule_from_a_selection_takes_exactly_that_selection(app, bank):
    everyone = app.items()
    pick = lambda f: [i["id"] for i in everyone if f(i)]
    for wanted in (pick(lambda i: i["merchant"] == "ZORP GYM 12"), pick(lambda i: "GYM" in i["merchant"]), pick(lambda i: i["amount"] in (-600, -1200)), pick(lambda i: i["amount"] == 3000),
                   pick(lambda i: i["merchant"] in ("ZORP CAFE", "QUUX LTD")), [everyone[0]["id"], everyone[3]["id"]], [i["id"] for i in everyone]):
        d = app.ok("/api/rules/draft", {"ids": wanted})
        p = app.ok("/api/rules/preview", {"conditions": d["conditions"], "belong": d["belong"], "exclude": d["exclude"]})
        assert sorted(i["id"] for i in p["items"] if i["state"] in ("belongs", "matches")) == sorted(wanted)
        assert d["exclude"] == [], d["conditions"]
    d = app.ok("/api/rules/draft", {"ids": pick(lambda i: "GYM" in i["merchant"])})
    assert [(l["field"], l["values"]) for l in d["conditions"]["of"]] == [("who", ["zorp gym"])]


def test_identical_twins_are_left_out_by_hand(app, checking):
    app.send_file("a.csv", HEAD + "01/03/2026,TWIN,-5.00\n01/03/2026,TWIN,-5.00\n", account_id=checking)
    one, two = (i["id"] for i in app.items())
    d = app.ok("/api/rules/draft", {"ids": [one]})
    assert d["exclude"] == [two]
    app.ok("/api/rules", {k: d[k] for k in ("name", "conditions", "belong", "exclude")} | {"category": "Gifts"})
    assert {i["id"]: i["category"] == "Gifts" for i in app.items()} == {one: True, two: False}


RENT = [("2024-02-01", 100000), ("2024-08-01", 100000), ("2025-02-01", 105000), ("2025-08-01", 105000), ("2026-01-01", 105000)]


def test_expected_amounts():
    flat = [("2026-01-01", 1000), ("2026-02-01", 1200)]
    assert expected_range({"mode": "any"}, flat, "2026-03-01") == (None, None)
    assert expected_range({"mode": "fixed", "low": 5}, flat, "2026-03-01") == (5, None)
    assert expected_range({"mode": "percent", "percent": 10}, flat, "2026-03-01") == (900, 1320)
    assert expected_range({"mode": "spread", "times": 2}, flat, "2026-03-01") == (600, 1600)
    still, rising = ({"mode": "percent", "percent": 0, "follow": f} for f in (False, True))
    assert expected_range(still, RENT, "2026-06-01") == (105000, 105000)
    assert expected_range(rising, RENT, "2026-06-01") == (105000, 110000)        # may stay, may rise by as much again
    assert expected_range(rising, RENT, "2027-06-01")[1] == 115000
    assert expected_range(rising, RENT, "2024-03-01") == (100000, 105000)
    falling = [(d, 205000 - a) for d, a in RENT]
    assert expected_range(rising, falling, "2026-06-01") == (95000, 100000)


def test_unusual_amounts_wait_for_an_answer_and_then_teach(app, checking):
    app.send_file("a.csv", HEAD + "01/03/2026,POWERCO,-50.00\n02/03/2026,POWERCO,-60.00\n03/03/2026,POWERCO,-64.00\n04/03/2026,POWERCO,-90.00\n", account_id=checking)
    ids = {i["amount"]: i["id"] for i in app.items()}
    app.ok("/api/rules", rule("Power", "Electricity", leaf("who", "contains", "powerco"), expected={"mode": "percent", "percent": 10}, belong=[ids[-5000], ids[-6000]]))
    o = app.get("/api/rules").json()[0]
    assert (o["belongs"], o["matches"], o["unusual"]) == (2, 1, 1) and o["expects"].startswith("Expects 45.00 to 66.00 now")
    assert next(i for i in app.items() if i["amount"] == -9000)["category"] != "Electricity"
    app.ok(f"/api/rules/{o['id']}/members", {"ids": [ids[-9000]], "belongs": True})
    o = app.get("/api/rules").json()[0]
    assert o["unusual"] == 0 and "99.00" in o["expects"]


def test_documents_are_badged(app, checking):
    badge = lambda name: next((s["badge"], s["badge_says"]) for s in app.get("/api/sources").json() if s["name"] == name)
    app.send_file("a.csv", HEAD + "01/03/2026,A B,-5.00\n01/04/2026,C D,-6.00\n")
    assert badge("a.csv") == ("review", "Which account?")
    app.patch("/api/sources/1", json={"account_id": checking})
    assert badge("a.csv") == ("review", "Not proven yet")
    app.patch("/api/sources/1", json={"trusted": True})
    assert badge("a.csv") == ("pass", "Read correctly")
    app.send_file("s.txt", "Statement period 12/28/2025 to 01/27/2026\nBeginning balance $100.00\nEnding balance $50.00\n01/02 SHOP 20.00 DR\n01/03 CAFE 5.00 DR\n", account_id=checking)
    assert badge("s.txt") == ("fail", "Doesn’t add up")
    app.send_file("x.pdf", b"%PDF-1.4 nope")
    assert badge("x.pdf") == ("fail", "Couldn’t be read")


def test_words_read_naturally():
    t = clean(group("all", leaf("who", "contains", "a", "b", no=True), leaf("way", "is", "out"), leaf("amount", "between", [500, None]), leaf("day", "between", [28, 3])))
    assert words(t, {}) == "who doesn't contain “a” or “b” and money goes out and amount is 5.00 or more and day of the month is 28 to 3" and len(leaves(t)) == 4


def test_store_numbers_only_when_needed(app, checking):
    app.send_file("a.csv", HEAD + "01/03/2026,CHEVRON 0093817,-40.00\n01/09/2026,CHEVRON 0093817,-41.00\n01/10/2026,OTHER,-3.00\n", account_id=checking)
    ids = [i["id"] for i in app.items() if "CHEVRON" in i["merchant"]]
    assert app.ok("/api/rules/draft", {"ids": ids})["conditions"]["of"][0]["values"] == ["chevron"]
    app.send_file("b.csv", HEAD + "01/04/2026,CHEVRON 555,-40.50\n", account_id=checking)
    assert app.ok("/api/rules/draft", {"ids": ids})["conditions"]["of"][0]["values"] == ["chevron 0093817"]
