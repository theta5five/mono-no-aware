"""Copies and restoring, starting by itself, reminders, a year for taxes, one loan, addresses, and taking back what was typed."""
import gzip
import json
import re
import shutil
import sqlite3
import subprocess
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from mono import backups, limits, remind, service, taxyear
from mono.db import connect, rows

STATIC = Path(__file__).parent.parent / "src/mono/static"
node = pytest.mark.skipif(not shutil.which("node"), reason="needs node")
CSV = "Date,Description,Amount\n2026-03-02,Corner Shop,-12.50\n2026-03-05,Book Store,-30.00\n"


def run(file, names, code):
    return json.loads(subprocess.run(["node", "--input-type=module", "-e", f"import {{ {names} }} from {json.dumps((STATIC / file).as_uri())}; console.log(JSON.stringify({code}))"], capture_output=True, text=True, check=True).stdout)


# Copies

def test_a_copy_holds_the_records_and_the_files_and_brings_both_back(app, settings, checking):
    source = app.send_file("march.csv", CSV, account_id=checking)["source_id"]
    made = app.ok("/api/backups")
    assert made["files"] == 1 and made["missing"] == 0
    where = settings.data_dir / "backups"
    [path] = where.glob("auto-*.db.gz")
    assert path.stat().st_mode & 0o077 == 0                                     # nobody else on the computer may read it
    [kept] = [settings.data_dir / r["path"] for r in rows(connect(settings.db_path), "SELECT path FROM source WHERE id=?", source)]
    app.ok("/api/observations", {"text": "Written after the copy"})
    kept.unlink()                                                               # the original is lost
    back = app.ok(f"/api/backups/{path.name}/restore")
    assert back["files_back"] == 1 and kept.read_bytes() == CSV.encode()
    assert app.get("/api/observations").json() == [] and len(app.items()) == 2
    assert back["before"] != path.name and app.ok(f"/api/backups/{back['before']}/restore")      # and forward again
    assert [o["text"] for o in app.get("/api/observations").json()] == ["Written after the copy"]


