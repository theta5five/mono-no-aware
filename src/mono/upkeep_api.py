"""Looking after the app itself: copies and restoring, starting with the computer, reminders, and what the user typed and may take back.

Also one year for taxes, and one loan. Both only read.
"""
from datetime import date

from fastapi import HTTPException
from pydantic import BaseModel, Field

from . import backups, car, coins, remind, service, taxyear
from .db import Conflict, decide, one, rows


class Copies(BaseModel):
    on: bool = True
    folder: str = Field("", max_length=500)


class Names(BaseModel):
    names: list[str] = Field(min_length=1, max_length=500)


class Later(BaseModel):
    key: str = Field(min_length=3, max_length=200)
    days: int | None = Field(None, ge=1, le=400)            # None: never again


class NoteEdit(BaseModel):
    text: str = Field(min_length=1, max_length=5000)


class AssetEdit(BaseModel):
    name: str = Field(min_length=1, max_length=80)


def add(app, Db, settings):
    def known(conn, table, row_id):
        if not one(conn, f"SELECT id FROM {table} WHERE id=?", row_id):
            raise HTTPException(404, "That doesn't exist any more.")

    # Copies
    @app.get("/api/backups")
    def copies(conn=Db):
        return backups.overview(settings, conn)

    @app.post("/api/backups")
    def back_up(conn=Db):
        return backups.make(settings, conn)

    @app.put("/api/backups")
    def where_copies_go(body: Copies, conn=Db):
        backups.choose(settings, conn, body.on, body.folder.strip())
        return backups.overview(settings, conn)

    @app.post("/api/backups/{name}/restore")
    def go_back(name: str, conn=Db):
        return backups.restore(settings, conn, name)

    @app.post("/api/backups/remove")
    def clear_copies(body: Names, conn=Db):
        return {"removed": backups.remove(settings, conn, body.names)}

    @app.get("/api/start")
    def starting():
        return service.state()

    # Reminders
    @app.get("/api/reminders")
    def reminders(conn=Db):
        return remind.overview(conn, settings)

    @app.post("/api/reminders/later")
    def later(body: Later, conn=Db):
        with decide(conn, "snooze", "Put off a reminder" if body.days else "Stopped a reminder") as d:
            remind.put_off(conn, d, body.key, body.days)
        return {"ok": True}

    @app.delete("/api/reminders/{key}")
    def again(key: str, conn=Db):
        old = one(conn, "SELECT id FROM snooze WHERE key=?", key)
        if old:
            with decide(conn, "snooze", "Asked for a reminder again") as d:
                _drop(conn, d, "snooze", old["id"])
        return {"ok": True}

    # One year for taxes, and one loan
    @app.get("/api/taxes")
    def tax_year(year: str | None = None, conn=Db):
        return taxyear.overview(conn, year)

    @app.get("/api/loans/{account_id}")
    def one_loan(account_id: int, conn=Db):
        if not one(conn, "SELECT id FROM account WHERE id=? AND type='loan'", account_id):
            raise HTTPException(404, "That isn't a loan.")
        return car.owed(conn, account_id)

    # What was typed can be taken back
    def _drop(conn, d, table, row_id):
        d.touch(table, row_id)
        conn.execute(f"DELETE FROM {table} WHERE id=?", (row_id,))

    @app.patch("/api/observations/{note_id}")
    def change_note(note_id: int, body: NoteEdit, conn=Db):
        known(conn, "observation", note_id)
        with decide(conn, "note", "Changed a note") as d:
            d.update("observation", note_id, text=body.text.strip())
        return {"ok": True}

    @app.delete("/api/observations/{note_id}")
    def drop_note(note_id: int, conn=Db):
        known(conn, "observation", note_id)
        with decide(conn, "note", "Removed a note") as d:
            _drop(conn, d, "observation", note_id)
        return {"ok": True}

    @app.delete("/api/balances/{balance_id}")
    def drop_typed_balance(balance_id: int, conn=Db):
        b = one(conn, "SELECT b.id, b.basis, a.name FROM balance b JOIN account a ON a.id=b.account_id WHERE b.id=?", balance_id)
        if not b:
            raise HTTPException(404, "That doesn't exist any more.")
        if b["basis"] != "manual":
            raise Conflict("That amount comes from a document. Correct it on the document's page.")
        with decide(conn, "estimate", f"Took back the amount typed for {b['name']}") as d:
            _drop(conn, d, "balance", balance_id)
        return {"ok": True}

    @app.delete("/api/crypto/counts/{count_id}")
    def drop_count(count_id: int, conn=Db):
        c = one(conn, "SELECT n.*, c.symbol, c.cash FROM coin_count n JOIN coin c ON c.id=n.coin_id WHERE n.id=?", count_id)
        if not c:
            raise HTTPException(404, "That doesn't exist any more.")
        with decide(conn, "estimate", f"Took back a count of {c['symbol']}") as d:
            _drop(conn, d, "coin_count", count_id)
            same = one(conn, "SELECT b.id FROM balance b JOIN account a ON a.id=b.account_id WHERE a.external_ref=? AND b.as_of=? AND b.basis='manual' AND b.note=? ORDER BY b.id DESC LIMIT 1",
                       f"coinbase:{c['symbol']}", c["as_of"], f"Counted {c['quantity']} {c['symbol']}")
            if same:                                        # the account followed the count, so it follows it back
                _drop(conn, d, "balance", same["id"])
        return {"ok": True}

    @app.patch("/api/assets/{asset_id}")
    def rename_asset(asset_id: int, body: AssetEdit, conn=Db):
        known(conn, "asset", asset_id)
        if one(conn, "SELECT id FROM asset WHERE name=? AND id!=?", body.name.strip(), asset_id):
            raise Conflict("There's already something with that name.")
        with decide(conn, "edit", f"Renamed to {body.name.strip()}") as d:
            d.update("asset", asset_id, name=body.name.strip())
        return {"ok": True}

    @app.delete("/api/assets/{asset_id}")
    def drop_asset(asset_id: int, conn=Db):
        """Only what nothing belongs to. Its worth and nothing else goes with it."""
        known(conn, "asset", asset_id)
        used = {"payments or documents": ("item", "source", "trip"), "rules": ("rule",), "a loan": ("account",), "fill-ups or odometer readings": ("fill", "reading")}
        held = [word for word, tables in used.items() if any(one(conn, f"SELECT id FROM {t} WHERE asset_id=? LIMIT 1", asset_id) for t in tables)]
        if held:
            raise Conflict(f"It still has {' and '.join(held)}. Point those elsewhere first.")
        with decide(conn, "edit", f"Removed {one(conn, 'SELECT name FROM asset WHERE id=?', asset_id)['name']}") as d:
            for v in rows(conn, "SELECT id FROM asset_value WHERE asset_id=?", asset_id):
                _drop(conn, d, "asset_value", v["id"])
            _drop(conn, d, "asset", asset_id)
        return {"ok": True}
