"""What Social Security might pay. All earnings are invented; the formula's figures are the published ones."""
from datetime import date

import pytest

from mono import social

PLAN = {"model": "moneyguy", "born": "1990-06", "age": 67, "income": 7_280_000, "replace_pct": 80, "takeout": 4, "growth": 7, "inflation": 3, "raises": 3, "accounts": []}


def test_the_index_and_the_formula_agree():
    # The law makes the slices from 180 and 1,085 dollars in 1979, raised by the index two years before
    assert [round(x * social.WAGES[social.LAST] / social.WAGES[1977]) * 100 for x in (180, 1085)] == list(social.BENDS)
    assert (min(social.WAGES), len(social.WAGES), social.WAGES[2000], social.WAGES[2024]) == (1975, 51, 32154.82, 69846.57) and (social.CAPS[2010], social.CAPS[2026], social.CAPS[2027]) == (106800, 184500, 192300)


def test_the_age_it_starts_changes_what_is_paid():
    assert [round(social.part(804, a * 12) * 100, 1) for a in (62, 64, 65, 67, 68, 70, 72)] == [70, 80, 86.7, 100, 108, 124, 124]
    assert social.part(792, 62 * 12) == pytest.approx(.75)
    assert [social.full_age(y) for y in (1937, 1938, 1942, 1943, 1954, 1955, 1959, 1960, 1990)] == [780, 782, 790, 792, 792, 794, 802, 804, 804]


def test_the_formula_worked_by_hand():
    level = {y: 60_000_00 for y in range(2026, 2061)}                       # 35 years of $60,000 make $5,000 a month
    a = social.amount(level)
    assert a["average"] == 500000 and a["full"] == int((.9 * 1340 + .32 * 3660) * 10) * 10 and a["credits"] == 140
    more = social.amount({y: 500_000_00 for y in range(2027, 2062)})        # only the cap counts
    assert more["average"] == 192300 * 100 // 12 // 100 * 100 and more["full"] == int((.9 * 1340 + .32 * 6737 + .15 * (16025 - 8077)) * 10) * 10
    assert social.amount({2026: 60_000_00})["credits"] == 4 and social.amount({2026: 60_000_00})["average"] == 14200
    assert social.raised(2000, 3_215_482) == pytest.approx(7_280_033) and social.raised(1990, 100) == pytest.approx(100 * 72800.33 / 21027.98)


def test_the_copied_statement_is_read_line_by_line():
    found, left = social.read_statement("Work Year  Earnings\n2019 $41,200 $41,200\n2020: 43900.50\n1981-1990 $9,000\n\n2021\t$0\n2022 12 months")
    assert found == {2019: 4_120_000, 2020: 4_390_050, 2021: 0, 2022: 1200} and left == ["Work Year  Earnings", "1981-1990 $9,000"]


def test_an_estimate_from_income_then_from_what_was_really_earned(app, settings):
    assert app.get("/api/social").json()["need"] == "plan"
    assert app.put("/api/retirement", json=PLAN).status_code == 200
    d, this = app.get("/api/social").json(), date.today().year
    assert d["years"][0]["year"] == 2012 and {y["by"] for y in d["years"]} == {"guess", "income"} and d["claim"] == 67 and d["share"] == 100
    old = next(y for y in d["years"] if y["year"] == 2020)
    assert old["amount"] == pytest.approx(7_280_000 * 55628.60 / 72800.33, abs=1) and old["raised"] == pytest.approx(7_280_000, abs=2)
    at = {a["age"]: a for a in d["ages"]}
    assert at[67]["full"] == pytest.approx((.9 * 1340 + .32 * (6066 - 1340)) * 100, abs=200) and at[62]["monthly"] < .7 * at[67]["monthly"] + 100 and at[70]["monthly"] == pytest.approx(at[67]["monthly"] * 1.24, abs=300)
    # Years without work bring it down, and count as said by the user
    assert app.post("/api/social/earnings", json={"text": "\n".join(f"{y} $0" for y in range(2012, 2024))}).json()["count"] == 12
    less = app.get("/api/social").json()
    assert less["ages"][5]["monthly"] < d["ages"][5]["monthly"] and next(y for y in less["years"] if y["year"] == 2020)["by"] == "you"
    app.ok(f"/api/decisions/{app.get('/api/decisions').json()[0]['id']}/undo")
    assert app.get("/api/social").json()["ages"] == d["ages"]
    # One year, then taken away again
    app.ok("/api/social/earnings", {"years": {"2020": 5_000_000}}); app.ok("/api/social/earnings", {"years": {"2020": None}})
    assert app.get("/api/social").json()["years"] == d["years"]
    app.ok("/api/social/choice", {"claim": 70, "share": 78, "begun": 2015})
    e = app.get("/api/social").json()
    assert (e["claim"], e["share"], e["begun"], e["years"][0]["year"]) == (70, 78, 2015, 2015)
    for path, wrong in (("choice", {"claim": 61}), ("choice", {"share": 101}), ("earnings", {"text": "nothing here"}), ("earnings", {"years": {str(this + 1): 5}}), ("earnings", {"years": {"2020": -5}})):
        assert app.post(f"/api/social/{path}", json=wrong).status_code == 422


def test_too_few_years_pay_nothing(app):
    app.put("/api/retirement", json=PLAN | {"born": f"{date.today().year - 60}-01", "age": 64})
    app.ok("/api/social/choice", {"begun": date.today().year - 1})
    d = app.get("/api/social").json()
    assert all(a["credits"] < 40 and a["monthly"] == 0 for a in d["ages"])


def test_a_full_year_of_stubs_fills_the_year(app, settings, monkeypatch):
    app.put("/api/retirement", json=PLAN)
    slips = [{"date": f"2022-{m:02}-{d}", "gross": 150_000} for m in range(1, 13) for d in ("08", "22")] + [{"date": f"2023-{m:02}-10", "gross": 300_000} for m in range(1, 8)]
    monkeypatch.setattr(social, "stubs", lambda conn: slips)
    years = {y["year"]: y for y in app.get("/api/social").json()["years"]}
    assert (years[2022]["amount"], years[2022]["by"], years[2022]["count"]) == (3_600_000, "stubs", 24) and years[2023]["by"] == "guess"       # 2023 stops in July
