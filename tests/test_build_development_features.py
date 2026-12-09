"""Verify leakage boundaries through the real normalizer and synthetic cache."""

from contextlib import closing
from datetime import timedelta
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from scripts import build_development_features as features, cbbd_normalization as policy
from scripts import normalize_cbbd as normalizer
from scripts.cbbd_cache import CbbdCache
from scripts.check_cbbd_coverage import API_ORIGIN, MILLISECOND, window_boundaries
from test_normalize_cbbd import OBSERVED, SEASON, TIP, box, game


class DevelopmentFeaturesTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.cache = root / "cache"
        self.output = root / "normalized"
        self.target = features.Occurrence(SEASON, 99, 1, 2, policy.utc_time("2024-11-14T18:00Z"))

    def target_game(self, **changes):
        row = game(99, status="scheduled", startDate=policy.utc_text(self.target.tip))
        return {**row, **changes}

    def capture(self, endpoint, records, observed, all_windows=False, season=SEASON):
        windows = window_boundaries(season)
        with closing(CbbdCache(self.cache)) as cache:
            for index, (start, end) in enumerate(zip(windows, windows[1:])):
                if index == 2 or all_windows:
                    rows = records if index == 2 else []
                    cache.store(API_ORIGIN, endpoint, {
                        "season": season, "startDateRange": start.isoformat(timespec="milliseconds"),
                        "endDateRange": (end - MILLISECOND).isoformat(timespec="milliseconds"),
                    }, observed, json.dumps(rows).encode(), rows)

    def seed(self, *games):
        self.capture("/games", [self.target_game(), *games], OBSERVED, all_windows=True)
        self.capture("/games/teams", [box(), box(2)], OBSERVED, all_windows=True)

    def bundle(self, mode, delay=24):
        cutoff = None if mode == "snapshot" else self.target.cutoff
        options = normalizer.Options(SEASON, SEASON, mode, cutoff, delay)
        return normalizer.normalize(self.cache, self.output, options)[0]

    def snapshot(self, mode, delay=24):
        return features.build_features(self.bundle(mode, delay), self.target, "synthetic", mode, delay)

    def test_verified_history_excludes_target_future_and_late_correction(self):
        self.seed(game(), game(12, startDate="2024-11-15T18:00Z"), game(13, startTimeTbd=True),
                  game(14, gameNotes="exhibition"))
        self.capture("/games", [self.target_game(startDate="2024-11-16T18:00Z"),
                                game(homePoints=89)], "2024-11-17T18:00:00Z")
        snapshot = self.snapshot("verified")
        history, = snapshot["history"]["home"]["same_season"]
        self.assertEqual((history["game_id"], history["points_for"], history["possessions"]),
                         (10, 80, 63.6))
        self.assertNotIn("quality_flags", history)
        self.assertNotIn("outcome_timing", history)
        self.assertEqual(snapshot["target_schedule_status"], "captured_by_cutoff")
        self.assertEqual(snapshot["target"]["scheduled_tip_utc"], policy.utc_text(self.target.tip))
        self.assertFalse(snapshot["release_eligible"])
        self.assertEqual(snapshot["audit"]["excluded_games"], {
            "at_or_after_cutoff": 1, "exhibition_or_scrimmage": 1,
            "target_occurrence": 1, "unknown_prior_tip": 1,
        })
        audit = snapshot["audit"]
        self.assertEqual(audit["input_games"],
                         audit["eligible_history_games"] + sum(audit["excluded_games"].values()))

    def test_verified_score_available_with_delayed_box_and_separate_label(self):
        self.capture("/games", [self.target_game(), game()], OBSERVED, all_windows=True)
        self.capture("/games/teams", [box(), box(2)], "2024-11-15T18:00Z", all_windows=True)
        snapshot = self.snapshot("verified")
        row, = snapshot["history"]["away"]["same_season"]
        self.assertEqual(row["points_for"], 74)
        self.assertIsNone(row["possessions"])
        self.assertNotIn("home_points", snapshot["target"])
        self.capture("/games", [self.target_game(status="final"), game()], "2024-11-15T18:00Z")
        final_bundle = self.bundle("snapshot")
        label = features.read_outcome_label(final_bundle, self.target, "synthetic")
        self.assertEqual((label["home_points"], label["away_points"]), (80, 74))
        self.assertFalse(label["release_eligible"])
        with self.assertRaisesRegex(ValueError, "mode"):
            features.build_features(final_bundle, self.target, "synthetic", "verified", 24)

    def test_retrospective_delay_and_same_day_completion(self):
        self.target = features.Occurrence(SEASON, 99, 1, 2, policy.utc_time(TIP) + timedelta(hours=27))
        self.seed(game(), game(12, startDate=policy.utc_text(self.target.tip - timedelta(hours=4))),
                  game(13, gameNotes="game suspended and later resumed"),
                  game(14, startDate=policy.utc_text(self.target.tip - timedelta(hours=42))))
        for delay, expected in ((12, [14, 10]), (24, [14]), (48, [])):
            with self.subTest(delay=delay):
                snapshot = self.snapshot("retrospective", delay)
                self.assertEqual(snapshot["target_schedule_status"], "reconstructed_schedule")
                self.assertEqual([row["game_id"] for row in snapshot["history"]["home"]["same_season"]],
                                 expected)
        strict = self.snapshot("verified")
        self.assertEqual(strict["target_schedule_status"], "target_schedule_unavailable")

    def test_target_tip_mismatch_withholds_features(self):
        self.capture("/games", [self.target_game(startDate="2024-11-16T18:00Z"), game()],
                     OBSERVED, all_windows=True)
        self.capture("/games/teams", [box(), box(2)], OBSERVED, all_windows=True)
        snapshot = self.snapshot("verified")
        self.assertEqual(snapshot["target_schedule_status"], "target_schedule_changed")
        self.assertEqual(snapshot["audit"]["eligible_history_games"], 0)
        self.assertEqual(snapshot["history"]["home"]["same_season"], [])

    def test_prior_season_observations_remain_separate_from_current_history(self):
        self.seed()
        previous = SEASON - 1
        self.capture("/games", [game(99, season=previous, startDate="2023-11-15T18:00Z")],
                     "2023-11-17T12:00Z", season=previous)
        options = normalizer.Options(previous, SEASON, "verified", self.target.cutoff)
        bundle, _, _ = normalizer.normalize(self.cache, self.output, options)
        snapshot = features.build_features(bundle, self.target, "synthetic", "verified", 24)
        history = snapshot["history"]["home"]
        self.assertEqual(history["same_season"], [])
        prior, = history["prior_seasons"]
        self.assertEqual((prior["season"], prior["game_id"], prior["points_for"]), (previous, 99, 80))
        self.assertIsNone(prior["possessions"])

    def cli(self, bundle, output, season=SEASON):
        return subprocess.run([
            sys.executable, str(Path(features.__file__).resolve()), "--bundle", str(bundle),
            "--output", str(output), "--profile", "synthetic", "--mode", "verified",
            "--season", str(season), "--game-id", "99", "--home-team", "1", "--away-team", "2",
            "--tip", policy.utc_text(self.target.tip),
        ], text=True, capture_output=True)

    def test_cli_rejects_holdout_before_access_and_reproduces_output(self):
        missing = self.output / "missing"
        destination = self.output.parent / "features"
        result = self.cli(missing, destination / "holdout.json", 2026)
        self.assertIn("development ending year", result.stderr)
        self.assertFalse(destination.exists())
        self.seed(game())
        bundle = self.bundle("verified")
        first, second = destination / "first.json", destination / "second.json"
        for output in (first, second):
            result = self.cli(bundle, output)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(first.read_bytes(), second.read_bytes())
        games = bundle / "games.jsonl"
        games.write_bytes(games.read_bytes().replace(b'"home_points":80', b'"home_points":81'))
        # A changed file must fail even when its manifest and directory name remain pinned.
        result = self.cli(bundle, destination / "tampered.json")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("integrity verification", result.stderr)
        self.assertFalse((destination / "tampered.json").exists())


if __name__ == "__main__":
    unittest.main()
