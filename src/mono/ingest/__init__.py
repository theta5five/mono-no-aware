"""Take in one file: note where it is, read what it claims, hand the claims to the matcher.

Reading is recorded as a run (table `analysis`): which reader, which version, what it was
allowed to look at. A better reader can then redo its own work without touching decisions.
"""
import hashlib
import json
import mimetypes
import time
from pathlib import Path

from .. import coins, correlate, institutions, reading
from ..db import Conflict, insert, now, one, rows, transaction, update
from ..prefs import prefs
from .base import Claim, Parsed
from .ofx import read_ofx
from .paper import _describe, pdf_text, read_document
from .photo import read_photo
from .shared import read_shared
from .tables import read_csv
from .track import read_gpx

IMAGES = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".tif", ".tiff"}
TABLES = {".csv", ".tsv"}
BANK = {".ofx", ".qfx", ".qbo"}
# Raise a reader's number when it gets better. Files it read before are then offered for reading again.
VERSIONS = {"photo": 1, "pdf": 7, "bank": 1, "gpx": 1, "table": 4, "shared": 1, "text": 4}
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


def read(name, data, settings, account_type=None, photo_text=True, page_map=None, types=None, rules=None, read_as=None) -> Parsed:
    reader, order = reader_for(name), settings.date_order
    try:
        if reader == "photo":
            return read_photo(data, order, photo_text or bool(read_as), read_as)
        if reader == "pdf" or data[:5] == b"%PDF-":
            return read_document(pdf_text(data), order, account_type=account_type, name=name, page_map=page_map, types=types, rules=rules, read_as=read_as)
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
        return read_document(text.split("\f"), order, account_type=account_type, name=name, page_map=page_map, types=types, rules=rules, read_as=read_as)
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


def ingest(conn, settings, name, data, account_id=None, asset_id=None, at_path=None, photo_text=True, institution=None) -> dict:
    """at_path: the file stays where it is and only its details are recorded."""
    name = Path(name.replace("\\", "/")).name[:200] or "file"
    digest = hashlib.sha256(data).hexdigest()
    if one(conn, "SELECT id FROM ignored WHERE sha256=?", digest):
        return {"duplicate": True, "ignored": True, "name": name, "message": "On your “don't add again” list, so it was skipped."}
    if existing := one(conn, "SELECT id,name FROM source WHERE sha256=?", digest):
        return {"source_id": existing["id"], "duplicate": True, "name": name,
                "message": f"Already here as {existing['name']}. Nothing was added."}
    account = one(conn, "SELECT * FROM account WHERE id=?", account_id) if account_id else None
    book = reading.book(conn, (one(conn, "SELECT id FROM institution WHERE name=?", institution.strip()) or {}).get("id") if institution else None)
    parsed = read(name, data, settings, account and account["type"], photo_text, rules=book)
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
        if parsed.kind == "statement":
            ruled = book.owner(parsed.text, None, name)[0] if not (institution or "").strip() else None
            update(conn, "source", source_id, institution_id=ruled or institutions.recognise(conn, _heading(name, parsed), institution or parsed.institution),
                   institution_by="rule" if ruled else "user" if (institution or "").strip() else "text")
        counts = _store(conn, settings, source_id, name, parsed, account_id, asset_id, photo_text, book)
    return {"source_id": source_id, "duplicate": False, "name": name, "kind": parsed.kind, "status": parsed.status,
            "note": parsed.note, **counts,
            "needs_account": bool(needs(conn, source_id)), "needs": needs(conn, source_id), "institution": (one(conn, "SELECT n.name FROM source s JOIN institution n ON n.id=s.institution_id WHERE s.id=?", source_id) or {}).get("name")}


def _heading(name, parsed):
    """Text where a bank may name itself. In an export, any bank named is just part of a transaction."""
    return parsed.text if reader_for(name) in ("pdf", "text") else ""


