"""One PDF, several accounts. The PDFs here are real files, so the cropped pictures are tested too."""
import io
import shutil

import pytest
from PIL import Image

from mono.ingest.paper import read_accounts

from test_statements import doc


def make_pdf(pages):
    """A small text PDF, written by hand so no extra library is needed."""
    objects = [b"<</Type/Catalog/Pages 2 0 R>>", None, b"<</Type/Font/Subtype/Type1/BaseFont/Courier>>"]
    kids = []
    for page in pages:
        esc = lambda l: l.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream = ("BT /F1 9 Tf 40 760 Td 14 TL " + " ".join(f"({esc(l)}) Tj T*" for l in page.splitlines()) + " ET").encode()
        objects.append(b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream))
        objects.append(b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents %d 0 R/Resources<</Font<</F1 3 0 R>>>>>>" % len(objects))
        kids.append(len(objects))
    objects[1] = b"<</Type/Pages/Count %d/Kids[%s]>>" % (len(kids), b" ".join(b"%d 0 R" % k for k in kids))
    out, at = io.BytesIO(b""), []
    out.write(b"%PDF-1.4\n")
    for n, o in enumerate(objects, 1):
        at.append(out.tell())
        out.write(b"%d 0 obj" % n + o + b"endobj\n")
    start = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1) + b"".join(b"%010d 00000 n \n" % a for a in at))
    out.write(b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (len(objects) + 1, start))
    return out.getvalue()


CHECKING = """EXAMPLE CREDIT UNION
Statement period 12/28/2025 through 01/27/2026
Account summary            Number      Ending balance
Free Checking              xxxx1111         $839.75
Regular Savings            xxxx2222       $1,519.80

FREE CHECKING   Account number xxxx1111
Beginning balance                      $1,000.00
Withdrawals
12/30  City Water                          60.25
01/05  Corner Cafe                         50.00
01/05  Corner Cafe                         50.00
Ending balance                           $839.75
"""
SAVINGS = """REGULAR SAVINGS   Account number xxxx2222
Beginning balance                        $500.00
Deposits
01/09  Zelle payment from
       Sample Person                    1,019.80
Ending balance                         $1,519.80
"""


@pytest.fixture
def joint(app):
    return {k: app.ok("/api/accounts", {"name": f"Example {k}", "type": k, "institution": "Example Credit Union", "last4": n})["id"]
            for k, n in (("checking", "1111"), ("savings", "2222"))}


@pytest.mark.parametrize("pages", [[CHECKING, SAVINGS], [CHECKING + "\n" + SAVINGS]])
def test_split_by_opening_balances(pages):
    p = read_accounts(pages)
    assert [(s["type"], s["last4"]) for s in p.sections] == [("checking", "1111"), ("savings", "2222")]
    assert [(c.account_key, c.amount) for c in p.claims] == [("s1", -6025), ("s1", -5000), ("s1", -5000), ("s2", 101980)]
    assert p.note == "It covers 2 accounts. The rows add up for each."


def test_expected_accounts_are_filled_in_and_everything_is_proven(app, joint):
    r = app.send_file("Statement.pdf", make_pdf([CHECKING, SAVINGS]), institution="Example Credit Union")
    assert r["institution"] == "Example Credit Union" and not r["needs_account"]
    d = doc(app, r)
    assert [(s["account_id"], s["expected"], s["check"]["off"]) for s in d["sections"]] == [(joint["checking"], 1, 0), (joint["savings"], 1, 0)]
    assert d["pages"] == 2 and all(i["true"] for i in app.items())
    assert {a["name"]: a["estimate"] for a in app.get("/api/accounts").json()} == {"Example checking": 83975, "Example savings": 151980}


def test_unknown_accounts_can_be_chosen_per_part(app):
    r = app.send_file("Statement.pdf", make_pdf([CHECKING, SAVINGS]))
    assert r["needs_account"]
    a, b = (app.ok("/api/accounts", {"name": n, "type": t})["id"] for n, t in (("Mine", "checking"), ("Rainy day", "savings")))
    for key, account in (("s1", a), ("s2", b)):
        assert app.patch(f"/api/sources/{r['source_id']}", json={"account_id": account, "section": key}).status_code == 200
    d = doc(app, r)
    assert [(s["account"], s["expected"], len(s["items"])) for s in d["sections"]] == [("Mine", 0, 3), ("Rainy day", 0, 1)]
    assert all(i["true"] for i in app.items())
    app.ok(f"/api/sources/{r['source_id']}/reread")
    assert [s["account"] for s in doc(app, r)["sections"]] == ["Mine", "Rainy day"]


