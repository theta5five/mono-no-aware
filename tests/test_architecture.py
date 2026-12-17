"""Promises taken from the August 2026 architecture: continuity, independence, reading runs, files left in place."""
import json
import shutil
import sqlite3

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from mono import ingest as reading
from mono.api import create_app
from mono.continuity import chain
from mono.db import MIGRATIONS, connect, migrate

from test_core import BANK, RECEIPT

RUNNING = ("Date,Description,Amount,Balance\n06/01/2026,OPENING COFFEE,-5.00,1000.00\n06/02/2026,SHELL OIL,-40.00,960.00\n"
           "06/03/2026,PAYROLL,500.00,1460.00\n06/05/2026,CITY WATER,-60.00,1400.00\n")


def review(app):
    return app.get("/api/review").json()


def test_balances_prove_the_items_between_them(app, checking):
    app.send_file("a.csv", RUNNING, account_id=checking)
    seg = app.get("/api/accounts").json()[0]["chain"][0]
    assert (seg["state"], seg["gap"], seg["count"]) == ("proven", 0, 3)
    water = next(i for i in app.items() if i["merchant"] == "CITY WATER")
    a = app.get(f"/api/items/{water['id']}").json()["assessment"]
    assert a["balance_proves"] and a["fields"]["amount"]["sure"] == 40 and a["fields"]["merchant"]["sure"] == 30
    assert review(app)["findings"] == []
    assert water["true"] is False                     # one export agreeing with itself isn't enough


def test_a_gap_is_found_explained_and_closes_when_fixed(app, checking):
    app.send_file("a.csv", RUNNING, account_id=checking)
    water = next(i for i in app.items() if i["merchant"] == "CITY WATER")
    app.ok(f"/api/items/{water['id']}/reject")
    f = review(app)["findings"][0]
    assert f["amount"] == -6000 and f["clues"][0]["item_id"] == water["id"] and "rejected" in f["clues"][0]["text"]
    app.ok(f"/api/items/{water['id']}/reopen")
    assert review(app)["findings"] == []


def test_a_gap_can_be_set_aside(app, checking):
    app.send_file("a.csv", RUNNING, account_id=checking)
    app.ok(f"/api/items/{next(i['id'] for i in app.items() if i['amount'] == 50000)}/reject")
    app.ok("/api/findings/dismiss", {"key": review(app)["findings"][0]["key"]})
    assert review(app)["findings"] == []


def test_receipt_date_does_not_break_the_balance(app, checking):
    """Bought on the 31st, posted on the 2nd: the bank's date decides which stretch it belongs to."""
    app.send_file("a.csv", "Date,Description,Amount,Balance\n06/01/2026,COFFEE,-5.00,100.00\n06/02/2026,TRADER JOES,-20.50,79.50\n", account_id=checking)
    app.send_file("r.txt", RECEIPT.replace("06/03/2026", "05/31/2026"))
    item = next(i for i in app.items() if i["amount"] == -2050)
    assert item["date"] == "2026-05-31" and item["documents"] == 2
    assert app.get("/api/accounts").json()[0]["chain"][0]["state"] == "proven"


def test_copies_of_a_receipt_are_one_source(app, checking):
    app.send_file("r.txt", RECEIPT)
    app.send_file("scan.txt", RECEIPT + "\n")
    item = app.items()[0]
    a = app.get(f"/api/items/{item['id']}").json()["assessment"]
    assert item["documents"] == 2 and a["independent_sources"] == 1 and a["fields"]["amount"]["sure"] == 30
    app.send_file("a.csv", BANK, account_id=checking)
    a = app.get(f"/api/items/{item['id']}").json()["assessment"]
    assert a["independent_sources"] == 2 and a["fields"]["amount"]["sure"] == 40


def test_tax_needs_more_than_budgeting(app, checking):
    app.send_file("a.csv", BANK, account_id=checking)
    i = next(i for i in app.items() if i["amount"] == -2050)
    app.ok("/api/confirm", {"ids": [i["id"]], "fields": {"category": "Groceries"}})
    enough = lambda: {e["purpose"]: e for e in app.get(f"/api/items/{i['id']}").json()["assessment"]["enough_for"]}
    assert enough()["account"]["enough"] and enough()["tax"]["short"] == ["receipt is missing"]
    app.send_file("r.txt", RECEIPT)
    assert enough()["tax"]["enough"]


