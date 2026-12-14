"""Persist deterministic calendar slots and final-game follow-ups."""

from dataclasses import dataclass
from datetime import datetime, time, timedelta

from scripts.prospective.contracts import (
    CLASS_ROUTES, GAME_ROUTES, PORTAL, RATINGS, ROSTER, SEASON, UTC, Request,
    digest, parse_stamp, stamp, utc,
)

TICK = timedelta(minutes=15)
REPAIR_LIMIT = timedelta(days=7)
WINDOW_TAIL = timedelta(hours=2)
ACCOUNT, SCHEDULE, SNAPSHOT, INITIAL, CORRECTION, BACKGROUND = range(-1, 5)
MANUAL_CANARY = 5
RUN_ATTEMPTS = 120
RUN_SECONDS = 600
SCHEDULE_INTERVAL_HOURS = 2

SCHEMA = """
CREATE TABLE IF NOT EXISTS due_slots (
    id TEXT PRIMARY KEY, due TEXT NOT NULL, ready TEXT NOT NULL, expires TEXT NOT NULL,
    priority INTEGER NOT NULL, query TEXT NOT NULL, depth INTEGER NOT NULL,
    durable INTEGER NOT NULL, dependency TEXT REFERENCES due_slots(id),
    disposition TEXT, observation INTEGER
);
CREATE INDEX IF NOT EXISTS slots_ready ON due_slots(disposition, priority, ready, due, id);
CREATE TABLE IF NOT EXISTS recovery_links (
    missed TEXT PRIMARY KEY REFERENCES due_slots(id), recovery TEXT NOT NULL REFERENCES due_slots(id)
);
CREATE TABLE IF NOT EXISTS calendar_cursor (id INTEGER PRIMARY KEY CHECK(id=1), tick TEXT);
"""


@dataclass(frozen=True)
class Slot:
    id: str
    due: datetime
    expires: datetime
    priority: int
    request: Request
    depth: int
    durable: bool

    @classmethod
    def create(cls, request, due, priority, *, series, depth=0, durable=False):
        due = utc(due)
        identifier = digest([series, request.encoded(), stamp(due)])
        lifetime = WINDOW_TAIL if durable else TICK
        return cls(identifier, due, due + lifetime, priority, request, depth, durable)

    @classmethod
    def from_row(cls, row):
        key, due, expiry, priority, query, depth, durable = row
        return cls(key, parse_stamp(due), parse_stamp(expiry), priority, Request.decode(query), depth, bool(durable))


def manual_canary_slot(request, configuration, authorization, begin, expires, index, *, mode="canary"):
    slot = Slot.create(request, begin, MANUAL_CANARY, series=f"{mode}-{configuration}-{authorization}-{index}")
    return Slot(slot.id, slot.due, expires, slot.priority, request, 0, False)


