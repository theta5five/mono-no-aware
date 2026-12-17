import io
from datetime import date

import pytest
from PIL import Image, ImageDraw, ImageFont

from mono.ingest.base import cents, guess_order, parse_date
from mono.ingest.paper import read_receipt, read_statement
from mono.ingest.tables import read_csv
from mono.ingest.track import read_gpx


@pytest.mark.parametrize("text,value", [("$1,234.50", 123450), ("(12.00)", -1200), ("12.00-", -1200), ("-$5", -500), ("1.234,50", 123450), ("", None), ("abc", None)])
def test_cents(text, value):
    assert cents(text) == value


def test_dates():
    assert parse_date("13/02/2026") == "2026-02-13"
    assert parse_date("02/03/2026", "DMY") == "2026-03-02"
    assert parse_date("20260605120000[-8:PST]") == "2026-06-05"
    assert parse_date("Jun 3, 2026") == "2026-06-03"
    assert parse_date("02/31/2026") is None
    assert guess_order(["01/02/2026", "25/02/2026"], "MDY") == ("DMY", True)


def test_card_export_with_positive_purchases_is_flipped():
    p = read_csv("Date,Description,Amount\n06/13/2026,SHOP,10.00\n06/14/2026,CAFE,4.00\n06/15/2026,PAYMENT,-2.00\n06/16/2026,X Y,1.00\n", "credit")
    assert [c.amount for c in p.claims] == [-1000, -400, 200, -100] and "flipped" in p.note


def test_debit_credit_columns():
    p = read_csv("Posted Date,Description,Debit,Credit,Balance\n2026-06-02,RENT,900.00,,100.00\n2026-06-01,PAY,,1000.00,1000.00\n")
    assert [c.amount for c in p.claims] == [-90000, 100000] and p.balances[-1] == {"as_of": "2026-06-02", "amount": 10000, "account_key": None}


def test_printed_statement_sections_and_year_turn():
    page = """Statement period 12/15/2025 through 01/14/2026
Deposits and credits
01/02 PAYROLL ACME 1,500.00
Withdrawals and debits
12/28 CITY WATER 60.25
01/05 MORTGAGE CO 1,200.00
Ending balance 1,239.75"""
    p = read_statement([page])
    assert [(c.date, c.amount) for c in p.claims] == [("2026-01-02", 150000), ("2025-12-28", -6025), ("2026-01-05", -120000)]
    assert p.balances[0]["amount"] == 123975 and p.balances[0]["as_of"] == "2026-01-14"


def test_receipt_that_does_not_add_up_says_so():
    p = read_receipt("SHOP\n06/03/2026\nTHING 5.00\nTOTAL 9.00\n")
    assert "add up" in p.note and p.claims[0].confidence < .9


def test_fuel_receipt_gallons_and_odometer():
    p = read_receipt("SHELL\n06/03/2026\nGALLONS 10.234\nODOMETER 45,210\nFUEL TOTAL 41.10\n")
    assert p.claims[0].extra["gallons"] == 10.234 and round(p.readings[0][2] / 1.609344) == 45210


def test_obd_log(app):
    car = app.ok("/api/assets", {"name": "Civic", "kind": "car"})["id"]
    head = "Device Time,Longitude,Latitude,Engine RPM(rpm),Speed (OBD)(km/h),Engine Coolant Temperature(°C),DTC\n"
    body = "".join(f"03-Jun-2026 08:{m:02}:{s:02}.000,-122.3,47.6,{2000 + s},60,{80 + m},{'P0420' if m == 9 else ''}\n" for m in range(10) for s in range(0, 60, 10))
    app.send_file("trackLog.csv", head + body, asset_id=car)
    trip = app.get("/api/review").json()["trips"][0]
    assert trip["distance_m"] == pytest.approx(60000 / 3600 * 590, rel=.01)
    detail = app.get("/api/assets").json()[0]["trips"][0]["data"]
    assert detail["codes"] == ["P0420"] and len(detail["series"]) == 10 and detail["max_coolant_c"] == 89


def test_gpx():
    p = read_gpx('<gpx xmlns="http://www.topografix.com/GPX/1/1"><trk><trkseg><trkpt lat="47.60" lon="-122.3"><time>2026-06-03T08:00:00Z</time></trkpt>'
                 '<trkpt lat="47.61" lon="-122.3"><time>2026-06-03T08:05:00Z</time></trkpt></trkseg></trk></gpx>')
    assert p.trips[0]["distance_m"] == pytest.approx(1112, abs=5)


def test_photo_of_receipt_with_place(app):
    img = Image.new("RGB", (900, 900), "white")
    d, font = ImageDraw.Draw(img), ImageFont.load_default(44)
    for n, l in enumerate(["CORNER MARKET", "06/03/2026", "APPLES 4.50", "BREAD 3.25", "TOTAL 7.75"]):
        d.text((60, 60 + n * 90), l, fill="black", font=font)
    exif = Image.Exif()
    exif[306] = "2026:06:03 14:30:00"
    exif.get_ifd(0x8825).update({1: "N", 2: (47.0, 36.0, 0.0), 3: "W", 4: (122.0, 18.0, 0.0)})
    buf = io.BytesIO()
    img.save(buf, "JPEG", exif=exif)
    r = app.send_file("IMG_1.jpg", buf.getvalue())
    assert r["kind"] == "receipt" and app.items()[0]["amount"] == -775
    photo = app.get("/api/places").json()["photos"][0]
    assert (photo["lat"], photo["lon"]) == (47.6, -122.3)


def test_unreadable_files_are_kept(app):
    r = app.send_file("broken.pdf", b"%PDF-1.4 nope")
    assert r["status"] == "unread" and app.get(f"/api/sources/{r['source_id']}/file").content == b"%PDF-1.4 nope"


def test_forecast_finds_repeats_and_uses_whole_months(app, settings, checking):
    from mono.forecast import project
    from mono.db import connect
    out = ["Date,Description,Amount"]
    for m in range(1, 7):
        out += [f"2026-{m:02}-03,LANDLORD RENT,-1000.00", f"2026-{m:02}-12,SAFEWAY,-{100 + m * 10}.00", f"2026-{m:02}-20,SAFEWAY,-50.00"]
    app.send_file("y.csv", "\n".join(out), account_id=checking)
    app.ok(f"/api/accounts/{checking}/estimate", {"amount": 500000, "as_of": "2026-07-01"})
    conn = connect(settings.db_path)
    f = project(conn, 12, today=date(2026, 7, 1))
    assert [r["merchant"] for r in f["recurring"]] == ["LANDLORD RENT"]
    g = next(c for c in f["categories"] if c["category"] == "Groceries")
    assert g["expected"] == -18500 and g["months"] == 6
    assert {m["fixed"] for m in f["months"]} == {-100000}          # rent lands exactly once every month
    assert f["months"][1]["expected"] == -118500 and f["opening"] == 500000

