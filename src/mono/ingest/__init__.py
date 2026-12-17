"""Take in one file: note where it is, read what it claims, hand the claims to the matcher.

Reading is recorded as a run (table `analysis`): which reader, which version, what it was
allowed to look at. A better reader can then redo its own work without touching decisions.
"""
import hashlib
import json
import mimetypes
import time
from pathlib import Path

from .. import correlate
from ..db import Conflict, insert, now, one, rows, transaction, update
from ..prefs import prefs
from .base import Claim, Parsed
from .ofx import read_ofx
from .paper import pdf_text, read_document
from .photo import read_photo
from .shared import read_shared
from .tables import read_csv
from .track import read_gpx

IMAGES = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".tif", ".tiff"}
TABLES = {".csv", ".tsv"}
BANK = {".ofx", ".qfx", ".qbo"}
# Raise a reader's number when it gets better. Files it read before are then offered for reading again.
VERSIONS = {"photo": 1, "pdf": 3, "bank": 1, "gpx": 1, "table": 3, "shared": 1, "text": 1}
ACTIVE = "l.status!='rejected'"


def reader_for(name):
    ext = Path(name).suffix.lower()
    return ("photo" if ext in IMAGES else "pdf" if ext == ".pdf" else "bank" if ext in BANK else "gpx" if ext == ".gpx"
            else "table" if ext in TABLES else "shared" if ext == ".json" else "text")


def _decode(data):
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def read(name, data, settings, account_type=None, photo_text=True) -> Parsed:
    reader, order = reader_for(name), settings.date_order
    try:
        if reader == "photo":
            return read_photo(data, order, photo_text)
        if reader == "pdf" or data[:5] == b"%PDF-":
            return read_document(pdf_text(data), order, account_type=account_type, name=name)
        if b"\0" in data[:2000]:
            return Parsed("document", status="unread", note="This file type can't be read yet. The original is kept.")
        text = _decode(data)
        if reader == "bank" or "<OFX>" in text[:3000].upper():
            return read_ofx(text)
        if reader == "gpx":
            return read_gpx(text)
        if reader == "shared" and (shared := read_shared(text)):
            return shared
        if reader == "table":
            return read_csv(text, account_type, order)
        return read_document([text], order, account_type=account_type, name=name)
    except Exception as e:                       # never lose a file because a reader failed
        return Parsed("document", status="unread", note=f"Couldn't be read ({type(e).__name__}). The original is kept.")


def original(conn, settings, source):
    """The file itself: our copy, or wherever it was last seen unchanged."""
    if source["kept"]:
        path = settings.data_dir / source["path"]
        return path if source["path"] and path.is_file() else None
    for l in rows(conn, "SELECT path FROM location WHERE source_id=? ORDER BY seen_at DESC", source["id"]):
        path = Path(l["path"])
        try:
            if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == source["sha256"]:
                return path
        except OSError:
            continue
    return None


def ingest(conn, settings, name, data, account_id=None, asset_id=None, at_path=None, photo_text=True) -> dict:
    """at_path: the file stays where it is and only its details are recorded."""
    name = Path(name.replace("\\", "/")).name[:200] or "file"
    digest = hashlib.sha256(data).hexdigest()
    if one(conn, "SELECT id FROM ignored WHERE sha256=?", digest):
        return {"duplicate": True, "ignored": True, "name": name, "message": "On your “don't add again” list, so it was skipped."}
    if existing := one(conn, "SELECT id,name FROM source WHERE sha256=?", digest):
        return {"source_id": existing["id"], "duplicate": True, "name": name,
                "message": f"Already here as {existing['name']}. Nothing was added."}
    account = one(conn, "SELECT * FROM account WHERE id=?", account_id) if account_id else None
    parsed = read(name, data, settings, account and account["type"], photo_text)
    relative = ""
    if at_path is None:
        path = settings.files_dir / digest[:2] / digest
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        relative = str(path.relative_to(settings.data_dir))
    with transaction(conn):
        if one(conn, "SELECT id FROM source WHERE sha256=?", digest):
            return {"duplicate": True, "name": name, "message": "Already here. Nothing was added."}
        source_id = insert(conn, "source", sha256=digest, name=name, kind=parsed.kind, size=len(data), added_at=now(),
                           mime=mimetypes.guess_type(name)[0] or "application/octet-stream", path=relative,
                           kept=int(at_path is None), account_id=account_id, asset_id=asset_id)
        counts = _store(conn, settings, source_id, name, parsed, account_id, asset_id, photo_text)
    return {"source_id": source_id, "duplicate": False, "name": name, "kind": parsed.kind, "status": parsed.status,
            "note": parsed.note, **counts,
            "needs_account": parsed.kind == "statement" and not one(conn, "SELECT account_id a FROM source WHERE id=?", source_id)["a"]}


