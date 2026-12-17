"""Synthetic coverage for canary recovery and incident maintenance."""

from dataclasses import asdict, replace
from datetime import timedelta
from hashlib import sha256
import json
import os
import runpy
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts.prospective.configuration import (
    Authorization, CANARY_ROUTES, Configuration, MAX_CANARY_BYTES, canary_requests, code_sha256,
)
from scripts.prospective.contracts import Rejected, stamp
from scripts.prospective.dispatcher import FixtureResponse
from scripts.prospective.ledger import account_session
from scripts.prospective.recovery import RecoveryPlan, resolve
from scripts.prospective.runtime import run_work
from scripts.prospective.schemas import CHECKS
from scripts.prospective.store import acquisition_store
from test_prospective_acquisition import BUDGET, MANIFEST, NOW, TIP, FakeClock, game, info, reply
from test_prospective_schemas import play_fixture, shot_fixture


ROOT = Path(__file__).resolve().parents[1]


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.clock = FakeClock(NOW + timedelta(days=1))
        self.remaining = 500000
        self.calls = []
        self.failures = {}
        manifest = replace(MANIFEST, schema_version="cbbd-v1", split_depth=0, routes=CANARY_ROUTES,
                           portal_cycle=None, cycle_start=None, cycle_stop=None,
                           portal_fields=(), portal_team_fields=())
        games = [[123, 34, 67], [456, 34, 67]]
        self.document = {
            "manifest": json.loads(json.dumps(manifest.document())), "ledger": str(self.root / "ledger"),
            "state": str(self.root / "state"), "approval": str(self.root / "approval.json"),
            "planner_uid": 812, "broker_uid": 813, "canary_uid": 814, "canary_games": games,
            "active_start": stamp(manifest.start), "active_stop": stamp(manifest.stop),
            "canary_requests": [json.loads(request.encoded()) for request in canary_requests(TIP.date(), games)],
        }
        self.old = Configuration.from_document(self.document)
        self.old.ledger.mkdir(mode=0o700)
        self.original_begin = self.clock.now
        self.original_expires = self.original_begin + timedelta(minutes=45)
        self.old_approval = self.approval(self.old, "original", self.original_begin, self.original_expires)

    def approval(self, config, identity, begin, expires, plan=None):
        doc = {
            "authorization": identity, "mode": "recovery" if plan else "canary",
            "not_before": stamp(begin), "expires": stamp(expires), "configuration_sha256": config.pin,
            "enabled": True, "workspace_bytes": MAX_CANARY_BYTES, "budget": asdict(replace(BUDGET, job_limit=18)),
        }
        if plan is not None:
            doc["recovery_sha256"] = plan.pin
        return doc

    def transport(self, target, _deadline):
        self.calls.append(target)
        self.clock.advance(4)
        if target == "/info":
            return info(self.clock.now, self.remaining)
        if self.failures.get(target, 0):
            self.failures[target] -= 1
            return FixtureResponse(503)
        self.remaining -= 1
        if target.startswith("/games?"):
            rows = [game("final", i) | {"startTimeTbd": False, "homePoints": 71, "awayPoints": 68}
                    for i in (123, 456)]
        elif target.startswith("/plays/game/"):
            game_id = int(target.rsplit("/", 1)[-1])
            rows = [play_fixture(game_id, TIP),
                    play_fixture(game_id, TIP, id=2, shotInfo=shot_fixture({"x": None, "y": 4.5}))]
        else:
            rows = []
        return reply(rows, remaining=str(self.remaining))

    def run_broker(self, config, doc, *, plan=None):
        with account_session(config.ledger, allow_migration=False) as ledger:
            with acquisition_store(config.state, config.manifest) as store:
                return run_work(ledger, store, config,
                                lambda: Authorization.read(doc, config, doc["mode"], self.clock.now),
                                self.transport, self.clock, self.clock.advance, recovery=plan)

    def incident_fixture(self, successor_code="c" * 64):
        with account_session(self.old.ledger):
            pass
        player_boxes = self.old.requests[4].bind(self.old.manifest, lambda _: None).target
        self.failures[player_boxes] = 1
        initial = self.run_broker(self.old, self.old_approval)
        self.assertEqual((initial["status"], initial["issued_attempts"]), ("canary-incomplete", 6))
        self.clock.advance(75)
        with patch.dict(CHECKS, {"/plays/game": lambda _: False}):
            failed = self.run_broker(self.old, self.old_approval)
        self.assertEqual((failed["status"], failed["issued_attempts"]), ("canary-incomplete", 8))
        with account_session(self.old.ledger, allow_migration=False) as ledger:
            self.original_history = ledger.db.execute("SELECT * FROM requests ORDER BY id").fetchall()
            with acquisition_store(self.old.state, self.old.manifest) as store:
                self.original_captures = store.db.execute("SELECT * FROM captures ORDER BY attempt").fetchall()
                self.quarantine = store.db.execute("SELECT * FROM quarantine").fetchone()
                self.assertEqual(len(self.original_captures), 5)
                self.assertEqual(ledger.incident(), "response-contract")
        self.clock.advance((self.original_expires - self.clock.now).total_seconds() + 1)
        self.config = Configuration.from_document(
            self.document | {"manifest": self.document["manifest"] | {"code_sha256": successor_code}})
        self.plan_doc = {
            "configuration_sha256": self.config.pin, "predecessor": self.old.manifest.sha256,
            "original_configuration_sha256": self.old.pin, "original_authorization": "original",
            "original_begin": stamp(self.original_begin), "original_expires": stamp(self.original_expires),
            "validated_at": stamp(self.clock.now), "attempts": list(range(1, 9)),
            "receipt_sha256": [sha256(r[-1].encode()).hexdigest() for r in
                               (*self.original_captures, self.quarantine)],
            "authorization": "continuation", "not_before": stamp(self.clock.now),
            "expires": stamp(self.clock.now + timedelta(minutes=45)),
        }
        self.plan = RecoveryPlan.read(self.plan_doc)
        self.permit = self.approval(self.config, self.plan.authorization, self.plan.begin, self.plan.expires, self.plan)

    def maintenance(self, plan=None):
        with account_session(self.old.ledger, allow_migration=False) as ledger:
            resolve(ledger, self.config, plan or self.plan, "resolution", self.clock.now)

    def run_confined_entrypoint(self, action):
        (self.root / "outside").write_text("synthetic protected sentinel")
        (self.root / "credential-mount").mkdir(exist_ok=True)
        bundle = self.root / "fixture.json"
        successor = self.document | {"manifest": self.document["manifest"] |
                                     {"code_sha256": self.config.manifest.code_sha256}}
        bundle.write_text(json.dumps({
            "original": self.document, "successor": successor, "original_approval": self.old_approval,
            "plan": self.plan_doc, "permit": self.permit, "now": stamp(self.clock.now),
        }))
        process = subprocess.run(
            [sys.executable, "-IB", "-c", CONFINED_RECOVERY_PROBE, str(ROOT), str(bundle), action],
            env={"PATH": os.defpath}, capture_output=True, text=True, check=False, timeout=30,
        )
        self.assertEqual(process.returncode, 0, process.stderr + process.stdout)

    def test_candidate_loads_schema_in_clean_landlocked_process(self):
        self.incident_fixture(code_sha256(ROOT))
        databases = (self.old.ledger / "requests.sqlite3", self.old.state / "observations.sqlite3")
        before = [file.read_bytes() for file in databases]
        self.run_confined_entrypoint("candidate")
        self.assertEqual([file.read_bytes() for file in databases], before)

    def test_production_resolution_and_recovery_load_schema_under_landlock(self):
        self.incident_fixture(code_sha256(ROOT))
        self.run_confined_entrypoint("resolve")
        with account_session(self.old.ledger, allow_migration=False) as ledger:
            self.assertIsNone(ledger.incident())
            self.assertEqual(ledger.db.execute("SELECT * FROM requests ORDER BY id").fetchall(),
                             self.original_history)
        self.assertEqual(self.run_broker(self.config, self.permit, plan=self.plan)["status"], "canary-complete")
        self.run_confined_entrypoint("recovery")
        with account_session(self.old.ledger, allow_migration=False) as ledger:
            self.assertEqual(ledger.month_counts(self.plan.begin.strftime("%Y-%m"))[1], 17)

    def renewal_approval(self, identity="renewed"):
        now = self.clock.now
        return self.approval(self.config, identity, now, now + timedelta(minutes=45), self.plan) | {
            "execution_code_sha256": code_sha256(ROOT),
        }

    def test_expired_resolved_plan_runs_nine_requests_without_rebinding(self):
        self.incident_fixture()
        self.maintenance()
        self.clock.advance(3600)
        self.permit = self.renewal_approval()
        helper = runpy.run_path(str(ROOT / "docs/operations/prepare_recovery_activation.py"))
        begin, expires, identity = helper["execution_window"](
            self.config, self.plan, self.clock(), self.permit["execution_code_sha256"], stage=True)
        self.assertEqual((begin, expires), (self.clock.now, self.clock.now + timedelta(minutes=45)))
        self.assertNotEqual(identity, self.plan.authorization)
        budget = helper["inspect_evidence"](self.config, self.plan, self.old_approval["budget"], begin, expires)
        self.assertEqual(budget, self.permit["budget"])
        with account_session(self.old.ledger, allow_migration=False) as ledger:
            resolutions = ledger.db.execute("SELECT * FROM prospective_recovery_resolutions").fetchall()
        self.assertEqual(self.run_broker(self.config, self.permit, plan=self.plan)["status"], "canary-complete")
        self.assertEqual(len(self.calls), 17)
        self.assertEqual(self.calls[8:].count("/info"), 2)
        self.run_confined_entrypoint("recovery")
        with account_session(self.old.ledger, allow_migration=False) as ledger:
            self.assertEqual(ledger.db.execute("SELECT * FROM prospective_recovery_resolutions").fetchall(), resolutions)
            self.assertEqual(ledger.db.execute("SELECT * FROM requests WHERE id<=8 ORDER BY id").fetchall(),
                             self.original_history)
            with acquisition_store(self.config.state, self.config.manifest) as store:
                self.assertEqual(store.db.execute("SELECT * FROM quarantine").fetchone(), self.quarantine)
                self.assertEqual(store.db.execute("SELECT manifest FROM partition_binding").fetchone(),
                                 (self.config.manifest.sha256,))
                self.assertEqual(store.receipt(10)["execution_code_sha256"], self.permit["execution_code_sha256"])
        later = self.renewal_approval("another-window")
        with self.assertRaisesRegex(Rejected, "already issued"):
            self.run_broker(self.config, later, plan=self.plan)
        self.assertEqual(len(self.calls), 17)

    def test_renewal_requires_expiry_and_preserves_the_retry_ceiling(self):
        self.incident_fixture()
        self.maintenance()
        with self.assertRaisesRegex(Rejected, "must follow expiry"):
            self.run_broker(self.config, self.renewal_approval(), plan=self.plan)
        with self.assertRaisesRegex(Rejected, "original quota month"):
            self.plan.check_renewal_window(self.config, self.plan.begin + timedelta(days=31),
                                          self.plan.expires + timedelta(days=31))
        self.clock.advance(3600)
        approval = self.renewal_approval()
        self.failures["/plays/game/456"] = 1
        self.assertEqual(self.run_broker(self.config, approval, plan=self.plan)["status"], "canary-incomplete")
        self.clock.advance(75)
        completed = self.run_broker(self.config, approval, plan=self.plan)
        self.assertEqual((completed["status"], completed["issued_attempts"]), ("canary-complete", 18))

    def test_resolution_and_restart_preserve_evidence_and_use_fresh_probes(self):
        self.incident_fixture()
        self.maintenance()
        self.failures["/plays/game/456"] = 1
        waiting = self.run_broker(self.config, self.permit, plan=self.plan)
        self.assertEqual(waiting["status"], "canary-incomplete")
        self.assertEqual(self.calls[8:], ["/info", "/plays/game/456"])
        self.clock.advance(75)
        completed = self.run_broker(self.config, self.permit, plan=self.plan)
        self.assertEqual((completed["status"], completed["issued_attempts"]), ("canary-complete", 18))
        self.assertEqual((completed["reused_capture_legs"], completed["offline_revalidated_legs"]), (5, 1))
        self.assertEqual(len(self.calls[8:]), 10)
        self.assertEqual(self.calls[8:].count("/info"), 2)
        self.assertNotIn("/plays/game/123", self.calls[8:])
        self.assertEqual(self.calls[8:][-1], "/info")
        self.assertEqual(self.calls.count("/info"), 3)
        with account_session(self.old.ledger, allow_migration=False) as ledger:
            self.assertEqual(ledger.db.execute("SELECT * FROM requests WHERE id<=8 ORDER BY id").fetchall(),
                             self.original_history)
            self.assertEqual(ledger.db.execute("SELECT fenced,incident FROM prospective_control").fetchone(),
                             (1, None))
            self.assertEqual(ledger.db.execute("SELECT COUNT(*) FROM prospective_recovery_resolutions").fetchone(), (1,))
            with self.assertRaisesRegex(sqlite3.IntegrityError, "immutable"):
                ledger.db.execute("DELETE FROM prospective_recovery_resolutions")
            ledger.db.rollback()
            with acquisition_store(self.config.state, self.config.manifest) as store:
                self.assertEqual(store.db.execute("SELECT * FROM quarantine").fetchone(), self.quarantine)
                self.assertEqual(store.db.execute("SELECT * FROM captures WHERE attempt<=8 ORDER BY attempt").fetchall(),
                                 self.original_captures)
                self.assertEqual(store.verify(ledger), 12)
        self.assertEqual(self.run_broker(self.config, self.permit, plan=self.plan)["status"], "canary-complete")
        self.assertEqual(len(self.calls), 18)

    def test_nominal_recovery_uses_nine_requests_and_original_expiry_is_rejected(self):
        self.incident_fixture()
        with self.assertRaisesRegex(Rejected, "No current owner approval"):
            Authorization.read(self.old_approval, self.old, "canary", self.clock.now)
        self.maintenance()
        status = self.run_broker(self.config, self.permit, plan=self.plan)
        self.assertEqual((status["status"], status["issued_attempts"]), ("canary-complete", 17))
        self.assertEqual(len(self.calls[8:]), 9)

    def test_tampered_receipt_pin_and_raw_capture_fail_closed(self):
        self.incident_fixture()
        hashes = self.plan_doc["receipt_sha256"].copy()
        hashes[-1] = "1" * 64
        with self.assertRaisesRegex(Rejected, "receipt.*recovery pin"):
            self.maintenance(RecoveryPlan.read(self.plan_doc | {"receipt_sha256": hashes}))
        self.maintenance()
        raw = self.config.state / self.original_captures[0][1] / self.original_captures[0][2]
        raw.chmod(0o600)
        raw.write_bytes(b"[]")
        with self.assertRaises(Rejected):
            self.run_broker(self.config, self.permit, plan=self.plan)
        self.assertEqual(len(self.calls), 8)

    def test_interrupted_maintenance_retains_latch_and_resumes_same_succession(self):
        self.incident_fixture()
        with account_session(self.old.ledger, allow_migration=False) as ledger, ledger.db:
            ledger.db.execute("CREATE TRIGGER stop_resolution BEFORE UPDATE ON prospective_control "
                              "WHEN NEW.incident IS NULL BEGIN SELECT RAISE(ABORT,'fixture interruption'); END")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "fixture interruption"):
            self.maintenance()
        with account_session(self.old.ledger, allow_migration=False) as ledger, ledger.db:
            self.assertEqual(ledger.incident(), "response-contract")
            ledger.db.execute("DROP TRIGGER stop_resolution")
            with acquisition_store(self.config.state, self.config.manifest) as store:
                self.assertEqual(store.db.execute("SELECT manifest FROM partition_binding").fetchone(),
                                 (self.config.manifest.sha256,))
        with self.assertRaisesRegex(Rejected, "recorded incident resolution"):
            self.run_broker(self.config, self.permit, plan=self.plan)
        self.assertEqual(len(self.calls), 8)
        self.maintenance()
        self.assertEqual(len(self.calls), 8)

    def test_second_retry_would_consume_required_capacity(self):
        self.incident_fixture()
        self.maintenance()
        self.failures["/plays/game/456"] = 2
        for _ in range(2):
            self.assertEqual(self.run_broker(self.config, self.permit, plan=self.plan)["status"], "canary-incomplete")
            self.clock.advance(315)
        before = self.calls.copy()
        self.assertEqual(self.run_broker(self.config, self.permit, plan=self.plan)["status"], "budget-paused")
        self.assertEqual(self.calls, before)
        self.assertLessEqual(len(self.calls), 18)


