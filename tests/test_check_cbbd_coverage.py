"""Synthetic tests for the CBBD diagnostic. All HTTP is mocked."""

from contextlib import closing, redirect_stderr, redirect_stdout
from datetime import datetime
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import sqlite3
import stat
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from scripts import check_cbbd_coverage as diagnostic


def game(game_id, home_team, away_team, **changes):
    return {
        "id": game_id, "status": "final",
        "homeTeamId": home_team, "awayTeamId": away_team,
        "homePoints": 80, "awayPoints": 70,
        **changes,
    }


def box(game_id, team_id):
    return {
        "gameId": game_id, "teamId": team_id,
        "teamStats": {
            "points": {"total": 0},
            "possessions": 70,
            "fieldGoals": {"made": 0, "attempted": 1},
            "threePointFieldGoals": {"made": 0, "attempted": 1},
            "freeThrows": {"made": 0, "attempted": 0},
            "rebounds": {"offensive": 0, "defensive": 1},
            "turnovers": {"total": 0},
        },
    }


class CoverageTests(unittest.TestCase):
    def test_independent_class_totals_scores_and_crosswalk_candidates(self):
        def contest(ref_id, mapped_id, pairs, kind="division_i_vs_division_i"):
            return {"reference_game_id": ref_id, "cbbd_game_id": mapped_id,
                    "date": "2024-11-10", "participants": pairs, "matchup": kind}

        tip = {"startDate": "2024-11-09T23:30:00-02:00", "startTimeTbd": False}
        games = [
            game(1, 10, 20), game(2, 11, 21),
            game(3, 12, 22, **tip), game(4, 13, 23, **tip), game(5, 13, 23, **tip),
            game(6, 14, 24, **tip),
        ]
        reference = {"final_schedule": {"source": "synthetic", "games": [
            contest("agrees", 1, [[20, 70], [10, 80]]),
            contest("conflicts", 2, [[11, 81], [21, 70]], "division_i_vs_non_division_i"),
            contest("candidate", None, [[22, 70], [12, 80]]),
            contest("ambiguous", None, [[13, 80], [23, 70]]),
            contest("repeated-a", None, [[14, 80], [24, 70]]),
            contest("repeated-b", None, [[24, 70], [14, 80]]),
            contest("unknown", None, [[15, 80], [None, 70]], "unknown_membership"),
        ]}}
        report = diagnostic.summarize(2025, games, [], [], reference, propose_matches=True)
        independent = report["independent_coverage"]
        self.assertEqual(independent["unreviewed_game_crosswalk_candidates"], [
            {"entity": "game", "reference_id": "candidate", "cbbd_id": 3},
        ])
        self.assertEqual(independent["unmapped_reference_games"], 5)
        self.assertEqual(independent["score_comparison"],
                         {"agrees": 1, "conflicts": 1, "unverifiable": 5})
        by_class = independent["by_reference_matchup"]
        self.assertEqual(by_class["division_i_vs_non_division_i"]["score_comparison"]["conflicts"], 1)
        self.assertEqual(by_class["unknown_membership"]["unmapped_reference_games"], 1)
        self.assertEqual(by_class["division_i_vs_division_i"]["metrics"][
            "reference_games_found_in_cbbd_schedule"
        ], {"covered": 1, "total": 5, "percent": 20.0})
        pooled = diagnostic.aggregate_seasons([report, {**report, "season": 2024}])
        self.assertEqual(pooled["independent_coverage"]["score_comparison"]["agrees"], 2)

    def test_summarizes_final_scores_team_coverage_box_gaps_and_duplicates(self):
        games = [
            game(1, 10, 20), game(1, 10, 20),
            game(2, 20, 30, awayPoints=None),
            game(3, 10, 40),
            game(4, 30, 40, status="cancelled"),
            game(-1, 10, 20),
        ]
        teams = [{"id": team_id} for team_id in (10, 20, 20, 40, 50)]
        incomplete = box(2, 20)
        incomplete["teamStats"]["possessions"] = None
        boxes = [
            box(1, 10), box(1, 20), box(2, 20), incomplete,
            box(1, 40), box(4, 30), box(99, 40), box(1, -1),
        ]
        report = diagnostic.summarize(2026, games, teams, boxes)
        result = report["internal_completeness"]
        game_coverage = result["game_coverage"]
        self.assertEqual(game_coverage["schedule_game_ids"], 4)
        self.assertEqual(game_coverage["final_games_with_both_scores"]["covered"], 2)
        self.assertEqual(game_coverage["box_score_game_ids_absent_from_schedule"], 1)
        teams = result["team_coverage"]
        self.assertEqual(teams["listed_teams_with_final_game"]["percent"], 75.0)
        self.assertEqual(teams["listed_teams_with_matched_box"]["percent"], 50.0)
        self.assertEqual(teams["final_game_teams_absent_from_team_list"], 1)
        completeness = result["box_score_completeness"]
        self.assertEqual(
            completeness["expected_team_games_with_box"],
            {"covered": 3, "total": 6, "percent": 50.0},
        )
        self.assertEqual(completeness["expected_team_games_with_core_stats"]["covered"], 2)
        self.assertEqual(completeness["final_games_with_any_matching_box"]["covered"], 2)
        self.assertEqual(completeness["final_games_with_both_core_boxes"]["covered"], 1)
        self.assertEqual(completeness["unmatched_box_keys"], 3)
        fields = result["missing_statistical_fields"]
        self.assertEqual(fields["final_game_counts"]["awayPoints"], 1)
        self.assertEqual(fields["matched_team_box_denominator"], 3)
        self.assertEqual(fields["team_box_counts"]["teamStats.points.total"], 0)
        self.assertEqual(fields["team_box_counts"]["teamStats.possessions"], 1)
        self.assertEqual(fields["team_box_counts"]["opponentStats.points.total"], 3)
        for counts in result["record_counts"].values():
            self.assertEqual(counts["duplicate_rows"], 1)
        self.assertEqual(result["record_counts"]["/games/teams"]["invalid_key_rows"], 1)
        self.assertEqual(result["unmatched_box_records"], {
            "invalid_key": {"keys": 0, "rows": 1},
            "game_absent_from_schedule": {"keys": 1, "rows": 1},
            "game_not_final": {"keys": 1, "rows": 1},
            "unresolved_schedule_participants": {"keys": 0, "rows": 0},
            "team_absent_from_final_matchup": {"keys": 1, "rows": 1},
        })
        possessions = result["possessions"]
        self.assertEqual(possessions["missing_team_box"], 3)
        self.assertEqual(possessions["missing_or_nonnumeric_own_possessions"], 1)
        self.assertEqual(possessions["field_gaps_with_all_estimation_inputs"], 1)
        self.assertEqual(possessions["team_games_with_positive_own_possessions"]["covered"], 2)

    def test_unresolved_participants_cannot_make_a_two_team_box(self):
        games = [game(1, 10, -1), game(2, 20, 30), game(2, 20, 40)]
        boxes = [box(1, 10), box(2, 20), box(2, 30), box(2, 30)]
        result = diagnostic.summarize(2026, games, [], boxes)["internal_completeness"]
        self.assertEqual(result["game_coverage"]["final_games_without_two_resolved_team_ids"], 2)
        self.assertEqual(
            result["box_score_completeness"]["final_games_with_both_team_boxes"]["covered"], 0
        )
        self.assertEqual(
            result["unmatched_box_records"]["unresolved_schedule_participants"],
            {"keys": 1, "rows": 2},
        )

    def test_empty_denominator_has_no_percentage(self):
        result = diagnostic.summarize(2026, [], [], [])["internal_completeness"]
        self.assertIsNone(result["team_coverage"]["listed_teams_with_final_game"]["percent"])
        self.assertIsNone(
            result["box_score_completeness"]["expected_team_games_with_box"]["percent"]
        )

    def test_membership_can_change_across_seasons_and_unlisted_teams_stay_unknown(self):
        games = [
            game(1, 10, 20), game(2, 10, 30), game(3, 10, -1),
            game(4, 30, 40), game(5, 10, 20, status="cancelled"),
        ]
        for year, division_i, non_division_i, expected in (
            (2017, [10], [20, 30, 40], (0, 2, 1, 1)),
            (2018, [10, 20], [30], (1, 1, 0, 2)),
        ):
            with self.subTest(year=year):
                report = diagnostic.summarize(year, games, [{"id": 40}], [], {
                    "membership_source": "synthetic membership",
                    "division_i_team_ids": division_i,
                    "non_division_i_team_ids": non_division_i,
                })
                by_matchup = report["internal_completeness"]["by_matchup"]
                self.assertEqual(tuple(
                    by_matchup[kind]["final_game_ids"] for kind in diagnostic.MATCHUP_TYPES
                ), expected)
                self.assertEqual(sum(item["schedule_game_ids"] for item in by_matchup.values()), 5)
                self.assertEqual(report["independent_coverage"]["status"], "no_independent_schedule")

    def test_possession_gaps_check_reciprocal_box_and_nonpositive_values(self):
        zero = box(1, 10)
        zero["teamStats"]["possessions"] = 0
        reciprocal = box(1, 20)
        reciprocal.update({"opponentId": 10, "opponentStats": {"possessions": 66}})
        bad_id = box(2, 20)
        bad_id.update({"opponentId": 99, "opponentStats": {"possessions": 65}})
        report = diagnostic.summarize(
            2026, [game(1, 10, 20), game(2, 10, 20)], [], [zero, reciprocal, bad_id]
        )
        internal = report["internal_completeness"]
        self.assertEqual(internal["missing_statistical_fields"]["team_box_counts"][
            "teamStats.possessions"
        ], 0)
        self.assertEqual(internal["possessions"]["nonpositive_own_possessions"], 1)
        self.assertEqual(internal["possessions"]["missing_team_box"], 1)
        self.assertEqual(internal["possessions"]["gaps_with_reciprocal_opponent_possessions"], 1)
        self.assertEqual(len(report["diagnostic_samples"]["possession_gaps"]), 2)

    def test_aggregate_pools_counts_and_limits_independent_denominator_to_reference_games(self):
        reference = {"final_schedule": {"source": "synthetic schedule", "games": [
            {"reference_game_id": "a", "cbbd_game_id": 1},
            {"reference_game_id": "b", "cbbd_game_id": 2},
            {"reference_game_id": "c", "cbbd_game_id": None},
        ]}}
        reports = [
            diagnostic.summarize(2017, [game(1, 10, 20)], [], [box(1, 10), box(1, 20)], reference),
            diagnostic.summarize(2018, [game(i, 10, 20) for i in (1, 2, 3)], [], []),
        ]
        aggregate = diagnostic.aggregate_seasons(reports)
        self.assertEqual(
            aggregate["internal_completeness"]["box_score_completeness"][
                "final_games_with_both_team_boxes"
            ], {"covered": 1, "total": 4, "percent": 25.0}
        )
        independent = aggregate["independent_coverage"]
        self.assertEqual(independent["seasons_compared"], [2017])
        self.assertEqual(independent["status"], "compared_for_subset_of_seasons")
        self.assertEqual(independent["unmapped_reference_games"], 1)
        self.assertEqual(independent["mapped_reference_games_absent_from_cbbd_schedule"], 1)
        self.assertEqual(
            independent["metrics"]["reference_games_with_both_team_boxes_in_cbbd"],
            {"covered": 1, "total": 3, "percent": 33.33},
        )


class RequestTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cache_dir = Path(directory.name) / "cache"
        self.database = self.cache_dir / "responses.sqlite3"
        self.single_season = ("--start-season", "2025", "--end-season", "2025")
        mock_https = patch.object(diagnostic, "HTTPSConnection")
        self.https = mock_https.start()
        self.addCleanup(mock_https.stop)
        self.response = self.https.return_value.getresponse.return_value
        self.response.status = 200
        self.response.getheader.return_value = "800"
        self.response.read.return_value = b"[]"
        self.key = "synthetic-fixture-key"

    def run_cli(self, environment, *args):
        stdout = StringIO()
        stderr = StringIO()
        with (
            patch.dict(os.environ, environment, clear=True),
            patch.object(sys, "argv", [
                "check_cbbd_coverage.py", "--cache-dir", str(self.cache_dir), *args
            ]),
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            exit_code = diagnostic.main()
        self.assertNotIn(self.key, stdout.getvalue() + stderr.getvalue())
        return exit_code, stdout.getvalue(), stderr.getvalue()

    def test_default_range_queries_only_development_seasons_and_reports_117_calls(self):
        exit_code, stdout, stderr = self.run_cli({"CBBD_API_KEY": self.key})
        self.assertEqual((exit_code, stderr), (0, ""))
        report = json.loads(stdout)
        self.assertEqual([item["season"] for item in report["seasons"]], list(range(2017, 2026)))
        usage = report["api_calls"]
        self.assertEqual(report["report_type"], "internal_completeness")
        self.assertEqual(report["aggregate"]["independent_coverage"]["status"], "no_independent_schedule")
        self.assertEqual(usage["attempted_requests"], 117)
        self.assertEqual(usage["successful_metered_http_responses"], 117)
        self.assertEqual(usage["last_reported_account_quota_remaining"], 800)
        self.assertEqual(
            usage["attempts_by_endpoint"], {"/teams": 9, "/games": 54, "/games/teams": 54}
        )
        for index, call in enumerate(self.https.return_value.request.call_args_list):
            method, target = call.args
            url = urlsplit(target)
            params = parse_qs(url.query)
            self.assertEqual(method, "GET")
            season = 2017 + index // 13
            self.assertEqual(params["season"], [str(season)])
            self.assertEqual(call.kwargs["headers"]["Authorization"], f"Bearer {self.key}")
            expected_params = {"season"}
            if url.path != "/teams":
                expected_params.update({"startDateRange", "endDateRange"})
                window = (index % 13 - 1) % 6
                start = datetime.fromisoformat(params["startDateRange"][0])
                end = datetime.fromisoformat(params["endDateRange"][0]) + diagnostic.MILLISECOND
                months = [(season - 1, m) for m in (7, 9, 11)] + [
                    (season, m) for m in (1, 3, 5, 7)
                ]
                self.assertEqual((start.year, start.month, start.day), (*months[window], 1))
                self.assertEqual((end.year, end.month, end.day), (*months[window + 1], 1))
            self.assertEqual(set(params), expected_params)
        self.https.assert_called_with("api.collegebasketballdata.com", timeout=30)

    def test_offline_reuses_raw_records_and_hashes_without_a_key(self):
        teams_body = b'[ { "id": 10 } ]'
        self.response.read.side_effect = [teams_body, *([b"[]"] * 12)]
        _, stdout, _ = self.run_cli({"CBBD_API_KEY": self.key}, *self.single_season)
        original = json.loads(stdout)
        self.assertEqual(stat.S_IMODE(self.cache_dir.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(self.database.stat().st_mode), 0o600)
        with closing(sqlite3.connect(self.database)) as connection:
            source, method, endpoint, params, timestamp, digest, body, key, version = connection.execute(
                """
                SELECT source, method, endpoint, params_json, retrieved_at_utc,
                    payload_sha256, body, record_key_json, record_sha256
                FROM captures
                JOIN payloads ON payloads.sha256 = captures.payload_sha256
                JOIN record_observations ON record_observations.capture_id = captures.id
                """
            ).fetchone()
        self.assertEqual((source, method, endpoint), (diagnostic.API_ORIGIN, "GET", "/teams"))
        self.assertEqual(json.loads(params), {"season": 2025})
        self.assertEqual(datetime.fromisoformat(timestamp).utcoffset().total_seconds(), 0)
        self.assertEqual(body, teams_body)
        self.assertEqual(digest, sha256(teams_body).hexdigest())
        self.assertEqual(json.loads(key), [10])
        self.assertEqual(version, sha256(b'{"id":10}').hexdigest())
        self.assertNotIn(self.key.encode(), self.database.read_bytes())

        self.https.reset_mock()
        exit_code, stdout, stderr = self.run_cli({}, *self.single_season, "--offline")
        self.assertEqual((exit_code, stderr), (0, ""))
        replay = json.loads(stdout)
        self.assertEqual(replay["seasons"], original["seasons"])
        self.assertEqual(replay["aggregate"], original["aggregate"])
        self.assertEqual(replay["cache"]["cache_hits"], 13)
        self.assertEqual(replay["api_calls"]["attempted_requests"], 0)
        self.https.assert_not_called()

    def test_crosswalk_candidates_reject_holdout_and_online_mode_before_input_reads(self):
        missing = Path(self.cache_dir.parent) / "missing-reference.json"
        development = ("--start-season", "2025", "--end-season", "2025")
        holdout = ("--start-season", "2026", "--end-season", "2026")
        for flags in ((*holdout, "--offline"), development):
            with self.subTest(flags=flags), self.assertRaises(SystemExit) as error:
                self.run_cli({}, *flags, "--reference", str(missing), "--propose-game-matches")
            self.assertEqual(error.exception.code, 2)
        self.assertFalse(self.cache_dir.exists())
        self.https.assert_not_called()

    def test_refresh_preserves_record_versions_and_cache_first_uses_latest(self):
        old = b'[{"id":10,"school":"First"}]'
        new = b'[{"id":10,"school":"Revised"}]'
        self.response.read.side_effect = [old, *([b"[]"] * 12), new, *([b"[]"] * 12)]
        for args in (self.single_season, (*self.single_season, "--refresh")):
            exit_code, stdout, stderr = self.run_cli({"CBBD_API_KEY": self.key}, *args)
            self.assertEqual((exit_code, stderr), (0, ""))
            self.assertEqual(json.loads(stdout)["api_calls"]["attempted_requests"], 13)
        with closing(sqlite3.connect(self.database)) as connection:
            observations = connection.execute(
                """
                SELECT captures.id, record_key_json, record_sha256, body
                FROM captures
                JOIN payloads ON payloads.sha256 = captures.payload_sha256
                JOIN record_observations ON record_observations.capture_id = captures.id
                ORDER BY captures.id
                """
            ).fetchall()
            self.assertEqual(connection.execute("SELECT count(*) FROM captures").fetchone(), (26,))
            self.assertEqual(connection.execute("SELECT count(*) FROM payloads").fetchone(), (3,))
        self.assertEqual([entry[3] for entry in observations], [old, new])
        self.assertEqual([entry[1] for entry in observations], ["[10]", "[10]"])
        self.assertNotEqual(observations[0][2], observations[1][2])
        self.https.reset_mock()
        exit_code, stdout, stderr = self.run_cli({}, *self.single_season)
        self.assertEqual((exit_code, stderr), (0, ""))
        self.assertEqual(
            json.loads(stdout)["seasons"][0]["input_capture_ids"][0], observations[1][0]
        )
        self.https.assert_not_called()

    def test_retry_reuses_cached_split_windows_after_network_failure(self):
        self.response.read.side_effect = [b"[]", b"[{},{}]", b'[{"id":1}]', OSError(self.key)]
        with patch.object(diagnostic, "RESULT_CAP", 2):
            exit_code, stdout, stderr = self.run_cli({"CBBD_API_KEY": self.key}, *self.single_season)
            self.assertEqual((exit_code, stdout), (1, ""))
            self.assertEqual(json.loads(stderr)["api_calls"]["attempted_requests"], 4)

            self.https.reset_mock()
            exit_code, stdout, stderr = self.run_cli({}, *self.single_season, "--offline")
            self.assertEqual((exit_code, stdout), (1, ""))
            self.assertIn("No cached response", stderr)
            self.https.assert_not_called()

            self.response.read.side_effect = None
            exit_code, stdout, stderr = self.run_cli({"CBBD_API_KEY": self.key}, *self.single_season)
            self.assertEqual((exit_code, stderr), (0, ""))
            report = json.loads(stdout)
            self.assertEqual(report["cache"]["cache_hits"], 3)
            self.assertEqual(report["api_calls"]["attempted_requests"], 12)
            self.assertEqual(len(report["seasons"][0]["input_capture_ids"]), 14)
            self.assertNotIn(2, report["seasons"][0]["input_capture_ids"])

    def test_offline_fails_without_creating_a_missing_cache(self):
        exit_code, stdout, stderr = self.run_cli(
            {"CBBD_API_KEY": self.key}, *self.single_season, "--offline"
        )
        self.assertEqual((exit_code, stdout), (1, ""))
        self.assertIn("offline CBBD cache does not exist", stderr)
        self.assertFalse(self.cache_dir.exists())
        self.https.assert_not_called()

    def test_corrupt_payload_stops_before_network_access(self):
        self.run_cli({"CBBD_API_KEY": self.key}, *self.single_season)
        with closing(sqlite3.connect(self.database)) as connection, connection:
            connection.execute("UPDATE payloads SET body = ?", (b"[{}]",))
        self.https.reset_mock()
        exit_code, stdout, stderr = self.run_cli({"CBBD_API_KEY": self.key}, *self.single_season)
        self.assertEqual((exit_code, stdout), (1, ""))
        self.assertIn("failed SHA-256 verification", stderr)
        self.https.assert_not_called()

    def test_cache_rejects_public_directory_and_paths_inside_git(self):
        self.cache_dir.mkdir()
        self.cache_dir.chmod(0o755)
        other_worktree = self.cache_dir.parent / "other_worktree"
        other_worktree.mkdir()
        (other_worktree / ".git").write_text("gitdir: /private/repo/.git/worktrees/other\n")
        for path, reason in (
            (self.cache_dir, "must be private"),
            (Path(diagnostic.__file__).resolve().parent, "outside Git worktrees"),
            (other_worktree / "cache", "outside Git worktrees"),
        ):
            with self.subTest(path=path):
                exit_code, stdout, stderr = self.run_cli(
                    {"CBBD_API_KEY": self.key}, *self.single_season, "--cache-dir", str(path)
                )
                self.assertEqual((exit_code, stdout), (1, ""))
                self.assertIn(reason, stderr)
        self.assertFalse((other_worktree / "cache").exists())
        self.https.assert_not_called()

    def test_result_cap_splits_into_disjoint_inclusive_queries(self):
        self.response.read.side_effect = [b"[{}, {}]", b'[{"id": 1}]', b'[{"id": 2}]']
        client = diagnostic.CbbdClient(self.key)
        start, end = diagnostic.window_boundaries(2019)[:2]
        with patch.object(diagnostic, "RESULT_CAP", 2):
            rows = diagnostic.fetch_window(client, "/games", 2019, start, end)
        self.assertEqual(rows, [{"id": 1}, {"id": 2}])
        targets = [call.args[1] for call in self.https.return_value.request.call_args_list]
        dates = [parse_qs(urlsplit(target).query) for target in targets]
        left_end = datetime.fromisoformat(dates[1]["endDateRange"][0])
        right_start = datetime.fromisoformat(dates[2]["startDateRange"][0])
        self.assertEqual(right_start - left_end, diagnostic.MILLISECOND)
        self.assertEqual(dates[0]["startDateRange"], dates[1]["startDateRange"])
        self.assertEqual(dates[0]["endDateRange"], dates[2]["endDateRange"])
        self.assertTrue(all(params["season"] == ["2019"] for params in dates))

    def test_shared_budget_stops_at_250_across_seasons_and_splits(self):
        def capped_windows():
            target = self.https.return_value.request.call_args.args[1]
            url = urlsplit(target)
            params = parse_qs(url.query)
            if url.path == "/games/teams" and params["season"] != ["2017"]:
                start = datetime.fromisoformat(params["startDateRange"][0])
                end = datetime.fromisoformat(params["endDateRange"][0])
                if (end - start).days >= 4:
                    return b"[{}]"
            return b"[]"

        self.response.read.side_effect = capped_windows
        with patch.object(diagnostic, "RESULT_CAP", 1):
            exit_code, stdout, stderr = self.run_cli({"CBBD_API_KEY": self.key})
        self.assertEqual((exit_code, stdout), (1, ""))
        self.assertIn("Request limit reached", json.loads(stderr)["error"])
        failure = json.loads(stderr)
        self.assertEqual(failure["api_calls"]["attempted_requests"], 250)
        self.assertGreater(failure["season"], 2017)
        self.assertEqual(self.https.return_value.request.call_count, 250)

    def test_custom_range_loads_local_reference_before_requests(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "reference.json"
            path.write_text(json.dumps({"2020": {
                "membership_source": "synthetic membership",
                "division_i_team_ids": [10, 20],
                "non_division_i_team_ids": [30],
            }}))
            args = ("--start-season", "2020", "--end-season", "2020", "--reference", str(path))
            exit_code, stdout, stderr = self.run_cli({"CBBD_API_KEY": self.key}, *args)
        self.assertEqual((exit_code, stderr), (0, ""))
        report = json.loads(stdout)
        self.assertEqual(report["api_calls"]["attempted_requests"], 13)
        self.assertEqual([item["season"] for item in report["seasons"]], [2020])
        self.assertEqual(report["seasons"][0]["membership_source"], "synthetic membership")

    def test_conflicting_membership_is_rejected_before_requests(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "reference.json"
            path.write_text(json.dumps({"2020": {
                "membership_source": "synthetic membership",
                "division_i_team_ids": [10, 20],
                "non_division_i_team_ids": [20],
            }}))
            args = ("--start-season", "2020", "--end-season", "2020", "--reference", str(path))
            exit_code, stdout, stderr = self.run_cli({"CBBD_API_KEY": self.key}, *args)
        self.assertEqual((exit_code, stdout), (1, ""))
        self.assertIn("conflicting Division I membership", json.loads(stderr)["error"])
        self.https.assert_not_called()

    def test_invalid_or_over_budget_range_stops_before_requests(self):
        for start, end in (("2026", "2017"), ("2000", "2026")):
            with self.subTest(start=start, end=end):
                with self.assertRaises(SystemExit) as error:
                    self.run_cli(
                        {"CBBD_API_KEY": self.key}, "--start-season", start, "--end-season", end
                    )
                self.assertEqual(error.exception.code, 2)
        self.https.assert_not_called()

    def test_holdout_and_older_eras_blocked_before_cache_or_transport(self):
        for year in ("2016", "2026", "2027"):
            for mode in ("--offline", "--refresh"):
                with self.subTest(year=year, mode=mode), patch.object(diagnostic, "CbbdCache") as cache:
                    with self.assertRaises(SystemExit):
                        self.run_cli({"CBBD_API_KEY": self.key},
                                     "--start-season", year, "--end-season", year, mode)
                    cache.assert_not_called()
        self.https.assert_not_called()

    def test_http_error_never_reads_body_or_retries(self):
        self.response.status = 429
        self.response.read.return_value = self.key.encode()
        exit_code, stdout, stderr = self.run_cli({"CBBD_API_KEY": self.key})
        self.assertEqual((exit_code, stdout), (1, ""))
        self.assertIn("HTTP 429", json.loads(stderr)["error"])
        self.assertEqual(json.loads(stderr)["api_calls"]["attempted_requests"], 1)
        self.response.read.assert_not_called()

    def test_transport_error_text_is_suppressed(self):
        self.https.return_value.request.side_effect = OSError(self.key)
        exit_code, stdout, stderr = self.run_cli({"CBBD_API_KEY": self.key})
        self.assertEqual((exit_code, stdout), (1, ""))
        self.assertIn("request or JSON decoding failed", json.loads(stderr)["error"])

    def test_missing_key_stops_before_any_request(self):
        exit_code, stdout, stderr = self.run_cli({})
        self.assertEqual((exit_code, stdout), (2, ""))
        self.assertIn("CBBD_API_KEY", stderr)
        self.https.assert_not_called()


if __name__ == "__main__":
    unittest.main()