def unplaced(conn, source_id):
    """Parts of a document without an account."""
    parts = rows(conn, "SELECT * FROM section WHERE source_id=?", source_id)
    if parts:
        return [p for p in parts if not p["account_id"]]
    return rows(conn, "SELECT id FROM source WHERE id=? AND account_id IS NULL", source_id)


def needs(conn, source_id):
    """Accounts this document is about that the user still has to name, with what it says about each."""
    source = one(conn, "SELECT * FROM source WHERE id=?", source_id)
    if source["kind"] != "statement":
        return []
    return [p if "key" in p else {"key": None, **about(source)} for p in
            ({k: u[k] for k in ("key", "label", "type", "last4")} if "key" in u else u for u in unplaced(conn, source_id))]


def about(source):
    """The kind of account and last digits a document covering one account prints, if it prints them."""
    if reader_for(source["name"]) not in ("pdf", "text"):
        return {"label": "Account", "type": None, "last4": None}
    found = _describe(source["text"], 1)
    return {"label": found["label"] if found["type"] or found["last4"] else "Account", "type": found["type"], "last4": found["last4"]}


def _sections(conn, source_id, parsed, institution_id, name, book):
    """Keep what the user chose for each part; fill in the likely account for the rest. {key: account_id}"""
    old = {s["key"]: s for s in rows(conn, "SELECT * FROM section WHERE source_id=?", source_id)}
    conn.execute("DELETE FROM section WHERE source_id=?", (source_id,))
    chosen = {}
    for s in parsed.sections:
        was = old.get(s["key"])
        if s.get("account_id"):
            chosen[s["key"]] = (s["account_id"], 0)
        elif ruled := _ruled(book, parsed, s, name) if not was or was["expected"] or not was["account_id"] or was["label"] != s["label"] else None:
            chosen[s["key"]] = (ruled, 0)
        elif was and was["account_id"] and was["label"] == s["label"]:
            chosen[s["key"]] = (was["account_id"], was["expected"])
    for s in parsed.sections:
        if s["key"] not in chosen:
            mine = [c for c in parsed.claims if c.account_key == s["key"]]
            guess = institutions.expect(conn, mine, institution_id, s["type"], s["last4"], source_id, taken=[a for a, _ in chosen.values()])
            chosen[s["key"]] = (guess, int(bool(guess)))
        insert(conn, "section", source_id=source_id, key=s["key"], label=s["label"], type=s["type"], last4=s["last4"],
               account_id=chosen[s["key"]][0], expected=chosen[s["key"]][1], **dict(zip(("first_line", "last_line"), s.get("lines") or ())))
    return {k: a for k, (a, _) in chosen.items()}


def _ruled(book, parsed, section, name):
    """The account a reading rule gives this part of the document."""
    text = None
    if section and section.get("lines"):
        first, last = section["lines"]
        text = "\n".join(parsed.text.splitlines()[first - 1:last])
    account, ids = book.owner(parsed.text, text, name)[1:]
    if account:
        parsed.applied += [{"rule": i, "does": "belongs", "key": section and section["key"]} for i in ids]
    return account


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