class Queue:
    def __init__(self, db):
        self.db = db

    def insert(self, slot, dependency=None):
        self.db.execute(
            "INSERT OR IGNORE INTO due_slots (id,due,ready,expires,priority,query,depth,durable,dependency) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (slot.id, stamp(slot.due), stamp(slot.due), stamp(slot.expires), slot.priority,
             slot.request.encoded(), slot.depth, int(slot.durable), dependency),
        )

    def materialize(self, manifest, activation, now, active_start, active_stop):
        """Advance the cursor only in the transaction that creates its slots."""
        activation, now, active_start, active_stop = map(utc, (activation, now, active_start, active_stop))
        start = activation.replace(second=0, microsecond=0)
        start = start.replace(minute=(start.minute // 15) * 15)
        cursor = self.db.execute("SELECT tick FROM calendar_cursor").fetchone()
        tick = parse_stamp(cursor[0]) + TICK if cursor else start
        last = None
        with self.db:
            while tick <= min(now, manifest.stop - TICK):
                if tick >= activation:
                    for slot in calendar_slots(manifest, tick, active_start <= tick < active_stop):
                        self.insert(slot)
                last = tick
                tick += TICK
            if last is not None:
                self.db.execute("INSERT INTO calendar_cursor VALUES (1,?) "
                                "ON CONFLICT(id) DO UPDATE SET tick=excluded.tick", (stamp(last),))

    def pending(self, now, limit=-1):
        return [Slot.from_row(row) for row in self.db.execute(
            "SELECT q.id,q.due,q.expires,q.priority,q.query,q.depth,q.durable FROM due_slots q "
            "LEFT JOIN due_slots d ON d.id=q.dependency "
            "WHERE q.priority<>? AND q.disposition IS NULL AND q.ready<=? AND q.expires>=? "
            "AND (q.dependency IS NULL OR d.disposition IS NOT NULL) "
            "ORDER BY q.priority,q.due,q.id LIMIT ?",
            (MANUAL_CANARY, stamp(now), stamp(now), limit),
        )]

    def ready(self, slot_id, now):
        return self.db.execute(
            "SELECT 1 FROM due_slots q LEFT JOIN due_slots d ON d.id=q.dependency "
            "WHERE q.id=? AND q.disposition IS NULL AND q.ready<=? AND q.expires>=? "
            "AND (q.dependency IS NULL OR d.disposition IS NOT NULL)",
            (slot_id, stamp(now), stamp(now)),
        ).fetchone() is not None

    def slot(self, slot_id):
        row = self.db.execute(
            "SELECT id,due,expires,priority,query,depth,durable FROM due_slots WHERE id=?", (slot_id,),
        ).fetchone()
        return Slot.from_row(row) if row else None

    def disposition(self, slot_id):
        row = self.db.execute("SELECT disposition FROM due_slots WHERE id=?", (slot_id,)).fetchone()
        return row[0] if row else None

    def expire(self, now):
        """Record expired slots and coalesce recent postgame gaps per query."""
        with self.db:
            old = self.db.execute(
                "SELECT id,due,expires,priority,query,depth,durable FROM due_slots "
                "WHERE disposition IS NULL AND expires<? ORDER BY due,id", (stamp(now),),
            ).fetchall()
            recoveries = {}
            for row in old:
                slot = Slot.from_row(row)
                self.finish(slot.id, "missed")
                if not slot.durable or now - slot.due > REPAIR_LIMIT:
                    continue
                query = slot.request.encoded()
                if query not in recoveries:
                    pending = self.db.execute(
                        "SELECT q.id FROM due_slots q JOIN recovery_links r ON r.recovery=q.id "
                        "WHERE q.query=? AND q.disposition IS NULL AND q.expires>=? LIMIT 1",
                        (query, stamp(now)),
                    ).fetchone()
                    if pending is not None:
                        recoveries[query] = pending[0]
                if query not in recoveries:
                    recovery = Slot.create(slot.request, now, CORRECTION, series="recovery")
                    self.insert(recovery)
                    recoveries[query] = recovery.id
                self.db.execute("INSERT INTO recovery_links VALUES (?,?)", (slot.id, recoveries[query]))

    def finish(self, slot_id, status, observation=None):
        self.db.execute(
            "UPDATE due_slots SET disposition=?,observation=? WHERE id=? AND disposition IS NULL",
            (status, observation, slot_id),
        )

    def retry(self, slot, at):
        if at > slot.expires:
            self.finish(slot.id, "retry-window-expired")
        else:
            self.db.execute("UPDATE due_slots SET ready=? WHERE id=? AND disposition IS NULL", (stamp(at), slot.id))

    def split(self, slot, at, limit):
        if slot.depth >= limit:
            self.finish(slot.id, "saturated-incomplete")
            return
        for request in slot.request.bisect():
            child = Slot.create(request, at, slot.priority, series=slot.id, depth=slot.depth + 1,
                                durable=slot.durable)
            self.insert(child)
        self.finish(slot.id, "saturated-split")

    def late_watch(self, manifest, now):
        if "/games" not in manifest.routes or not manifest.start <= now < manifest.stop:
            return
        day = datetime.combine(now.date(), time(9), UTC)
        if now < day:
            return
        rows = self.db.execute(
            "SELECT DISTINCT substr(json_extract(row_json,'$.startDate'),1,10) FROM games "
            "WHERE json_extract(row_json,'$.status') IN ('scheduled','in_progress','postponed') "
            "AND substr(json_extract(row_json,'$.startDate'),1,10) BETWEEN ? AND ?",
            ((day - timedelta(days=7)).date().isoformat(), (day - timedelta(days=4)).date().isoformat()),
        ).fetchall()
        with self.db:
            for (date_text,) in rows:
                lower = datetime.fromisoformat(date_text).replace(tzinfo=UTC)
                start, stop = max(lower, manifest.start), min(lower + timedelta(days=1), manifest.stop)
                if start < stop:
                    slot = Slot.create(Request("/games", SEASON, start, stop), day, BACKGROUND,
                                       series="late-final-watch", durable=True)
                    self.insert(slot)

    def game_followups(self, manifest, game, observed):
        for ordinal, offset in enumerate((timedelta(hours=2), timedelta(days=1), timedelta(days=7))):
            due = observed + offset
            if due >= manifest.stop:
                continue
            dependency = None
            for route in GAME_ROUTES:
                if route in manifest.routes:
                    slot = Slot.create(Request(route, game_id=game.game_id), due,
                                       INITIAL if ordinal == 0 else CORRECTION,
                                       series=f"final-{ordinal}", durable=True)
                    self.insert(slot, dependency)
                    dependency = slot.id
        day = datetime.combine(game.tip.date(), time(), UTC)
        regular = day + timedelta(days=1, hours=8)
        late = observed > regular
        # Form one late box cohort per UTC quarter-hour for each affected game day.
        minutes = 15 - (observed.minute % 15)
        base = observed.replace(second=0, microsecond=0) + timedelta(minutes=minutes) if late else regular
        start, stop = max(day, manifest.start), min(day + timedelta(days=1), manifest.stop)
        for ordinal, days in enumerate((0, 1, 7)):
            for route in ("/games/teams", "/games/players"):
                if route in manifest.routes and base + timedelta(days=days) < manifest.stop:
                    slot = Slot.create(Request(route, SEASON, start, stop), base + timedelta(days=days),
                                       INITIAL if ordinal == 0 else CORRECTION,
                                       series=f"{'late-box' if late else 'box'}-{ordinal}", durable=True)
                    self.insert(slot)


def calendar_slots(manifest, tick, active):
    if tick.minute or not manifest.start <= tick < manifest.stop:
        return
    weekly = tick.weekday() == 0
    if "/games" in manifest.routes:
        if active and tick.hour % SCHEDULE_INTERVAL_HOURS == 0:
            start = max(manifest.start, tick - timedelta(days=3))
            stop = min(manifest.stop, tick + timedelta(days=14))
            yield Slot.create(Request("/games", SEASON, start, stop), tick, SCHEDULE, series="schedule")
        if weekly and tick.hour == 9:
            start = tick + timedelta(days=14) if active else tick
            if start < manifest.stop:
                yield Slot.create(Request("/games", SEASON, start, manifest.stop),
                                  tick, BACKGROUND, series="schedule-horizon")
    if ROSTER in manifest.routes and tick.hour == 14 and (active or weekly):
        yield Slot.create(Request(ROSTER, SEASON), tick, SNAPSHOT, series="roster")
    if RATINGS in manifest.routes and active and tick.hour in (14, 18):
        yield Slot.create(Request(RATINGS, SEASON, day=tick.date()), tick, SNAPSHOT, series="ratings")
    if tick.hour == 16 and weekly:
        for route in CLASS_ROUTES:
            if route in manifest.routes:
                yield Slot.create(Request(route, SEASON), tick, BACKGROUND, series="class")
    if PORTAL in manifest.routes and tick.hour == 16:
        if weekly or manifest.cycle_start <= tick.date() < manifest.cycle_stop:
            yield Slot.create(Request(PORTAL, SEASON), tick, BACKGROUND, series="portal")
