"""Disposable rehearsal of the 493-only maintenance gate, without host services."""

from contextlib import contextmanager
from hashlib import sha256
import json
import os
import shutil
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

from deploy.historical import recovery_493 as gate
from scripts.prospective.historical_engine import FAILED_QUERY, ORIGINAL_CODE, validation_failure
from scripts.prospective.historical_plan import DIRECTORY, Query
from scripts.prospective.contracts import digest
import test_historical_acquisition as fixture


@contextmanager
def stopped_batch():
    queries = [Query(DIRECTORY, 2017), Query(DIRECTORY, 2020), Query(DIRECTORY, 2023), FAILED_QUERY]
    replies = [fixture.info(), *(fixture.reply(fixture.directory(q.season)) for q in queries[:3]), fixture.reply([])]
    with fixture.HistoricalTest().scenario(queries, replies, max_attempts=2000,
                                            sentinels=[0, 1, 2, 3]) as (batch, clock, _, approval):
        db = batch.ledger.db
        db.execute("INSERT INTO requests VALUES (488,'2026-12','S07.P02','/info','{}',0,'2026-12-15T00:00:00Z','{}')")
        batch.code = ORIGINAL_CODE
        process = batch.process

        def legacy(query, *args):
            if query == FAILED_QUERY:
                return validation_failure(), None, None
            return process(query, *args)

        with patch.object(batch, "process", legacy):
            if batch.run(clock.advance)["status"] != "validation-failed":
                raise AssertionError("Failed to construct synthetic stop")
        batch.code = gate.CODE
        yield batch, digest([approval, ORIGINAL_CODE]), clock


class MaintenanceTest(unittest.TestCase):
    def test_only_latch_changes_and_charge_is_retained(self):
        with stopped_batch() as (batch, head, clock):
            db = batch.ledger.db

            def verify(incident):
                return gate.check_prefix(db, batch, head, incident)

            decision = verify(gate.INCIDENT)
            self.assertEqual(decision["remaining_starts"], 1995)
            self.assertEqual(decision["charge_upper_bound_493"], 1)
            before = list(db.iterdump())
            with self.assertRaises(ValueError):
                gate.resolve(db, verify, decision | {"prefix_sha256": "a"*64})
            self.assertEqual(list(db.iterdump()), before)
            gate.resolve(db, verify, decision)
            after = list(db.iterdump())
            self.assertEqual(len(before), len(after))
            changes = [(x, y) for x, y in zip(before, after) if x != y]
            self.assertEqual(len(changes), 1)
            self.assertIn("prospective_control", changes[0][0])
            self.assertIsNone(batch.ledger.incident())
            budget, _ = fixture.approval_budget(batch.approval(), batch.plan, clock.now)
            self.assertEqual(batch.ledger.shared_remaining(budget, clock.now), 499996)
            self.assertEqual(batch.ledger.provider_balance_range(budget, clock.now, 493), (499996, 499997))
            with self.assertRaises(ValueError):
                gate.resolve(db, verify, decision)

    def test_rechecks_before_commit_and_rolls_back_on_drift(self):
        with stopped_batch() as (batch, head, _):
            db = batch.ledger.db
            decision = gate.check_prefix(db, batch, head, gate.INCIDENT)
            with self.assertRaises(ValueError):
                gate.resolve(db, lambda incident: decision if incident else {}, decision)
            self.assertEqual(batch.ledger.incident(), gate.INCIDENT)
            for statement in ("UPDATE prospective_control SET incident='other'",
                              "UPDATE requests SET metered=0 WHERE id=493",
                              "UPDATE prospective_reservations SET remaining=1",
                              "UPDATE requests SET result_json=NULL WHERE id=488"):
                db.execute(statement)
                with self.assertRaises(ValueError):
                    gate.check_prefix(db, batch, head, gate.INCIDENT)
                db.rollback()

    def test_readonly_review_expiry_and_successor_proof(self):
        from tools import historical_acquisition as h

        with stopped_batch() as (batch, head, clock):
            root = batch.store.root.parent / "host"
            root.mkdir(mode=0o700)
            shutil.copytree(root.parent / "ledger", root / "ledger")
            control = root / "controls"
            archive = control / "approvals"
            archive.mkdir(parents=True)
            old = batch.approval()
            schedule = {"plan_sha256": batch.pin, "nonfinal": {}}
            binding = {"code_sha256": gate.CODE, "plan_sha256": batch.pin, "schedule_sha256": digest(schedule),
                       "previous_approval": head, "helper_sha256": sha256(Path(gate.__file__).read_bytes()).hexdigest()}
            for name, doc in (("last-approval", {"approval_pin": head}), ("schedule", schedule),
                              ("installation-493", binding), (f"approvals/{head}", old)):
                (control / f"{name}.json").write_text(json.dumps(doc))
            os.link(archive / f"{head}.json", archive / f"{head}.started")
            batch.store.root.rename(root / "historical-2017-2025")
            lock = (root / "ledger/pilot.lock").stat()
            installed = batch.plan, batch.scope, batch.pin, gate.CODE, (lock.st_dev, lock.st_ino)
            with patch.multiple(h, CONTROL=control, DATA=root, installed_plan=lambda: installed,
                                read_control=lambda path: json.loads(path.read_bytes()), host_clock=clock), \
                    patch.object(gate.pwd, "getpwnam", return_value=gate.pwd.getpwuid(os.getuid())):
                path = root / "ledger/requests.sqlite3"
                before = path.read_bytes()
                proof = gate.run(h, "review")
                self.assertEqual(path.read_bytes(), before)
                with self.assertRaises(ValueError):
                    gate.run(h, "prepare")
                clock.advance(6*3600)
                self.assertEqual(gate.run(h, "prepare"), proof)
                decision = control / "resolution-493.json"
                decision.write_text(json.dumps(proof))
                os.utime(decision, (clock.now.timestamp(),)*2)
                self.assertEqual(gate.run(h, gate.ACTION), proof)
                with self.assertRaises(FileNotFoundError):
                    gate.run(h, "ready")
                (control / "resolved-493.json").write_text(json.dumps(proof))
                self.assertEqual(gate.run(h, "ready"), proof)
                with self.assertRaises(ValueError):
                    gate.run(h, gate.ACTION)

    def test_pinned_helpers_and_bash_syntax(self):
        root = Path(gate.__file__).parent
        installer = (root / "install-493.sh").read_text()
        for path in (root / "gates-493.sh", Path(gate.__file__)):
            self.assertIn(sha256(path.read_bytes()).hexdigest(), installer)
        for name in ("install-493.sh", "gates-493.sh"):
            subprocess.run(["/bin/bash", "-n", str(root / name)], check=True)
        body = installer.split("<<'ROOT_493'\n")[1].split("\nROOT_493")[0]
        subprocess.run(["/bin/bash", "-n"], input=body, text=True, check=True)
        compile(body.split("<<'PY493'\n")[1].split("\nPY493")[0], "install-493", "exec")
