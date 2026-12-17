"""Offline historical dispatch using a disposable operational ledger."""

from contextlib import contextmanager
from dataclasses import asdict, replace
from datetime import timedelta
from hashlib import sha256
from importlib.util import find_spec
import json
import os
import textwrap
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts.prospective.contracts import Rejected, digest, stamp
from scripts.prospective.dispatcher import FixtureResponse
from scripts.prospective.historical_engine import Batch, HistoricalStore, approval_budget
from scripts.prospective.historical_plan import (
    CURRENT_FLOOR, DIRECTORY, FIRST_BATCH, PARTITION, WORKSPACE_BYTES, Query, day_window, inventory, validate_response,
)
from scripts.prospective.historical_warehouse import prospective_records, publish, records
from scripts.prospective.ledger import Ledger, account_session
from scripts.prospective.transport import ResponseTooLarge
from scripts.prospective.store import acquisition_store
from test_prospective_acquisition import MANIFEST, NOW, FakeClock, Scenario, game, info, reply


def directory(season):
    return {"season": season, "seasonLabel": str(season), "conferences": [], "teams": [{
        "id": 1, "school": "Synthetic College", "sourceId": None, "mascot": None,
        "abbreviation": None, "displayName": None, "shortDisplayName": None, "conferenceId": 0,
    }]}


def scope():
    return {"season_range": [2017, 2025], "season_inventory": {
        str(season): {"provider_proxy_final_dates": {"12": f"{season}-01-02"},
                      "missing_team_box_sides": [], "empty_player_box_sides": [],
                      "missing_player_box_sides": [], "missing_or_empty_roster_program_ids": []}
        for season in range(2017, 2026)
    }}


