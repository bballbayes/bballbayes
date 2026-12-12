from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from scripts import cbbd_discovery as discovery
from scripts.cbbd_cache import canonical_json
from scripts.s05r_acquire import Stop
from scripts.s05r_preflight import open_ledger, serial_pilot
from test_s05r_acquire import Response


NOW = datetime(2026, 12, 12, 15, tzinfo=timezone.utc)
KEY = "synthetic-discovery-key"


def game(game_id, home, away, *, status="final", tip="2026-12-06T23:15:00Z", season=2027, tbd=False):
    return {
        "id": game_id, "season": season, "startDate": tip, "status": status, "startTimeTbd": tbd,
        "homeTeamId": home, "awayTeamId": away, "homeTeam": f"Team {home}", "awayTeam": f"Team {away}",
    }


class DiscoveryTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(os.umask, os.umask(0o077))
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.workspace = self.root / "discovery-2027-2026-12-06"
        self.workspace.mkdir(mode=0o700)
        (self.root / "pilot.lock").touch(mode=0o600)
        with closing(open_ledger(self.root)) as db, db:
            db.execute(
                "INSERT INTO requests VALUES (1, '2026-12', 'fixture', '/games/players', '{}', 1, ?, ?)",
                ((NOW - timedelta(days=1)).isoformat(), canonical_json({"remaining_bound": 499999})),
            )
        self.approval = {
            "authorize": discovery.WORK_PACKAGE, "tier": "Tier 6", "additional_cost_usd": 0,
            "terms_effective_date": "2026-08-12", "other_account_clients_paused": True,
            "dashboard_observed_at_utc": NOW.isoformat(), "ledger_through_id": 1,
            "dashboard_remaining_calls": 499999, "dashboard_total_api_calls": 1,
            "unrecorded_attempts_upper_bound": 0, "outstanding_project_commitments_upper_bound": 0,
            "outstanding_shared_metered_commitments_upper_bound": 0,
        }
        self.write_control("approval.json", self.approval)
        for target in ("scripts.cbbd_discovery.utc_now", "scripts.s05r_acquire.utc_now"):
            clock = patch(target, return_value=NOW)
            clock.start()
            self.addCleanup(clock.stop)
        transport = patch("scripts.s05r_acquire.HTTPSConnection")
        self.transport = transport.start()
        self.addCleanup(transport.stop)
        self.connection = self.transport.return_value

    def write_control(self, name, value):
        (self.workspace / name).write_text(json.dumps(value))

    def ledger_rows(self):
        uri = (self.root / "requests.sqlite3").as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            return db.execute(
                "SELECT endpoint, params_json, result_json FROM requests WHERE work_package=?",
                (discovery.WORK_PACKAGE,),
            ).fetchall()

    def test_one_exact_get_without_crosswalk_captures_and_reports_unqualified_finals(self):
        rows = [
            game(10, 1, 2), game(11, 1, 3, tip="2026-12-06T01:00:00Z"),
            game(12, 2, 3, status="scheduled"), game(13, 1, 4, tip="2026-12-06T03:00:00Z"),
            game(14, 3, 2, tip="2026-12-06T23:59:59.999Z"),
            game(15, 2, 3, tip="2026-12-06T00:00:00Z", tbd=True),
        ]
        response = Response(rows, 200, 499998)
        self.connection.getresponse.return_value = response

        def inspect_send(method, target, headers):
            url = urlsplit(target)
            self.assertEqual((method, url.path), ("GET", "/games"))
            self.assertEqual(parse_qs(url.query), {
                "season": ["2027"], "startDateRange": ["2026-12-06T00:00:00.000+00:00"],
                "endDateRange": ["2026-12-06T23:59:59.999+00:00"],
            })
            self.assertEqual(headers["Authorization"], f"Bearer {KEY}")
            self.assertIsNone(self.ledger_rows()[0][2])
            with self.assertRaises(BlockingIOError), serial_pilot(self.root):
                self.fail("The dispatcher released the account lock before transport.")

        self.connection.request.side_effect = inspect_send
        report = discovery.run(self.root, KEY)
        self.assertEqual([row["game_id"] for row in report], [11, 13])
        self.assertEqual(report[0], {
            "game_id": 11, "home_team_id": 1, "home_team": "Team 1",
            "away_team_id": 3, "away_team": "Team 3",
            "start_time_utc": "2026-12-06T01:00:00.000000+00:00",
            "qualification_status": "Unqualified pending independent Division I membership verification",
        })
        result = json.loads(self.ledger_rows()[0][2])
        raw = self.workspace / result["path"]
        self.assertEqual((result["outcome"], result["remaining_bound"]), ("accepted", 499998))
        self.assertEqual(raw.stat().st_mode & 0o777, 0o600)
        self.assertEqual(json.loads(raw.read_bytes()), rows)
        evidence = self.workspace / f"budget-{result['budget_evidence_sha256']}.json"
        self.assertEqual(json.loads(evidence.read_bytes()), {"approval": self.approval})
        with self.assertRaisesRegex(Stop, "already reserved"):
            discovery.run(self.root, KEY)
        self.connection.request.assert_called_once()

    def test_rejects_mixed_season_and_out_of_day_before_reporting(self):
        for bad in (
            game(11, 1, 3, season=2026),
            game(11, 1, 3, tip="2026-12-07T00:00:00Z"),
            game(11, 1, 3, tip="2026-12-06T00:00:00+01:00"),
        ):
            with self.subTest(bad=bad):
                report = []
                with self.assertRaises(Stop):
                    discovery.validate_schedule(json.dumps([game(10, 1, 2), bad]), report)
                self.assertEqual(report, [])
        self.connection.getresponse.return_value = Response([game(10, 1, 2, season=2026)], 200, 499998)
        with self.assertRaisesRegex(Stop, "sole attempt stopped"):
            discovery.run(self.root, KEY)
        result = json.loads(self.ledger_rows()[0][2])
        self.assertEqual(result["outcome"], "policy_stop")
        self.assertEqual(list((self.workspace / "raw").glob("*.json")), [])
        self.connection.request.assert_called_once()

    def test_http_failure_is_reconciled_and_cannot_retry(self):
        self.connection.getresponse.return_value = Response([], 503, 499998)
        with self.assertRaisesRegex(Stop, "sole attempt stopped"):
            discovery.run(self.root, KEY)
        with self.assertRaisesRegex(Stop, "already reserved"):
            discovery.run(self.root, KEY)
        self.assertEqual(json.loads(self.ledger_rows()[0][2])["status"], 503)
        self.connection.request.assert_called_once()

    def test_transport_failure_spends_the_attempt(self):
        self.connection.request.side_effect = TimeoutError
        with self.assertRaisesRegex(Stop, "sole attempt stopped"):
            discovery.run(self.root, KEY)
        self.assertEqual(json.loads(self.ledger_rows()[0][2])["remaining_bound"], 499998)
        with self.assertRaisesRegex(Stop, "already reserved"):
            discovery.run(self.root, KEY)
        self.connection.request.assert_called_once()

    def test_unexplained_quota_drop_stops_capture(self):
        self.connection.getresponse.return_value = Response([game(10, 1, 2)], 200, 499997)
        with self.assertRaisesRegex(Stop, "sole attempt stopped"):
            discovery.run(self.root, KEY)
        self.assertEqual(json.loads(self.ledger_rows()[0][2])["outcome"], "policy_stop")

    def test_valid_capture_reports_available_candidates_and_ignores_membership_file(self):
        self.write_control("membership.json", {"2026": {}})
        rows = [
            game(10, 1, 2),
            dict(game(11, 1, 4), homeTeam=None),
            game(12, 1, 1),
        ]
        self.connection.getresponse.return_value = Response(rows, 200, 499998)
        report = discovery.run(self.root, KEY)
        self.assertEqual([row["game_id"] for row in report], [10])
        result = json.loads(self.ledger_rows()[0][2])
        self.assertEqual(result["outcome"], "accepted")
        self.assertEqual(json.loads((self.workspace / result["path"]).read_bytes()), rows)
        self.connection.request.assert_called_once()

    def test_valid_capture_with_no_candidates_returns_empty_report(self):
        rows = [game(10, 1, 2, status="scheduled"), game(11, 1, 4, tbd=True)]
        self.connection.getresponse.return_value = Response(rows, 200, 499998)
        self.assertEqual(discovery.run(self.root, KEY), [])
        result = json.loads(self.ledger_rows()[0][2])
        self.assertEqual(result["outcome"], "accepted")
        self.assertEqual(json.loads((self.workspace / result["path"]).read_bytes()), rows)
        self.connection.request.assert_called_once()

    def test_stale_inconsistent_or_insufficient_evidence_never_reserves(self):
        for changes, reason in (
            ({"dashboard_observed_at_utc": "2026-12-11T15:00:00Z"}, "Current UTC"),
            ({"ledger_through_id": 0}, "Reconcile"),
            ({"dashboard_total_api_calls": 0}, "inconsistent"),
            ({"outstanding_project_commitments_upper_bound": 400000}, "project ceiling"),
            ({"outstanding_shared_metered_commitments_upper_bound": 499999}, "shared quota"),
            ({"other_account_clients_paused": False}, "paused account"),
        ):
            with self.subTest(changes=changes):
                self.write_control("approval.json", self.approval | changes)
                with self.assertRaisesRegex(Stop, reason):
                    discovery.run(self.root, KEY)
        self.assertEqual(self.ledger_rows(), [])
        self.transport.assert_not_called()

    def test_lock_contention_and_unresolved_reservation_fail_closed(self):
        with serial_pilot(self.root):
            with self.assertRaises(BlockingIOError):
                discovery.run(self.root, KEY)
        with closing(open_ledger(self.root)) as db, db:
            db.execute("UPDATE requests SET result_json = NULL")
        with self.assertRaisesRegex(Stop, "unresolved"):
            discovery.run(self.root, KEY)
        self.transport.assert_not_called()

    def test_crash_after_reservation_never_sends_again(self):
        self.connection.request.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            discovery.run(self.root, KEY)
        self.assertIsNone(self.ledger_rows()[0][2])
        with self.assertRaisesRegex(Stop, "already reserved"):
            discovery.run(self.root, KEY)
        self.connection.request.assert_called_once()

    def test_cutover_schema_refused_without_modifying_ledger(self):
        with closing(open_ledger(self.root)) as db, db:
            db.execute("CREATE TABLE prospective_ledger_schema (version INTEGER)")
        with self.assertRaisesRegex(Stop, "existing legacy ledger"):
            discovery.run(self.root, KEY)
        self.assertEqual(self.ledger_rows(), [])
        self.transport.assert_not_called()

    def test_approval_expiring_before_reservation_never_sends(self):
        with patch("scripts.s05r_acquire.utc_now", side_effect=(NOW, NOW + timedelta(days=1))):
            with self.assertRaisesRegex(Stop, "expired before reservation"):
                discovery.run(self.root, KEY)
        self.assertEqual(self.ledger_rows(), [])
        self.transport.assert_not_called()

    def test_cli_has_no_scope_overrides(self):
        for args in (["--season", "2026"], ["--endpoint", "/info"], ["--date", "2026-12-07"], ["--retries", "1"]):
            with self.subTest(args=args), patch("sys.argv", ["discovery", *args]), patch("sys.stderr"):
                with self.assertRaises(SystemExit) as error:
                    discovery.main()
                self.assertEqual(error.exception.code, 2)
        self.transport.assert_not_called()


if __name__ == "__main__":
    unittest.main()
