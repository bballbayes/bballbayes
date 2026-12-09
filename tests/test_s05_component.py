"""Known answers and cutoff/numerical failure cases for the approved calibrator."""

import math
from pathlib import Path
import subprocess
import tempfile
import unittest

from scripts.s05_component import (
    Kernel, Oriented, Unavailable, covariance, d04_probability, features, fit_model, orientations, residual,
)
from scripts.s05_component_inputs import outcome_at_close, source_for
from scripts.s05_component_preflight import make_forecast, synthetic_cases
from scripts.s05_residual_distribution import seed_for
from scripts import evaluate_development as d04
from scripts import run_development_point_models as s04


COMPONENTS = (70.0, 1.01, .97)
SIGMA = [[.01,.002,0], [.002,.04,-.002], [0,-.002,.04]]


class PosteriorTests(unittest.TestCase):
    def test_known_solution_and_inactive_columns(self):
        rows = [((-1., 4., 0.), (1., 3., 0.)), ((1., 4., 0.), (3., 1., 2.))] * 50
        fit, audit = fit_model(SIGMA, rows)
        self.assertEqual(audit["effective_rank"], 2)
        for got, expected in zip(fit.coefficients, [(200/116,100/164), (200/116,-100/164), (100/116,100/164)]):
            self.assertAlmostEqual(got[0], expected[0], places=14)
            self.assertAlmostEqual(got[1], expected[1], places=14)
            self.assertEqual(got[2:], [0,0])
        law = fit.predict(COMPONENTS)
        self.assertAlmostEqual(law.leverage, 1/116+math.log(70)**2/164)
        self.assertAlmostEqual(law.lower[0][0]**2, (1+law.leverage)*SIGMA[0][0])

    def test_covariance_uses_unbiased_variance_shrinkage_and_signed_pairs(self):
        rows = [(-1.,2.,4.), (1.,-2.,-4.)]*50
        sigma, audit = covariance(rows)
        self.assertAlmostEqual(sigma[0][1], -.9*200/99)
        self.assertAlmostEqual(sigma[1][2], .9*800/99)
        self.assertAlmostEqual(sigma[0][0], 100/99 + 1e-6*700/99)
        self.assertEqual(audit["raw"]["correlations"][0][1], -1)
        for method in (covariance, lambda r: fit_model(SIGMA, r)):
            with self.assertRaisesRegex(Unavailable, "insufficient"):
                method([])
        with self.assertRaisesRegex(Unavailable, "nonpositive"):
            covariance([(0,0,0)]*100)

    def test_zero_score_and_feature_overflow(self):
        self.assertTrue(all(map(math.isfinite, residual(COMPONENTS, 72.0, [0, 65]))))
        self.assertTrue(all(map(math.isfinite, features([1e300, 1e300, 1e-300]))))
        with self.assertRaisesRegex(Unavailable, "invalid_paired_response"):
            residual(COMPONENTS, None, [0, 65])

    def test_cutoff_occurrence_delayed_pairs_and_season_guard(self):
        close = s04.s03.training_cutoff(2023)
        tip = "2022-06-20T10:00:00Z"
        target = {"home_team_id": 1,"away_team_id": 2,"scheduled_tip_utc": tip}
        game = {**target, "final_result_valid": True, "possessions_estimated": 72.0}
        self.assertIsNone(outcome_at_close(target, game, close.timestamp()-1, close))
        self.assertEqual(outcome_at_close(target, game, close.timestamp(), close), "paired_outcome_not_eligible_at_close")
        self.assertEqual(outcome_at_close(target, {**game, "possessions_estimated": None}, None, close),
                         "score_only_at_block_close")
        self.assertEqual(outcome_at_close(target, {**game, "away_team_id": 3}, close.timestamp()-1, close),
                         "outcome_occurrence_mismatch")
        for year in (2024, 2025, 2026):
            with self.assertRaisesRegex(ValueError, "only accepts"):
                list(source_for(None, None, None, year, 24))


class NativeComponentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.directory.cleanup)
        library = Path(cls.directory.name) / "component.so"
        root = Path(__file__).resolve().parents[1]
        subprocess.run(["/usr/bin/g++","-B/usr/bin/","-O3","-std=c++17","-Wall","-Wextra","-Werror","-shared","-fPIC",
                        str(root / "scripts/s05_component_kernel.cpp"),"-o",str(library)], check=True)
        cls.kernel = Kernel(library)

    def test_analytic_diagonal_product_and_mean(self):
        law = synthetic_cases()[0]["diagonal"]
        summary = self.kernel.summarize([law])
        mean, h, a = law.score_normal()
        margins = []
        for m, sd in zip(mean, (math.hypot(*h), math.hypot(*a))):
            upper = [1, *(math.erfc((math.log(k)-m)/sd/math.sqrt(2))/2 for k in range(1, 1000))]
            margins.append([x-y for x,y in zip(upper,upper[1:])])
        tie = math.fsum(h*a for h,a in zip(*margins))
        self.assertAlmostEqual(math.exp(summary["log_tie"]), tie, places=12)
        p = math.fsum(h*math.fsum(margins[1][:i]) for i,h in enumerate(margins[0]))
        self.assertAlmostEqual(math.exp(summary["log_win"][0]), p+tie/2, places=11)
        for score, marginal in zip(summary["scores"], margins):
            self.assertAlmostEqual(score, sum(i*p for i,p in enumerate(marginal))+tie/2, places=6)

    def test_neutral_exchange_unknown_and_score_only_invariance(self):
        rows = [(features(COMPONENTS), (.05,.03,-.04))]*100
        fit, _ = fit_model(SIGMA, rows)
        target = {"components": COMPONENTS, "venue": "neutral", "s04_scores": [70.7, 67.9], "cold": True}
        _, left = make_forecast(self.kernel, fit, target)
        _, missing_boxes = make_forecast(self.kernel, fit, {**target, "score": [1,2], "possessions": None})
        self.assertEqual(left, missing_boxes)
        _, right = make_forecast(self.kernel, fit, {**target, "components": (70,.97,1.01)})
        self.assertEqual(left["scores"], list(reversed(right["scores"])))
        self.assertEqual(left["log_win"], list(reversed(right["log_win"])))
        _, unknown = make_forecast(self.kernel, fit, {**target, "venue": "unknown"})
        self.assertTrue(unknown["venue_unknown"])
        self.assertEqual(unknown["log_win"], left["log_win"])
        equal = self.kernel.summarize(orientations(fit, (70, 1, 1), "neutral"))
        self.assertAlmostEqual(math.exp(equal["log_win"][0]), .5, places=11)
        self.assertEqual(make_forecast(self.kernel, None, target)[1]["missing"], "calibration_fit_unavailable")
        self.assertEqual(make_forecast(self.kernel, fit, {**target, "components": None})[1]["missing"],
                         "s04_components_unavailable")
        self.assertEqual(make_forecast(self.kernel, fit, {**target, "components": [70,0,1], "venue": "home"})[1]["missing"],
                         "invalid_s04_components")

    def test_tail_limits_and_seeded_integer_distribution(self):
        ordinary, stress = synthetic_cases()
        order = ("diagonal", "near-zero")
        draws = {}
        for names in (order, order[::-1]):
            for name in names:
                value = self.kernel.draw([ordinary[name]], seed_for("synthetic",2023,name,"test","pilot-A"), 128)
                self.assertEqual(draws.setdefault(name, bytes(value)), bytes(value))
                self.assertTrue(all(a != b for a,b in zip(value[::2],value[1::2])))
        low = self.kernel.summarize([stress["rare-home-30"]])
        high = self.kernel.summarize([stress["rare-away-30"]])
        self.assertAlmostEqual(low["log_win"][0], high["log_win"][1], places=10)
        self.assertLess(low["log_win"][0], math.log(1e-29))
        with self.assertRaisesRegex(Unavailable, "complement"):
            d04_probability(*high["log_win"])
        huge = Oriented([1000.,1000.],[0.]*3,[[0.]*3]*3)
        with self.assertRaisesRegex(Unavailable, "integer_artifact"):
            self.kernel.draw([huge], 1, 5)
        tie_at_limit = Oriented([math.log(65535.5)]*2,[0.]*3,[[0.]*3]*3)
        with self.assertRaisesRegex(Unavailable, "integer_artifact"):
            self.kernel.draw([tie_at_limit], 1, 5)
        low = Oriented([-1000.,-1000.],[0.]*3,[[0.]*3]*3)
        self.assertTrue(all(x in (0,1) for x in self.kernel.draw([low], 1, 5)))

    def test_packed_rank_matches_frozen_scoring(self):
        law = synthetic_cases()[0]["ordinary-correlated"]
        draws = self.kernel.draw([law], 777, 2052)
        packed = self.kernel.ranks(draws, 2048, offset=2)
        values = [d04.outcomes([h,a]) for h,a in zip(draws[4:4100:2],draws[5:4100:2])]
        for rank, raw, y in zip(packed,zip(*values),(60,66,-6,126)):
            raw = sorted(raw)
            self.assertEqual(len(rank),len(raw))
            for q in (.025, .1, .9, .975):
                self.assertEqual(d04.percentile(rank,q),d04.percentile(raw,q))
            self.assertAlmostEqual(rank.crps(y),d04.crps(raw,y),places=12)
