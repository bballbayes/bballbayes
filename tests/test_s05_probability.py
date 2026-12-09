"""Known answers and numerical checks for the S05 predictive and conditional kernels."""

import ctypes as ct
from itertools import product
import json
from math import exp, factorial, fsum, log
from pathlib import Path
from random import Random
import subprocess
from tempfile import TemporaryDirectory
import unittest

from scripts.evaluate_development import probability_row
from scripts.s05_evidence import bias_decomposition
from scripts.s05_pilot import Native, Panel, chain_quality, verified_inner
from scripts.s05_probability import PoissonPair, ResidualBank, lattice


class ProbabilityTests(unittest.TestCase):
    def test_integer_support_and_neutral_symmetry(self):
        forward = dict(lattice(1.0, 1.0))
        self.assertEqual(forward, {(2, 1): 0.5, (1, 2): 0.5})
        bank = ResidualBank.center([(1, 3, "neutral"), (3, 7, "neutral")])
        for independent in (True, False):
            forecast = bank.for_game((70, 70), "unknown").summarize(Random(19), 48, independent)
            self.assertAlmostEqual(forecast["home_win_probability"], 0.5)
            self.assertAlmostEqual(forecast["away_win_probability"], 0.5)
            self.assertTrue(all(h >= 0 and a >= 0 and h != a for h, a in forecast["score_draws"]))
            self.assertEqual(forecast, bank.for_game((70, 70), "unknown").summarize(
                Random(19), 48, independent
            ))

    def test_reference_mean_is_explicit_and_point_champion_stays_fixed(self):
        bank = ResidualBank.center([(0, 0, "home")])
        forecast = bank.for_game((70, 70), "home").summarize(Random(501), 40)
        self.assertEqual(forecast["scores"], (70, 70))
        self.assertGreater(forecast["reference_distribution_mean"][0], 70.4)
        self.assertAlmostEqual(forecast["reference_distribution_mean"][0],
                               forecast["reference_distribution_mean"][1])
        row = {"label": [71, 70], "forecasts": {"reference": json.loads(json.dumps(forecast))}}
        scored = probability_row(row, "reference", {"0.80": .03, "0.95": .02})
        self.assertAlmostEqual(scored["brier"], 0.25)

    def test_count_law_matches_independent_normalization_and_means(self):
        for home, away in ((.005, .008), (3, 2), (30, 40), (48, 25)):
            def masses(rate):
                return [exp(-rate) * rate**k / factorial(k) for k in range(120)]

            table = [(h, a, ph * pa) for (h, ph), (a, pa) in
                     product(enumerate(masses(home)), enumerate(masses(away))) if h != a]
            total = fsum(m for _, _, m in table)
            (win, loss), (home_mean, away_mean) = PoissonPair(home, away).summarize()
            self.assertAlmostEqual(win + loss, 1.0, places=14)
            self.assertAlmostEqual(loss, fsum(m for h, a, m in table if h < a) / total, places=13)
            self.assertAlmostEqual(home_mean, fsum(h * m for h, _, m in table) / total, places=11)
            self.assertAlmostEqual(away_mean, fsum(a * m for _, a, m in table) / total, places=11)
        (_, upset), _ = PoissonPair(100, 1).summarize()
        self.assertGreater(upset, 0)
        (home, away), _ = PoissonPair(1e-20, 2e-20).summarize()
        self.assertAlmostEqual(home, 1 / 3)
        self.assertAlmostEqual(away, 2 / 3)
        self.assertIn(PoissonPair(1e-20, 2e-20).draw(Random(4)), {(0, 1), (1, 0)})

    def test_bias_components_close_on_paired_labels(self):
        actual = {"score": [80, 73], "possessions": 70}
        champ = {"forecast": [75, 73]}
        weak = {"components": [71, 1.08, 1.05]}
        other = {"score": [68, 65], "possessions": 64}
        champ_other = {"forecast": [71, 65]}
        weak_other = {"components": [67, 1.06, 1.04]}
        history = [(actual, champ, weak), (other, champ_other, weak_other)]
        total = bias_decomposition(history, (70, 1.03), 2)
        self.assertAlmostEqual(total["unexplained_closure"], 0)
        self.assertAlmostEqual(total["bias"], -1)

    def test_s05_preflight_rejects_outer_and_protected_seasons_before_io(self):
        for year in (2024, 2025, 2026):
            with self.assertRaises(ValueError):
                verified_inner(Path("/unavailable-s05"), year)

    def test_chain_diagnostics_distinguish_iid_from_shifted_chains(self):
        chains = []
        for seed in range(4):
            rng = Random(seed)
            chains.append([rng.gauss(0, 1) for _ in range(300)])
        iid = chain_quality(chains)
        self.assertLess(iid["rank_rhat"], 1.01)
        self.assertGreater(iid["bulk_ess"], 400)
        shifted = chain_quality(chains[:3] + [[x + 2 for x in chains[3]]])
        self.assertGreater(shifted["rank_rhat"], 1.05)


class NativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        library = Path(directory.name) / "s05.so"
        subprocess.run([
            "/usr/bin/g++", "-B/usr/bin/", "-std=c++17", "-O3", "-Wall", "-Wextra", "-Werror",
            "-shared", "-fPIC", "scripts/s05_conditional.cpp", "-o", str(library),
        ], check=True)
        cls.solver = Native(library)

    def test_count_normalizer_and_gradients(self):
        for h, a in ((.005, .008), (3, 2), (24.9, 24.9), (25.1, 25.1), (60, 90)):
            adjustment = (ct.c_double * 3)()
            self.solver.dll.s05_count(h, a, adjustment)
            tie = fsum(exp(-h - a + k * log(h) + k * log(a) - 2 * log(factorial(k)))
                       for k in range(130))
            self.assertAlmostEqual(adjustment[0], log(1 - tie), places=12)
            expected = fsum(k * exp(-h - a + k * log(h) + k * log(a) - 2 * log(factorial(k)))
                            for k in range(130))
            self.assertAlmostEqual(adjustment[1], (expected - h * tie) / (1 - tie), places=11)
            self.assertAlmostEqual(adjustment[2], (expected - a * tie) / (1 - tie), places=11)

    def test_conditional_gradient_under_both_anchor_treatments(self):
        panel = Panel("synthetic", 3, ((0, 1, log(68.5), 65, 63, 1),
                                       (1, 2, log(73), 77, 82, 0)), 70, 1.05)
        eps = 1e-5
        for drift in (False, True):
            dim = 3 * panel.teams + 2 * int(drift) + 2 * len(panel.games)
            state = [0.015 * ((i % 5) - 2) for i in range(dim)]
            _, grad = self.solver.gradient(panel, drift, state)
            for i, exact in enumerate(grad):
                above, below = state.copy(), state.copy()
                above[i] += eps
                below[i] -= eps
                numeric = (self.solver.gradient(panel, drift, above)[0]
                           - self.solver.gradient(panel, drift, below)[0]) / (2 * eps)
                self.assertAlmostEqual(exact, numeric, places=7)


if __name__ == "__main__":
    unittest.main()