def test_a_damaged_or_newer_copy_changes_nothing(app, settings, checking):
    app.send_file("march.csv", CSV, account_id=checking)
    name = app.ok("/api/backups")["name"]
    path = settings.data_dir / "backups" / name
    whole = path.read_bytes()
    path.write_bytes(whole[: len(whole) // 2])
    assert app.post(f"/api/backups/{name}/restore").status_code == 409 and len(app.items()) == 2
    raw = settings.data_dir / "newer.db"
    raw.write_bytes(gzip.decompress(whole))
    with sqlite3.connect(raw) as c:
        c.execute("PRAGMA user_version=999")
    path.write_bytes(gzip.compress(raw.read_bytes()))
    r = app.post(f"/api/backups/{name}/restore")
    assert r.status_code == 409 and "newer version" in r.json()["detail"] and len(app.items()) == 2
    assert app.post("/api/backups/..%2Fmono.db/restore").status_code in (404, 405, 409)


def test_an_old_loose_copy_can_be_restored_and_is_brought_up_to_date(app, settings, checking):
    app.send_file("march.csv", CSV, account_id=checking)
    where = settings.data_dir / "backups"
    where.mkdir(exist_ok=True)
    with sqlite3.connect(where / "mono-before-something.db") as copy, sqlite3.connect(settings.db_path) as now:
        now.backup(copy)
    app.ok("/api/observations", {"text": "Later"})
    app.ok("/api/backups/mono-before-something.db/restore")
    assert app.get("/api/observations").json() == []


def test_copies_thin_out_with_age_but_the_newest_stays():
    today = date(2026, 12, 29)
    every = [datetime(2026, 12, 29, 9) - timedelta(days=n) for n in range(500)] + [datetime(2026, 12, 29, 6)]
    stay = backups.keep(every, today)
    assert len([d for d in stay if (today - d.date()).days < 7]) == 7 and datetime(2026, 12, 29, 6) not in stay
    assert max(every) in stay and len(stay) <= backups.DAYS + backups.WEEKS + backups.MONTHS
    assert len({(d.year, d.month) for d in stay}) == 12
    assert backups.keep([datetime(2020, 1, 1)], today) == {datetime(2020, 1, 1)}         # an old one that is all there is


def test_clearing_takes_only_its_own_copies_and_files_nothing_needs(app, settings, checking):
    app.send_file("march.csv", CSV, account_id=checking)
    where = settings.data_dir / "backups"
    where.mkdir(exist_ok=True)
    (where / "mono-before-mine.db").write_bytes(b"x")
    (where / "holiday.txt").write_text("not a copy")
    with connect(settings.db_path) as conn:
        for hours in (3, 2, 1):
            backups.make(settings, conn, at=datetime.now().replace(hour=12) - timedelta(minutes=hours))
    assert len(list(where.glob("auto-*.db.gz"))) == 1                            # one a day
    stray = where / backups.FILES / "ab" / ("ab" * 32)
    stray.parent.mkdir(parents=True)
    stray.write_bytes(b"of a copy that is gone")
    backups.thin(where)
    assert not stray.exists() and len(list((where / backups.FILES).glob("??/*"))) == 1
    assert (where / "mono-before-mine.db").exists() and (where / "holiday.txt").exists() and len(list(settings.files_dir.glob("??/*"))) == 1


def test_the_newest_copy_cannot_be_removed_and_others_only_by_name(app, settings, checking):
    app.send_file("march.csv", CSV, account_id=checking)
    name = app.ok("/api/backups")["name"]
    (settings.data_dir / "backups/mono-before-old.db").write_bytes(b"x")
    assert app.post("/api/backups/remove", json={"names": [name]}).status_code == 409
    assert app.post("/api/backups/remove", json={"names": ["../mono.db"]}).status_code == 409 and settings.db_path.exists()
    assert app.ok("/api/backups/remove", {"names": ["mono-before-old.db"]})["removed"] == 1


def test_copies_are_made_when_due_and_a_failure_is_said(app, settings, checking, tmp_path, monkeypatch):
    assert backups.tend(settings) is None                                       # nothing to lose yet
    app.send_file("march.csv", CSV, account_id=checking)
    assert backups.tend(settings) and backups.tend(settings) is None            # made, and not again right away
    with connect(settings.db_path) as conn:
        assert backups.due(settings, {}, datetime.now() + timedelta(hours=21)) and not backups.due(settings, {"on": "0"}, datetime.now() + timedelta(days=9))
        assert "from" in backups.stale(settings, conn, datetime.now() + timedelta(days=5))
    monkeypatch.setattr(backups, "due", lambda *a: True)
    monkeypatch.setattr(backups.shutil, "copyfileobj", lambda *a: (_ for _ in ()).throw(OSError("No space left on device")))
    assert backups.tend(settings) is None
    d = app.get("/api/backups").json()
    assert "No space left" in d["problem"] and len(d["copies"]) == 1 and not list((settings.data_dir / "backups").glob(".*"))
    assert any(x["kind"] == "backup" for x in app.get("/api/reminders").json()["now"])


def test_copies_can_go_elsewhere_but_not_among_the_records(app, settings, checking, tmp_path):
    app.send_file("march.csv", CSV, account_id=checking)
    for bad in (str(settings.data_dir), str(settings.files_dir), "relative/path", "/nowhere/at/all"):
        assert app.put("/api/backups", json={"folder": bad}).status_code == 409, bad
    other = tmp_path / "other-disk"
    assert app.put("/api/backups", json={"folder": str(other)}).json()["folder"] == str(other)
    name = app.ok("/api/backups")["name"]
    assert (other / name).exists() and app.ok(f"/api/backups/{name}/restore")
    assert app.get("/api/backups").json()["folder"] == str(other)                # where copies go isn't part of what is restored


# Starting

def test_the_service_starts_what_runs_now_and_can_be_removed(tmp_path, monkeypatch):
    calls, said = [], []
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr(service.shutil, "which", lambda _: "/usr/bin/systemctl")
    monkeypatch.setattr(service, "_run", lambda *w: calls.append(w) or subprocess.CompletedProcess(w, 0, "enabled\n", ""))
    monkeypatch.setattr(service, "_lingers", lambda: False)
    monkeypatch.chdir(tmp_path)
    assert service.command(["install"], said.append) == 0
    text = service.unit_path().read_text()
    assert f"WorkingDirectory={tmp_path}" in text and "-m mono" in text and "Restart=on-failure" in text and "WantedBy=default.target" in text
    assert ("enable", service.NAME) in calls and not any("start" in c for c in calls)        # a running one is never doubled
    assert any("enable-linger" in s for s in said) and service.state()["on"]
    assert '"/opt/my \\"app\\" %%h/python"' in service.unit("/x", '/opt/my "app" %h/python')
    assert service.command(["remove"], said.append) == 0 and not service.unit_path().exists()
    assert service.command(["dance"], said.append) == 2


# Reminders

def test_a_bill_that_never_came_is_said_once_and_can_be_put_off(app, checking, settings):
    day, on = date.today(), lambda n: (date.today() - timedelta(days=n)).isoformat()
    with connect(settings.db_path) as conn:
        conn.execute("INSERT INTO expectation (name, amount, currency, every, first, account_id, category, created_at) VALUES ('Water', -4000, 'USD', 'monthly', ?, ?, '', ?)", (on(20), checking, on(60)))
    app.send_file("bank.csv", f"Date,Description,Amount\n{on(30)},Corner Shop,-5.00\n{on(1)},Corner Shop,-6.00\n", account_id=checking)
    [x] = [x for x in app.get("/api/reminders").json()["now"] if x["kind"] == "late"]
    assert "Water" in x["text"] and on(20) in x["text"]
    app.ok("/api/reminders/later", {"key": x["key"], "days": 14})
    d = app.get("/api/reminders").json()
    assert not [y for y in d["now"] if y["kind"] == "late"] and d["quiet"][0]["until"] == (day + timedelta(days=14)).isoformat()
    app.delete(f"/api/reminders/{x['key']}")
    assert [y for y in app.get("/api/reminders").json()["now"] if y["kind"] == "late"]


def test_figures_that_ship_with_the_app_say_when_they_are_old(app, settings):
    with connect(settings.db_path) as conn:
        assert not [x for x in remind.aged(conn, "2026-12-29") if "limits" in x["key"] or "rates" in x["key"]]
        later = {x["key"].split(":")[1] for x in remind.aged(conn, f"{max(limits.SIMPLE) + 1}-06-01")}
        assert {"limits", "cpi", "rates"} <= later and "typical" not in later     # nothing planned, so no price rests on it


# A year for taxes

def test_a_year_is_summed_up_and_says_what_is_not_proven(app, settings, checking):
    app.send_file("y.csv", "Date,Description,Amount\n2025-02-01,Interest Payment,1.25\n2025-05-01,Food Bank,-50.00\n2026-02-01,Food Bank,-70.00\n", account_id=checking)
    with connect(settings.db_path) as conn:
        conn.execute("UPDATE item SET category='Donations' WHERE amount<0")
        conn.execute("UPDATE item SET category='Interest earned' WHERE amount>0")
        conn.execute("UPDATE item SET status='confirmed' WHERE amount>0")
        assert taxyear.overview(conn, None, "2026-04-01")["year"] == "2025" and taxyear.overview(conn, None, "2026-11-01")["year"] == "2026"
    d = app.get("/api/taxes?year=2025").json()
    found = {r["name"]: r for p in d["parts"] for r in p["rows"]}
    assert found["Interest"]["amount"] == 125 and found["Interest"]["sure"]
    assert found["Donations"]["amount"] == -5000 and not found["Donations"]["sure"] and "1 of 1" in found["Donations"]["says"]
    assert d["years"] == ["2026", "2025"] and d["forms"] == []


# One loan

@node
def test_paying_more_ends_a_loan_sooner_and_never_covering_the_interest_is_said():
    plain, more, once, never, done = run("loan.js", "payoff", "[payoff(1000000,6,20000), payoff(1000000,6,30000), payoff(1000000,6,20000,500000), payoff(1000000,12,10000), payoff(5000,6,100,5000)]")
    assert plain["months"] == 58 and 150000 < plain["interest"] < 160000         # 10,000 at 6% and 200 a month
    assert more["months"] == 37 and more["interest"] < plain["interest"] and once["months"] < 30
    assert never is None and done == {"months": 0, "interest": 0, "path": [0]}
    assert run("loan.js", "span", "[span(1), span(12), span(26)]") == ["1 month", "1 year", "2 years and 2 months"]


def test_a_loan_page_starts_from_what_is_owed(app, checking):
    loan = app.ok("/api/accounts", {"name": "Boat loan", "type": "loan"})["id"]
    assert app.get(f"/api/loans/{loan}").json()["owed"] is None and app.get(f"/api/loans/{checking}").status_code == 404
    app.ok(f"/api/accounts/{loan}/estimate", {"amount": -500000, "as_of": "2026-01-31"})
    assert app.get(f"/api/loans/{loan}").json()["owed"] == 500000


# Addresses

@node
def test_every_place_has_an_address_that_leads_back_to_it():
    known = json.dumps(["review", "ledger", "document", "documents", "search", "rules"])
    there = [["document", 12], ["review", {"kind": "item", "id": 3}], ["search", "coffee & tea / 50%"], ["ledger", None], ["rules", {"tab": "shops", "find": "a=b"}]]
    assert run("where.js", "address, place", f"{json.dumps(there)}.map(([n, w]) => place(address(n, w), {known}))") == there
    assert run("where.js", "address, place", f"[address('rule', {{draft: {{name: 'x'}}, fresh: true}}), place('#document', {known}), place('#nowhere/3', {known}), place('', {known}), place('#search/%E0%A4%A', {known})]") == \
        ["#rule?fresh=true", ["documents", None], ["review", None], ["review", None], ["ledger", None]]


# Taking back what was typed

def test_notes_can_be_changed_and_removed_and_that_undone(app):
    note = app.ok("/api/observations", {"text": "Teh fence"})["id"]
    app.patch(f"/api/observations/{note}", json={"text": "The fence"})
    assert app.get("/api/observations").json()[0]["text"] == "The fence"
    app.delete(f"/api/observations/{note}")
    assert app.get("/api/observations").json() == []
    app.ok(f"/api/decisions/{app.get('/api/decisions').json()[0]['id']}/undo")
    assert app.get("/api/observations").json()[0]["text"] == "The fence" and app.delete("/api/observations/99").status_code == 404


def test_typed_amounts_and_things_can_be_taken_back(app, checking, settings):
    app.ok(f"/api/accounts/{checking}/estimate", {"amount": 10000, "as_of": "2026-01-31"})
    with connect(settings.db_path) as conn:
        typed = rows(conn, "SELECT id FROM balance")[0]["id"]
        conn.execute("INSERT INTO balance (account_id, as_of, amount, basis, created_at) VALUES (?,'2026-02-28',5,'statement','2026-03-01')", (checking,))
        printed = rows(conn, "SELECT MAX(id) id FROM balance")[0]["id"]
    assert app.delete(f"/api/balances/{typed}").status_code == 200 and app.delete(f"/api/balances/{printed}").status_code == 409
    shed = app.ok("/api/assets", {"kind": "other", "name": "Shed", "distance_unit": "mi"})["id"]
    app.ok(f"/api/assets/{shed}/value", {"amount": 90000, "as_of": "2026-01-01"})
    app.patch(f"/api/assets/{shed}", json={"name": "Garden shed"})
    assert app.get("/api/assets").json()[0]["name"] == "Garden shed"
    app.send_file("x.csv", CSV, account_id=checking)
    [item] = [i["id"] for i in app.items() if i["amount"] == -1250]
    app.ok("/api/bulk", {"ids": [item], "set": {"asset_id": shed}})
    assert app.delete(f"/api/assets/{shed}").status_code == 409                  # something still belongs to it
    app.ok("/api/bulk", {"ids": [item], "set": {"asset_id": None}})
    assert app.delete(f"/api/assets/{shed}").status_code == 200 and app.get("/api/assets").json() == []


def test_a_count_of_coins_takes_its_balance_back_with_it(app, settings):
    app.ok("/api/crypto/moves", {"date": "2026-01-05", "symbol": "USDC", "means": "buy", "quantity": "10", "price": "1"})
    coin = app.get("/api/crypto").json()["coins"][0]
    app.ok(f"/api/crypto/coins/{coin['id']}/count", {"quantity": "10", "as_of": "2026-01-06"})
    count = app.get("/api/crypto").json()["coins"][0]["counted"]["id"]
    with connect(settings.db_path) as conn:
        before = rows(conn, "SELECT COUNT(*) n FROM balance WHERE basis='manual'")[0]["n"]
        assert app.delete(f"/api/crypto/counts/{count}").status_code == 200
        assert rows(conn, "SELECT COUNT(*) n FROM balance WHERE basis='manual'")[0]["n"] == max(before - 1, 0)
    assert app.get("/api/crypto").json()["coins"][0]["counted"] is None


# Sharing

def test_a_shared_item_says_how_it_is_known_and_keeps_its_name(app, settings, checking):
    app.send_file("march.csv", CSV, account_id=checking)
    one, two = app.items()
    assert app.post("/api/share", json={"ids": [one["id"]]}).status_code == 409
    app.ok("/api/confirm", {"ids": [one["id"]]})
    first, again = (app.post("/api/share", json={"ids": [one["id"]]}).json()["items"][0] for _ in range(2))
    assert first == again and first["known"] == "confirmed" and len(first["id"]) == 24
    assert not {"account", "account_id", "note"} & set(first)
    got = app.send_file("theirs.json", json.dumps({"format": "mono-share/1", "from": "A friend", "items": [{**first, "date": "2026-07-01"}]}))
    with connect(settings.db_path) as conn:
        data = json.loads(rows(conn, "SELECT data FROM record WHERE source_id=?", got["source_id"])[0]["data"])
    assert data["shared_id"] == first["id"] and data["shared_known"] == "confirmed"


# One look for every page

def test_pages_share_their_parts_and_use_named_colours():
    shared = ("table", "seg", "empty", "field", "pick", "slider", "sub", "r")
    for page in STATIC.glob("*.js"):
        text = page.read_text()
        if page.name != "lib.js":
            assert not [n for n in shared if re.search(rf"^(?:export )?(?:const|function) {n}\b", text, re.M)], page.name
        assert not re.findall(r"""['"`:\s](#[0-9a-fA-F]{6}|rgba?\()""", text), page.name
        for made in re.findall(r"from '\./([\w.]+)'", text):
            assert (STATIC / made).is_file(), f"{page.name} asks for {made}"
    css = (STATIC / "app.css").read_text()
    names, rules = css[: css.index(":root[data-theme=light]")], css[css.index(":root[data-theme=light]"):]
    assert not [d for d in re.findall(r"[\w-]+:([^;{}]+)", rules) if re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(", d)]
    assert not {v for v in re.findall(r"var\((--[\w-]+)", css + "".join(p.read_text() for p in STATIC.glob("*.js")))} - set(re.findall(r"(--[\w-]+):", names + rules + "".join(p.read_text() for p in STATIC.glob("*.js")))) - {"--a"}


def test_the_phone_can_put_it_on_its_home_screen(app):
    page = app.get("/").text
    manifest = re.search(r'rel="manifest" href="([^"]+)"', page)[1]
    d = app.get(manifest)
    assert d.status_code == 200 and "json" in d.headers["content-type"] and d.json()["display"] == "standalone"
    assert all(app.get(manifest.rsplit("/", 1)[0] + "/" + i["src"]).status_code == 200 for i in d.json()["icons"])