def _account(conn, info, settings):
    if found := one(conn, "SELECT id FROM account WHERE external_ref=?", info["ref"]):
        return found["id"]
    name, n = info["name"], 2
    while one(conn, "SELECT id FROM account WHERE name=?", name):
        name, n = f"{info['name']} ({n})", n + 1
    return insert(conn, "account", name=name, type=info["type"], external_ref=info["ref"],
                  currency=info["currency"] or settings.currency)


def _lines(conn, record_id):
    return [(n["description"], n["quantity"], n["amount"]) for n in
            rows(conn, "SELECT * FROM line WHERE record_id=? ORDER BY ordinal", record_id)]


def _store(conn, settings, source_id, name, parsed, account_id, asset_id, photo_text):
    """Write one reading run. On a second run, unchanged claims are left alone and changed ones replaced."""
    wants = prefs(conn)
    if not wants["location"]:                       # left out on purpose, so not kept at all
        parsed.points, parsed.lat, parsed.lon = [], None, None
    run = insert(conn, "analysis", source_id=source_id, reader=reader_for(name), version=VERSIONS[reader_for(name)], ran_at=now(),
                 status=parsed.status, note=parsed.note, options=json.dumps({"photo_text": photo_text, "location": wants["location"]}))
    update(conn, "source", source_id, kind=parsed.kind, occurred_at=parsed.occurred_at, lat=parsed.lat, lon=parsed.lon,
           status=parsed.status, note=parsed.note, text=parsed.text)
    accounts = {}
    for key, info in parsed.accounts.items():
        if account_id and len(parsed.accounts) == 1:      # the user said which account this is
            accounts[key] = account_id
            if not one(conn, "SELECT id FROM account WHERE external_ref=?", key):
                update(conn, "account", account_id, external_ref=key)
        else:
            accounts[key] = _account(conn, info, settings)
    if len(set(accounts.values())) == 1:
        update(conn, "source", source_id, account_id=next(iter(accounts.values())))

    _apply_corrections(conn, source_id, parsed)
    before = rows(conn, f"SELECT * FROM record r WHERE source_id=? AND EXISTS (SELECT 1 FROM link l WHERE l.record_id=r.id AND {ACTIVE})", source_id)
    new = matched = replaced = same = 0
    fresh = []
    for c in parsed.claims:
        acct = accounts.get(c.account_key, account_id)
        currency = c.extra.pop("currency", "") or (one(conn, "SELECT currency FROM account WHERE id=?", acct) or {}).get(
            "currency", settings.currency)
        data = {"date": c.date, "amount": c.amount, "merchant": c.merchant, "currency": currency, "account_id": acct,
                "asset_id": asset_id, **c.extra}
        where = {"line": c.line_no, "page": c.page} | ({"part": c.part} if c.part else {}) | ({"added": c.added} if c.added else {})
        lines = [(l["description"], l["quantity"], l["amount"]) for l in c.lines]
        twin = next((r for r in before if json.loads(r["data"]) == data and json.loads(r["locator"]) == where
                     and _lines(conn, r["id"]) == lines), None)
        if twin:
            before.remove(twin)
            update(conn, "record", twin["id"], analysis_id=run)
            same += 1
        else:
            fresh.append((c, data, where))
    for c, data, where in fresh:
        record_id = insert(conn, "record", source_id=source_id, analysis_id=run, role=c.role, confidence=c.confidence,
                           locator=json.dumps(where), data=json.dumps(data))
        for n, l in enumerate(c.lines):
            insert(conn, "line", record_id=record_id, ordinal=n, **l)
        old = next((r for r in before if json.loads(r["locator"]) == where), None)
        if old:                                           # the same spot in the file, now read differently
            before.remove(old)
            link = one(conn, f"SELECT * FROM link l WHERE record_id=? AND {ACTIVE}", old["id"])
            update(conn, "link", link["id"], status="rejected", reason="Replaced by a newer reading")
            insert(conn, "link", item_id=link["item_id"], record_id=record_id, reason="Newer reading of the same place in the file")
            correlate.refresh(conn, link["item_id"])
            _forget(conn, old["id"], link["item_id"])
            correlate.settle_place(conn, record_id)
            replaced += 1
        elif correlate.place(conn, record_id):
            matched += 1
        else:
            new += 1
    for old in before:                                    # claims the newer reader no longer makes
        link = one(conn, f"SELECT * FROM link l WHERE record_id=? AND {ACTIVE}", old["id"])
        update(conn, "link", link["id"], status="rejected", reason="A newer reading no longer finds this")
        if len(correlate.evidence(conn, link["item_id"])):
            correlate.refresh(conn, link["item_id"])
        elif one(conn, "SELECT status FROM item WHERE id=?", link["item_id"])["status"] == "unconfirmed":
            update(conn, "item", link["item_id"], status="rejected")
        _forget(conn, old["id"], link["item_id"])
    correlate.find_transfers(conn)

    for table in ("balance", "trip", "reading"):
        conn.execute(f"DELETE FROM {table} WHERE source_id=? AND status='unconfirmed'", (source_id,))
    conn.execute("DELETE FROM point WHERE source_id=?", (source_id,))
    settled = lambda table, **k: one(conn, f"SELECT id FROM {table} WHERE source_id=? AND " + " AND ".join(f"{c} IS ?" for c in k),
                                     source_id, *k.values())
    for b in parsed.balances:
        acct = accounts.get(b["account_key"], account_id)      # may be unknown still; the balance waits for it
        if not one(conn, "SELECT id FROM balance WHERE source_id=? AND status='confirmed' AND account_id IS ?", source_id, acct):
            insert(conn, "balance", account_id=acct, as_of=b["as_of"], amount=b["amount"], basis="statement",
                   source_id=source_id, created_at=now())
    for t in parsed.trips:
        if not settled("trip", started_at=t["started_at"]):
            insert(conn, "trip", source_id=source_id, asset_id=asset_id, started_at=t["started_at"], ended_at=t["ended_at"],
                   distance_m=t["distance_m"], data=json.dumps(t["data"]))
    for at, lat, lon in parsed.points:
        insert(conn, "point", source_id=source_id, at=at, lat=lat, lon=lon)
    for at, metric, value in parsed.readings:
        if not settled("reading", at=at, metric=metric):
            insert(conn, "reading", source_id=source_id, asset_id=asset_id, at=at, metric=metric, value=value)
    return {"new": new, "matched": matched, "replaced": replaced, "same": same, "gone": len(before), "trips": len(parsed.trips)}