def test_pages_can_be_assigned_by_hand(app, joint):
    """No balances to split by: the user says page 2 is savings and page 3 has no transactions."""
    strip = lambda t: "\n".join(l for l in t.splitlines() if "alance" not in l and "xxxx" not in l)
    r = app.send_file("Statement.pdf", make_pdf([strip(CHECKING), strip(SAVINGS), "01/20 Example of how to balance your account 25.00"]))
    assert len(doc(app, r)["sections"]) == 1 and len(app.items()) == 5
    assert app.put(f"/api/sources/{r['source_id']}/pages", json={"pages": {"1": joint["checking"], "2": joint["savings"], "3": 0}}).status_code == 200
    d = doc(app, r)
    assert [(s["account_id"], len(s["items"])) for s in d["sections"]] == [(joint["checking"], 3), (joint["savings"], 1)] and len(app.items()) == 4
    key = d["sections"][1]["key"]
    app.put(f"/api/sources/{r['source_id']}/balances", json={"section": key, "opening_date": "2025-12-27", "opening": 50000, "closing_date": "2026-01-27", "closing": 151980})
    d = doc(app, r)
    assert d["sections"][0]["check"] is None and d["sections"][1]["check"]["off"] == 0
    app.put(f"/api/sources/{r['source_id']}/pages", json={"pages": {}})
    assert len(doc(app, r)["sections"]) == 1


def test_a_single_row_can_be_moved_to_the_other_account(app, joint):
    r = app.send_file("Statement.pdf", make_pdf([CHECKING, SAVINGS]))
    row = doc(app, r)["sections"][0]["items"][0]
    app.ok(f"/api/sources/{r['source_id']}/rows", {"line": row["line"], "part": 0, "section": "s2"})
    d = doc(app, r)
    assert [len(s["items"]) for s in d["sections"]] == [2, 2] and d["sections"][0]["check"]["off"] == -6025
    moved = next(i for i in app.items() if i["merchant"] == "City Water")
    assert moved["account_id"] == joint["savings"] and moved["amount"] == -6025
    app.ok(f"/api/sources/{r['source_id']}/rows", {"line": row["line"], "part": 0, "section": "s1"})
    assert all(s["check"]["off"] == 0 for s in doc(app, r)["sections"])


def test_statement_read_before_the_split_existed(app, joint, monkeypatch):
    """The whole file sat in checking. Reading it again moves the savings rows out."""
    from mono.ingest import paper
    monkeypatch.setattr(paper, "_parts", lambda pages: [])
    r = app.send_file("Statement.pdf", make_pdf([CHECKING, SAVINGS]), account_id=joint["checking"])
    assert doc(app, r)["check"]["off"] != 0 and {i["account_id"] for i in app.items()} == {joint["checking"]}
    monkeypatch.undo()
    app.ok(f"/api/sources/{r['source_id']}/reread")
    assert {i["merchant"]: i["account_id"] for i in app.items()}["Zelle payment from Sample Person"] == joint["savings"]
    assert [s["check"]["off"] for s in doc(app, r)["sections"]] == [0, 0] and all(i["true"] for i in app.items())


def test_other_exports_tell_which_account_it_is(app):
    a = app.ok("/api/accounts", {"name": "One", "type": "checking"})["id"]
    app.ok("/api/accounts", {"name": "Two", "type": "checking"})
    app.send_file("a.csv", "Date,Description,Amount\n12/30/2025,CITY WATER,-60.25\n01/05/2026,CORNER CAFE,-50.00\n01/05/2026,CORNER CAFE,-50.00\n", account_id=a)
    d = doc(app, app.send_file("Statement.pdf", make_pdf([CHECKING, SAVINGS])))
    assert [s["account_id"] for s in d["sections"]] == [a, None]


@pytest.mark.skipif(not shutil.which("pdftotext"), reason="needs Poppler")
def test_each_row_has_its_own_picture(app, joint):
    r = app.send_file("Statement.pdf", make_pdf([CHECKING, SAVINGS]))
    rows = [i for s in doc(app, r)["sections"] for i in s["items"]]
    assert [i["written"].split()[1] for i in rows] == ["City", "Corner", "Corner", "Zelle"]
    shots = [app.get(f"/api/sources/{r['source_id']}/crop", params={"line": i["line"], "page": i["page"]}) for i in rows]
    assert all(s.status_code == 200 for s in shots)
    sizes = [Image.open(io.BytesIO(s.content)).size for s in shots]
    assert all(300 < w < 900 for w, _ in sizes) and all(h < 45 for _, h in sizes[:3]) and 50 < sizes[3][1] < 65      # the wrapped row shows both lines
    assert app.get(f"/api/sources/{r['source_id']}/pages/2").headers["content-type"] == "image/png"
    assert app.get(f"/api/sources/{r['source_id']}/crop", params={"line": 999, "page": 1}).status_code == 404