def test_things_left_out_on_purpose(app, checking):
    app.ok("/api/prefs", {"receipt": False, "location": False})
    app.send_file("t.gpx", '<gpx><trk><trkseg><trkpt lat="47.6" lon="-122.3"><time>2026-06-03T08:00:00Z</time></trkpt>'
                  '<trkpt lat="47.7" lon="-122.3"><time>2026-06-03T09:00:00Z</time></trkpt></trkseg></trk></gpx>')
    assert app.get("/api/places").json()["trips"][0]["path"] == []
    app.send_file("a.csv", BANK, account_id=checking)
    a = app.get(f"/api/items/{app.items()[0]['id']}").json()["assessment"]
    assert a["fields"]["receipt"]["state"] == "not wanted"


def test_unwanted_file_is_remembered_only_by_fingerprint(app, settings):
    r = app.send_file("r.txt", RECEIPT)
    app.delete(f"/api/sources/{r['source_id']}", params={"never_again": True})
    assert app.items() == [] and not [p for p in settings.files_dir.rglob("*") if p.is_file()]
    assert app.send_file("again.txt", RECEIPT)["ignored"]
    app.delete(f"/api/ignored/{app.get('/api/ignored').json()[0]['id']}")
    assert app.send_file("again.txt", RECEIPT)["new"] == 1


def test_better_reader_replaces_its_own_work_only(app, checking, monkeypatch):
    r = app.send_file("a.csv", BANK, account_id=checking)
    tj, shell = (next(i for i in app.items() if i["amount"] == a) for a in (-2050, -4110))
    app.ok("/api/confirm", {"ids": [tj["id"]], "fields": {"merchant": "Trader Joe's"}})
    real = reading.read_csv

    def better(*args):
        out = real(*args)
        out.claims[0].merchant, out.claims[1].merchant = "TRADER JOES", "Shell"
        return out
    monkeypatch.setattr(reading, "read_csv", better)
    out = app.ok(f"/api/sources/{r['source_id']}/reread")
    assert (out["replaced"], out["same"], out["new"]) == (2, 0, 0)
    now = {i["id"]: i for i in app.items()}
    assert now[tj["id"]]["merchant"] == "Trader Joe's" and now[shell["id"]]["merchant"] == "Shell" and len(now) == 2
    held = app.get(f"/api/items/{tj['id']}").json()["evidence"]
    assert [e["link_status"] for e in held] == ["rejected", "proposed"]               # kept, a decision rested on it
    assert len(app.get(f"/api/items/{shell['id']}").json()["evidence"]) == 1          # not kept, nothing did
    assert app.ok(f"/api/sources/{r['source_id']}/reread")["same"] == 2


def test_failed_reread_changes_nothing(app, checking, monkeypatch):
    r = app.send_file("a.csv", BANK, account_id=checking)
    monkeypatch.setattr(reading, "read_csv", lambda *a: 1 / 0)
    assert app.post(f"/api/sources/{r['source_id']}/reread").status_code == 409 and len(app.items()) == 2


@pytest.fixture
def photos(tmp_path_factory):
    root = tmp_path_factory.mktemp("stuff")
    (root / "sub").mkdir()
    (root / "bank.csv").write_text(BANK)
    (root / "notes.docx").write_text("not looked at")
    (root / ".hidden.csv").write_text(RUNNING)
    Image.new("RGB", (60, 60), "red").save(root / "sub" / "a.jpg")
    return root


def test_folders_are_read_in_place(app, settings, photos):
    f = app.ok("/api/folders", {"path": str(photos)})["id"]
    out = app.ok(f"/api/folders/{f}/look")
    assert (out["added"], out["remaining"]) == (2, 0) and len(app.items()) == 2
    assert not settings.files_dir.exists()                                             # nothing copied
    src = {s["name"]: s for s in app.get("/api/sources").json()}
    assert src["a.jpg"]["at_path"] == str(photos / "sub" / "a.jpg")
    assert app.get(f"/api/sources/{src['bank.csv']['id']}/file").text == BANK
    assert app.ok(f"/api/folders/{f}/look")["known"] == 2
    app.delete(f"/api/sources/{src['bank.csv']['id']}", params={"never_again": True})
    assert (photos / "bank.csv").exists() and app.ok(f"/api/folders/{f}/look")["skipped"] == 1