def _store(conn, settings, source_id, name, parsed, account_id, asset_id, photo_text, book):
    """Write one reading run. On a second run, unchanged claims are left alone and changed ones replaced."""
    wants = prefs(conn)
    if not wants["location"]:                       # left out on purpose, so not kept at all
        parsed.points, parsed.lat, parsed.lon = [], None, None
    if parsed.moves:
        coins.store(conn, source_id, parsed)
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
    place_of = one(conn, "SELECT institution_id i FROM source WHERE id=?", source_id)["i"]
    if place_of:
        for a in accounts.values():
            conn.execute("UPDATE account SET institution_id=? WHERE id=? AND institution_id IS NULL", (place_of, a))
    if parsed.sections:
        accounts = _sections(conn, source_id, parsed, place_of, name, book)
        account_id = None
        update(conn, "source", source_id, account_id=None)
    else:
        conn.execute("DELETE FROM section WHERE source_id=?", (source_id,))
        guessed = one(conn, "SELECT expected e FROM source WHERE id=?", source_id)["e"]
        ruled = _ruled(book, parsed, None, name) if parsed.kind == "statement" and not accounts and (guessed or not account_id) else None
        if ruled:
            account_id = ruled
            update(conn, "source", source_id, account_id=ruled, expected=0)
        elif parsed.kind == "statement" and not account_id and not accounts:
            about = _describe(parsed.text, 1) if reader_for(name) in ("pdf", "text") else {"type": None, "last4": None}
            account_id = institutions.expect(conn, parsed.claims, place_of, about["type"], about["last4"], source_id)
            update(conn, "source", source_id, account_id=account_id, expected=int(bool(account_id)))

    _apply_corrections(conn, source_id, parsed)
    if parsed.kind == "statement" and one(conn, "SELECT institution_by b FROM source WHERE id=?", source_id)["b"] == "rule":
        done = {a["rule"] for a in parsed.applied}
        parsed.applied += [{"rule": i, "does": "belongs", "key": None} for i in book.owner(parsed.text, None, name)[2] - done]
    update(conn, "analysis", run, applied=json.dumps(parsed.applied))
    before = rows(conn, f"SELECT * FROM record r WHERE source_id=? AND EXISTS (SELECT 1 FROM link l WHERE l.record_id=r.id AND {ACTIVE})", source_id)
    new = matched = replaced = same = 0
    fresh = []
    for c in parsed.claims:
        acct = c.account_id or accounts.get(c.account_key, account_id)
        currency = c.extra.pop("currency", "") or (one(conn, "SELECT currency FROM account WHERE id=?", acct) or {}).get(
            "currency", settings.currency)
        data = {"date": c.date, "amount": c.amount, "merchant": c.merchant, "currency": currency, "account_id": acct,
                "asset_id": asset_id, **c.extra}
        where = {"line": c.line_no, "page": c.page} | ({"part": c.part} if c.part else {}) | ({"added": c.added} if c.added else {}) | (
            {"section": c.account_key} if parsed.sections else {})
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
        spot = lambda w: (w.get("line"), w.get("part", 0), w.get("added"))
        old = next((r for r in before if spot(json.loads(r["locator"])) == spot(where)), None)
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
        if not one(conn, "SELECT id FROM balance WHERE source_id=? AND status='confirmed' AND (account_id IS ? OR section IS ?)", source_id, acct, b["account_key"] if parsed.sections else "-"):
            insert(conn, "balance", account_id=acct, as_of=b["as_of"], amount=b["amount"], basis="statement",
                   source_id=source_id, created_at=now(), section=b["account_key"] if parsed.sections else None)
    conn.execute("DELETE FROM detail WHERE source_id=?", (source_id,))
    for f in parsed.details:
        insert(conn, "detail", source_id=source_id, section=_part_of(f, parsed), name=f["name"][:120], subject=f["subject"][:120], kind=f["kind"],
               value=f["value"], amount=f["amount"], line=f["line"], page=f["page"], table_title=f["table"][:200])
    for t in parsed.trips:
        if not settled("trip", started_at=t["started_at"]):
            insert(conn, "trip", source_id=source_id, asset_id=asset_id, started_at=t["started_at"], ended_at=t["ended_at"],
                   distance_m=t["distance_m"], data=json.dumps(t["data"]))
    for at, lat, lon in parsed.points:
        insert(conn, "point", source_id=source_id, at=at, lat=lat, lon=lon)
    for at, metric, value in parsed.readings:
        if not settled("reading", at=at, metric=metric):
            insert(conn, "reading", source_id=source_id, asset_id=asset_id, at=at, metric=metric, value=value)
    if parsed.claims or before:
        from ..rules import recategorise
        recategorise(conn)
    return {"new": new, "matched": matched, "replaced": replaced, "same": same, "gone": len(before), "trips": len(parsed.trips)}


