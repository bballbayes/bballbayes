"""Synthetic chronology and pinned-input checks for S04 replay."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from scripts.run_development_point_models import GRID, INNER, open_seasons, select
from scripts.s04_ratings import Game, Recipe
from scripts.s04_replay import Fold, History, Regime, Target, make_target, replay, s03


class ReplayTest(TestCase):
    def test_guard_rejects_holdout_before_opening_cache(self):
        with patch.object(s03, "CbbdCache", side_effect=AssertionError("Cache was opened")):
            with self.assertRaises(ValueError):
                list(open_seasons(Path("never-open"), {}, 2026))

    def test_grid_and_selection_coverage_and_ties(self):
        self.assertEqual(len(GRID), 54)
        self.assertEqual(len({recipe.key for recipe in GRID}), 54)
        values = {recipe: {year: [1.0] * 200 for year in INNER} for recipe in GRID}
        result = select(values)
        self.assertEqual(result["winner"]["family"], "A")
        self.assertEqual(result["winner"]["ridge"], 16)
        self.assertIsNone(result["winner"]["half_life"])
        self.assertEqual(result["challenger"]["family"], "M")
        values[GRID[0]][INNER[0]][0] = None
        values[GRID[1]][INNER[0]][1] = None
        result = select(values)
        self.assertIsNone(result["winner"])
        self.assertEqual(result["common_coverage"][INNER[0]], 0.99)
        values[GRID[1]][INNER[0]][2] = None
        result = select(values)
        self.assertEqual(result["common_coverage"][INNER[0]], 0.995)
        self.assertIsNotNone(result["winner"])

    def test_delayed_boxes_corrections_and_removals(self):
        tip = datetime(2022, 11, 25, 15, tzinfo=timezone.utc)
        targets = tuple(Target(s03.Occurrence(2023, 100 + i, 1, 2, tip + timedelta(days=i)),
                               "reconstructed_schedule", "neutral", {}) for i in range(4))
        first = targets[0].occurrence.cutoff.timestamp()
        base = History(first + 1, Game(1, 3, False, first - 86400, 70, 71, 61), {}, [])
        corrected = History(first + 1, Game(1, 3, False, first - 86400, 72, 75, 61), {}, [])
        fold = Fold(2023, "retrospective", 24, (), (
            Regime((1, 2, 3), (base,), targets[:2]),
            Regime((1, 2, 3), (corrected,), targets[2:3]),
            Regime((1, 2, 3), (), targets[3:]),
        ))

        class HistoryProbeSolver:
            def fit(self, rows, count, recipe, venue, block, active, prior, warm, pace, weight=1.0):
                state = list(prior)
                if pace:
                    evidence = sum(rows[i].weighted_response * weight for i in range(count))
                    state[0] = evidence / 10
                    state[-1] = -state[0]
                return state, [0] * 6

        rows = list(replay(HistoryProbeSolver(), fold, Recipe("M", None, 0, 1),
                           ((70, 1), 0, None, {})))
        self.assertEqual([row["history_end"] for row in rows], [0, 1, 1, 0])
        self.assertEqual(rows[0]["forecast"], rows[3]["forecast"])
        self.assertGreater(rows[2]["forecast"][0], rows[1]["forecast"][0])
        self.assertEqual(rows[0]["history"][0][0], 0)
        self.assertEqual(rows[1]["history"][0][0], 1)

    def test_missing_or_rescheduled_target_is_unavailable(self):
        tip = datetime(2022, 11, 25, 15, tzinfo=timezone.utc)
        occurrence = s03.Occurrence(2023, 123, 1, 2, tip)
        target = make_target(occurrence, None, {1, 2}, "verified")
        self.assertEqual(target.evidence, "target_schedule_unavailable")
        self.assertIsNone(target.venue)
        target = make_target(occurrence, {
            "season": 2023, "game_id": 123, "home_team_id": 1, "away_team_id": 2,
            "scheduled_tip_utc": s03.policy.utc_text(tip + timedelta(days=1)), "source": {"id": 1},
        }, {1, 2}, "retrospective")
        self.assertEqual(target.evidence, "target_schedule_changed")
        self.assertIsNone(target.venue)
