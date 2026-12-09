"""Check native residual parity, artifact scoring, and chronological bank guards."""

from datetime import datetime, timezone
from itertools import chain
from pathlib import Path
from random import Random
import subprocess
from tempfile import TemporaryDirectory
import unittest

from scripts import evaluate_development as d04
from scripts.s05_probability import ResidualBank
from scripts.s05_residual_distribution import NativeBank, decode_pairs, packed_for_scores, score_draws
from scripts.s05_residual_inputs import residual_rows


class ResidualReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.library = Path(directory.name) / "residual.so"
        subprocess.run([
            "/usr/bin/g++", "-B/usr/bin/", "-std=c++17", "-O3", "-Wall", "-Wextra", "-Werror",
            "-shared", "-fPIC", "scripts/s05_residual_kernel.cpp", "-o", str(cls.library),
        ], check=True)

    def test_summaries_match_current_reference_across_boundary_and_tie_cases(self):
        cases = (
            [(2, 3, "home"), (3, 2, "home"), (-8, -9, "home"), (5, -6, "unknown")],
            [(2, 3, "neutral"), (3, 2, "neutral"), (-8, -9, "neutral"), (5, -6, "unknown")],
        )
        for errors in cases:
            bank = ResidualBank.center(errors)
            native = NativeBank(self.library, bank)
            for points, venue in (((2.1, 2.0), "home"), ((61.5, 60.5), "neutral"),
                                   ((70.2, 78.4), "unknown")):
                group, reports = native.setup(points, venue)
                for index, report in enumerate(reports):
                    independent = bool(index)
                    python = bank.for_game(points, venue).summarize(Random(37), 4, independent)
                    for name in ("home_win_probability", "away_win_probability"):
                        self.assertAlmostEqual(report[name], python[name], places=12)
                    for x, y in zip(report["reference_distribution_mean"], python["reference_distribution_mean"]):
                        self.assertAlmostEqual(x, y, places=10)
                    data = packed_for_scores(native.draw(points, group, independent, 315, 256))
                    self.assertEqual(data, packed_for_scores(native.draw(points, group, independent, 315, 256)))
                    self.assertTrue(all(h != a and min(h, a) >= 0 for h, a in decode_pairs(data)))

    def test_compressed_histogram_scoring_matches_frozen_evaluator(self):
        pairs = [[1, 0], [71, 69], [71, 69], [84, 62], [77, 78], [79, 63], [33, 37]]
        levels = {"0.80": .03, "0.95": .02}
        for actual in ([0, 4], [83, 62]):
            for p in (.02, .57, .97):
                expected = d04.probability_row(
                    {"label": actual, "forecasts": {"pair": {"score_draws": pairs,
                                                              "home_win_probability": p}}},
                    "pair", levels)
                actual_report = score_draws(actual, p, list(chain.from_iterable(pairs)), levels)
                for name in d04.COMPONENTS:
                    observed = actual_report["components"][name]
                    self.assertIsNotNone(observed.pop("width"))
                    self.assertAlmostEqual(observed.pop("crps"), expected["components"][name].pop("crps"),
                                           places=13)
                self.assertEqual(actual_report, expected)

    def test_bank_requires_eligible_outcome_and_rejects_occurrence_or_version_mismatch(self):
        cutoff = datetime(2022, 11, 1, 20, tzinfo=timezone.utc)
        game = {"outcome_timing": {"retrospective_eligible_at_utc": {"24": "2022-11-02T23:00:00Z"}},
                "home_points": 80, "away_points": 78, "source": {"version": "pinned"}}
        label = {"season": 2023, "game_id": "fixture", "cutoff_utc": cutoff.isoformat(),
                 "score": [80, 78], "source": game["source"], "home_team_id": "H", "away_team_id": "A"}
        row = {"game_id": "fixture", "forecast": [75, 72], "venue": "home"}
        self.assertEqual(list(residual_rows(2023, 24, {"fixture": game}, [label], [row]))[0]["error"], [5, 6])
        for wrong in ({**label, "source": {"version": "other"}}, {**label, "season": 2026},
                      {**label, "game_id": "other"}):
            with self.assertRaises(ValueError):
                list(residual_rows(2023, 24, {"fixture": game}, [wrong], [row]))
        game["outcome_timing"]["retrospective_eligible_at_utc"]["24"] = "2023-08-01T00:00:00Z"
        with self.assertRaises(ValueError):
            list(residual_rows(2023, 24, {"fixture": game}, [label], [row]))
