"""Known-answer and numerical checks for S04's two rating links."""

from itertools import combinations, permutations
from math import log, sqrt
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from scripts.s04_ratings import (
    Game, Ratings, Recipe, SeasonFit, Solver, anchors, fit_venue, graph_diagnostics, matchup,
)


class RatingsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        library = Path(directory.name) / "solver.so"
        subprocess.run([
            "/usr/bin/g++", "-B/usr/bin/", "-std=c++17", "-O3", "-Wall", "-Wextra", "-Werror",
            "-shared", "-fPIC", "scripts/s04_solver.cpp", "-o", str(library),
        ], check=True)
        cls.solver = Solver(library)

    def test_conditional_components_and_symmetric_venue(self):
        home, away = (0.1, 0.2, 0.03), (0.08, -0.1, 0.01)
        for family in ("A", "M"):
            with self.subTest(link=family):
                league = 70, 1.02
                neutral = matchup(family, league, 0, home, away)
                swapped = matchup(family, league, 0, away, home)
                self.assertEqual(neutral, (swapped[0], swapped[2], swapped[1]))
                at_home = matchup(family, league, 0.08, home, away)
                self.assertEqual(neutral[0], at_home[0])
                if family == "A":
                    self.assertAlmostEqual(at_home[1] + at_home[2], neutral[1] + neutral[2])
                    self.assertAlmostEqual(neutral[0], 71.4)
                    self.assertAlmostEqual(neutral[1], 1.224)
                else:
                    self.assertAlmostEqual(at_home[1] * at_home[2], neutral[1] * neutral[2])
                    self.assertGreater(at_home[1] + at_home[2], neutral[1] + neutral[2])

    def test_disconnected_and_venue_rank(self):
        graph = [Game(1, 2, True, 0, 65, 66, 65), Game(3, 4, True, 0, 65, 66, 65)]
        diagnostic = graph_diagnostics((1, 2, 3, 4), graph)
        self.assertEqual(diagnostic["pace_centered_nullity"], 2)
        self.assertEqual(diagnostic["rate_centered_nullity"], 3)
        self.assertFalse(diagnostic["venue_identified"])
        recipe = Recipe("A", None, 0, 1)
        self.assertEqual(fit_venue(self.solver, [((1, 2, 3, 4), graph)], (65, 1), recipe)[0], 0)
        graph.append(Game(1, 2, False, 0, 65, 60, 61))
        self.assertTrue(graph_diagnostics((1, 2, 3, 4), graph)["venue_identified"])

    def test_additive_projection_includes_unplayed_pairs_and_rating_display(self):
        pace, _ = self.solver.project_prior([-4, -3, 1, 6], 4, True, 0.4)
        rates, count = self.solver.project_prior([-4, -3, 1, 6, 4, -8, 1, 3], 4, False, 0.4)
        self.assertGreater(count, 0)
        offense, defense = rates[:4], rates[4:]
        for component in (pace, offense, defense):
            self.assertAlmostEqual(sum(component), 0, places=8)
        for i, j in combinations(range(4), 2):
            self.assertGreaterEqual(1 + (pace[i] + pace[j]) / 2 + 1e-8, 0.1)
        for i, j in permutations(range(4), 2):
            self.assertGreaterEqual(1 + offense[i] - defense[j] - 0.4 + 1e-8, 0.1)
        for i in range(4):
            self.assertGreaterEqual(1 + pace[i] / 2 + 1e-8, 0.1)
            self.assertGreaterEqual(1 + offense[i] + 1e-8, 0.1)
            self.assertGreaterEqual(1 - defense[i] + 1e-8, 0.1)

    def test_cold_priors_and_direction_of_opponent_ratings(self):
        previous = Ratings((1, 2, 4), (0.3, -0.2, 0), (0.2, -0.1, 0), (0.2, -0.1, 0))
        teams = (1, 2, 3, 4, 5)
        for family in ("A", "M"):
            recipe = Recipe(family, 30, 0.5, 1)
            model = SeasonFit(self.solver, teams, (70, 1), recipe, 0.0, previous, 500, 0)
            pace, rates = model.fit(-1)
            self.assertEqual(pace[-1], 0)
            self.assertAlmostEqual(rates[3], previous.offense[2] / 2 - sum(previous.offense) / 6)
            truth = {1: (0.20, 0, 0.10), 2: (-0.10, 0, -0.10),
                     3: (-0.05, 0.15, 0), 5: (-0.05, -0.15, 0)}
            for _ in range(50):
                # 1 against 3 and 2 against 5 have identical raw rates.
                for home, away in combinations(truth, 2):
                    volume, home_rate, away_rate = matchup(family, (70, 1), 0, truth[home], truth[away])
                    model.add(Game(home, away, False, 0, volume, volume * home_rate, volume * away_rate))
            pace, rates = model.fit(86_400)
            self.assertGreater(rates[0], rates[1])
            self.assertGreater(rates[5 + 2], rates[5 + 4])
            self.assertGreater(pace[0], pace[1])
            self.assertEqual(rates[3], model.priors[1][3])
            self.assertAlmostEqual(sum(pace), 0)
            self.assertAlmostEqual(sum(rates[:5]), 0)
            self.assertAlmostEqual(sum(rates[5:]), 0)
            self.assertLess(model.team_diagnostics(1, 86_400)[1], model.team_diagnostics(1, 0)[1])
            cold = model.fit(86_400, cold=True)
            self.assertEqual((pace, rates), cold)

    def test_fit_matches_analytic_stationary_point(self):
        # Three teams with all pairings. If one smaller response occurs once
        # while its mirror occurs once, the first two fitted shifts differ.
        games = [Game(1, 2, False, 0, 70, 70, 70), Game(2, 3, False, 0, 84, 84, 84),
                 Game(3, 1, False, 0, 56, 56, 56)]
        league = anchors(games)
        for family in ("A", "M"):
            model = SeasonFit(self.solver, (1, 2, 3), league, Recipe(family, None, 0, 1),
                              0, None, len(games), 0)
            for row in games:
                model.add(row)
            pace, rate = model.fit(0)
            # Independently differentiate unaggregated loss by finite differences
            # along centered directions on the original (unscaled) objective.
            def objective(state):
                result = sum(value * value / 2 for value in state)
                for game in games:
                    u = game.pace / league[0]
                    mean = matchup(family, (1, 1), 0, (0, 0, state[game.home - 1]),
                                   (0, 0, state[game.away - 1]))[0]
                    result += mean - u - u * log(mean / u)
                return result

            step = 1e-5
            for index in (0, 1):
                above, below = pace.copy(), pace.copy()
                above[index], below[index] = pace[index] + step, pace[index] - step
                above[2], below[2] = pace[2] - step, pace[2] + step
                self.assertLess(abs(objective(above) - objective(below)) / (2 * step), 2e-6)
            self.assertTrue(all(abs(value) < 1e-7 for value in rate))
            self.assertLess(sqrt(sum(value * value for value in pace)), 0.2)


if __name__ == "__main__":
    unittest.main()