def _apply_corrections(conn, source_id, parsed):
    for fix in rows(conn, "SELECT * FROM correction WHERE source_id=? ORDER BY id", source_id):
        data = json.loads(fix["data"])
        if fix["line"] is None or data.get("from_line"):
            parsed.claims.append(Claim("bank", data["date"], data["amount"], data["merchant"], line_no=data.get("from_line"), added=fix["id"]))
            continue
        claim = next((c for c in parsed.claims if c.line_no == fix["line"] and c.part == fix["part"] and not c.added), None)
        if claim and data.get("skip"):
            parsed.claims.remove(claim)
        elif claim:
            claim.date, claim.amount, claim.merchant, claim.confidence = data["date"], data["amount"], data["merchant"], 1.0
            claim.extra.pop("direction_guessed", None)
    if parsed.kind == "statement" and len(parsed.balances) == 2 and parsed.note and "closing balance" in parsed.note:
        off = parsed.balances[1]["amount"] - parsed.balances[0]["amount"] - sum(c.amount for c in parsed.claims)
        if not off:
            parsed.note = "The rows add up to the closing balance."


def _forget(conn, record_id, item_id):
    """Superseded readings are kept only where a decision rested on them, so a bad reader can't bloat the file."""
    item = one(conn, "SELECT status, decided_at FROM item WHERE id=?", item_id)
    used = item["status"] == "confirmed" or item["decided_at"] or one(
        conn, "SELECT 1 x FROM question WHERE status!='open' AND (a_id=? OR b_id=?)", item_id, item_id)
    if not used:
        for table in ("line", "link"):
            conn.execute(f"DELETE FROM {table} WHERE record_id=?", (record_id,))
        conn.execute("DELETE FROM record WHERE id=?", (record_id,))


