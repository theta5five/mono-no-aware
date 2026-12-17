"""Writes invented files to samples/out so you can try the app without your own data."""
import random
from datetime import date, datetime, timedelta
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).with_name("out")
OUT.mkdir(exist_ok=True)
random.seed(7)
today = date.today()
start = (today.replace(day=1) - timedelta(days=185)).replace(day=1)
last = today - timedelta(days=3)

rows, balance, d = [], 4200.00, start
while d <= last:
    if d.day in (1, 15):
        rows.append((d, "ACME CORP PAYROLL DIR DEP", 2150.00))
    if d.day == 2:
        rows.append((d, "CEDARVIEW RENT", -1450.00))
    if d.day == 9:
        rows.append((d, "CITY LIGHT ELECTRIC", -round(random.uniform(70, 130), 2)))
    if d.day == 12:
        rows.append((d, "NETFLIX.COM", -15.49))
    if d.weekday() == 5:
        rows.append((d, "SAFEWAY #1448 SEATTLE WA", -round(random.uniform(45, 120), 2)))
    if d.weekday() == 2 and random.random() < .7:
        rows.append((d, "CHEVRON 0093817", -round(random.uniform(34, 55), 2)))
    d += timedelta(days=1)
buy = last - timedelta(days=4)
rows += [(buy + timedelta(days=1), "PINE ST HARDWARE SEATTLE WA", -47.85), (buy, "SQ *TMBR LLC", -18.00), (buy, "ONLINE TRANSFER TO SAVINGS", -300.00)]
rows.sort(key=lambda r: r[0])


def export(name, chosen):
    running, lines = balance, []
    for when, who, amount in rows:
        running += amount
        if when in chosen:
            lines.append(f"{when:%m/%d/%Y},{who},{amount:.2f},{running:.2f}")
    (OUT / name).write_text("Date,Description,Amount,Balance\n" + "\n".join(lines) + "\n")


days = [start + timedelta(days=n) for n in range((last - start).days + 1)]
export("checking-first-half.csv", days[:130])
export("checking-second-half.csv", days[115:])           # overlaps on purpose


def receipt(name, lines):
    img = Image.new("RGB", (820, 120 + 62 * len(lines)), "#f7f6f2")
    draw, font = ImageDraw.Draw(img), ImageFont.load_default(38)
    for n, (left, right) in enumerate(lines):
        draw.text((60, 60 + n * 62), left, fill="#222", font=font)
        draw.text((760 - draw.textlength(right, font=font), 60 + n * 62), right, fill="#222", font=font)
    exif = Image.Exif()
    exif[306] = f"{buy:%Y:%m:%d} 16:20:00"
    exif.get_ifd(0x8825).update({1: "N", 2: (47.0, 36.0, 36.0), 3: "W", 4: (122.0, 19.0, 48.0)})
    img.save(OUT / name, quality=90, exif=exif)


receipt("receipt-hardware.jpg", [("PINE ST HARDWARE", ""), (f"{buy:%m/%d/%Y}", ""), ("DECK SCREWS", "12.99"), ("WOOD STAIN", "24.50"), ("SANDPAPER", "6.15"),
                                 ("SUBTOTAL", "43.64"), ("TAX", "4.21"), ("TOTAL", "47.85")])
receipt("receipt-cafe.jpg", [("TIMBER CAFE", ""), (f"{buy:%m/%d/%Y}", ""), ("SANDWICH", "13.00"), ("COFFEE", "5.00"), ("TOTAL", "18.00")])

t = f"{buy + timedelta(days=1):%Y%m%d}"
(OUT / "savings.ofx").write_text(f"OFXHEADER:100\n\n<OFX><STMTRS><CURDEF>USD<BANKACCTFROM><BANKID>1<ACCTID>000007731<ACCTTYPE>SAVINGS</BANKACCTFROM>\n<BANKTRANLIST>\n"
                                 f"<STMTTRN><TRNTYPE>CREDIT<DTPOSTED>{t}<TRNAMT>300.00<FITID>S1<NAME>TRANSFER FROM CHECKING</STMTTRN>\n</BANKTRANLIST>\n"
                                 f"<LEDGERBAL><BALAMT>6120.00<DTASOF>{t}</LEDGERBAL></STMTRS></OFX>\n")
drive = datetime(buy.year, buy.month, buy.day, 15, 50)
log = ["Device Time,Longitude,Latitude,Engine RPM(rpm),Speed (OBD)(km/h),Engine Coolant Temperature(°C),DTC"]
for n in range(150):
    at = drive + timedelta(seconds=10 * n)
    log.append(f"{at:%d-%b-%Y %H:%M:%S}.000,{-122.36 + n * .0002:.5f},{47.58 + (n ** 1.5) * .000016:.5f},{1400 + n % 40 * 30},{35 + n % 30},{60 + min(n, 31)},{'P0420' if n > 120 else ''}")
(OUT / "obd-drive.csv").write_text("\n".join(log) + "\n", encoding="utf-8")
print(f"Wrote {len(list(OUT.iterdir()))} files to {OUT}")