def test_identical_rows_get_the_right_one(tmp_path):
    from mono import locate
    path = tmp_path / "x.pdf"
    path.write_bytes(make_pdf([CHECKING]))
    calls, real = [], Image.Image.crop
    lines = CHECKING.splitlines()
    at = [n for n, l in enumerate(lines, 1) if "Cafe" in l]
    boxes = [box for box, t in locate._lines(str(path), "t", 1) if "Cafe" in t]
    Image.Image.crop = lambda self, box=None: calls.append(box) or real(self, box)
    try:
        for n in at:
            locate.crop(str(path), "t", 1, CHECKING, n, 1)
    finally:
        Image.Image.crop = real
    assert [c[1] for c in calls] == [int(b[1] - 5) for b in boxes]


def test_bank_named_in_a_transaction_is_not_the_institution(app):
    assert app.send_file("a.csv", "Date,Description,Amount\n01/02/2026,CHASE CARD PAYMENT,-5.00\n")["institution"] is None


def test_an_export_follows_once_its_statement_is_placed(app):
    e = app.send_file("a.csv", "Date,Description,Amount\n12/30/2025,CITY WATER,-60.25\n01/05/2026,CORNER CAFE,-50.00\n01/05/2026,CORNER CAFE,-50.00\n02/01/2026,CHEVRON,-40.00\n")
    r = app.send_file("Statement.pdf", make_pdf([CHECKING, SAVINGS]))
    a = app.ok("/api/accounts", {"name": "Mine", "type": "checking"})["id"]
    app.patch(f"/api/sources/{r['source_id']}", json={"account_id": a, "section": "s1"})
    d = doc(app, e)
    assert (d["account_id"], d["expected"]) == (a, 1) and app.get("/api/accounts").json()[0]["estimate"] == 83975 - 4000
    app.patch(f"/api/sources/{e['source_id']}", json={"account_id": a})
    assert doc(app, e)["expected"] == 0


def test_status_can_be_marked_good_and_taken_back(app, joint):
    r = app.send_file("Statement.pdf", make_pdf([CHECKING, SAVINGS]))
    i = doc(app, r)["items"][0]
    app.ok("/api/confirm", {"ids": [i["id"]]})
    now = doc(app, r)["items"][0]
    assert now["status"] == "confirmed" and now["category_by"] == "suggested"       # good says nothing about the category
    app.ok(f"/api/items/{i['id']}/reopen")
    assert doc(app, r)["items"][0]["status"] == "unconfirmed"


@pytest.mark.skipif(not (shutil.which("tesseract") and shutil.which("pdftoppm")), reason="needs Tesseract and Poppler")
def test_scanned_statement_is_split_and_pictured(app, joint, tmp_path):
    import subprocess
    (tmp_path / "a.pdf").write_bytes(make_pdf([CHECKING, SAVINGS]))
    subprocess.run(["pdftoppm", "-r", "200", "-png", str(tmp_path / "a.pdf"), str(tmp_path / "p")], check=True)
    pages = [Image.open(p).convert("RGB") for p in sorted(tmp_path.glob("p*.png"))]
    pages[0].save(tmp_path / "scan.pdf", save_all=True, append_images=pages[1:], resolution=200)
    r = app.send_file("scan.pdf", (tmp_path / "scan.pdf").read_bytes())
    d = doc(app, r)
    assert [s["account_id"] for s in d["sections"]] == [joint["checking"], joint["savings"]]
    i = d["sections"][0]["items"][0]
    assert app.get(f"/api/sources/{r['source_id']}/crop", params={"line": i["line"], "page": i["page"]}).status_code == 200


def test_rows_added_before_the_split_stay_visible_and_removable(app, joint, monkeypatch):
    from mono.ingest import paper
    monkeypatch.setattr(paper, "_parts", lambda pages: [])
    r = app.send_file("Statement.pdf", make_pdf([CHECKING, SAVINGS]), account_id=joint["checking"])
    app.ok(f"/api/sources/{r['source_id']}/rows", {"date": "2026-01-06", "amount": -100, "merchant": "Extra"})
    monkeypatch.undo()
    app.ok(f"/api/sources/{r['source_id']}/reread")
    first = doc(app, r)["sections"][0]
    extra = next(i for i in first["items"] if i["added"])
    assert first["check"]["off"] == 100 and len(first["items"]) == 4
    app.delete(f"/api/sources/{r['source_id']}/rows", params={"added": extra["added"]})
    assert [s["check"]["off"] for s in doc(app, r)["sections"]] == [0, 0] and all(i["true"] for i in app.items())


def test_a_different_number_is_never_expected(app):
    app.ok("/api/accounts", {"name": "Savings 7731", "type": "savings", "institution": "Example Credit Union"})
    d = doc(app, app.send_file("Statement.pdf", make_pdf([CHECKING, SAVINGS]), institution="Example Credit Union"))
    assert [s["account_id"] for s in d["sections"]] == [None, None]