def _part_of(figure, parsed):
    """Which account's part of the document a figure belongs to: named in its row or table, or where it stands."""
    if len(parsed.sections) < 2:
        return parsed.sections[0]["key"] if parsed.sections else None
    words = f"{figure['subject']} {figure['table']}".lower()
    named = [s["key"] for s in parsed.sections if s.get("last4") and s["last4"] in words]
    if not named and figure["subject"]:
        named = [s["key"] for s in parsed.sections if s.get("type") and s["type"] in words]
    if len(named) == 1:
        return named[0]
    for s in parsed.sections:
        lines = [c.line_no for c in parsed.claims if c.account_key == s["key"] and c.line_no] + list(s.get("lines") or ())
        if lines and min(lines) <= figure["line"] <= max(lines) + 12:
            return s["key"]
    return None


def _apply_corrections(conn, source_id, parsed):
    keys = [s["key"] for s in parsed.sections]
    for fix in rows(conn, "SELECT * FROM correction WHERE source_id=? ORDER BY id", source_id):
        data = json.loads(fix["data"])
        if fix["line"] is None or data.get("from_line"):
            if keys and data.get("section") not in keys:         # added before the document was split: go by where it stands
                data["section"] = next((s["key"] for s in parsed.sections if s.get("lines") and s["lines"][0] <= (data.get("from_line") or 0) <= s["lines"][1]), keys[0])
            parsed.claims.append(Claim("bank", data["date"], data["amount"], data["merchant"], line_no=data.get("from_line"), added=fix["id"], account_key=data.get("section") if keys else None))
            continue
        claim = next((c for c in parsed.claims if c.line_no == fix["line"] and c.part == fix["part"] and not c.added), None)
        left_out = next((a for a in parsed.applied if a["does"] == "skip" and a["line"] == fix["line"]), None)
        if not claim and left_out and "amount" in data:         # a rule left it out, the user says it counts
            parsed.applied.remove(left_out)
            claim = Claim("bank", left_out["date"], 0, "", line_no=fix["line"], page=left_out["page"], part=fix["part"], account_key=left_out["key"])
            parsed.claims.append(claim)
        if claim and data.get("skip"):
            parsed.claims.remove(claim)
        elif claim:
            if data.get("section") in keys:
                claim.account_key = data["section"]            # the row belongs to the other account
            if "amount" in data:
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
    pages = {p: a for p, a in json.loads(source["page_map"] or "{}").items()}
    kinds = {a["id"]: a["type"] for a in rows(conn, "SELECT id, type FROM account")}
    types = kinds | {s["key"]: kinds[s["account_id"]] for s in rows(conn, "SELECT * FROM section WHERE source_id=? AND account_id IS NOT NULL", source_id)}
    book = reading.book(conn, source["institution_id"] if source["institution_by"] == "user" else None)
    parsed = read(source["name"], path.read_bytes(), settings, account and account["type"], photo_text, pages or None, types, book, source["read_as"])
    if parsed.status == "unread" and source["status"] == "read":
        raise Conflict(f"This time it couldn't be read, so nothing was changed. {parsed.note or ''}")
    with transaction(conn):
        ruled = book.owner(parsed.text, None, source["name"])[0] if parsed.kind == "statement" and source["institution_by"] != "user" else None
        if ruled:
            update(conn, "source", source_id, institution_id=ruled, institution_by="rule")
        elif parsed.kind == "statement" and not source["institution_id"]:
            update(conn, "source", source_id, institution_id=institutions.recognise(conn, _heading(source["name"], parsed), parsed.institution))
        return _store(conn, settings, source_id, source["name"], parsed, source["account_id"], source["asset_id"], photo_text, book)


def outdated(source):
    return source["kind"] != "typed" and ((source["version"] or 0) < VERSIONS[reader_for(source["name"])] or bool(source.get("stale")))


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
