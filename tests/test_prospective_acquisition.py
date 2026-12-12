"""Synthetic integration tests for the prospective dispatcher and shared ledger."""

from contextlib import ExitStack, closing, contextmanager
from dataclasses import replace
from datetime import datetime, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from scripts.prospective.contracts import (
    INFO, MAX_BYTES, ROUTES, SEASON, UTC, Manifest, Rejected, Request, ScopeViolation, stamp,
)
from scripts.prospective.dispatcher import ClockReading, Dispatcher, FixtureResponse, Permit, bounded_body
from scripts.prospective.ledger import Budget, account_session
from scripts.prospective.queue import SCHEDULE, Slot
from scripts.prospective.store import acquisition_store
from scripts.s05r_preflight import next_reset, open_ledger, serial_pilot

NOW = datetime(2027, 1, 9, 12, tzinfo=UTC)
TIP = NOW - timedelta(hours=12)
GIB = 1024**3
MANIFEST = Manifest(
    datetime(2026, 10, 1, tzinfo=UTC), datetime(2027, 6, 1, tzinfo=UTC),
    "a" * 64, "b" * 64, "synthetic", ROUTES, ("Fixture",), SEASON, 3,
    datetime(2027, 3, 1, tzinfo=UTC).date(), datetime(2027, 4, 1, tzinfo=UTC).date(),
    ("year", "id", "origin", "destination"), ("teamId", "team"),
)
BUDGET = Budget("2027-01", 0, 0, 0, 30000, 500000, 0)
QUERY = Request("/games", SEASON, TIP - timedelta(hours=1), TIP + timedelta(hours=1))


def game(status="scheduled", game_id=123, year=SEASON, tip=TIP):
    return {"id": game_id, "season": year, "status": status, "startDate": stamp(tip),
            "homeTeamId": 34, "awayTeamId": 67}


def reply(rows, **headers):
    return FixtureResponse(200, (json.dumps(rows).encode("ascii"),), **headers)


def info(now=NOW, remaining=500000):
    return reply({"tierName": "Tier 6", "monthlyLimit": 500000, "patronLevel": 6, "sharedPool": True,
                  "products": ["cbb", "cfb"], "usedCalls": 500000 - remaining, "remainingCalls": remaining,
                  "resetAt": stamp(next_reset(now))})


class FakeClock:
    def __init__(self, now=NOW):
        self.now = now
        self.elapsed = 0
        self.uncertainty = timedelta(milliseconds=250)

    def advance(self, seconds):
        self.elapsed += seconds
        self.now += timedelta(seconds=seconds)

    def __call__(self):
        return ClockReading(self.now, self.elapsed, self.uncertainty)


class Scenario:
    def __init__(self, root, ledger, store, *, clock=None, hook=lambda _: None, budget=BUDGET):
        self.root = root
        self.clock = clock or FakeClock()
        self.permit = Permit(MANIFEST.sha256, MANIFEST.stop, True, 40 * GIB)
        self.transport_calls = []
        self.response = reply([game()])
        self.ledger, self.store = ledger, store
        self.dispatcher = Dispatcher(ledger, store, self.transport, self.clock, lambda: self.permit, budget, hook=hook)

    def transport(self, target, deadline):
        self.transport_calls.append(target)
        if self.clock.elapsed + 4 > deadline:
            self.clock.advance(deadline - self.clock.elapsed)
            raise TimeoutError
        self.clock.advance(4)
        return self.response

    def bootstrap(self, response=None):
        self.ledger.fence()
        slot = self.dispatcher.probe_slot()
        self.dispatcher.add(slot)
        self.response = response if response is not None else info(self.clock.now)
        reservation = self.reserve(1, 0)
        result = self.dispatcher.send(reservation, slot)
        if result["outcome"] != "verified":
            raise AssertionError(result)

    def reserve(self, attempts, metered):
        return self.ledger.reserve(self.dispatcher.budget, self.clock.now, attempts, metered, MANIFEST.sha256)

    def fresh_slot(self, request=QUERY, series="fixture"):
        slot = Slot.create(request, self.clock.now, SCHEDULE, series=series)
        self.dispatcher.add(slot)
        return slot

    def capture(self, response, request=QUERY, series="fixture"):
        slot = self.fresh_slot(request, series)
        self.response = response
        self.dispatcher.send(self.reserve(1, 1), slot)
        return slot


