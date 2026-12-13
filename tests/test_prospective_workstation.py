"""Offline coverage for the production prospective gate and review corrections."""

from dataclasses import asdict, replace
from datetime import datetime, timedelta
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest

from scripts.prospective.clock import STA_UNSYNC, clock_uncertainty, host_clock
from scripts.prospective.configuration import Authorization, CANARY_ROUTES, Configuration, MAX_CANARY_BYTES, canary_requests
from scripts.prospective.contracts import Rejected, Request, ScopedSchemaViolation, UTC, stamp
from scripts.prospective.dispatcher import Dispatcher, FixtureResponse
from scripts.prospective.ledger import account_session
from scripts.prospective.queue import INITIAL, MANUAL_CANARY, Slot
from scripts.prospective.runtime import run_work
from scripts.prospective.store import Transition, acquisition_store
from scripts.prospective.transport import HttpsTransport, TransportRejected, classify_429, credential
from scripts.s05r_preflight import next_reset
from test_prospective_acquisition import BUDGET, MANIFEST, NOW, QUERY, TIP, FakeClock, game, info, reply, scenario

from test_prospective_schemas import play_fixture, shot_fixture

CANARY_NOW = NOW + timedelta(days=1)
DUMMY = "synthetic-workstation-rehearsal-only"


class WorkstationTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_transition_requires_approval_and_preserves_exact_observations(self):
        with scenario(self.root) as case:
            case.bootstrap()
            captured = case.capture(reply([game()]))
            pending = case.fresh_slot(series="unissued")
            attempt = case.ledger.attempts(captured.id)[0][0]
            receipt = case.store.receipt(attempt)
            original = case.store.object_path(receipt["namespace"], receipt["payload_sha256"]).read_bytes()
        successor = replace(MANIFEST, schema_version="cbbd-v1", code_sha256="c"*64)
        transition = Transition(MANIFEST.sha256, successor.sha256, stamp(NOW + timedelta(minutes=1)), "synthetic")
        with account_session(self.root / "ledger") as ledger:
            with self.assertRaisesRegex(Rejected, "approved transition"), acquisition_store(self.root / "store", successor):
                self.fail("Manifest changed without approval.")
            with acquisition_store(self.root / "store", successor, transition=transition, ledger=ledger) as store:
                self.assertEqual(store.verify(ledger), 1)
                self.assertEqual(store.receipt(attempt), receipt)
                self.assertEqual(store.object_path(receipt["namespace"], receipt["payload_sha256"]).read_bytes(), original)
                self.assertEqual(store.queue.disposition(pending.id), "superseded-manifest")
                self.assertIsNotNone(store.game(123))
            with self.assertRaises(Rejected), acquisition_store(self.root / "store", MANIFEST):
                self.fail("Unreviewed rollback was accepted.")

    def test_schema_checks_run_after_scope_and_foundation_hash_is_stable(self):
        strict = replace(MANIFEST, schema_version="cbbd-v1")
        bound = QUERY.bind(strict, lambda _: None)
        with self.assertRaises(ScopedSchemaViolation):
            bound.validate(reply([game()]).chunks[0], lambda _: None)
        good = game() | {"startTimeTbd": False, "homePoints": None, "awayPoints": None}
        self.assertEqual(bound.validate(reply([good]).chunks[0], lambda _: None), ([good], False))
        roster = Request("/teams/roster", 2027).bind(strict, lambda _: None)
        with self.assertRaises(ScopedSchemaViolation):
            roster.validate(reply([{"season": 2027, "teamId": 9, "team": "Synthetic", "players": [7]}]).chunks[0],
                            lambda _: None)
        self.assertNotIn("schema_version", MANIFEST.document())

    def test_late_final_creates_future_box_slots_and_a_bounded_old_schedule_probe(self):
        with scenario(self.root) as case:
            case.bootstrap()
            case.capture(reply([game()]))
            case.clock.advance(4 * 86400)
            with case.store.db:
                case.store.queue.late_watch(MANIFEST, case.clock.now)
            case.store.queue.expire(case.clock.now)
            watch = case.store.queue.pending(case.clock.now, limit=1)[0]
            self.assertEqual(watch.request.start.date(), TIP.date())
            self.assertEqual(case.store.db.execute("SELECT COUNT(*) FROM recovery_links").fetchone()[0], 1)
            case.store.queue.expire(case.clock.now)
            self.assertEqual(case.store.db.execute("SELECT COUNT(*) FROM recovery_links").fetchone()[0], 1)
            case.bootstrap(info(case.clock.now, remaining=499999))
            case.capture(reply([game("final")]), series="late-final")
            obligations = [Slot.from_row(row) for row in case.store.db.execute(
                "SELECT id,due,expires,priority,query,depth,durable FROM due_slots WHERE priority=?",
                (INITIAL,),
            )]
            self.assertEqual(len(obligations), 5)
            self.assertTrue(all(slot.due > case.clock.now for slot in obligations))
            self.assertEqual(sum(slot.request.route.startswith("/games/") for slot in obligations), 2)

    def test_failed_metered_attempt_is_not_assumed_charged_or_free(self):
        with scenario(self.root) as case:
            case.bootstrap()
            failed = case.fresh_slot(series="indeterminate")
            case.response = FixtureResponse(503)
            case.dispatcher.send(case.reserve(1, 1), failed)
            self.assertEqual(case.ledger.shared_remaining(BUDGET, case.clock.now), 499999)
            case.capture(reply([game()], remaining="499999"), series="next")
            self.assertIsNone(case.ledger.incident())
            self.assertEqual(case.store.verify(case.ledger), 1)
            case.capture(reply([game()], remaining="499999"), series="impossible-balance")
            self.assertEqual(case.ledger.incident(), "quota-reconciliation")
            self.assertEqual(case.store.verify(case.ledger), 1)

    def test_opening_info_anchors_to_observed_legacy_header_without_dashboard(self):
        with scenario(self.root) as case:
            legacy = {
                "outcome": "accepted", "status": 200, "remaining_header": 499600,
                "remaining_bound": 499599, "reset_utc": next_reset(NOW).isoformat(),
            }
            with case.ledger.db:
                case.ledger.db.execute(
                    "INSERT INTO requests(quota_month,work_package,endpoint,params_json,metered,"
                    "started_at_utc,result_json) VALUES ('2027-01','legacy','/games','{}',1,?,?)",
                    (stamp(NOW - timedelta(minutes=1)), json.dumps(legacy)),
                )
            with self.assertRaisesRegex(Rejected, "fresh verified"):
                case.ledger.fence()
                case.reserve(1, 1)
            case.bootstrap(info(remaining=499600))
            self.assertEqual(case.ledger.shared_remaining(BUDGET, case.clock.now), 499600)
            probe = case.ledger.attempts(case.dispatcher.probe_slot().id)[0][1]
            self.assertEqual(probe["account"]["remaining_calls"], 499600)
            self.assertEqual(probe["reconciliation"], {"minimum_remaining": 499600, "maximum_remaining": 499600})
            case.capture(reply([game()], remaining="499599"))
            self.assertEqual(case.ledger.shared_remaining(BUDGET, case.clock.now), 499599)

    def test_unexplained_opening_info_charge_latches_and_blocks_metered_dispatch(self):
        with scenario(self.root, budget=replace(BUDGET, nonledger_attempts=2)) as case:
            case.ledger.fence()
            slot = case.dispatcher.probe_slot()
            case.dispatcher.add(slot)
            case.response = info(remaining=499997)
            result = case.dispatcher.send(case.reserve(1, 0), slot)
            self.assertEqual(result["incident"], "quota-reconciliation")
            self.assertEqual(case.ledger.incident(), "quota-reconciliation")
            self.assertEqual(result["reconciliation"], {"observed_remaining": 499997,
                                                       "minimum_remaining": 499998, "maximum_remaining": 500000})
            self.assertEqual(case.ledger.db.execute("SELECT COUNT(*) FROM prospective_balances").fetchone()[0], 0)
            with self.assertRaisesRegex(Rejected, "latched incident"):
                case.reserve(1, 1)
            self.assertEqual(case.transport_calls, ["/info"])

    def test_new_month_reconciles_without_a_dashboard_or_previous_month_balance(self):
        february = datetime(2027, 2, 1, 1, tzinfo=UTC)
        with scenario(self.root, budget=replace(BUDGET, month="2027-02", nonledger_attempts=2)) as case:
            with case.ledger.db:
                case.ledger.db.execute(
                    "INSERT INTO requests(quota_month,work_package,endpoint,params_json,metered,started_at_utc) "
                    "VALUES ('2027-01','legacy','/games','{}',1,?)", (stamp(NOW),),
                )
            case.clock.advance((february - case.clock.now).total_seconds())
            case.bootstrap(info(february, remaining=499998))
            self.assertEqual(case.ledger.shared_remaining(case.dispatcher.budget, case.clock.now), 499998)
            self.assertEqual(case.ledger.month_counts("2027-02"), (1, 1))

    def test_failed_info_header_cannot_bootstrap_a_verified_balance(self):
        with scenario(self.root) as case:
            case.ledger.fence()
            slot = case.dispatcher.probe_slot()
            case.dispatcher.add(slot)
            case.response = FixtureResponse(503, remaining="500000")
            case.dispatcher.send(case.reserve(1, 0), slot)
            self.assertEqual(case.ledger.db.execute("SELECT COUNT(*) FROM prospective_balances").fetchone()[0], 0)
            with self.assertRaisesRegex(Rejected, "fresh verified"):
                case.reserve(1, 1)

    def test_no_implicit_ledger_creation_or_migration_for_broker(self):
        root = self.root / "ledger"
        root.mkdir(mode=0o700)
        with self.assertRaises(Rejected), account_session(root, allow_migration=False):
            self.fail("Operational open created a ledger.")
        self.assertEqual(list(root.iterdir()), [])

    def test_credential_and_tls_transport_with_no_network(self):
        file = self.root / "cbbd-api-key"
        file.write_text(DUMMY + "\n")
        file.chmod(0o600)
        self.assertEqual(credential(self.root), DUMMY)
        redirected = FakeHttps(302, b"")
        transport = HttpsTransport(lambda: credential(self.root), factory=redirected.factory, monotonic=lambda: 1)
        self.assertEqual(transport("/info", 9).status, 302)
        self.assertEqual(redirected.calls, ["/info"])
        self.assertTrue(redirected.verified_context)
        with self.assertRaises(TransportRejected):
            transport("https://fixture.invalid/info", 9)
        self.assertEqual(redirected.calls, ["/info"])
        echo = FakeHttps(200, DUMMY.encode("ascii"))
        with self.assertRaisesRegex(TransportRejected, "credential material"):
            HttpsTransport(lambda: DUMMY, factory=echo.factory, monotonic=lambda: 1)("/info", 9)
        file.chmod(0o644)
        with self.assertRaises(TransportRejected):
            credential(self.root)
        self.assertEqual(classify_429(b'{"message":"Monthly call quota exceeded."}'), "monthly-quota")
        self.assertEqual(classify_429(b"Too many concurrent requests for this endpoint."), "concurrency")
        self.assertIsNone(classify_429(b"unclassified"))

    def canary_configuration(self):
        manifest = replace(MANIFEST, schema_version="cbbd-v1", split_depth=0, routes=CANARY_ROUTES,
                           portal_cycle=None, cycle_start=None, cycle_stop=None,
                           portal_fields=(), portal_team_fields=())
        games = [[123, 34, 67], [456, 34, 67]]
        requests = canary_requests(TIP.date(), games)
        document = {
            "manifest": json.loads(json.dumps(manifest.document())),
            "ledger": str(self.root / "ledger"), "state": str(self.root / "state"),
            "approval": str(self.root / "permit"), "planner_uid": 812, "broker_uid": 813, "canary_uid": 814,
            "active_start": stamp(manifest.start), "active_stop": stamp(manifest.stop), "canary_games": games,
            "canary_requests": [json.loads(request.encoded()) for request in requests],
        }
        return document, Configuration.from_document(document)

    def canary_approval(self, config):
        return {"authorization": "synthetic", "mode": "canary", "not_before": stamp(CANARY_NOW),
                "expires": stamp(CANARY_NOW + timedelta(minutes=45)), "configuration_sha256": config.pin,
                "enabled": True, "workspace_bytes": MAX_CANARY_BYTES,
                "budget": asdict(replace(BUDGET, job_limit=18))}

    def exercise_canary(self, failures, expected, *, expire=False, mismatched=False, with_daily=False):
        _, config = self.canary_configuration()
        doc = self.canary_approval(config)
        clock = FakeClock(CANARY_NOW)
        calls = []
        balance = 500000
        tries = {}
        targets = ["/info"] + [request.bind(config.manifest, lambda game_id:
                   SimpleNamespace(status="final", tip=TIP) if game_id else None).target
                   for request in config.requests] + ["/info"]

        def transport(target, deadline):
            nonlocal balance
            self.assertLessEqual(deadline, 45 * 60)
            calls.append(target)
            tries[target] = tries.get(target, 0) + 1
            clock.advance(4)
            if target == "/info":
                return info(remaining=balance)
            if target in failures and tries[target] == 1:
                return FixtureResponse(503)
            balance -= 1
            if target.startswith("/games?"):
                return reply([game("final", game_id) | {
                    "startTimeTbd": False, "homePoints": 71, "awayPoints": 68,
                    "awayTeamId": 99 if mismatched else 67,
                } for game_id in (123, 456)])
            if target.startswith("/plays/game/"):
                game_id = int(target.rsplit("/", 1)[1])
                return reply([
                    play_fixture(game_id, TIP),
                    play_fixture(game_id, TIP, id=2, shotInfo=shot_fixture({"x": None, "y": 4.5})),
                ])
            return reply([])

        def authorization():
            return Authorization.read(doc, config, "canary", clock.now)

        def denied():
            raise Rejected("Fixture owner permit absent.")

        config.ledger.mkdir(mode=0o700)
        with account_session(config.ledger) as ledger, acquisition_store(config.state, config.manifest) as store:
            with self.assertRaisesRegex(Rejected, "permit absent"):
                run_work(ledger, store, config, denied, transport, clock, clock.advance)
            if with_daily:
                # A fresh daily probe exists but cannot replace either canary probe.
                ledger.fence()
                approved = authorization()
                dispatcher = Dispatcher(ledger, store, lambda *_: info(), clock, lambda: approved.permit,
                                        approved.budget)
                daily = dispatcher.probe_slot()
                dispatcher.add(daily)
                dispatcher.send(ledger.reserve(approved.budget, CANARY_NOW, 1, 0, config.manifest.sha256), daily)
            self.assertEqual(calls, [])
        for invocation in range(5):
            with account_session(config.ledger) as ledger, acquisition_store(config.state, config.manifest) as store:
                result = run_work(ledger, store, config, authorization, transport, clock, clock.advance)
                self.assertIsNone(store.db.execute("SELECT tick FROM calendar_cursor").fetchone())
                self.assertTrue(all(slot.priority != MANUAL_CANARY for slot in store.queue.pending(clock.now)))
                if result["status"] != "canary-incomplete":
                    break
            if expire:
                clock.advance(45 * 60)
                with account_session(config.ledger) as ledger, acquisition_store(config.state, config.manifest) as store:
                    with self.assertRaisesRegex(Rejected, "No current owner approval"):
                        run_work(ledger, store, config, authorization, transport, clock, clock.advance)
                self.assertEqual(calls, targets[:2])
                return
            clock.advance(650 if invocation == 0 else 90)
        self.assertEqual(result["status"], expected)
        if mismatched:
            self.assertEqual(calls, targets[:2])
            return
        if expected == "canary-complete":
            expected_calls = [call for target in targets for call in [target] * (1 + (target in failures))]
            self.assertEqual(calls, expected_calls)
            with account_session(config.ledger) as ledger, acquisition_store(config.state, config.manifest) as store:
                self.assertEqual(run_work(ledger, store, config, authorization, transport, clock, clock.advance)
                                 ["status"], "canary-complete")
                self.assertEqual(calls, expected_calls)
                self.assertEqual(store.verify(ledger), 13)
                probes = ledger.db.execute(
                    "SELECT remaining FROM prospective_balances ORDER BY request_id",
                ).fetchall()
                self.assertEqual(probes, [(500000,)] * (1 + int(with_daily)) + [(499987,)])
                self.assertEqual(result["issued_attempts"], len(expected_calls) + int(with_daily))
        else:
            self.assertEqual(calls.count("/info"), 1)
            self.assertEqual(18 - result["issued_attempts"], 10)
            self.assertEqual(calls, [*targets[:2], targets[1], targets[2], targets[2], targets[3], targets[3],
                                     targets[4]])

    def test_canary_resumes_after_tick_deadline_and_reconciles_18_attempts(self):
        _, config = self.canary_configuration()
        schedule = config.requests[0].bind(config.manifest, lambda _: None).target
        self.exercise_canary({schedule, "/teams/roster?season=2027", "/recruiting/teams?year=2027"},
                             "canary-complete")

    def test_canary_does_not_reuse_daily_probe(self):
        self.exercise_canary(set(), "canary-complete", with_daily=True)

    def test_canary_cannot_spend_remaining_nominal_attempts_on_another_retry(self):
        _, config = self.canary_configuration()
        schedule = config.requests[0].bind(config.manifest, lambda _: None).target
        failures = {schedule, "/teams/roster?season=2027", "/ratings/history?date=2027-01-09&season=2027",
                    config.requests[3].bind(config.manifest, lambda _: None).target}
        self.exercise_canary(failures, "budget-paused")

    def test_canary_rejects_resume_after_expiry(self):
        _, config = self.canary_configuration()
        schedule = config.requests[0].bind(config.manifest, lambda _: None).target
        self.exercise_canary({schedule}, "", expire=True)

    def test_canary_rejects_wrong_schedule_teams(self):
        self.exercise_canary(set(), "canary-schedule-mismatch", mismatched=True)

    def test_late_canary_invocation_clips_transport_deadline_to_expiry(self):
        _, config = self.canary_configuration()
        doc = self.canary_approval(config)
        clock = FakeClock(CANARY_NOW)
        clock.advance(45 * 60 - 5)
        calls = []

        def authorization():
            return Authorization.read(doc, config, "canary", clock.now)

        def transport(target, deadline):
            calls.append(target)
            self.assertEqual(deadline, 45 * 60 - 0.25)
            clock.advance(4)
            return info()

        config.ledger.mkdir(mode=0o700)
        with account_session(config.ledger) as ledger, acquisition_store(config.state, config.manifest) as store:
            result = run_work(ledger, store, config, authorization, transport, clock, clock.advance)
            self.assertEqual(result["status"], "canary-stopped")
            self.assertEqual(calls, ["/info"])
            clock.advance(2)
            with self.assertRaises(Rejected):
                run_work(ledger, store, config, authorization, transport, clock, clock.advance)
            self.assertEqual(ledger.latest_id(), 1)

    def test_activation_rejects_changed_canary_sequence_time_or_capacity(self):
        document, config = self.canary_configuration()
        doc = self.canary_approval(config)
        self.assertEqual(Authorization.read(doc, config, "canary", CANARY_NOW).budget.job_limit, 18)
        for changes in ({"expires": stamp(CANARY_NOW + timedelta(minutes=46))},
                        {"workspace_bytes": MAX_CANARY_BYTES + 1},
                        {"budget": doc["budget"] | {"job_limit": 19}}):
            with self.assertRaises(Rejected):
                Authorization.read(doc | changes, config, "canary", CANARY_NOW)
        legs = document["canary_requests"]
        for altered in (legs[:-1], [legs[1], legs[0], *legs[2:]], [*legs, legs[-1]],
                        [*legs[:6], legs[6] | {"game_id": 999}, *legs[7:]],
                        [*legs[:2], legs[2] | {"day": "2027-01-08"}, *legs[3:]]):
            with self.assertRaisesRegex(Rejected, "exact approved"):
                Configuration.from_document(document | {"canary_requests": altered})
        with self.assertRaises(Rejected):
            Authorization.read(doc, config, "shadow", CANARY_NOW)

    def test_kernel_clock_query_and_untrusted_signals(self):
        self.assertIsNone(clock_uncertainty(0, STA_UNSYNC, 0, 10))
        self.assertIsNone(clock_uncertainty(0, 0, 2_100_000, 10))
        self.assertEqual(clock_uncertainty(0, 0, 1000, 400), timedelta(milliseconds=1))
        before, after = host_clock(), host_clock()
        self.assertLessEqual(before.elapsed, after.elapsed)
        self.assertEqual(after.now.utcoffset(), timedelta())


class FakeHttps:
    def __init__(self, status, body):
        self.status = status
        self.body = body
        self.calls = []
        self.sock = SimpleNamespace(settimeout=lambda _: None)
        self.verified_context = False

    def factory(self, host, *, port, context, timeout):
        assert host == "api.collegebasketballdata.com" and port == 443 and timeout > 0
        self.verified_context = context.check_hostname and context.verify_mode == 2
        return self

    def connect(self):
        pass

    def request(self, method, target, headers):
        assert method == "GET" and headers["Authorization"] == f"Bearer {DUMMY}"
        self.calls.append(target)

    def getresponse(self):
        return self

    def getheader(self, name, default=None):
        values = {"Content-Type": "application/json", "Content-Length": str(len(self.body))}
        return values.get(name, default)

    def read1(self, size):
        chunk, self.body = self.body[:size], self.body[size:]
        return chunk

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False