class HistoricalTest(unittest.TestCase):
    @contextmanager
    def scenario(self, queries, responses, *, max_attempts=30):
        data = scope()
        plan = {"batch": FIRST_BATCH, "partition": PARTITION, "scope_sha256": digest(data),
                "contract_sha256": "b"*64, "queries": [asdict(query) for query in queries], "sentinels": [0]}
        clock, targets = FakeClock(), []
        approval = {"plan_sha256": digest(plan), "not_before": stamp(NOW - timedelta(minutes=2)),
                    "expires": stamp(NOW + timedelta(days=4)), "enabled": True, "additional_cost_usd": 0,
                    "max_attempts": max_attempts, "workspace_bytes": WORKSPACE_BYTES,
                    "current_season_reserve": CURRENT_FLOOR,
                    "budget": {"nonledger_attempts": 0, "outside_project": 0, "outside_metered": 0}}
        queued = iter(responses)

        def transport(target, deadline):
            targets.append(target)
            self.assertGreater(deadline, clock.elapsed)
            response = next(queued)
            if isinstance(response, Exception):
                raise response
            return response

        with tempfile.TemporaryDirectory() as root, account_session(Path(root) / "ledger") as ledger:
            ledger.fence()
            raw = HistoricalStore(Path(root) / "raw")
            batch = Batch(Ledger(ledger.db, historical_batch=digest(plan)), raw, plan, data,
                          lambda: approval, clock, transport)
            yield batch, clock, targets, approval

    def test_frozen_scope_parameters_and_directory_shape(self):
        data = scope()
        data["season_inventory"]["2017"]["missing_team_box_sides"] = [[12, 1]]
        plan = inventory(data, "b"*64)
        self.assertEqual(plan["queries"][0]["route"], "/games/teams")
        self.assertTrue(all(2017 <= row["season"] <= 2025 for row in plan["queries"]))
        with self.assertRaises(Rejected):
            Query(DIRECTORY, 2026)
        for invalid in (directory(2026), directory(2017) | {"teams": [{"id": 1}]}):
            with self.assertRaises(Rejected):
                validate_response(Query(DIRECTORY, 2017), invalid, data)
        query = day_window("/games/teams", 2017, "2017-01-02")
        left, right = query.split()
        self.assertEqual(left.stop, right.start)
        self.assertIn("11%3A59%3A59.999", left.target)
        with self.assertRaises(Rejected):
            validate_response(query, [{"season": 2017, "gameId": 13, "teamId": 1,
                                       "startDate": "2017-01-02T13:00:00Z"}], data)

    def test_sentinel_retry_and_checkpoint_resume(self):
        queries = [Query(DIRECTORY, year) for year in (2017, 2018)]
        responses = [info(), FixtureResponse(503), reply(directory(2017), remaining="499999"),
                     reply(directory(2018), remaining="499998"), info(remaining=499998)]
        with self.scenario(queries, responses) as (batch, clock, targets, _):
            self.assertEqual(batch.run(clock.advance, seconds=10)["status"], "tranche-paused")
            result = batch.run(clock.advance)
            self.assertEqual(result["status"], "complete")
            self.assertEqual(result["captured_rows"], {DIRECTORY: 2})
            self.assertEqual(targets, ["/info", queries[0].target, queries[0].target, queries[1].target, "/info"])
            self.assertEqual(batch.ledger.month_counts("2027-01"), (5, 5))
            self.assertEqual(Ledger(batch.ledger.db).month_counts("2027-01"), (5, 0))
            clock.advance(2 * 86400)
            self.assertEqual(batch.run(clock.advance)["attempts"], 5)
            self.assertEqual(len(list(records(batch))), 2)
            receipt = next(batch.leaf_receipts(queries[0]))
            path = batch.store.receipt_path(receipt["attempt"])
            path.chmod(0o600)
            path.write_text(path.read_text().replace("observed_at", "altered"))
            with self.assertRaises(Rejected):
                batch.progress()

    def test_restart_reconciles_durable_receipt_before_next_send(self):
        query = Query(DIRECTORY, 2017)
        responses = [info(), reply(directory(2017), remaining="499999"), info(remaining=499999)]
        with self.scenario([query], responses) as (batch, clock, targets, _):
            finish = batch.ledger.finish

            def crash_on_capture(attempt, result, balance):
                if result["outcome"] == "captured":
                    raise OSError("synthetic crash after receipt")
                finish(attempt, result, balance)

            with patch.object(batch.ledger, "finish", crash_on_capture), self.assertRaises(OSError):
                batch.run(clock.advance)
            self.assertEqual(len(batch.ledger.unresolved()), 1)
            self.assertEqual(batch.run(clock.advance)["status"], "complete")
            self.assertEqual(targets, ["/info", query.target, "/info"])
            self.assertEqual(batch.ledger.unresolved(), [])

    def test_empty_sentinel_stops_bulk_and_budget_is_cumulative(self):
        queries = [Query(DIRECTORY, year) for year in (2017, 2018)]
        with self.scenario(queries, [info(), reply(directory(2017) | {"teams": []})]) as (batch, clock, targets, _):
            self.assertEqual(batch.run(clock.advance)["status"], "sentinel-empty")
            self.assertEqual(len(targets), 2)
        with self.scenario(queries, [info(), reply(directory(2017))], max_attempts=2) as (batch, clock, targets, _):
            self.assertEqual(batch.run(clock.advance)["status"], "budget-paused")
            self.assertEqual(batch.run(clock.advance)["attempts"], 2)
            self.assertEqual(len(targets), 2)

    def test_tranche_cannot_change_approval(self):
        query = Query(DIRECTORY, 2017)
        with self.scenario([query], [info()]) as (batch, clock, targets, approval):
            self.assertEqual(batch.run(clock.advance, seconds=2)["status"], "tranche-paused")
            approval["max_attempts"] += 1
            with self.assertRaisesRegex(Rejected, "original bounded historical approval"):
                batch.run(clock.advance)
            self.assertEqual(targets, ["/info"])

    def test_split_and_content_deduplication(self):
        query = day_window("/games/teams", 2017, "2017-01-02")
        responses = [info(), ResponseTooLarge(), reply([]), reply([])]
        with self.scenario([query], responses) as (batch, clock, targets, _):
            self.assertEqual(batch.run(clock.advance)["status"], "sentinel-empty")
            self.assertEqual(targets, ["/info", query.target, *(part.target for part in query.split())])
            self.assertEqual(len(list((batch.store.root / "objects").iterdir())), 1)

    def test_quota_anomaly_and_reserved_capacity(self):
        query = Query(DIRECTORY, 2017)
        with self.scenario([query], [info(remaining=499999)]) as (batch, clock, targets, _):
            self.assertEqual(batch.run(clock.advance)["status"], "quota-mismatch")
            self.assertEqual(batch.ledger.incident(), "historical-quota")
            self.assertEqual(targets, ["/info"])
        with self.scenario([query], [info()]) as (batch, clock, targets, control):
            control["current_season_reserve"] = CURRENT_FLOOR - 1
            with self.assertRaises(Rejected):
                batch.run(clock.advance)
            control["current_season_reserve"] = CURRENT_FLOOR
            budget, _ = approval_budget(control, batch.plan, clock.now)
            self.assertEqual((budget.outside_project, budget.outside_metered), (CURRENT_FLOOR, CURRENT_FLOOR))
            self.assertEqual(targets, [])

    def test_fence_and_scope_failure_prevent_further_sends(self):
        query = Query(DIRECTORY, 2017)
        with self.scenario([query], []) as (batch, clock, targets, _):
            batch.ledger.unfence()
            with self.assertRaises(Rejected):
                batch.run(clock.advance)
            self.assertEqual(targets, [])
        with self.scenario([query], []) as (batch, clock, targets, _):
            batch.ledger.db.execute("DROP TRIGGER fence_legacy_during_prospective")
            with self.assertRaisesRegex(Rejected, "Original legacy dispatcher trigger"):
                batch.run(clock.advance)
            self.assertEqual(targets, [])
        with self.scenario([query], [info(), reply(directory(2026))]) as (batch, clock, targets, _):
            self.assertEqual(batch.run(clock.advance)["status"], "validation-failed")
            self.assertEqual(len(targets), 2)
            self.assertEqual(list((batch.store.root / "objects").iterdir()), [])

    def test_current_warehouse_uses_verified_observation_availability(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = replace(MANIFEST, schema_version="cbbd-v1")
            with account_session(root / "ledger") as ledger, acquisition_store(root / "2027", manifest) as store:
                case = Scenario(root, ledger, store)
                case.permit = replace(case.permit, manifest=manifest.sha256)
                with patch.object(case, "reserve", side_effect=lambda attempts, metered: ledger.reserve(
                        case.dispatcher.budget, case.clock.now, attempts, metered, manifest.sha256)):
                    case.bootstrap()
                    case.capture(reply([game() | {"startTimeTbd": False, "homePoints": None, "awayPoints": None}]))
                [(year, route, receipt, observed, available, rows)] = prospective_records(store, ledger)
                self.assertEqual((year, route, len(rows)), (2027, "/games", 1))
                self.assertEqual(available, receipt["available_by"])
                self.assertEqual(observed, receipt["received"])

    def test_clean_process_status_entry_point_is_read_only(self):
        repo = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            raw = HistoricalStore(root / "raw")
            data = scope()
            contract = b"synthetic-contract"
            plan = inventory(data, sha256(contract).hexdigest())
            for name, value in (("inventory", json.dumps(data).encode()),
                                ("plan", json.dumps(plan).encode()), ("contract", contract)):
                (root / name).write_bytes(value)
            ledger_root = root / "ledger"
            with account_session(ledger_root):
                pass
            ledger_bytes = (ledger_root / "requests.sqlite3").read_bytes()
            lock_inode = (ledger_root / "pilot.lock").stat().st_ino
            result = subprocess.run([
                sys.executable, "-I", str(repo / "tools/historical_acquisition.py"), "status",
                "--inventory", str(root / "inventory"), "--plan", str(root / "plan"),
                "--contract", str(root / "contract"), "--ledger", str(ledger_root), "--raw", str(raw.root),
            ], capture_output=True, check=True, timeout=30)
            self.assertEqual(json.loads(result.stdout)["attempts"], 0)
            self.assertEqual((ledger_root / "requests.sqlite3").read_bytes(), ledger_bytes)
            self.assertEqual((ledger_root / "pilot.lock").stat().st_ino, lock_inode)

    @unittest.skipUnless(sys.platform == "linux", "Landlock requires Linux")
    def test_clean_process_historical_runtime_under_landlock(self):
        repo = Path(__file__).resolve().parents[1]
        child = textwrap.dedent("""
            import os
            from pathlib import Path
            from scripts.prospective.historical_plan import DIRECTORY, Query
            from scripts.prospective.isolation import kernel_filesystem
            from test_historical_acquisition import HistoricalTest, directory, info, reply

            query = Query(DIRECTORY, 2017)
            case = HistoricalTest()
            with case.scenario([query], [info(), reply(directory(2017)), info(remaining=499999)]) as context:
                batch, clock, _, _ = context
                kernel_filesystem((), (batch.store.root.parent,), ())
                try:
                    Path('/etc/passwd').read_bytes()
                except PermissionError:
                    pass
                else:
                    raise AssertionError('Landlock permitted an unrelated read')
                result = batch.run(clock.advance)
                assert result['status'] == 'complete' and result['attempts'] == 3
                # The parent removes disposable directories after confinement ends.
                os._exit(0)
        """)
        with tempfile.TemporaryDirectory() as temp:
            env = os.environ | {"TMPDIR": temp, "PYTHONPATH": str(repo / "tests")}
            subprocess.run([sys.executable, "-c", child], cwd=repo, env=env, capture_output=True,
                           check=True, timeout=30)

    @unittest.skipUnless(find_spec("duckdb"), "optional DuckDB package unavailable")
    def test_actual_parquet_generation(self):
        query = Query(DIRECTORY, 2017)
        with self.scenario([query], [info(), reply(directory(2017)), info(remaining=499999)]) as (batch, clock, _, _):
            self.assertEqual(batch.run(clock.advance)["status"], "complete")
            output = batch.store.root.parent / "warehouse"
            manifest = publish(batch, output)
            self.assertEqual(manifest["files"]["observations"]["rows"], 1)
