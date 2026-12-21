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

from scripts.cbbd_cache import canonical_json
from scripts.prospective.contracts import Rejected, digest, stamp
from scripts.prospective.dispatcher import FixtureResponse
from scripts.prospective.historical_engine import (
    FAILED_QUERY, ORIGINAL_CODE, Batch, HistoricalStore, approval_budget, approval_chain, validation_failure,
)
from scripts.prospective.historical_plan import (
    CURRENT_FLOOR, DIRECTORY, FIRST_BATCH, PARTITION, WORKSPACE_BYTES, Query, day_window, inventory, validate_response,
)
from scripts.prospective.historical_warehouse import prospective_records, publish, records
from scripts.prospective.ledger import Ledger, account_session
from scripts.prospective.transport import ResponseTooLarge
from scripts.prospective.store import acquisition_store
from test_prospective_acquisition import MANIFEST, NOW, FakeClock, Scenario, game, info, reply


def directory(season):
    return {"season": season, "seasonLabel": str(season), "conferences": [{"id": 1, "abbreviation": "SX", "name": "Synthetic Conference"}], "teams": [{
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
    def scenario(self, queries, responses, *, max_attempts=30, sentinels=None):
        data = scope()
        plan = {"batch": FIRST_BATCH, "partition": PARTITION, "scope_sha256": digest(data),
                "contract_sha256": "b"*64, "queries": [asdict(query) for query in queries], "sentinels": sentinels or [0]}
        if FAILED_QUERY in queries:
            data["season_inventory"]["2023"]["provider_proxy_final_dates"] = {"12": "2023-03-04"}
            plan["scope_sha256"] = digest(data)
        clock, targets = FakeClock(), []
        approval = {"plan_sha256": digest(plan), "not_before": stamp(NOW - timedelta(minutes=2)),
                    "expires": stamp(NOW + timedelta(hours=6) - timedelta(minutes=2)), "enabled": True, "additional_cost_usd": 0,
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
            clock.advance(120)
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

    def test_renewal_reconciles_old_staged_receipt_and_retains_starts(self):
        query = Query(DIRECTORY, 2017)
        responses = [info(), reply(directory(2017), remaining="499999"), info(remaining=499999)]
        with self.scenario([query], responses, max_attempts=3) as (batch, clock, targets, approval):
            finish = batch.ledger.finish

            def crash_after_capture(attempt, result, balance):
                if result["outcome"] == "captured":
                    raise OSError("fixture interruption")
                finish(attempt, result, balance)

            with patch.object(batch.ledger, "finish", crash_after_capture), self.assertRaises(OSError):
                batch.run(clock.advance)
            attempt = batch.ledger.unresolved()[0][0]
            original_bytes = batch.store.receipt_path(attempt).read_bytes()
            first_pin = digest([approval, batch.code])
            archived = {first_pin: approval.copy()}
            batch.archive = archived.get
            renewal = approval | {"previous_approval": first_pin, "not_before": stamp(NOW + timedelta(hours=1)),
                                  "expires": stamp(NOW + timedelta(hours=7))}
            with self.assertRaises(Rejected):
                approval_chain(renewal, batch.plan, batch.code, batch.archive)
            clock.advance(6 * 3600)
            renewal |= {"not_before": stamp(clock.now), "expires": stamp(clock.now + timedelta(hours=6))}
            for changes in ({"max_attempts": 4}, {"plan_sha256": "f"*64}, {"previous_approval": "f"*64}):
                with self.assertRaises(Rejected):
                    approval_chain(renewal | changes, batch.plan, batch.code, batch.archive)
            batch.approval = lambda: renewal
            self.assertEqual(batch.run(clock.advance)["status"], "complete")
            self.assertEqual(batch.issued(), 3)
            self.assertEqual(batch.store.receipt_path(attempt).read_bytes(), original_bytes)
            self.assertEqual(batch.audit(renewal, batch.archive)["status"], "audit-pass")
            self.assertEqual(targets, ["/info", query.target, "/info"])

    def test_renewal_across_billing_month_preserves_cumulative_cap(self):
        query = Query(DIRECTORY, 2017)
        end_of_month = NOW.replace(day=31, hour=20)
        next_month = end_of_month + timedelta(hours=5)
        with self.scenario([query], [info(end_of_month), info(next_month)], max_attempts=2) as (
                batch, clock, targets, approval):
            clock.now = end_of_month
            approval.update(not_before=stamp(end_of_month), expires=stamp(end_of_month + timedelta(hours=2)))
            self.assertEqual(batch.run(clock.advance, seconds=2)["status"], "tranche-paused")
            pin = digest([approval, batch.code])
            batch.archive = {pin: approval}.get
            renewal = approval | {"previous_approval": pin, "not_before": stamp(next_month),
                                  "expires": stamp(next_month + timedelta(hours=6))}
            batch.approval = lambda: renewal
            clock.now = next_month
            self.assertEqual(batch.run(clock.advance)["status"], "budget-paused")
            self.assertEqual(batch.issued(), 2)
            self.assertEqual(targets, ["/info", "/info"])

    def test_refresh_retries_and_repeated_expiry_within_one_utc_date(self):
        query = Query(DIRECTORY, 2017)
        responses = [info(), FixtureResponse(503), info(), info(),
                     reply(directory(2017), remaining="499999"), info(remaining=499999)]
        with patch("scripts.prospective.ledger.LEASE_WINDOW", timedelta(seconds=5)):
            with self.scenario([query], responses) as (batch, clock, targets, _):
                self.assertEqual(batch.run(clock.advance, seconds=2)["status"], "tranche-paused")
                clock.advance(8)
                self.assertEqual(batch.run(clock.advance, seconds=8)["status"], "tranche-paused")
                clock.advance(32)
                self.assertEqual(batch.run(clock.advance, seconds=2)["status"], "tranche-paused")
                clock.advance(8)
                self.assertEqual(batch.run(clock.advance)["status"], "complete")
                probes = batch.ledger.db.execute(
                    "SELECT a.slot,a.ordinal FROM prospective_attempts a JOIN requests r ON r.id=a.request_id "
                    "WHERE r.endpoint='/info' ORDER BY r.id").fetchall()
                self.assertEqual(probes[1][0], probes[2][0])
                self.assertEqual((probes[1][1], probes[2][1]), (1, 2))
                self.assertNotEqual(probes[2][0], probes[3][0])
                self.assertEqual(clock.now.date(), NOW.date())
                self.assertEqual(targets, ["/info"] * 4 + [query.target, "/info"])

    def test_split_child_is_revalidated_against_child_window(self):
        query = day_window("/games/players", 2017, "2017-01-02")
        row = {"gameId": 12, "teamId": 1, "season": 2017, "startDate": "2017-01-02T04:00:00Z",
               "team": "Synthetic", "opponent": "Other", "gameMinutes": 40, "isHome": True, "players": []}
        responses = [info(), ResponseTooLarge(), reply([row]), reply([]), info(remaining=499997)]
        with self.scenario([query], responses) as (batch, clock, _, _):
            self.assertEqual(batch.run(clock.advance)["status"], "complete")
            observations = list(records(batch))
            self.assertEqual([q for q, _, _ in observations], list(query.split()))
            _, receipt, _ = observations[0]
            body = reply([row | {"startDate": "2017-01-02T13:00:00Z"}]).chunks[0]
            payload = sha256(body).hexdigest()
            receipt |= {"payload_sha256": payload, "bytes": len(body)}
            receipt["result"]["payload_sha256"] = payload
            (batch.store.root / "objects" / payload).write_bytes(body)
            (batch.store.root / "objects" / payload).chmod(0o400)
            receipt_path = batch.store.receipt_path(receipt["attempt"])
            receipt_path.chmod(0o600)
            receipt_path.write_bytes(canonical_json(receipt).encode())
            new_result = receipt["result"] | {"receipt_sha256": digest(receipt)}
            batch.ledger.db.execute("UPDATE requests SET result_json=? WHERE id=?",
                                    (canonical_json(new_result), receipt["attempt"]))
            with self.assertRaisesRegex(Rejected, "escapes the positive schedule or window"):
                list(records(batch))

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

    def test_original_lock_prevents_competing_dispatch_and_audit(self):
        from tools.historical_acquisition import locked_read

        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp) / "ledger"
            with account_session(directory) as ledger:
                ledger.fence()
                lock = (directory / "pilot.lock").stat()
                original = (lock.st_dev, lock.st_ino)
                with self.assertRaises(BlockingIOError), account_session(directory, allow_migration=False):
                    self.fail("A competing dispatcher acquired the shared lock.")
                with self.assertRaises(BlockingIOError), locked_read(directory, original):
                    self.fail("The audit took the shared lock during dispatch.")
            with locked_read(directory, original) as source:
                Ledger(source).verify_legacy_fence()
                self.assertEqual(Ledger(source).month_counts("2027-01"), (0, 0))
            with self.assertRaisesRegex(Rejected, "Original account lock changed"), locked_read(directory, (0, 0)):
                self.fail("A replacement lock passed inspection.")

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
            import duckdb
            self.assertEqual(manifest["files"]["observations"]["rows"], 2)
            generation = output / digest(manifest)
            with duckdb.connect() as warehouse:
                actual = warehouse.execute(
                    "SELECT natural_key, json_extract_string(body, '$.name'), available_by "
                    "FROM read_parquet(?) JOIN read_parquet(?) USING (row_sha256) ORDER BY natural_key",
                    [str(generation / "observations.parquet"), str(generation / "row_versions.parquet")],
                ).fetchall()
            self.assertEqual(actual, [('["conference",1]', "Synthetic Conference", None),
                                      ('["team",1]', None, None)])
            self.assertEqual(publish(batch, output), manifest)

    def test_all_seven_endpoint_scope_and_schema_boundaries(self):
        stats = {"points": {"total": None}, "fieldGoals": {"made": 1, "attempted": 2},
                 "freeThrows": {"made": None, "attempted": None}, "rebounds": {"offensive": 1},
                 "turnovers": {"total": None}}
        side = {"gameId": 12, "teamId": 1, "season": 2017, "startDate": "2017-01-02T03:00:00Z",
                "team": "A", "opponent": "B", "gameMinutes": None, "isHome": True}
        cases = [
            (day_window("/games/teams", 2017, "2017-01-02"), side | {"teamStats": stats, "opponentStats": stats}),
            (day_window("/games/players", 2017, "2017-01-02"), side | {"players": [
                {"athleteId": 2, "points": None, "minutes": None}]}),
            (Query("/teams/roster", 2017), {"season": 2017, "teamId": 1, "team": "A", "players": []}),
            (Query("/ratings/history", 2017, "2017-01-02"),
             {"season": 2017, "date": "2017-01-02", "teamId": 1, "series": "replay", "games": 0,
              "offensiveRating": None, "defensiveRating": None, "netRating": None, "srs": None}),
            (Query("/recruiting/players", 2017), {"year": 2017, "id": 1, "name": "A", "stars": 0, "rating": 0}),
            (Query("/recruiting/teams", 2017), {"year": 2017, "teamId": 1, "ranking": 1, "rating": 0}),
            (Query(DIRECTORY, 2017), directory(2017)),
        ]
        for query, row in cases:
            field = "season" if "season" in row else "year"
            with self.subTest(route=query.route):
                validate_response(query, row if query.route == DIRECTORY else [row], scope())
                for wrong in (2026, None, True, "2017"):
                    bad = row | {field: wrong}
                    with self.assertRaises(Rejected):
                        validate_response(query, bad if query.route == DIRECTORY else [row, bad], scope())
                malformed = row.copy()
                malformed.pop(next(reversed(row)))
                with self.assertRaises(Rejected):
                    validate_response(query, malformed if query.route == DIRECTORY else [malformed], scope())
        with self.assertRaises(Rejected):
            validate_response(cases[3][0], [cases[3][1] | {"date": "2017-01-03"}], scope())

    def test_nonfinal_requires_separate_positive_evidence_and_counts_toward_cap(self):
        query = day_window("/games/players", 2017, "2017-01-02")
        row = {"season": 2017, "gameId": 13, "teamId": 1, "opponentId": 2, "startDate": "2017-01-02T03:00:00Z",
               "team": "A", "opponent": "B", "gameMinutes": None, "isHome": True, "players": []}
        final = row | {"gameId": 12}
        extra = {"2017/13": ["2017-01-02T03:00:00.000000+00:00", 1, 2, "postponed"]}
        with self.assertRaises(Rejected):
            validate_response(query, [final, row], scope())
        self.assertEqual(validate_response(query, [row]*999 + [final], scope(), nonfinal=extra), ([final], True))
        for change in ({"gameId": 14}, {"opponentId": 1}, {"teamId": 2}, {"season": 2026}, {"isHome": False},
                       {"startDate": "2017-01-02T03:00:01Z"}, {"players": [None]}):
            with self.assertRaises(Rejected):
                validate_response(query, [final, row | change], scope(), nonfinal=extra)
        with self.assertRaises(Rejected):
            validate_response(query.split()[1], [row], scope(), nonfinal=extra)

    def test_quarantine_is_immutable_and_never_a_capture(self):
        query = Query("/teams/roster", 2017)
        bad = reply([{"season": 2017, "team": "UNTRUSTED", "teamId": 1, "players": False}], remaining="499999")
        with self.scenario([query], [info(), bad]) as (batch, clock, targets, _):
            self.assertEqual(batch.run(clock.advance)["status"], "validation-failed")
            attempt, result = batch.ledger.attempts(batch.slot(query))[0]
            receipt = batch.store.receipt(attempt)
            self.assertEqual(result["reason"], "endpoint-schema")
            self.assertEqual(result["receipt_sha256"], digest(receipt))
            self.assertEqual(receipt["balance"], 499999)
            self.assertNotIn("UNTRUSTED", canonical_json(receipt))
            self.assertIsNone(receipt["available_by"])
            self.assertNotIn("payload_sha256", receipt)
            pin = sha256(bad.chunks[0]).hexdigest()
            self.assertEqual(receipt["quarantine_sha256"], pin)
            self.assertEqual(batch.store.body(pin, quarantine=True), bad.chunks[0])
            self.assertEqual(list(records(batch)), [])
            self.assertEqual(list((batch.store.root / "objects").iterdir()), [])
            batch.verify_staged(attempt, receipt)
            with self.assertRaises(Rejected):
                batch.store.persist(attempt, receipt | {"bytes": 0})
            with self.assertRaises(Rejected):
                batch.run(clock.advance)
            self.assertEqual(targets, ["/info", query.target])
            path = batch.store.root / "quarantine" / pin
            self.assertEqual(path.stat().st_mode & 0o777, 0o400)
            path.chmod(0o600)
            path.write_bytes(b"[]")
            with self.assertRaises(Rejected):
                batch.verify_staged(attempt, receipt)
        with self.scenario([query], [info(), bad]) as (batch, clock, _, _):
            with patch("scripts.prospective.historical_engine.QUARANTINE_LIMIT", 1):
                batch.run(clock.advance)
            attempt, result = batch.ledger.attempts(batch.slot(query))[0]
            self.assertEqual(result["retention"], "quarantine-cap")
            self.assertNotIn("quarantine_sha256", batch.store.receipt(attempt))
            self.assertEqual(list((batch.store.root / "quarantine").iterdir()), [])

    def test_no_body_for_unproven_scope_or_bad_json_or_account(self):
        query = day_window("/games/players", 2017, "2017-01-02")
        bad = {"season": 2017, "gameId": 12, "teamId": 1, "startDate": "2017-01-02T03:00:00Z"}
        for response, reason in (
            (reply([bad, bad | {"season": 2026}]), "season-or-year"),
            (reply([bad, bad | {"gameId": 13}]), "game-outside-positive-schedule"),
            (reply([bad, bad | {"startDate": "unsafe"}]), "invalid-utc-tip"),
            (FixtureResponse(200, (b"invalid",)), "invalid-json"),
            (None, "transport-or-account"),
        ):
            with self.scenario([query], [info(), response] if response else [reply({})]) as (batch, clock, _, _):
                self.assertEqual(batch.run(clock.advance)["status"], "validation-failed")
                receipt = batch.store.receipt(batch.ledger.latest_id())
                self.assertEqual(receipt["result"]["reason"], reason)
                self.assertNotIn("quarantine_sha256", receipt)
                self.assertNotIn("payload_sha256", receipt)
                self.assertFalse((batch.store.root / "quarantine").exists())

    def test_five_attempt_transition_retains_prefix_and_retries_only_failed_slot(self):
        queries = [Query(DIRECTORY, 2017), Query(DIRECTORY, 2020), Query(DIRECTORY, 2023), FAILED_QUERY]
        row = {"season": 2023, "gameId": 13, "teamId": 1, "opponentId": 2, "startDate": "2023-03-04T03:00:00Z",
               "team": "A", "opponent": "B", "gameMinutes": None, "isHome": True, "players": []}
        mixed = reply([row, row | {"gameId": 12}])
        replies = [info(), *(reply(directory(q.season)) for q in queries[:3]), mixed, mixed, info(remaining=499995)]
        with self.scenario(queries, replies, max_attempts=7, sentinels=[0, 1, 2, 3]) as (batch, clock, targets, old):
            db = batch.ledger.db
            db.execute("INSERT INTO requests VALUES (488,'2026-12','S07.P02','/info','{}',0,'2026-12-15T00:00:00Z','{}')")
            batch.code = ORIGINAL_CODE
            process = batch.process

            def legacy(query, *args):
                if query == FAILED_QUERY:
                    return validation_failure(), None, None
                return process(query, *args)

            with patch.object(batch, "process", legacy):
                self.assertEqual(batch.run(clock.advance)["status"], "validation-failed")
            self.assertTrue(batch.ledger.transition_ready(expected_incident="historical-validation"))
            original = [batch.store.receipt_path(i).read_bytes() for i in range(489, 494)]
            old_pin = digest([old, ORIGINAL_CODE])
            batch.archive = {old_pin: old}.get
            batch.code = "c"*64
            batch.schedule = {"plan_sha256": batch.pin,
                              "nonfinal": {"2023/13": ["2023-03-04T03:00:00.000000+00:00", 1, 2, "postponed"]}}
            clock.advance(6*3600)
            successor = old | {"previous_approval": old_pin, "not_before": stamp(clock.now),
                               "expires": stamp(clock.now + timedelta(hours=6)),
                               "prefix_sha256": batch.original_prefix(old_pin), "schedule_sha256": digest(batch.schedule)}
            batch.approval = lambda: successor
            with self.assertRaisesRegex(Rejected, "latched incident"):
                batch.run(clock.advance)
            # Simulate an independently resolved incident in this disposable fixture only.
            db.execute("UPDATE prospective_control SET incident=NULL")
            for change in ({"prefix_sha256": "0"*64}, {"schedule_sha256": "0"*64}, {"max_attempts": 8},
                           {"previous_approval": "0"*64}, {"not_before": old["not_before"]}):
                batch.approval = lambda: successor | change
                with self.assertRaises(Rejected):
                    batch.run(clock.advance)
                self.assertEqual(len(targets), 5)
            batch.approval = lambda: successor
            self.assertEqual(batch.run(clock.advance)["status"], "complete")
            self.assertEqual(batch.issued(), 7)
            self.assertEqual(targets[5:], [FAILED_QUERY.target, "/info"])
            self.assertEqual([batch.store.receipt_path(i).read_bytes() for i in range(489, 494)], original)
            self.assertEqual(batch.audit(successor, batch.archive)["dispositions"],
                             {"verified": 2, "captured": 4, "validation-failed": 1})
            _, receipt, rows = list(records(batch))[-1]
            self.assertEqual(receipt["result"]["source_ordinals"], [1])
            self.assertEqual([r["gameId"] for r in rows], [12])
            self.assertEqual(len(batch.ledger.attempts(batch.slot(FAILED_QUERY))), 2)

    def test_quarantine_crash_reconciles_without_resend(self):
        query = Query("/ratings/history", 2017, "2017-01-02")
        malformed = reply([{"season": 2017, "date": query.start}], remaining="499999")
        with self.scenario([query], [info(), malformed]) as (batch, clock, targets, _):
            finish = batch.ledger.finish

            def crash(attempt, result, balance):
                if result.get("incident"):
                    raise OSError("Interrupted after quarantine receipt")
                finish(attempt, result, balance)

            with patch.object(batch.ledger, "finish", crash), self.assertRaises(OSError):
                batch.run(clock.advance)
            self.assertEqual(len(batch.ledger.unresolved()), 1)
            with self.assertRaisesRegex(Rejected, "latched incident"):
                batch.run(clock.advance)
            self.assertTrue(batch.ledger.transition_ready(expected_incident="historical-validation"))
            self.assertEqual(targets, ["/info", query.target])
            self.assertEqual(list(records(batch)), [])

    def test_schedule_build_requires_pins_and_exact_final_population(self):
        from scripts.prospective.historical_schedule import nonfinal_schedule

        data = scope()
        data["season_inventory"]["2017"]["missing_player_box_sides"] = [[12, 1]]
        data["historical_plan_sha256"] = sha256(b"{}").hexdigest()
        plan = inventory(data, "a"*64)
        games = [{"season": y, "id": 12, "status": "final", "startDate": f"{y}-01-02T03:00:00Z"}
                 for y in range(2017, 2026)]
        extra = games[0] | {"id": 13, "status": "postponed", "homeTeamId": 1, "awayTeamId": 2}
        with patch("scripts.prospective.historical_schedule.reference_rows", return_value=games + [extra]):
            result = nonfinal_schedule(None, b"{}", data, plan)
            self.assertEqual(set(result["nonfinal"]), {"2017/13"})
            with self.assertRaises(Rejected):
                nonfinal_schedule(None, b"[]", data, plan)
        for changed in (games[1:], games + [extra, extra | {"homeTeamId": 3}], games + [extra | {"id": 12}]):
            with patch("scripts.prospective.historical_schedule.reference_rows", return_value=changed):
                with self.assertRaises(Rejected):
                    nonfinal_schedule(None, b"{}", data, plan)