def test_changed_original_is_not_passed_off_as_the_same(app, photos):
    f = app.ok("/api/folders", {"path": str(photos)})["id"]
    app.ok(f"/api/folders/{f}/look")
    s = next(s for s in app.get("/api/sources").json() if s["name"] == "bank.csv")
    (photos / "bank.csv").write_text(RUNNING)
    assert app.get(f"/api/sources/{s['id']}/file").status_code == 404 and len(app.items()) == 2


def test_photos_get_a_deeper_look_only_when_asked(app, photos, monkeypatch):
    calls = []
    monkeypatch.setattr("mono.ingest.photo.ocr", lambda p: calls.append(p) or "")
    f = app.ok("/api/folders", {"path": str(photos)})["id"]
    app.ok(f"/api/folders/{f}/look")
    assert calls == []
    app.patch(f"/api/folders/{f}", json={"path": str(photos), "read_photos": True})
    app.ok(f"/api/folders/{f}/look")
    app.ok(f"/api/folders/{f}/look")
    assert len(calls) == 1


def test_missing_regular_charge_and_impossible_travel(app, checking):
    out = ["Date,Description,Amount"] + [f"2026-{m:02}-12,NETFLIX,-15.49" for m in range(1, 5)] + ["2026-05-30,SHOP,-3.00"]
    app.send_file("a.csv", "\n".join(out), account_id=checking)
    track = lambda lat, t: (f'<gpx><trk><trkseg><trkpt lat="{lat}" lon="-122"><time>2026-06-03T{t}:00Z</time></trkpt>'
                            f'<trkpt lat="{lat}" lon="-122.01"><time>2026-06-03T{t}:30Z</time></trkpt></trkseg></trk></gpx>')
    app.send_file("home.gpx", track(47, "08:00"))
    app.send_file("far.gpx", track(20, "08:10"))
    assert {f["kind"] for f in review(app)["findings"]} == {"expected", "place"}


def test_graph_runs_one_way_from_file_to_item(app, checking):
    app.send_file("a.csv", BANK, account_id=checking)
    app.send_file("r.txt", RECEIPT)
    i = next(i for i in app.items() if i["documents"] == 2)
    g = app.get(f"/api/items/{i['id']}/graph").json()
    rank = {"artifact": 0, "analysis": 1, "evidence": 2, "assertion": 3, "item": 4}
    kind = {n["id"]: rank[n["type"]] for n in g["nodes"]}
    assert len(g["edges"]) == 8 and all(kind[e["to"]] == kind[e["from"]] + 1 for e in g["edges"])


def test_upgrade_keeps_everything_and_backs_up_first(tmp_path, settings):
    old = sqlite3.connect(tmp_path / "mono.db")
    old.executescript(MIGRATIONS[0].read_text() + "PRAGMA user_version=1;")
    old.executescript("""INSERT INTO source (id,sha256,name,mime,kind,path,size,added_at) VALUES (1,'x','a.csv','text/csv','statement','p',1,'2026-01-01');
        INSERT INTO record (id,source_id,role,data) VALUES (1,1,'bank','{"date":"2026-06-02","amount":-100,"merchant":"A","currency":"USD","account_id":null}');
        INSERT INTO item (id,status,amount,currency,date,merchant,created_at) VALUES (1,'confirmed',-100,'USD','2026-06-02','A','2026-01-01');
        INSERT INTO link (item_id,record_id,status) VALUES (1,1,'confirmed');""")
    old.commit()
    old.close()
    with TestClient(create_app(settings), headers={"X-Mono": "1"}) as c:
        assert c.get("/api/items/1").json()["assessment"]["fields"]["amount"]["sure"] == 50
        assert c.get("/api/sources").json()[0]["outdated"]
    saved = list((tmp_path / "backups").glob("*.db"))
    assert len(saved) == 1 and sqlite3.connect(saved[0]).execute("PRAGMA user_version").fetchone()[0] == 1