def reread(conn, settings, source_id, photo_text=True):
    source = one(conn, "SELECT * FROM source WHERE id=?", source_id)
    if not source or source["kind"] == "typed":
        raise Conflict("There's no file to read.")
    path = original(conn, settings, source)
    if not path:
        raise Conflict("The original can't be found any more, or it has changed. What was read before still stands.")
    account = one(conn, "SELECT * FROM account WHERE id=?", source["account_id"]) if source["account_id"] else None
    parsed = read(source["name"], path.read_bytes(), settings, account and account["type"], photo_text)
    if parsed.status == "unread" and source["status"] == "read":
        raise Conflict(f"This time it couldn't be read, so nothing was changed. {parsed.note or ''}")
    with transaction(conn):
        return _store(conn, settings, source_id, source["name"], parsed, source["account_id"], source["asset_id"], photo_text)


def outdated(source):
    return source["kind"] != "typed" and (source["version"] or 0) < VERSIONS[reader_for(source["name"])]


def look(conn, settings, folder_id, seconds=12):
    """Look through a folder in place. Stops after a while; call again until nothing remains."""
    folder = one(conn, "SELECT * FROM folder WHERE id=?", folder_id)
    root = Path(folder["path"])
    if not root.is_dir():
        raise Conflict("That folder can't be reached right now. Nothing was changed.")
    seen = {l["path"]: l for l in rows(conn, "SELECT l.*, s.kind, (SELECT options FROM analysis a WHERE a.source_id=s.id ORDER BY a.id DESC LIMIT 1) options "
                                       "FROM location l JOIN source s ON s.id=l.source_id")}
    out, started = {"added": 0, "known": 0, "skipped": 0, "matched": 0, "remaining": 0}, time.monotonic()
    for path in sorted(root.rglob("*")):
        inside = path.relative_to(root)
        if any(p.startswith(".") for p in inside.parts) or path.suffix.lower() not in IMAGES | TABLES | BANK | {".pdf", ".gpx"}:
            continue
        if path.is_symlink() or not path.is_file() or settings.data_dir in path.parents:
            continue
        photo, stat = path.suffix.lower() in IMAGES, path.stat()
        old = seen.get(str(path))
        unchanged = old and old["size"] == stat.st_size and old["mtime"] == stat.st_mtime
        deeper = unchanged and photo and folder["read_photos"] and json.loads(old["options"] or "{}").get("photo_text") is False
        if unchanged and not deeper:
            out["known"] += 1
            continue
        if stat.st_size > settings.max_upload_mb * 1024 * 1024 or not stat.st_size:
            out["skipped"] += 1
            continue
        if time.monotonic() - started > seconds:
            out["remaining"] += 1
            continue
        if deeper:
            r = reread(conn, settings, old["source_id"])
            out["added"] += 1
        else:
            r = ingest(conn, settings, path.name, path.read_bytes(), at_path=path, photo_text=not photo or bool(folder["read_photos"]))
            out["skipped" if r.get("ignored") else "known" if r["duplicate"] else "added"] += 1
            if r.get("source_id"):
                conn.execute("INSERT INTO location (source_id,path,size,mtime,seen_at) VALUES (?,?,?,?,?) ON CONFLICT(path) DO UPDATE SET "
                             "source_id=excluded.source_id,size=excluded.size,mtime=excluded.mtime,seen_at=excluded.seen_at",
                             (r["source_id"], str(path), stat.st_size, stat.st_mtime, now()))
        out["matched"] += r.get("matched", 0)
    if not out["remaining"]:
        update(conn, "folder", folder_id, last_look=now())
    return out
