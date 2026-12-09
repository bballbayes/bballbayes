"""Independent known answers for paired-box diagnostics."""

from unittest import TestCase

from scripts.evaluate_s04_point_models import components, point_forecast


class ComponentDiagnosticsTest(TestCase):
    def test_score_margin_and_total_are_coherent(self):
        self.assertEqual(point_forecast((68.25, 74.75)),
                         {"scores": [68.25, 74.75], "margin": -6.5, "total": 143})

    def test_covariance_bias_and_missing_paired_box(self):
        rows = [
            ({"possessions": 72, "score": [108, 72]},
             {"forecast": [70, 70], "components": [70, 1, 1]}),
            ({"possessions": 68, "score": [34, 68]},
             {"forecast": [70, 70], "components": [70, 1, 1]}),
            ({"possessions": None, "score": [68, 72]},
             {"forecast": [70, 70], "components": [70, 1, 1]}),
        ]
        result = components(rows, (69, 0.99))
        self.assertEqual(result["paired_box_scored"], 2)
        self.assertEqual(result["without_pair"], 1)
        self.assertEqual(result["pace_possessions"]["mae"], 2)
        self.assertEqual(result["offensive_points_per_100"]["home"]["mae"], 50)
        self.assertEqual(result["defensive_points_allowed_per_100"]["away"]["mae"], 50)
        self.assertEqual(result["error_decomposition"]["home"]["residual_covariance_points"], 1)
        self.assertEqual(result["error_decomposition"]["total"]["covariance_contribution_to_bias"], -1)
        self.assertEqual(result["error_decomposition"]["total"]["forecast_minus_actual_points"], -1)
        self.assertAlmostEqual(result["anchor_drift"]["actual_side_rate_minus_anchor"], 0.01)
