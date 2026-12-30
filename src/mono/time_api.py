"""Everything under /api/time, and the address OwnTracks sends to."""
import base64
import csv
import io
import re
import secrets
from datetime import date, datetime, timedelta
from typing import Literal

from fastapi import File, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from . import bought, hours, past, phone, regular, timeline
from .continuity import LIVE
from .db import Conflict, decide, insert, now, one, rows, transaction
from .prefs import prefs
from .timeline import next_day

INTAKE = "/api/owntracks"
DAY, CLOCK = r"^\d{4}-\d{2}-\d{2}$", r"^([01]\d|2[0-3]):[0-5]\d$"
STARTERS = (("Home", "home"), ("Work", "work"), ("Sleep", "sleep"), ("Self-employment", "self"), ("Hobby", "hobby"), ("Exercise", "other"))


class Activity(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    kind: Literal["work", "self", "hobby", "home", "sleep", "other"]
    holidays: list[str] = Field([], max_length=30)
    holiday_paid: bool = False


class Usual(BaseModel):
    weekdays: list[int] = Field(min_length=1, max_length=7)
    start: str = Field(pattern=CLOCK)
    stop: str = Field(pattern=CLOCK)
    unpaid: int = Field(0, ge=0, le=600)
    first: str = Field(pattern=DAY)
    until: str | None = Field(None, pattern=DAY)


class Off(BaseModel):
    first: str = Field(pattern=DAY)
    last: str = Field(pattern=DAY)
    name: str = Field(min_length=1, max_length=60)
    paid: bool = False


class Say(BaseModel):
    activity_id: int
    day: str = Field(pattern=DAY)
    minutes: int = Field(ge=0, le=1440)
    start: str | None = Field(None, pattern=CLOCK)
    whole: bool = False
    note: str = Field("", max_length=300)


class Confirm(BaseModel):
    activity_id: int
    days: list[str] = Field(min_length=1, max_length=400)


class PayPlan(BaseModel):
    regular_id: int | None = None
    rate: int | None = Field(None, gt=0, le=10**7)
    keep: int | None = Field(None, gt=0, le=1000)
    overtime: int | None = Field(None, gt=0, le=168)
    cutoffs: str = Field("10,25", pattern=r"^([1-9]|[12]\d|3[01])(,([1-9]|[12]\d|3[01]))?$")
    lag: int = Field(5, ge=0, le=60)


class Spot(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    radius: int = Field(150, ge=30, le=5000)
    activity_id: int | None = None


class Tie(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=2000)
    activity_id: int | None


class Where(BaseModel):
    path: str = Field(min_length=1, max_length=1000)


class PastName(BaseModel):
    app: Literal["lifecycle", "arc", "moves"]
    label: str = Field(min_length=1, max_length=80)
    place: str = Field("", max_length=300)      # only for time spent there
    activity_id: int | None = None
    create: bool = False                        # make an activity of that name


class PastNames(BaseModel):
    names: list[PastName] = Field(min_length=1, max_length=500)


class PhoneName(BaseModel):
    name: str = Field(min_length=1, max_length=60)


class PhoneCounts(BaseModel):
    counts: bool


def add(app, Db, settings):
    def real(day):
        try:
            return date.fromisoformat(day).isoformat()
        except ValueError:
            raise HTTPException(422, "That isn't a real date.")

    def get(conn, table, row_id, name):
        if not (row := one(conn, f"SELECT * FROM {table} WHERE id=?", row_id)):
            raise HTTPException(404, f"That {name} is gone.")
        return row

    def activity(conn, activity_id):
        return get(conn, "activity", activity_id, "activity")

    # The phone
    @app.post(INTAKE)
    async def intake(request: Request, conn=Db):
        """OwnTracks in HTTP mode. The key is the password; the user name can be anything."""
        scheme, _, value = request.headers.get("authorization", "").partition(" ")
        try:
            key = base64.b64decode(value).decode().partition(":")[2] if scheme.lower() == "basic" else ""
        except ValueError:
            key = ""
        if not (who := phone.known(conn, key)):
            return JSONResponse({"detail": "Unknown key."}, 401, {"WWW-Authenticate": 'Basic realm="owntracks"'})
        body = b""
        async for part in request.stream():
            body += part
            if len(body) > phone.LIMIT:
                return JSONResponse([])                         # refusing it would make the phone send it again and again
        with transaction(conn):
            phone.take(conn, who, body.decode("utf-8", "replace"))
        return JSONResponse([])

    @app.get("/api/time/phones")
    def phones(conn=Db):
        found = rows(conn, "SELECT p.id, p.name, p.counts, p.created_at, p.last_at, p.battery, p.problem, COUNT(f.id) fixes, MIN(f.tst) first, MAX(f.tst) last FROM phone p LEFT JOIN fix f ON f.phone_id=p.id GROUP BY p.id ORDER BY p.id")
        return {"phones": found, "path": INTAKE, "on": prefs(conn)["location"], "hosts": [h for h in settings.hosts if h not in ("localhost", "127.0.0.1", "testserver", "*")]}

    @app.post("/api/time/phones")
    def add_phone(body: PhoneName, conn=Db):
        """The key is in this answer only. What is kept can't be turned back into it."""
        key = secrets.token_urlsafe(18)
        with transaction(conn):
            new = insert(conn, "phone", name=body.name.strip(), key_hash=phone.hashed(key), created_at=now())
        return {"id": new, "key": key}

    @app.patch("/api/time/phones/{phone_id}")
    def set_phone(phone_id: int, body: PhoneCounts, conn=Db):
        get(conn, "phone", phone_id, "phone")
        with transaction(conn):
            conn.execute("UPDATE phone SET counts=? WHERE id=?", (int(body.counts), phone_id))
        return {"ok": True}

    @app.delete("/api/time/phones/{phone_id}")
    def drop_phone(phone_id: int, conn=Db):
        """Its key stops working and every position it sent is deleted. Can't be undone."""
        get(conn, "phone", phone_id, "phone")
        with transaction(conn):
            conn.execute("DELETE FROM phone WHERE id=?", (phone_id,))
        return {"ok": True}

    @app.delete("/api/time/fixes")
    def forget(before: str, conn=Db):
        """Deletes positions from before a day. Can't be undone."""
        with transaction(conn):
            n = conn.execute("DELETE FROM fix WHERE tst<?", (timeline.stamp(real(before)),)).rowcount
        return {"deleted": n}

    @app.post("/api/time/phones/{phone_id}/recorder")
    async def recorder(phone_id: int, files: list[UploadFile] = File(...), conn=Db):
        who, lines, added = get(conn, "phone", phone_id, "phone"), 0, 0
        if not prefs(conn)["location"]:
            raise Conflict("Keeping locations is switched off in Settings.")
        for f in files:
            data = await f.read(settings.max_upload_mb * 1024 * 1024 + 1)
            if len(data) > settings.max_upload_mb * 1024 * 1024:
                raise HTTPException(413, f"{f.filename} is too large.")
            with transaction(conn):
                a, b = phone.recorder(conn, who, data.decode("utf-8", "replace"))
            lines, added = lines + a, added + b
        if not lines:
            raise Conflict("No positions were found in that. It takes the .rec files of an OwnTracks Recorder.")
        return {"read": lines, "added": added}

    # What other trackers recorded
    @app.get("/api/time/history")
    def histories(conn=Db):
        return past.overview(conn)

    @app.post("/api/time/history")
    def read_history(body: Where, conn=Db):
        """Reads exports of Life Cycle, Moves and Arc where they are on this computer. Nothing there is changed."""
        if not prefs(conn)["location"]:
            raise Conflict("Keeping locations is switched off in Settings.")
        found = past.look(body.path.strip())
        if not found:
            raise Conflict("No export of Life Cycle, Moves or Arc was found there.")
        with transaction(conn):
            return {"read": past.keep(conn, body.path.strip(), found)}

    @app.patch("/api/time/history/{history_id}")
    def use_history(history_id: int, body: PhoneCounts, conn=Db):
        get(conn, "history", history_id, "history")
        with transaction(conn):
            conn.execute("UPDATE history SET counts=? WHERE id=?", (int(body.counts), history_id))
        return {"ok": True}

    @app.delete("/api/time/history/{history_id}")
    def drop_history(history_id: int, conn=Db):
        """Forgets what was read. The export itself stays, so it can be read again."""
        get(conn, "history", history_id, "history")
        with transaction(conn):
            conn.execute("DELETE FROM history WHERE id=?", (history_id,))
        return {"ok": True}

    @app.post("/api/time/history/names")
    def name_history(body: PastNames, conn=Db):
        first = body.names[0]
        with decide(conn, "time", f"{first.label} in {past.APPS[first.app]} set to an activity" if len(body.names) == 1 else f"{len(body.names)} names from other trackers set to activities") as d:
            for n in body.names:
                to = n.activity_id
                if n.create:
                    there = one(conn, "SELECT id FROM activity WHERE name=? COLLATE NOCASE", n.label[:60].strip())
                    to = there["id"] if there else d.insert("activity", name=n.label[:60].strip(), kind={"home": "home", "sleep": "sleep", "work": "work"}.get(n.label.lower().strip(), "other"), position=one(conn, "SELECT COALESCE(MAX(position),-1)+1 n FROM activity")["n"], created_at=now())
                elif to:
                    activity(conn, to)
                take_away(conn, d, "past_name", "app=? AND label=? AND place=?", n.app, n.label, n.place)
                if to:
                    d.insert("past_name", app=n.app, label=n.label, place=n.place, activity_id=to)
        return {"ok": True}

    # Looking
    @app.get("/api/time/day")
    def one_day(day: str | None = None, conn=Db):
        day = real(day or date.today().isoformat())
        names = {a["id"]: a for a in rows(conn, "SELECT id, name, kind, position FROM activity")}
        places = timeline.spots(conn)
        segs = timeline.segments(conn, day, day)
        for s in segs:
            s["activity"] = names[s["activity_id"]]["name"] if s["activity_id"] else None
            if s["type"] == "stay" and not s["spot"] and s["lat"] is not None:
                s["beside"] = timeline.beside(places, s["lat"], s["lon"])
        found = []
        for a in names.values():
            if one(conn, "SELECT 1 x FROM usual WHERE activity_id=? UNION SELECT 1 FROM stretch WHERE activity_id=? AND day=? UNION SELECT 1 FROM day_off WHERE activity_id=? AND day=? UNION SELECT 1 FROM spot WHERE activity_id=?", a["id"], a["id"], day, a["id"], day, a["id"]) and a["kind"] not in ("home", "sleep"):
                d = hours.days(conn, a["id"], day, day)[0]
                if d["how"] != "none" or d["usual"]:
                    found.append(d | {"activity_id": a["id"], "activity": a["name"]})
        return {"day": day, "segments": segs, "hours": found, "from": timeline.stamp(day), "to": timeline.stamp(next_day(day)), "now": int(datetime.now().timestamp()),
                "said": rows(conn, "SELECT s.*, a.name activity FROM stretch s JOIN activity a ON a.id=s.activity_id WHERE s.day=? ORDER BY s.start", day), "sums": hours.totals(conn, day, day)["sums"], "paid": bought.on_day(conn, day)}

    @app.get("/api/time/totals")
    def sums(span: Literal["week", "month", "year"] = "week", at: str | None = None, conn=Db):
        at = date.fromisoformat(real(at or date.today().isoformat()))
        def around(d):
            if span == "week":
                first = d - timedelta(days=(d.weekday() + 1) % 7)
                return first, first + timedelta(days=6)
            if span == "month":
                first = d.replace(day=1)
                return first, (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
            return d.replace(month=1, day=1), d.replace(month=12, day=31)
        first, last = around(at)
        before = around(first - timedelta(days=1))
        this = hours.totals(conn, first.isoformat(), last.isoformat())
        running = first <= date.today() < last                  # then only as many days of the one before
        prior = hours.totals(conn, before[0].isoformat(), min(before[1], before[0] + (date.today() - first)).isoformat() if running else before[1].isoformat())
        parts = this["days"]
        if span == "year":
            parts = {}
            for d, x in this["days"].items():
                for k, v in x.items():
                    parts.setdefault(d[:7], {})[k] = parts.get(d[:7], {}).get(k, 0) + v
        return {"first": first.isoformat(), "last": last.isoformat(), "before": before[0].isoformat(), "after": (last + timedelta(days=1)).isoformat(), "sums": this["sums"], "guessed": this["guessed"],
                "previous": prior["sums"], "running": running, "parts": [{"at": k, "sums": v} for k, v in parts.items()], "activities": rows(conn, "SELECT id, name, kind, position FROM activity ORDER BY position, id")}

    @app.get("/api/time/activities")
    def activities(conn=Db):
        out, usual, off = [], hours.usuals(conn), rows(conn, "SELECT * FROM day_off WHERE day>=? ORDER BY day", next_day(date.today().isoformat(), -400))
        places, today = timeline.spots(conn), date.today().isoformat()
        for a in rows(conn, "SELECT * FROM activity ORDER BY position, id"):
            money = hours.money(conn, a["id"])
            out.append(a | {"holidays": [k for k in a["holidays"].split(",") if k], "usual": [u for u in usual if u["activity_id"] == a["id"]], "off": [o for o in off if o["activity_id"] == a["id"]], "spots": [s["name"] for s in places if s["activity_id"] == a["id"]],
                            "pay": next(iter(hours.plans(conn, a["id"])), None), "in": money["in"], "out": money["out"], "items": len(money["items"])})
        year = today[:4]
        return {"activities": out, "kinds": hours.KINDS, "common": hours.COMMON.split(","), "holidays": [{"key": k, "name": n[0], "next": min(hours.holidays(k, today, f"{int(year) + 2}-12-31"), default=None)} for k, n in hours.HOLIDAYS.items()],
                "rules": [{"id": e["rule_id"], "name": e["name"], "employer": e["employer"], "every": e["every"], "says": regular.says(e)} for e in regular.load(conn) if e["amount"] > 0], "proposed": regular.propose(conn)}

    @app.get("/api/time/activities/{activity_id}/money")
    def activity_money(activity_id: int, find: str = "", conn=Db):
        activity(conn, activity_id)
        out = hours.money(conn, activity_id)
        if find.strip():
            like = "%" + find.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            out["found"] = rows(conn, f"SELECT i.id, i.date, i.amount, i.merchant, i.currency, i.category, i.status, x.activity_id tied FROM item i LEFT JOIN item_activity x ON x.item_id=i.id WHERE {LIVE} AND (i.merchant LIKE ? ESCAPE '\\' OR i.category LIKE ? ESCAPE '\\') AND x.activity_id IS NOT ? ORDER BY i.date DESC LIMIT 200", like, like, activity_id)
        return out

    @app.get("/api/time/pay")
    def owed(conn=Db):
        out = []
        for plan in hours.plans(conn):
            x = {"activity_id": plan["activity_id"], "activity": plan["activity"], "kind": plan["kind"], "plan": plan, "schedule": None, "billed": None}
            if plan["regular_id"] and (found := hours.pay(conn, plan)):
                found.pop("every", None)
                x["schedule"] = found | {"rule": {k: found["rule"][k] for k in ("rule_id", "name", "employer", "currency")}}
            else:
                x["billed"] = hours.billed(conn, plan)
            out.append(x)
        return {"pay": out, "owed": sum((x["schedule"] or {}).get("owed", 0) + ((x["billed"] or {}).get("owed", 0)) for x in out)}

    @app.get("/api/time/hours")
    def month_hours(activity_id: int, month: str, conn=Db):
        activity(conn, activity_id)
        if not re.match(r"^\d{4}-(0[1-9]|1[0-2])$", month):
            raise HTTPException(422, "Write the month like 2026-12.")
        first = date.fromisoformat(month + "-01")
        last = (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        return {"days": hours.days(conn, activity_id, first.isoformat(), last.isoformat()), "today": date.today().isoformat()}

    @app.get("/api/time/hours.csv")
    def hours_csv(first: str, last: str, conn=Db):
        first, last, out = real(first), real(last), io.StringIO()
        if last < first or date.fromisoformat(last) - date.fromisoformat(first) > timedelta(days=1100):
            raise Conflict("Choose up to three years, the first day before the last.")
        w = csv.writer(out)
        w.writerow(["Day", "Activity", "Hours", "Paid time off", "Based on", "Note"])
        safe = lambda t: "'" + t if t[:1] in "=+-@\t\r" else t   # a spreadsheet must not run it
        says = {"said": "you", "seen": "phone", "usual": "usual hours", "off": "day off", "away": "phone was elsewhere"}
        for a in rows(conn, "SELECT id, name FROM activity WHERE kind NOT IN ('home','sleep') ORDER BY position, id"):
            for d in hours.days(conn, a["id"], first, min(last, date.today().isoformat())) if first <= date.today().isoformat() else ():
                if d["count"] or d["paid_off"] or d["how"] == "off":
                    w.writerow([d["day"], safe(a["name"]), f"{d['count'] / 60:.2f}", f"{d['paid_off'] / 60:.2f}", d["app"] or says[d["how"]], safe(d["note"] or d["off"] or "")])
        return Response(out.getvalue(), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="hours-{first}-to-{last}.csv"'})

    @app.get("/api/time/spots")
    def places(conn=Db):
        return {"spots": timeline.spots(conn), "unnamed": timeline.unnamed(conn)}

    # Changing
    @app.post("/api/time/activities/starters")
    def starters(conn=Db):
        if one(conn, "SELECT 1 x FROM activity"):
            raise Conflict("There are activities already.")
        with decide(conn, "time", "Added the usual activities") as d:
            for n, (name, kind) in enumerate(STARTERS):
                d.insert("activity", name=name, kind=kind, holidays=hours.COMMON if kind == "work" else "", holiday_paid=int(kind == "work"), position=n, created_at=now())
        return {"ok": True}

    def activity_values(conn, body, but=None):
        if one(conn, "SELECT 1 x FROM activity WHERE name=? COLLATE NOCASE AND id IS NOT ?", body.name.strip(), but):
            raise Conflict("There's an activity with that name already.")
        return {"name": body.name.strip(), "kind": body.kind, "holidays": ",".join(k for k in hours.HOLIDAYS if k in body.holidays), "holiday_paid": int(body.holiday_paid)}

    @app.post("/api/time/activities")
    def add_activity(body: Activity, conn=Db):
        values = activity_values(conn, body)
        with decide(conn, "time", f"Added activity {values['name']}") as d:
            new = d.insert("activity", **values, position=one(conn, "SELECT COALESCE(MAX(position),-1)+1 n FROM activity")["n"], created_at=now())
        return {"id": new}

    @app.put("/api/time/activities/{activity_id}")
    def edit_activity(activity_id: int, body: Activity, conn=Db):
        activity(conn, activity_id)
        values = activity_values(conn, body, activity_id)
        with decide(conn, "time", f"Changed activity {values['name']}") as d:
            d.update("activity", activity_id, **values)
        return {"ok": True}

    def take_away(conn, d, table, where, *args):
        for r in rows(conn, f"SELECT id FROM {table} WHERE {where}", *args):
            d.touch(table, r["id"])
            conn.execute(f"DELETE FROM {table} WHERE id=?", (r["id"],))

    @app.delete("/api/time/activities/{activity_id}")
    def drop_activity(activity_id: int, conn=Db):
        a = activity(conn, activity_id)
        with decide(conn, "time", f"Deleted activity {a['name']}") as d:
            for s in rows(conn, "SELECT id FROM spot WHERE activity_id=?", activity_id):
                d.update("spot", s["id"], activity_id=None)
            for table in ("past_name", "item_activity", "pay_plan", "stretch", "day_off", "usual"):
                take_away(conn, d, table, "activity_id=?", activity_id)
            take_away(conn, d, "activity", "id=?", activity_id)
        return {"ok": True}

    def usual_values(body):
        first, until = real(body.first), real(body.until) if body.until else None
        if until and until < first:
            raise Conflict("It can't end before it starts.")
        if any(not 0 <= n <= 6 for n in body.weekdays):
            raise HTTPException(422, "Weekdays go from 0 to 6.")
        v = {"weekdays": ",".join(str(n) for n in sorted(set(body.weekdays))), "start": body.start, "stop": body.stop, "unpaid": body.unpaid, "first": first, "until": until}
        if not hours.length(v):
            raise Conflict("The unpaid break is as long as the day.")
        return v

    @app.post("/api/time/activities/{activity_id}/usual")
    def add_usual(activity_id: int, body: Usual, conn=Db):
        a, v = activity(conn, activity_id), usual_values(body)
        with decide(conn, "time", f"{a['name']}: usual hours {v['start']} to {v['stop']}") as d:
            return {"id": d.insert("usual", activity_id=activity_id, **v)}

    @app.put("/api/time/usual/{usual_id}")
    def edit_usual(usual_id: int, body: Usual, conn=Db):
        a, v = activity(conn, get(conn, "usual", usual_id, "schedule")["activity_id"]), usual_values(body)
        with decide(conn, "time", f"{a['name']}: usual hours {v['start']} to {v['stop']}") as d:
            d.update("usual", usual_id, **v)
        return {"ok": True}

    @app.delete("/api/time/usual/{usual_id}")
    def drop_usual(usual_id: int, conn=Db):
        a = activity(conn, get(conn, "usual", usual_id, "schedule")["activity_id"])
        with decide(conn, "time", f"{a['name']}: usual hours deleted") as d:
            take_away(conn, d, "usual", "id=?", usual_id)
        return {"ok": True}

    @app.post("/api/time/activities/{activity_id}/off")
    def add_off(activity_id: int, body: Off, conn=Db):
        """Days off, such as a holiday of your own, vacation or sickness. Paid ones count the usual hours."""
        a, first, last = activity(conn, activity_id), real(body.first), real(body.last)
        if last < first or date.fromisoformat(last) - date.fromisoformat(first) > timedelta(days=366):
            raise Conflict("Choose up to a year, the first day before the last.")
        plans, n = [p for p in hours.usuals(conn) if p["activity_id"] == activity_id], 0
        with decide(conn, "time", f"{a['name']}: {body.name.strip()} from {first} to {last}" if last > first else f"{a['name']}: {body.name.strip()} on {first}") as d:
            for day in hours._span(first, last):
                usual = sum(hours.length(p) for p in hours.on(plans, day))
                if not usual and first != last:
                    continue
                take_away(conn, d, "day_off", "activity_id=? AND day=?", activity_id, day)
                d.insert("day_off", activity_id=activity_id, day=day, name=body.name.strip(), minutes=usual if body.paid else 0)
                n += 1
            if not n:
                raise Conflict("None of those days is a usual day for this.")
        return {"days": n}

    @app.delete("/api/time/off/{off_id}")
    def drop_off(off_id: int, conn=Db):
        o = get(conn, "day_off", off_id, "day off")
        with decide(conn, "time", f"{o['name']} on {o['day']} taken back") as d:
            take_away(conn, d, "day_off", "id=?", off_id)
        return {"ok": True}

    @app.post("/api/time/say")
    def say(body: Say, conn=Db):
        """Hours for one day: its total, or something on top, with a start time when known."""
        a, day = activity(conn, body.activity_id), real(body.day)
        if not body.whole and not body.minutes:
            raise Conflict("Write how long it was.")
        if body.whole and body.start:
            raise Conflict("A day's total has no start time.")
        with decide(conn, "time", f"{a['name']} on {day}: {body.minutes / 60:g} hours{'' if body.whole else ' more'}") as d:
            if body.whole:                                      # the total takes the place of everything said before
                take_away(conn, d, "stretch", "activity_id=? AND day=?", body.activity_id, day)
            new = d.insert("stretch", activity_id=body.activity_id, day=day, start=body.start, minutes=body.minutes, whole=int(body.whole), note=body.note.strip(), created_at=now())
        return {"id": new}

    @app.delete("/api/time/say/{stretch_id}")
    def unsay(stretch_id: int, conn=Db):
        s = get(conn, "stretch", stretch_id, "entry")
        with decide(conn, "time", f"{activity(conn, s['activity_id'])['name']} on {s['day']}: entry taken back") as d:
            take_away(conn, d, "stretch", "id=?", stretch_id)
        return {"ok": True}

    @app.post("/api/time/confirm")
    def confirm(body: Confirm, conn=Db):
        """These days' hours are right as counted. Later changes to usual hours or locations no longer move them."""
        a, today, n = activity(conn, body.activity_id), date.today().isoformat(), 0
        wanted = sorted({real(x) for x in body.days})
        if wanted[-1] > today:
            raise Conflict("Only days up to today can be confirmed.")
        found = {d["day"]: d for d in hours.days(conn, body.activity_id, wanted[0], wanted[-1])}
        with decide(conn, "time", f"{a['name']}: hours confirmed for {wanted[0] if len(wanted) == 1 else f'{len(wanted)} days'}") as d:
            for day in wanted:
                x = found[day]
                if x["how"] in ("said", "off") and not x["look"] or (x["how"] == "none"):
                    continue
                if x["how"] == "off":                           # was there on a day off: both count
                    d.insert("stretch", activity_id=body.activity_id, day=day, minutes=x["count"] - x["more"] + x["paid_off"], whole=1, note=x["off"], created_at=now())
                else:
                    d.insert("stretch", activity_id=body.activity_id, day=day, minutes=x["count"] - x["more"], whole=1, note="", created_at=now())
                n += 1
        return {"days": n}

    @app.put("/api/time/activities/{activity_id}/pay")
    def set_pay(activity_id: int, body: PayPlan, conn=Db):
        a = activity(conn, activity_id)
        if body.regular_id:
            e = next(iter(regular.load(conn, body.regular_id)), None)
            if not e or e["amount"] < 0:
                raise Conflict("That paycheck rule is gone.")
            if other := one(conn, "SELECT a.name FROM pay_plan p JOIN activity a ON a.id=p.activity_id WHERE p.regular_id=? AND p.activity_id!=?", body.regular_id, activity_id):
                raise Conflict(f"That paycheck already belongs to {other['name']}.")
            if e["every"] == "twice" and "," not in body.cutoffs:
                raise Conflict("Say for both paychecks which day they go up to.")
        elif not body.rate:
            raise Conflict("Choose the paycheck it comes with, or write what an hour is worth.")
        with decide(conn, "time", f"{a['name']}: how it is paid") as d:
            old = one(conn, "SELECT id FROM pay_plan WHERE activity_id=?", activity_id)
            d.update("pay_plan", old["id"], **body.model_dump()) if old else d.insert("pay_plan", activity_id=activity_id, **body.model_dump())
        return {"ok": True}

    @app.delete("/api/time/activities/{activity_id}/pay")
    def drop_pay(activity_id: int, conn=Db):
        with decide(conn, "time", f"{activity(conn, activity_id)['name']}: no pay expected from hours") as d:
            take_away(conn, d, "pay_plan", "activity_id=?", activity_id)
        return {"ok": True}

    def spot_values(conn, body):
        if body.activity_id:
            activity(conn, body.activity_id)
        return body.model_dump() | {"name": body.name.strip()}

    @app.post("/api/time/spots")
    def add_spot(body: Spot, conn=Db):
        values = spot_values(conn, body)
        with decide(conn, "time", f"Named the place {values['name']}") as d:
            return {"id": d.insert("spot", **values)}

    @app.put("/api/time/spots/{spot_id}")
    def edit_spot(spot_id: int, body: Spot, conn=Db):
        get(conn, "spot", spot_id, "place")
        values = spot_values(conn, body)
        with decide(conn, "time", f"Changed the place {values['name']}") as d:
            d.update("spot", spot_id, **values)
        return {"ok": True}

    @app.delete("/api/time/spots/{spot_id}")
    def drop_spot(spot_id: int, conn=Db):
        s = get(conn, "spot", spot_id, "place")
        with decide(conn, "time", f"Deleted the place {s['name']}") as d:
            take_away(conn, d, "spot", "id=?", spot_id)
        return {"ok": True}

    @app.post("/api/time/tie")
    def tie(body: Tie, conn=Db):
        """Which activity these items were for. None takes it away."""
        from .review import get_item
        items, name = [get_item(conn, i) for i in dict.fromkeys(body.ids)], activity(conn, body.activity_id)["name"] if body.activity_id else None
        what = items[0]["merchant"] if len(items) == 1 else f"{len(items)} items"
        with decide(conn, "time", f"{what}: {'for ' + name if name else 'no activity'}") as d:
            for i in items:
                old = one(conn, "SELECT id FROM item_activity WHERE item_id=?", i["id"])
                if old and body.activity_id:
                    d.update("item_activity", old["id"], activity_id=body.activity_id)
                elif old:
                    take_away(conn, d, "item_activity", "id=?", old["id"])
                elif body.activity_id:
                    d.insert("item_activity", item_id=i["id"], activity_id=body.activity_id)
        return {"ok": True}