CONFINED_RECOVERY_PROBE = """
import json
import os
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace

repository, bundle_path, action = sys.argv[1:]
repository = Path(repository)
bundle_path = Path(bundle_path)
fixture = bundle_path.parent
bundle = json.loads(bundle_path.read_bytes())
sys.path.insert(0, str(repository))


def deny_network(event, _args):
    if event in {"socket.connect", "socket.getaddrinfo"}:
        raise AssertionError("network access from an offline recovery test")


sys.addaudithook(deny_network)
assert "scripts.prospective.schemas" not in sys.modules

from scripts.prospective.clock import ClockReading
from scripts.prospective.configuration import Configuration
from scripts.prospective.contracts import Rejected, parse_stamp
from scripts.prospective.isolation import close_inherited, seal_socket_creation
from scripts.prospective.recovery import RecoveryPlan
from scripts.s05r_preflight import serial_pilot

assert "scripts.prospective.schemas" not in sys.modules
old = Configuration.from_document(bundle["original"])
config = Configuration.from_document(bundle["successor"])
plan = RecoveryPlan.read(bundle["plan"])
now = parse_stamp(bundle["now"])
outside = fixture / "outside"
assert outside.read_text() == "synthetic protected sentinel"


def require_confined(operation):
    def checked(*args, **kwargs):
        try:
            outside.read_bytes()
        except PermissionError:
            pass
        else:
            raise AssertionError("Landlock did not deny outside read")
        return operation(*args, **kwargs)
    return checked


def unexpected_send(*args, **kwargs):
    raise AssertionError("a completed recovery attempted transport")


if action == "candidate":
    helper = repository / "docs/operations/prepare_recovery_candidate.py"
    sys.argv = [str(helper), str(repository), str(fixture), str(bundle_path), "unused", "1"]
    candidate = runpy.run_path(str(helper))
    verify = candidate["verify_candidate"]
    namespace = verify.__globals__
    namespace["verify_candidate"] = require_confined(verify)
    namespace["host_clock"] = lambda: ClockReading(now, 0, now - now)

    # The fixture files already belong to the current test user. This probe uses
    # that identity and the exact read-only confinement from the candidate helper.
    from unittest.mock import patch
    role = SimpleNamespace(pw_uid=os.getuid(), pw_gid=os.getgid())
    seal_socket_creation()
    with serial_pilot(config.ledger), patch.object(os, "setgroups"), patch.object(os, "setgid"), patch.object(os, "setuid"):
        result = candidate["as_dispatcher"](role, old, config, bundle["original_approval"], ())
    assert result["validation"] == "fresh"
    assert RecoveryPlan.read(result["plan"]).receipt_hashes == plan.receipt_hashes
else:
    from tools import prospective_worker as worker

    configuration_path = fixture / "configuration.json"
    plan_path = fixture / "recovery.json"
    resolution_path = fixture / "resolution.json"
    worker.RECOVERY = plan_path
    worker.SOCKET = fixture / "absent.sock"
    worker.HOST_FILES = ()
    worker.os = SimpleNamespace(
        getuid=lambda: config.broker_uid, geteuid=lambda: config.broker_uid,
        path=os.path, environ={"CREDENTIALS_DIRECTORY": str(fixture / "credential-mount")},
    )
    worker.host_clock = lambda: ClockReading(now, 0, now - now)
    controls = {
        configuration_path: bundle["successor"],
        plan_path: bundle["plan"],
        resolution_path: {"configuration_sha256": config.pin, "recovery_sha256": plan.pin,
                          "approved_at": bundle["now"], "authorization": "offline-fixture-resolution"},
    }
    worker.read_control = lambda path: controls[path] if path in controls else json.loads(path.read_bytes())
    if action == "resolve":
        worker.resolve = require_confined(worker.resolve)
        worker.resolve_recovery(configuration_path, plan_path, resolution_path)
    elif action == "recovery":
        config.approval.write_text(json.dumps(bundle["permit"]))
        configuration_path.write_text(json.dumps(bundle["successor"]))
        worker.close_inherited = lambda _stream: close_inherited()
        def authenticate_canary(_stream, uid):
            if uid != config.canary_uid:
                raise Rejected("unexpected synthetic peer")

        worker.authenticate_peer = authenticate_canary
        worker.read_byte = lambda _stream, _timeout: b"R"
        worker.HttpsTransport = lambda _read_key: unexpected_send
        worker.run_work = require_confined(worker.run_work)
        frames = []
        worker.broker(SimpleNamespace(sendall=frames.append), configuration_path)
        assert frames == [b"K"]
    else:
        raise AssertionError("unknown recovery test action")
"""


if __name__ == "__main__":
    unittest.main()
