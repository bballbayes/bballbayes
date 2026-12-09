"""Known-answer arithmetic and as-of cache tests for S03.02."""

from contextlib import closing
from datetime import timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from scripts import cbbd_normalization as policy, run_development_baselines as baseline
from scripts.cbbd_cache import CbbdCache
from scripts.check_cbbd_coverage import API_ORIGIN, MILLISECOND, window_boundaries
from scripts.normalize_cbbd import NormalizationError
from test_normalize_cbbd import SEASON, TIP, box, game


class BaselineArithmeticTests(unittest.TestCase):
    def test_pooled_priors_symmetric_venue_and_cumulative_efficiency(self):
        league = baseline.League()
        league.add(80, 70, "home", 60)
        league.add(85, 75, "neutral", 80)
        league.add(72, 68, "unknown", None)
        priors = league.priors()
        self.assertEqual(priors, {
            "scoring_games": 3, "paired_games": 2, "known_home_games": 1,
            "score": 75, "margin_adjustment": 10, "pace": 70, "efficiency": 310 / 280,
        })
        home = baseline.TeamHistory()
        home.add(60, 75, 75)
        home.add(80, 80, 60)
        away = baseline.TeamHistory()
        away.add(50, 40, 50)
        prediction = baseline.forecasts(home, away, "home", priors)
        self.assertEqual(prediction["naive"], baseline.point_scores(80, 70))
        self.assertAlmostEqual(prediction["rolling"]["home"], 60 * (155 / 140 + 1) / 2 + 5)
        self.assertAlmostEqual(prediction["rolling"]["away"], 60 * (0.8 + 135 / 140) / 2 - 5)
        neutral = baseline.forecasts(home, away, "neutral", priors)
        self.assertEqual(neutral, baseline.forecasts(home, away, "unknown", priors))
        self.assertAlmostEqual(prediction["rolling"]["total"], neutral["rolling"]["total"])
        cold = baseline.forecasts(baseline.TeamHistory(), baseline.TeamHistory(), "neutral", priors)
        self.assertAlmostEqual(cold["rolling"]["home"], 77.5)
        self.assertAlmostEqual(cold["rolling"]["away"], 77.5)

    def test_metric_denominator_bias_distribution_and_missing_forecasts(self):
        rows = [
            {"label": baseline.point_scores(80, 70),
             "predictions": {"naive": baseline.point_scores(70, 74)}},
            {"label": baseline.point_scores(75, 65), "predictions": {"naive": None}},
        ]
        result = baseline.metrics(rows, "naive")
        self.assertEqual((result["targets"], result["scored"], result["missing"], result["coverage"]),
                         (2, 1, 1, 0.5))
        self.assertEqual(result["paired_team_score_mae"], 7)
        self.assertEqual(result["margin"]["bias"], -14)
        self.assertEqual(result["total"]["rmse"], 6)
        self.assertEqual(result["home"]["abs_error_quantiles"]["p95"], 10)
        self.assertIsNone(baseline.metrics(rows[1:], "naive")["paired_team_score_mae"])

    def test_holdout_season_rejected_before_any_sql_query(self):
        connection = Mock()
        with self.assertRaisesRegex(NormalizationError, "2017–2025"):
            baseline.Season(connection, 2026)
        connection.execute.assert_not_called()


class BaselineCacheTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "cache"
        self.connect = CbbdCache(self.path)
        self.addCleanup(self.connect.close)
        self.priors = {"score": 80, "margin_adjustment": 10, "pace": 70, "efficiency": 1.0}

    def save(self, endpoint, rows, at, all_windows=False):
        def write(params, records):
            self.connect.store(API_ORIGIN, endpoint, params, at, json.dumps(records).encode(), records)

        if endpoint == "/teams":
            write({"season": SEASON}, rows)
            return
        windows = window_boundaries(SEASON)
        for index, (start, end) in enumerate(zip(windows, windows[1:])):
            if index == 2 or all_windows:
                write({"season": SEASON, "startDateRange": start.isoformat(timespec="milliseconds"),
                       "endDateRange": (end - MILLISECOND).isoformat(timespec="milliseconds")},
                      rows if index == 2 else [])

    def test_round_trip_versions_and_neutralized_rolling_scores(self):
        target_tip = "2024-11-14T18:00:00Z"
        target = game(99, startDate=target_tip, status="scheduled", neutralSite=None)
        original = game(neutralSite=False)
        self.save("/teams", [{"id": 1}, {"id": 2}], "2024-11-07T12:00Z")
        self.save("/games", [original, target, game(34, homeTeamId=3)],
                  "2024-11-11T12:00Z", all_windows=True)
        self.save("/games/teams", [box(), box(2)], "2024-11-12T12:00Z", all_windows=True)
        # Later revisions change both the score and the target venue.
        self.save("/games", [{**original, "homePoints": 100},
                             {**target, "neutralSite": False, "status": "final"}],
                  "2024-11-17T12:00Z")
        season = baseline.Season(self.connect.connection, SEASON)
        labels, listed = season.view("snapshot")
        outcome = labels[99]
        self.assertEqual(outcome["venue"], "home")
        targets, _ = baseline.ordered_targets(labels, listed, SEASON)
        for mode, delay in (("verified", None), ("retrospective", 24)):
            rows = list(baseline.predict_targets(season, targets, mode, delay, self.priors, season.view))
            actual = next(row for row in rows if row["game_id"] == 99)
            self.assertEqual(actual["quality_flags"], ["unknown_venue"])
            self.assertEqual(actual["history_games"], [1, 1])
            self.assertAlmostEqual(actual["predictions"]["rolling"]["home"], 75)
            self.assertAlmostEqual(actual["predictions"]["rolling"]["away"], 79)
            self.assertEqual(actual["predictions"]["naive"], baseline.point_scores(80, 80))
        self.assertNotIn(34, {target.game_id for target, _ in targets})

    def test_box_delay_and_roster_gate_preserve_common_target(self):
        self.save("/teams", [{"id": 1}, {"id": 2}], "2024-11-14T12:00Z")
        target_tip = policy.utc_text(policy.utc_time(TIP) + timedelta(hours=45))
        target = game(99, startDate=target_tip, neutralSite=True)
        self.save("/games", [game(neutralSite=True), target, game(34, awayTeamId=3)],
                  "2024-11-15T12:00Z", all_windows=True)
        self.save("/games/teams", [box(), box(2)], "2024-11-15T12:00Z", all_windows=True)
        season = baseline.Season(self.connect.connection, SEASON)
        labels, listed = season.view("snapshot")
        targets, excluded = baseline.ordered_targets(labels, listed, SEASON)
        self.assertEqual(excluded, {"outside_season_list_cohort": 1})
        for mode, delay, expected in (("retrospective", 12, [1, 1]),
                                       ("retrospective", 24, [1, 1]),
                                       ("retrospective", 48, [0, 0]),
                                       ("verified", None, None)):
            rows = list(baseline.predict_targets(season, targets, mode, delay, self.priors, season.view))
            actual = next(row for row in rows if row["game_id"] == 99)
            self.assertEqual(actual["history_games"], expected)
            self.assertEqual(baseline.metrics(rows, "naive")["targets"], 2)

    def test_updates_replace_prior_box_version_and_remove_disappeared_game(self):
        early = game(98, status="scheduled", startDate="2024-11-13T18:00Z")
        revised = game(99, status="scheduled", startDate="2024-11-15T18:00Z")
        deleted = game(100, status="scheduled", startDate="2024-11-17T18:00Z")
        self.save("/teams", [{"id": 1}, {"id": 2}], "2024-11-07T12:00Z")
        self.save("/games", [game(neutralSite=True), early, revised, deleted],
                  "2024-11-12T12:00Z", all_windows=True)
        self.save("/games/teams", [box(), box(2)], "2024-11-12T12:00Z", all_windows=True)
        self.save("/games/teams", [box(fga=75), box(2, fga=75)], "2024-11-14T12:00Z")
        self.save("/games", [early, revised, deleted], "2024-11-16T12:00Z")
        season = baseline.Season(self.connect.connection, SEASON)
        priors = self.priors
        # Labels are supplied separately, and the explicit occurrences predate outcome availability.
        targets = [
            (baseline.Occurrence(SEASON, row["id"], 1, 2, policy.utc_time(row["startDate"])),
             {"home_points": 75, "away_points": 67, "source": {}})
            for row in (early, revised, deleted)
        ]
        rows = list(baseline.predict_targets(season, targets, "verified", None, priors, season.view))
        self.assertEqual([row["history_games"] for row in rows], [[1, 1], [1, 1], [0, 0]])
        # The 20 additional shot attempts change pace even though both sides use the same score.
        first, second = [season.view("verified", target.cutoff)[0][10]["possessions_estimated"]
                         for target, _ in targets[:2]]
        self.assertAlmostEqual(second - first, 20.0)


if __name__ == "__main__":
    unittest.main()