@contextmanager
def scenario(root, **kwargs):
    with ExitStack() as stack:
        ledger_dir = root / "ledger"
        ledger_dir.mkdir(mode=0o700, exist_ok=True)
        ledger = stack.enter_context(account_session(ledger_dir))
        store = stack.enter_context(acquisition_store(root / "store", MANIFEST))
        yield Scenario(root, ledger, store, **kwargs)


class ProspectiveTest(unittest.TestCase):
    def setUp(self):
        directory = self.enter_temp_directory()
        self.root = Path(directory)

    def enter_temp_directory(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        return temporary.name

    def test_route_and_season_checks_precede_transport_and_body_store(self):
        with scenario(self.root) as case:
            case.bootstrap()
            for request in (Request("/games", 2026, QUERY.start, QUERY.stop),
                            Request("/games", SEASON, MANIFEST.start - timedelta(days=1), QUERY.stop),
                            Request("/recruiting/players", 2026), Request("/plays/game", game_id=9),
                            Request("/plays/date", SEASON), Request("https://fixture.invalid/games"),
                            Request("/%2e%2e/games"), Request("/games", SEASON, QUERY.start, QUERY.stop, team="*")):
                with self.subTest(request=request), self.assertRaises(Rejected):
                    case.fresh_slot(request)
            self.assertEqual(case.transport_calls, [INFO])
            case.capture(reply([game(), game(game_id=555, year=2026)]))
            self.assertEqual(case.transport_calls, [INFO, QUERY.bind(MANIFEST, case.store.game).target])
            self.assertEqual(case.ledger.incident(), "response-scope")
            for name in ("season-2027", "stage"):
                self.assertEqual(list((case.store.root / name).iterdir()), [])
            self.assertEqual(case.store.verify(case.ledger), 0)

    def test_redirect_does_not_read_or_follow_location(self):
        class ForbiddenChunks:
            def __iter__(self):
                raise AssertionError("Redirect body was accessed")

        with scenario(self.root) as case:
            case.bootstrap()
            case.capture(FixtureResponse(302, ForbiddenChunks()))
            self.assertEqual(len(case.transport_calls), 2)
            result = case.ledger.db.execute("SELECT result_json FROM requests ORDER BY id DESC").fetchone()[0]
            self.assertEqual(json.loads(result), {"outcome": "http-stop", "incident": "http-stop", "http_status": 302})
            self.assertEqual(case.store.verify(case.ledger), 0)

    def test_inclusive_split_saturation_and_mixed_game_routes(self):
        with scenario(self.root) as case:
            case.bootstrap()
            case.capture(reply([game()]))
            finals = case.capture(reply([game("final")]), series="final")
            self.assertIsNotNone(case.store.game(123))
            boundary = QUERY.bisect()[0].stop
            for part in QUERY.bisect():
                rows, saturation = part.bind(MANIFEST, case.store.game).validate(
                    reply([game(tip=boundary)]).chunks[0], case.store.game,
                )
                self.assertEqual(len(rows), 1)
                self.assertFalse(saturation)
            boxed = Request("/games/players", SEASON, QUERY.start, QUERY.stop)
            row = {"season": SEASON, "gameId": 123, "teamId": 34, "opponentId": 67, "startDate": stamp(TIP)}
            slot = case.capture(reply([row] * 1000), boxed, "saturated")
            self.assertEqual(case.store.queue.disposition(slot.id), "saturated-split")
            children = [item for item in case.store.queue.pending(case.clock.now) if item.depth == 1]
            self.assertEqual(len(children), 2)
            self.assertEqual({item.request.start for item in children}, {boxed.start, boundary})
            self.assertEqual(case.store.db.execute("SELECT count(*) FROM observations WHERE available_by IS NULL")
                             .fetchone()[0], 1000)
            self.assertEqual(case.store.queue.disposition(finals.id), "captured")
            timed = Request("/plays/game", game_id=123).bind(MANIFEST, case.store.game)
            with self.assertRaises(ScopeViolation):
                timed.validate(reply([{"gameId": 123, "teamId": 34}, {"gameId": 124, "teamId": 34}]).chunks[0],
                               case.store.game)
            self.assertEqual(case.store.verify(case.ledger), 3)

    def test_remaining_family_selectors_and_portal_field_contract(self):
        for request, row in (
            (Request("/teams/roster", SEASON, team="Fixture"), {"season": SEASON, "team": "Fixture"}),
            (Request("/ratings/history", SEASON, day=NOW.date()), {"season": SEASON, "date": NOW.date().isoformat()}),
            (Request("/recruiting/players", SEASON), {"year": SEASON, "id": 4}),
            (Request("/recruiting/teams", SEASON), {"year": SEASON, "teamId": 7}),
            (Request("/recruiting/portal", SEASON), {"year": SEASON, "id": 8, "origin": {"teamId": 7}}),
        ):
            with self.subTest(request=request):
                bound = request.bind(MANIFEST, lambda _: None)
                self.assertEqual(bound.validate(reply([row]).chunks[0], lambda _: None), ([row], False))
                with self.assertRaises(ScopeViolation):
                    bound.validate(reply([row | {"season": 2026}]).chunks[0], lambda _: None)
        portal = Request("/recruiting/portal", SEASON).bind(MANIFEST, lambda _: None)
        with self.assertRaises(ScopeViolation):
            portal.validate(reply([{"year": SEASON, "origin": {"season": 2026}}]).chunks[0], lambda _: None)
        with self.assertRaises(Rejected):
            replace(MANIFEST, portal_fields=())

    def test_restore_detects_a_corrupted_payload(self):
        with scenario(self.root) as case:
            case.bootstrap()
            case.capture(reply([game()]))
            raw = next((case.store.root / "season-2027").iterdir())
            raw.chmod(0o600)
            raw.write_bytes(b"[]")
            with self.assertRaisesRegex(Rejected, "failed integrity"):
                case.dispatcher.recover()
            self.assertEqual(case.ledger.incident(), "restore-integrity")

    def test_invalid_json_and_size_do_not_reach_capture(self):
        with self.assertRaises(Rejected):
            bounded_body((b"x" * MAX_BYTES, b"y"))
        with scenario(self.root) as case:
            case.bootstrap()
            case.capture(FixtureResponse(200, (b'[{"season":2026,"season":2027}]',)))
            self.assertEqual(case.store.verify(case.ledger), 0)
            self.assertEqual(case.ledger.incident(), "response-contract")

    def test_scoped_malformed_body_is_quarantined_without_availability(self):
        with scenario(self.root) as case:
            case.bootstrap()
            slot = case.capture(reply([game("invalid-status")]))
            self.assertEqual(case.store.queue.disposition(slot.id), "quarantined")
            attempt = case.ledger.attempts(slot.id)[0][0]
            self.assertIsNone(case.store.quarantined(attempt)["available_by"])
            self.assertEqual(case.store.verify(case.ledger), 0)
            self.assertIsNone(case.store.game(123))

    def test_exact_revisions_and_byte_identical_restoration(self):
        with scenario(self.root) as case:
            case.bootstrap()
            a = reply([game()])
            b = reply([game("postponed")])
            for index, response in enumerate((a, b, a, a)):
                case.capture(response, series=str(index))
            raw = case.store.db.execute("SELECT payload,receipt FROM captures ORDER BY attempt").fetchall()
            self.assertEqual([r[0] for r in raw], [sha256(x.chunks[0]).hexdigest() for x in (a, b, a, a)])
            times = [json.loads(r[1])["received"] for r in raw]
            self.assertEqual(len(set(times)), 4)
            available = case.store.db.execute("SELECT available_by FROM observations ORDER BY attempt").fetchall()
            self.assertTrue(all(by[0] > at for by, at in zip(available, times)))
            self.assertEqual(case.store.verify(case.ledger), 4)
        restore = self.root / "restore"
        restore.mkdir()
        for name in ("store", "ledger"):
            shutil.copytree(self.root / name, restore / name)
            for original in (self.root / name).rglob("*"):
                if original.is_file():
                    self.assertEqual(original.read_bytes(), (restore / original.relative_to(self.root)).read_bytes())
        with scenario(restore) as case:
            self.assertEqual(case.store.verify(case.ledger), 4)

    def test_clock_skew_and_untrusted_completed_capture(self):
        with scenario(self.root) as case:
            case.bootstrap()
            slot = case.fresh_slot()
            reserve = case.reserve(1, 1)
            case.clock.uncertainty = None
            with self.assertRaises(Rejected):
                case.dispatcher.send(reserve, slot)
            self.assertEqual(len(case.transport_calls), 1)
            case.clock.uncertainty = timedelta()
            def untrusted(_target, _deadline):
                case.clock.advance(4)
                case.clock.uncertainty = None
                return reply([game()])
            case.dispatcher.transport = untrusted
            case.dispatcher.send(reserve, slot)
            self.assertIsNone(case.store.db.execute("SELECT available_by FROM observations").fetchone()[0])
            self.assertIsNone(case.store.game(123))
            self.assertEqual(case.store.verify(case.ledger), 1)

    def test_wall_clock_jump_never_creates_an_availability_record(self):
        with scenario(self.root) as case:
            case.bootstrap()
            slot = case.fresh_slot()
            def jumped(_target, _deadline):
                case.clock.advance(4)
                case.clock.now += timedelta(minutes=10)
                return reply([game()])
            case.dispatcher.transport = jumped
            case.dispatcher.send(case.reserve(1, 1), slot)
            self.assertEqual(case.store.verify(case.ledger), 0)
            self.assertEqual(case.ledger.incident(), "response-contract")

    def test_crash_at_every_attempt_and_capture_boundary(self):
        successful = {"receipt", "promotion", "index", "disposition"}
        for checkpoint in ("reservation", "send", "body", "receipt", "promotion", "index", "disposition"):
            with self.subTest(checkpoint=checkpoint):
                root = self.root / checkpoint
                root.mkdir()
                with scenario(root) as case:
                    case.bootstrap()
                    slot = case.fresh_slot()
                    reserve = case.reserve(2, 2)
                    before = case.clock.now.isoformat()
                process = subprocess.run([sys.executable, "-c", CRASH_PROBE, str(root), checkpoint, slot.id,
                                          str(reserve), before], check=False, capture_output=True)
                self.assertEqual(process.returncode, 73, process.stderr.decode())
                with scenario(root, clock=FakeClock(NOW + timedelta(minutes=10))) as case:
                    case.dispatcher.recover()
                    case.dispatcher.recover()
                    expected = int(checkpoint in successful)
                    self.assertEqual(case.store.verify(case.ledger), expected)
                    self.assertEqual(len(case.ledger.attempts(slot.id)), 1)
                    self.assertEqual(case.ledger.remaining(reserve), 0)
                    self.assertEqual(case.transport_calls, [])
                    receipt = case.store.receipt(case.ledger.attempts(slot.id)[0][0])
                    if expected:
                        self.assertLess(receipt["received"], stamp(case.clock.now))
                        self.assertGreaterEqual(receipt["ingested"], receipt["received"])
                    self.assertEqual(list((case.store.root / "stage").iterdir()), [])

    def test_reset_quota_and_legacy_schema_compatibility(self):
        ledger_dir = self.root / "ledger"
        ledger_dir.mkdir(mode=0o700)
        legacy_sql = ("INSERT INTO requests(quota_month,work_package,endpoint,params_json,metered,started_at_utc) "
                      "VALUES ('2027-01','legacy','/info','{}',0,?)")
        with serial_pilot(ledger_dir), closing(open_ledger(ledger_dir)) as db:
            with db:
                db.execute(legacy_sql, (stamp(NOW - timedelta(seconds=5)),))
        with scenario(self.root) as case:
            case.bootstrap()
            lock = ledger_dir / "pilot.lock"
            inode = lock.stat().st_ino
            contender = subprocess.run([sys.executable, "-c", LOCK_PROBE, str(ledger_dir)], check=False)
            self.assertEqual(contender.returncode, 73)
            with closing(open_ledger(ledger_dir)) as old_db, self.assertRaises(sqlite3.IntegrityError), old_db:
                old_db.execute(legacy_sql.replace("'legacy'", "'other'"), (stamp(NOW),))
            self.assertEqual(lock.stat().st_ino, inode)
            for budget in (replace(BUDGET, nonledger_attempts=399998), replace(BUDGET, job_limit=1),
                           replace(BUDGET, outside_metered=500000), replace(BUDGET, outside_project=None),
                           replace(BUDGET, dashboard_remaining=0)):
                with self.subTest(budget=budget), self.assertRaises(Rejected):
                    case.ledger.reserve(budget, case.clock.now, 1, 1, MANIFEST.sha256)
            at_cap = replace(BUDGET, nonledger_attempts=399997)
            capacity = case.ledger.reserve(at_cap, case.clock.now, 1, 1, MANIFEST.sha256)
            with self.assertRaisesRegex(Rejected, "attempt ceiling"):
                case.ledger.reserve(at_cap, case.clock.now, 1, 1, MANIFEST.sha256)
            case.ledger.release(capacity)
            guard = datetime(2027, 1, 31, 23, 57, tzinfo=UTC)
            with self.assertRaisesRegex(Rejected, "reset guard"):
                case.ledger.reserve(BUDGET, guard, 1, 0, MANIFEST.sha256)
            case.clock.advance(24 * 3600)
            case.bootstrap()
            self.assertEqual(case.ledger.month_counts("2027-01"), (3, 2))
            with self.assertRaisesRegex(Rejected, "fresh verified"):
                february = datetime(2027, 2, 1, 1, tzinfo=UTC)
                case.ledger.reserve(replace(BUDGET, month="2027-02"), february, 1, 1, MANIFEST.sha256)
            case.ledger.unfence()
            with closing(open_ledger(ledger_dir)) as old_db, self.assertRaises(sqlite3.IntegrityError), old_db:
                old_db.execute(legacy_sql, (stamp(NOW),))

    def test_retry_bounds_and_owner_disable(self):
        with scenario(self.root) as case:
            case.bootstrap()
            slot = case.fresh_slot()
            reserve = case.reserve(4, 4)
            case.response = FixtureResponse(503, retry_after_seconds=70)
            case.dispatcher.send(reserve, slot)
            self.assertEqual(case.ledger.remaining(reserve), 3)
            with self.assertRaisesRegex(Rejected, "not currently due"):
                case.dispatcher.send(reserve, slot)
            case.clock.advance(70)
            case.dispatcher.send(reserve, slot)
            case.clock.advance(311)
            case.permit = replace(case.permit, enabled=False)
            with self.assertRaisesRegex(Rejected, "active synthetic permit"):
                case.dispatcher.send(reserve, slot)
            case.permit = replace(case.permit, enabled=True)
            case.dispatcher.send(reserve, slot)
            self.assertEqual(case.store.queue.disposition(slot.id), "retries-exhausted")
            self.assertEqual(case.ledger.remaining(reserve), 1)
            self.assertEqual(len(case.ledger.attempts(slot.id)), 3)


CRASH_PROBE = """
from datetime import datetime
import os
from pathlib import Path
import sys
sys.path.insert(0, 'tests')
from test_prospective_acquisition import FakeClock, game, reply, scenario
root, checkpoint, slot, reservation, started = sys.argv[1:]
def crash(point):
    if point == checkpoint:
        os._exit(73)
with scenario(Path(root), hook=crash, clock=FakeClock(datetime.fromisoformat(started))) as case:
    case.response = reply([game()])
    case.dispatcher.send(int(reservation), case.store.queue.slot(slot))
"""

LOCK_PROBE = """
import sys
from pathlib import Path
from scripts.s05r_preflight import serial_pilot
try:
    with serial_pilot(Path(sys.argv[1])):
        pass
except BlockingIOError:
    sys.exit(73)
"""
