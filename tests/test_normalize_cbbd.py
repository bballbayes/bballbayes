from contextlib import closing
from datetime import timedelta
from hashlib import sha256
import json
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import cbbd_normalization as policy, check_cbbd_coverage, normalize_cbbd as normalizer
from scripts.cbbd_cache import CbbdCache
from scripts.check_cbbd_coverage import API_ORIGIN, MILLISECOND, window_boundaries

SEASON = 2025
OBSERVED = "2024-11-12T12:00:00+00:00"
CORRECTED = "2024-11-14T12:00:00+00:00"
TIP = "2024-11-10T18:00:00+00:00"
DEFAULT_CUTOFF = "2024-11-12T00:00:00+00:00"


def game(game_id=10, **updates):
    return {
        "id": game_id, "season": SEASON, "status": "final", "seasonType": "regular",
        "startDate": TIP, "startTimeTbd": False, "homeTeamId": 1, "awayTeamId": 2,
        "homePoints": 80, "awayPoints": 74,
        "homePeriodPoints": [40, 40], "awayPeriodPoints": [36, 38],
        **updates,
    }


def box(team=1, game_id=10, *, fga=55, fta=15, orb=10, turnovers=12, reported=64, minutes=40):
    return {
        "gameId": game_id, "season": SEASON, "teamId": team, "opponentId": 2 if team == 1 else 1,
        "gameMinutes": minutes,
        "teamStats": {
            "fieldGoals": {"attempted": fga, "made": 24},
            "freeThrows": {"attempted": fta}, "rebounds": {"offensive": orb},
            "turnovers": {"total": turnovers}, "possessions": reported,
        },
    }


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


class NormalizationTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.cache = root / "source"
        self.output = root / "normalized"

    def capture(self, cache, endpoint, season, start, end, rows, receipt=OBSERVED):
        params = {
            "season": season,
            "startDateRange": start.isoformat(timespec="milliseconds"),
            "endDateRange": (end - MILLISECOND).isoformat(timespec="milliseconds"),
        }
        return cache.store(API_ORIGIN, endpoint, params, receipt, json.dumps(rows).encode(), rows)

    def seed(self, games=None, boxes=None, *, receipt=OBSERVED, season=SEASON):
        if games is None:
            games = [game()]
        if boxes is None:
            boxes = [box(), box(2, fga=60, fta=12, orb=8, turnovers=11, reported=0)]
        windows = window_boundaries(season)
        with closing(CbbdCache(self.cache)) as cache:
            for endpoint, records in zip(normalizer.ENDPOINTS, (games, boxes)):
                for index, (start, end) in enumerate(zip(windows, windows[1:])):
                    self.capture(cache, endpoint, season, start, end, records if index == 2 else [], receipt)
            # The provider roster has no authority to classify membership.
            cache.store(API_ORIGIN, "/teams", {"season": season}, receipt, b'[{"id": 1}]', [{"id": 1}])

    def append(self, endpoint, rows, receipt=CORRECTED):
        windows = window_boundaries(SEASON)
        with closing(CbbdCache(self.cache)) as cache:
            return self.capture(cache, endpoint, SEASON, windows[2], windows[3], rows, receipt)

    def run_normalization(self, mode="snapshot", cutoff=None, delay=24):
        settings = normalizer.Options(SEASON, SEASON, mode, policy.utc_time(cutoff), delay)
        return normalizer.normalize(self.cache, self.output, settings)

    def datasets(self, mode="snapshot", cutoff=None, delay=24):
        bundle, _, summaries = self.run_normalization(mode, cutoff, delay)
        return (*(read_jsonl(bundle / name) for name in normalizer.DATASETS), summaries[0])

    def test_approved_estimator_preserves_reported_values_and_source_lineage(self):
        self.seed()
        games, teams, issues, summary = self.datasets()
        match, = games
        home, away = teams
        self.assertEqual(match["possessions_estimated"], 65.94)
        self.assertEqual([r["possessions_estimated"] for r in teams], [65.94, 65.94])
        self.assertEqual([r["possessions_estimated_own"] for r in teams], [63.6, 68.28])
        self.assertEqual([r["possessions_reported"] for r in teams], [64, 0])
        self.assertEqual(home["estimate_minus_reported"], 1.94)
        self.assertIsNone(away["estimate_minus_reported"])
        self.assertEqual(away["reported_possessions_status"], "invalid")
        self.assertEqual(match["possession_box_sources"], [r["source"] for r in teams])
        self.assertEqual(len(match["source"]["record_sha256"]), 64)
        self.assertEqual(match["shared_possession_timing"]["verified_available_by_utc"],
                         "2024-11-12T12:00:00.000000+00:00")
        self.assertIsNone(match["outcome_timing"]["verified_source_available_at_utc"])
        self.assertEqual(match["forecast_input_cutoff_utc"], "2024-11-10T17:00:00.000000+00:00")
        self.assertEqual(match["publication_deadline_utc"], "2024-11-10T17:30:00.000000+00:00")
        self.assertEqual(match["matchup_membership"], "unknown_membership")
        self.assertFalse(match["forecast_scope_eligible"])
        self.assertEqual(match["training_scope"], "withheld_unknown_membership")
        self.assertEqual(match["countability"], "unverified")
        self.assertEqual(summary["verified_division_i_games"], 0)
        self.assertEqual(summary["shared_possession_estimates"], 1)
        self.assertEqual(issues, [])

    def test_overtime_keeps_full_game_total_and_derives_per_40(self):
        self.seed(
            [game(homePeriodPoints=[35, 32, 13], awayPeriodPoints=[34, 33, 7])],
            [box(minutes=45), box(2, minutes=45)],
        )
        games, teams, _, summary = self.datasets()
        self.assertEqual(games[0]["game_minutes"], 45)
        self.assertEqual(games[0]["overtime_periods"], 1)
        self.assertEqual(games[0]["possessions_estimated"], 63.6)
        self.assertAlmostEqual(games[0]["possessions_per_40"], 63.6 * 40 / 45)
        self.assertAlmostEqual(teams[0]["points_per_40"], 80 * 40 / 45)
        self.assertEqual(summary["overtime_games"], 1)

    def test_inconsistent_or_missing_duration_does_not_block_full_game_estimate(self):
        self.seed(
            [game(homePeriodPoints=[35, 32, 13], awayPeriodPoints=[34, 33, 7])],
            [box(minutes=45), box(2, minutes=40)],
        )
        games, teams, _, _ = self.datasets()
        self.assertIn("inconsistent_game_minutes", games[0]["quality_flags"])
        self.assertEqual(games[0]["overtime_periods"], 1)
        self.assertIsNone(games[0]["game_minutes"])
        self.assertIsNone(teams[0]["possessions_per_40"])
        self.assertEqual(games[0]["possessions_estimated"], 63.6)
        self.append("/games/teams", [box(minutes=45), box(2, minutes=None)])
        games, _, _, _ = self.datasets()
        self.assertIn("missing_game_minutes", games[0]["quality_flags"])

    def test_overtime_periods_must_tie_before_each_extra_period(self):
        self.seed(
            [game(homePeriodPoints=[35, 31, 14], awayPeriodPoints=[34, 33, 7])],
            [box(minutes=45), box(2, minutes=45)],
        )
        games, _, _, _ = self.datasets()
        self.assertIn("inconsistent_overtime_scores", games[0]["quality_flags"])
        self.assertIsNone(games[0]["game_minutes"])
        self.assertIsNone(games[0]["overtime_periods"])

    def test_missing_inputs_withhold_shared_estimate_and_preserve_zero(self):
        self.seed(boxes=[box(fta=0, reported=None), box(2, orb=None)])
        games, teams, _, _ = self.datasets()
        self.assertIsNone(games[0]["possessions_estimated"])
        self.assertEqual(teams[0]["possession_inputs"]["fta"], 0)
        self.assertEqual(teams[0]["possessions_estimated_own"], 57)
        self.assertIsNone(teams[1]["possession_inputs"]["orb"])
        self.assertIn("orb_missing", teams[1]["quality_flags"])
        self.assertEqual(teams[0]["reported_possessions_status"], "missing")

    def test_invalid_and_contradictory_counts_are_flagged(self):
        home = box(fga=20, fta=2.5, orb=-1, turnovers="2", reported=float("nan"))
        self.seed(boxes=[home, box(2)])
        games, teams, _, _ = self.datasets()
        self.assertIsNone(games[0]["possessions_estimated"])
        self.assertEqual(set(teams[0]["quality_flags"]), {
            "fieldGoals_made_exceeds_attempts", "fta_invalid", "orb_invalid",
            "turnovers_invalid", "reported_possessions_invalid",
        })
        self.assertIsNone(teams[0]["possessions_reported"])
        self.assertTrue(all(value is None for value in teams[0]["possession_inputs"].values()))

    def test_nonpositive_estimate_is_withheld_and_large_differences_are_reviewed(self):
        self.seed(
            [game(), game(11)],
            [box(orb=200), box(2), box(game_id=11, reported=53.44, fta=1, fga=61),
             box(2, game_id=11, reported=100, fta=1, fga=51)],
        )
        games, teams, _, _ = self.datasets()
        self.assertIn("nonpositive_team_possession_estimate", teams[0]["quality_flags"])
        self.assertIsNone(games[0]["possessions_estimated"])
        self.assertEqual(games[1]["possessions_estimated"], 58.44)
        self.assertIn("team_possession_estimates_disagree", games[1]["quality_flags"])
        self.assertIn("team_reported_possessions_disagree", games[1]["quality_flags"])
        self.assertIn("reported_possessions_disagree_with_estimate", teams[3]["quality_flags"])

    def test_reciprocal_identity_and_unmatched_boxes_are_auditable(self):
        incorrect = {**box(2), "opponentId": 77}
        self.seed(boxes=[box(), incorrect, box(1, 99), {**box(), "teamId": "invalid"}])
        games, teams, issues, summary = self.datasets()
        self.assertEqual([r["team_id"] for r in teams], [1])
        self.assertIsNone(games[0]["possessions_estimated"])
        self.assertIn("away_box_opponent_id_mismatch", games[0]["quality_flags"])
        self.assertEqual(summary["issues"], {
            "invalid_record_key": 1, "opponent_id_mismatch": 1, "unmatched_team_box": 1,
        })
        self.assertTrue(all(issue["source_versions"][0]["observations"] for issue in issues))

    def test_incomplete_and_administrative_games_withhold_postgame_statistics(self):
        games_input = [
            game(10, status="postponed"), game(11, status="cancelled"),
            game(12, status="suspended"), game(13, status="scheduled"),
            game(14, awayPoints=None), game(15, gameNotes="Administrative forfeit"),
            game(16, awayTeamId=1),
        ]
        self.seed(games_input, [box(side, identifier) for identifier in range(10, 17) for side in (1, 2)])
        games, teams, _, summary = self.datasets()
        self.assertEqual(summary["valid_final_results"], 0)
        self.assertEqual([g["status"] for g in games[:4]], ["postponed", "cancelled", "suspended", "scheduled"])
        self.assertIn("invalid_final_scores", games[4]["quality_flags"])
        self.assertIn("administrative_result_review", games[5]["quality_flags"])
        self.assertIn("unresolved_participants", games[6]["quality_flags"])
        self.assertTrue(all(r["final_points"] is None and r["possessions_reported"] is None for r in teams))
        self.assertTrue(all(r["possessions_estimated"] is None for r in games))

    def test_exhibitions_and_unknown_phases_remain_out_of_scope(self):
        self.seed([game(10, gameNotes="Exhibition"), game(11, seasonType="unknown")], boxes=[])
        games, _, _, _ = self.datasets()
        self.assertEqual(games[0]["countability"], "exhibition_or_scrimmage")
        self.assertIn("unverified_competition_phase", games[1]["quality_flags"])
        self.assertTrue(all(not g["scored_target_scope_eligible"] for g in games))

    def test_retrospective_delays_apply_at_the_cutoff_boundary(self):
        self.seed()
        early, early_teams, _, _ = self.datasets("retrospective", "2024-11-11T23:59:59+00:00")
        self.assertIsNone(early[0]["home_points"])
        self.assertIsNone(early_teams[0]["possessions_estimated_own"])
        on_time, _, _, _ = self.datasets("retrospective", DEFAULT_CUTOFF)
        self.assertEqual(on_time[0]["home_points"], 80)
        self.assertEqual(on_time[0]["outcome_timing"]["proxy_completion_utc"], "2024-11-11T00:00:00.000000+00:00")
        twelve, _, _, _ = self.datasets("retrospective", "2024-11-11T12:00:00+00:00", 12)
        self.assertIsNotNone(twelve[0]["possessions_estimated"])
        forty_eight, _, _, _ = self.datasets("retrospective", DEFAULT_CUTOFF, 48)
        self.assertIsNone(forty_eight[0]["possessions_estimated"])

    def test_unreliable_tip_and_resumed_game_block_completion_proxy(self):
        self.seed(
            [game(10, startTimeTbd=True), game(11, gameNotes="Resumed after suspension")],
            [box(side, game_id) for game_id in (10, 11) for side in (1, 2)],
        )
        games, _, _, _ = self.datasets("retrospective", CORRECTED)
        self.assertTrue(all(g["home_points"] is None for g in games))
        self.assertTrue(all("completion_proxy_unavailable" in g["quality_flags"] for g in games))
        self.assertIsNone(games[0]["forecast_input_cutoff_utc"])
        self.assertIn("completion_timing_review", games[1]["quality_flags"])
        verified, _, _, _ = self.datasets("verified", CORRECTED)
        self.assertTrue(all(g["home_points"] == 80 for g in verified))

    def test_verified_cutoff_requires_exact_boxes_and_final_schedule(self):
        self.seed(boxes=[], receipt=OBSERVED)
        self.append("/games/teams", [box(), box(2)], CORRECTED)
        early, _, _, _ = self.datasets("verified", DEFAULT_CUTOFF)
        self.assertEqual(early, [])
        partial, teams, _, _ = self.datasets("verified", OBSERVED)
        self.assertEqual(partial[0]["home_points"], 80)
        self.assertIsNone(partial[0]["possessions_estimated"])
        self.assertEqual(teams, [])
        verified, _, _, _ = self.datasets("verified", CORRECTED)
        self.assertEqual(verified[0]["possessions_estimated"], 63.6)
        self.assertEqual(verified[0]["shared_possession_timing"]["verified_available_by_utc"],
                         "2024-11-14T12:00:00.000000+00:00")

    def test_pregame_box_cannot_borrow_evidence_from_later_recapture(self):
        self.seed(games=[], boxes=[], receipt="2024-11-10T08:00:00+00:00")
        self.append("/games", [game()], OBSERVED)
        self.append("/games/teams", [box(), box(2)], "2024-11-10T16:00:00+00:00")
        self.append("/games/teams", [box(), box(2)], CORRECTED)
        for mode in ("verified", "retrospective"):
            with self.subTest(mode=mode):
                games, teams, _, _ = self.datasets(mode, OBSERVED)
                self.assertIsNone(games[0]["possessions_estimated"])
                self.assertIn("box_observed_before_recorded_start", teams[0]["quality_flags"])
        verified, _, _, _ = self.datasets("verified", CORRECTED)
        self.assertEqual(verified[0]["possessions_estimated"], 63.6)

    def test_box_score_contradiction_withholds_estimate_without_altering_result(self):
        home = box()
        home["teamStats"]["points"] = {"total": 60}
        self.seed(boxes=[home, box(2)])
        games, teams, _, _ = self.datasets()
        self.assertIn("box_points_disagree_with_final_score", teams[0]["quality_flags"])
        self.assertEqual(games[0]["home_points"], 80)
        self.assertEqual(teams[0]["possessions_reported"], 64)
        self.assertIsNone(games[0]["possessions_estimated"])

    def test_later_correction_preserves_original_as_of_and_bundle(self):
        self.seed()
        original, _, _ = self.run_normalization()
        correction = game(homePoints=82, homePeriodPoints=[40, 42])
        self.append("/games", [correction])
        self.append("/games/teams", [box(), box(2, fga=80)])
        latest_bundle, _, _ = self.run_normalization()
        self.assertNotEqual(original, latest_bundle)
        latest = read_jsonl(latest_bundle / "games.jsonl")[0]
        self.assertEqual(latest["home_points"], 82)
        self.assertEqual(len(latest["source_versions"]), 2)
        self.assertEqual(read_jsonl(original / "games.jsonl")[0]["home_points"], 80)
        for mode, cutoff in (("verified", OBSERVED), ("retrospective", DEFAULT_CUTOFF)):
            with self.subTest(mode=mode):
                earlier, _, _, _ = self.datasets(mode, cutoff)
                self.assertEqual(earlier[0]["home_points"], 80)
                self.assertEqual(earlier[0]["possessions_estimated"], 65.94)
                self.assertEqual(len(earlier[0]["source_versions"]), 1)

    def test_duplicate_lineage_and_same_capture_conflicts(self):
        self.seed()
        duplicate_id = self.append("/games", [game(), game()])
        games, _, issues, _ = self.datasets()
        self.assertEqual(issues, [])
        observations = games[0]["source"]["observations"]
        self.assertEqual(len(observations), 3)
        self.assertEqual(observations[-1], {"capture_id": duplicate_id, "row_index": 1})
        self.append("/games", [game(), game(homePoints=72)], "2024-11-15T12:00:00+00:00")
        games, teams, issues, _ = self.datasets()
        self.assertFalse(games[0]["final_result_valid"])
        self.assertEqual(teams, [])
        self.assertIn("conflicting_source_versions", {issue["reason"] for issue in issues})

    def test_disappeared_fixture_is_preserved_without_a_cancelled_status(self):
        self.seed()
        self.append("/games", [])
        games, teams, issues, _ = self.datasets()
        self.assertIsNone(games[0]["status"])
        self.assertEqual(teams, [])
        self.assertIn("absent_from_complete_schedule", {issue["reason"] for issue in issues})
        verified, _, _, _ = self.datasets("verified", OBSERVED)
        self.assertEqual(verified[0]["status"], "final")

    def test_capped_capture_keeps_lineage_while_using_complete_leaf(self):
        self.seed()
        windows = window_boundaries(SEASON)
        start, end = windows[2:4]
        middle = start + ((end - start) // MILLISECOND // 2) * MILLISECOND
        parent = self.append("/games", [game(), game(99), game(99)])
        with closing(CbbdCache(self.cache)) as cache:
            leaf = self.capture(cache, "/games", SEASON, start, middle, [game()], CORRECTED)
            self.capture(cache, "/games", SEASON, middle, end, [], CORRECTED)
        with patch.object(normalizer, "RESULT_CAP", 3), patch.object(check_cbbd_coverage, "RESULT_CAP", 3):
            games, _, issues, _ = self.datasets()
        self.assertEqual(games[0]["source"]["observations"][-2:], [
            {"capture_id": parent, "row_index": 0}, {"capture_id": leaf, "row_index": 0},
        ])
        self.assertIn("capped_only_record", {issue["reason"] for issue in issues})

    def test_deterministic_bundle_private_permissions_and_raw_cache_bytes(self):
        self.seed()
        raw_path = self.cache / "responses.sqlite3"
        original = sha256(raw_path.read_bytes()).hexdigest()
        first, reused, summary = self.run_normalization()
        second, reused_second, summary_second = self.run_normalization()
        self.assertFalse(reused)
        self.assertTrue(reused_second)
        self.assertEqual((first, summary), (second, summary_second))
        self.assertEqual(sha256(raw_path.read_bytes()).hexdigest(), original)
        manifest = json.loads((first / "manifest.json").read_text())
        self.assertEqual(sha256((first / "manifest.json").read_bytes()).hexdigest(), first.name)
        self.assertEqual(len(manifest["source_captures"]), 12)
        self.assertEqual(manifest["source_captures"][0]["request_params"]["season"], SEASON)
        self.assertEqual(stat.S_IMODE(first.stat().st_mode), 0o700)
        for name in (*normalizer.DATASETS, "manifest.json"):
            self.assertEqual(stat.S_IMODE((first / name).stat().st_mode), 0o600)
        (first / "games.jsonl").write_text("tampered\n")
        with self.assertRaisesRegex(normalizer.NormalizationError, "integrity"):
            self.run_normalization()

    def test_cli_replays_synthetic_cache_identically(self):
        self.seed()
        script = Path(normalizer.__file__).resolve()
        command = [
            sys.executable, str(script), "--start-season", str(SEASON), "--end-season", str(SEASON),
            "--cache-dir", str(self.cache), "--output-dir", str(self.output),
        ]
        reports = []
        for _ in range(2):
            result = subprocess.run(command, capture_output=True, text=True, check=True)
            reports.append(json.loads(result.stdout))
        first, second = reports
        self.assertFalse(first["reused"])
        self.assertTrue(second["reused"])
        self.assertEqual(first["bundle"], second["bundle"])
        self.assertEqual(first["seasons"], second["seasons"])
        bundle = Path(first["bundle"])
        game_record, = read_jsonl(bundle / "games.jsonl")
        self.assertEqual(game_record["possessions_estimated"], 65.94)
        self.assertEqual(first["seasons"][0]["team_games"], 2)

    def test_missing_or_tampered_cache_never_publishes_partial_bundle(self):
        with closing(CbbdCache(self.cache)):
            pass
        with self.assertRaisesRegex(normalizer.NormalizationError, "Missing cached"):
            self.run_normalization()
        self.assertEqual(list(self.output.iterdir()), [])
        self.seed()
        with closing(CbbdCache(self.cache)) as cache, cache.connection:
            cache.connection.execute("UPDATE record_observations SET record_sha256='tampered'")
        with self.assertRaisesRegex(normalizer.NormalizationError, "SHA-256"):
            self.run_normalization()
        self.assertEqual(list(self.output.iterdir()), [])

    def test_outside_worktree_output_and_holdout_guard(self):
        self.seed()
        options = normalizer.Options(SEASON, 2026)
        with patch.object(normalizer, "CbbdCache") as cache:
            with self.assertRaisesRegex(normalizer.NormalizationError, "2017–2025"):
                normalizer.normalize(self.cache, self.output, options)
            cache.assert_not_called()
        with self.assertRaisesRegex(normalizer.NormalizationError, "outside Git"):
            normalizer.normalize(self.cache, Path(__file__).parent / "ignored-output",
                                 normalizer.Options(SEASON, SEASON))
        with self.assertRaisesRegex(normalizer.NormalizationError, "separate directories"):
            normalizer.normalize(self.cache, self.cache / "derived", normalizer.Options(SEASON, SEASON))
        self.seed([game(season=2026)], boxes=[], season=2026)
        with patch.object(normalizer, "read_observations", wraps=normalizer.read_observations) as reader:
            self.run_normalization()
        self.assertEqual(reader.call_count, 12)
        self.assertTrue(all(json.loads(call.args[1].params_json)["season"] == SEASON
                            for call in reader.call_args_list))

    def test_documented_completion_precedes_proxy_in_timing_policy(self):
        tip = policy.utc_time(TIP)
        completion = tip + timedelta(hours=2)
        timing = policy.availability(tip, policy.utc_time(OBSERVED), proxy_allowed=True,
                                     documented_completion=completion)
        self.assertIsNone(timing.proxy_completion)
        self.assertEqual(timing.eligible_at("retrospective", 24), completion + timedelta(hours=24))


if __name__ == "__main__":
    unittest.main()
