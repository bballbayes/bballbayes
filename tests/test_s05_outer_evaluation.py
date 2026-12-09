"""Known-answer D-04 adapter and frozen outer-cohort guard checks."""

import json
from pathlib import Path
import unittest

from scripts import evaluate_development as d04
from scripts.s05_component import MODEL
from scripts.s05_component_preflight import score_ranks
from scripts.s05_outer_diagnostics import evaluate, group_label, parity
from scripts.s05_outer_inputs import POINT_MODELS, pregame_inputs
from scripts.s05_residual_distribution import MODELS, draw_counts


class OuterScoringTests(unittest.TestCase):
    def test_raw_and_packed_evaluators_match_with_missing_denominator(self):
        config = json.loads(d04.CONFIG.read_bytes())
        levels = config["probabilistic"]["interval_coverage_tolerance"]
        reference = MODELS[0]
        draws = [(65, 64), (66, 64), (68, 70), (60, 59)]
        flat = [x for draw in draws for x in draw]
        ranks = draw_counts(flat)
        records, packed = [], {}
        for year in (2024, 2025):
            for i in (1, 2):
                row = {
                    "season": year, "game_id": str(i), "tip_utc": f"{year}-01-{i+10:02d}T02:00:00Z",
                    "label": [65, 62] if i == 1 else [58, 66],
                    "forecasts": {m: {"scores": [64, 64]} for m in POINT_MODELS},
                    "subgroups": {"venue": "neutral"},
                }
                for name, p, means in [(MODEL, .6, [65.0, 63.0]), (reference, .7, [64, 64])]:
                    row["forecasts"][name] = {"scores": means, "home_win_probability": p,
                                               "score_draws": [list(draw) for draw in draws]}
                if i == 2 and year == 2025:
                    row["forecasts"][MODEL] = None
                pack = {}
                for m in (MODEL, reference):
                    forecast = row["forecasts"][m]
                    if forecast is not None:
                        scored = score_ranks(row["label"], forecast["home_win_probability"], ranks)
                        self.assertLessEqual(parity(row, forecast, flat, scored, levels, ranks), 1e-11)
                        pack[m] = scored
                records.append(row)
                packed[(year, str(i))] = pack
        data = {"schema": "bballbayes-development-evaluation-v1", "profile": "synthetic",
                "mode": "retrospective", "reporting_delay_hours": 24,
                "candidate": MODEL, "probability_reference": reference, "probabilistic": True,
                "baselines": list(POINT_MODELS), "rows": records}
        raw = d04.evaluate(data, config)
        for row in records:
            for forecast in row["forecasts"].values():
                if forecast is not None:
                    forecast.pop("score_draws", None)
        adapter, supplement = evaluate(data, config, packed)
        self.assertEqual(raw, adapter)
        self.assertEqual(supplement["own"][MODEL]["eligible"], 4)
        self.assertEqual(supplement["own"][MODEL]["scored"], 3)
        self.assertEqual(supplement["own"][reference]["scored"], 4)
        self.assertEqual(supplement["common"][reference]["scored"], 3)
        self.assertFalse(adapter["probability"]["criteria"]["probabilistic_coverage"])
        self.assertFalse(adapter["point"]["criteria"]["candidate_coverage"])

    def test_scope_guard_rejects_unsupported_modes_before_io(self):
        for mode in ("verified", "retrospective-2026", "retrospective-36"):
            with self.assertRaisesRegex(ValueError, "approved retrospective"):
                pregame_inputs(Path("/nonexistent"), {}, mode)

    def test_score_only_and_cutoff_history_labels_are_separate(self):
        archived = {"possessions": None, "phase": "postseason", "overtime_status": "overtime"}
        history = {"history": 0, "venue": "neutral"}
        result = group_label(archived, history)
        self.assertEqual(result, {"score_source": "score-only", "phase": "postseason",
                                 "duration": "overtime", "history": "cold", "venue": "neutral"})
