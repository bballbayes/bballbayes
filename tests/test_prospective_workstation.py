"""Offline coverage for the production prospective gate and review corrections."""

from dataclasses import asdict, replace
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest

from scripts.prospective.clock import STA_UNSYNC, clock_uncertainty, host_clock
from scripts.prospective.configuration import Authorization, Configuration, MAX_CANARY_BYTES
from scripts.prospective.contracts import Rejected, Request, ScopedSchemaViolation, stamp
from scripts.prospective.dispatcher import FixtureResponse, Permit
from scripts.prospective.ledger import account_session
from scripts.prospective.queue import INITIAL, Slot
from scripts.prospective.runtime import run_work
from scripts.prospective.store import Transition, acquisition_store
from scripts.prospective.transport import HttpsTransport, TransportRejected, classify_429, credential
from test_prospective_acquisition import BUDGET, MANIFEST, NOW, QUERY, TIP, FakeClock, game, info, reply, scenario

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
            self.assertEqual(case.ledger.incident(), "response-contract")
            self.assertEqual(case.store.verify(case.ledger), 1)

    def test_failed_info_header_cannot_bootstrap_a_verified_balance(self):
        with scenario(self.root) as case:
            case.ledger.fence()
            slot = case.dispatcher.probe_slot()
            case.dispatcher.add(slot)
            case.response = FixtureResponse(503, remaining="500000")
            case.dispatcher.send(case.reserve(1, 0), slot)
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

    def test_owner_activation_and_finite_restarting_canary_with_no_timer(self):
        strict = replace(MANIFEST, schema_version="cbbd-v1", split_depth=0)
        config = Configuration("a"*64, strict, self.root / "ledger", self.root / "state",
                               self.root / "permit", 812, 813, 814, strict.start, strict.stop, (QUERY,))
        clock = FakeClock()
        approved = Authorization("synthetic", "canary", NOW, Permit(strict.sha256, NOW + timedelta(minutes=20),
                                                                     True, MAX_CANARY_BYTES), BUDGET)
        calls = []
        def transport(target, _deadline):
            calls.append(target)
            clock.advance(4)
            if target == "/info":
                return info(remaining=499999 if len(calls) > 1 else 500000)
            return reply([game() | {"startTimeTbd": False, "homePoints": None, "awayPoints": None}])
        def denied():
            raise Rejected("Fixture owner permit absent.")

        config.ledger.mkdir(mode=0o700)
        with account_session(config.ledger) as ledger, acquisition_store(config.state, strict) as store:
            with self.assertRaisesRegex(Rejected, "permit absent"):
                run_work(ledger, store, config, denied, transport, clock, clock.advance)
            self.assertEqual(calls, [])
            result = run_work(ledger, store, config, lambda: approved, transport, clock, clock.advance)
            self.assertEqual(result["status"], "canary-complete")
            self.assertEqual(result["issued_attempts"], 3)
        with account_session(config.ledger) as ledger, acquisition_store(config.state, strict) as store:
            result = run_work(ledger, store, config, lambda: approved, transport, clock, clock.advance)
            self.assertEqual(result["status"], "canary-complete")
            self.assertEqual(len(calls), 3)
            self.assertEqual(store.verify(ledger), 1)

    def test_activation_rejects_canary_plan_with_expanded_time_or_capacity(self):
        strict = replace(MANIFEST, schema_version="cbbd-v1", split_depth=0)
        config = Configuration("a"*64, strict, self.root / "ledger", self.root / "state",
                               self.root / "permit", 812, 813, 814, strict.start, strict.stop, (QUERY,))
        doc = {"authorization": "synthetic", "mode": "canary", "not_before": stamp(NOW),
               "expires": stamp(NOW + timedelta(minutes=45)), "configuration_sha256": config.pin,
               "enabled": True, "workspace_bytes": MAX_CANARY_BYTES, "budget": asdict(replace(BUDGET, job_limit=18))}
        self.assertEqual(Authorization.read(doc, config, "canary", NOW).budget.job_limit, 18)
        with self.assertRaises(Rejected):
            Authorization.read(doc | {"expires": stamp(NOW + timedelta(minutes=46))}, config, "canary", NOW)
        with self.assertRaises(Rejected):
            Authorization.read(doc | {"workspace_bytes": MAX_CANARY_BYTES + 1}, config, "canary", NOW)
        wide = replace(config, requests=(replace(QUERY, stop=QUERY.stop + timedelta(days=1)),))
        with self.assertRaises(Rejected):
            Authorization.read(doc, wide, "canary", NOW)
        with self.assertRaises(Rejected):
            Authorization.read(doc, config, "shadow", NOW)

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
