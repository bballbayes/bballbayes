"""Known-answer tests for frozen evaluation metrics, bootstrap and data boundaries."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from scripts import evaluate_development as evaluation


SETTINGS = json.loads(evaluation.CONFIG.read_bytes())


def dataset(count=4):
    rows = []
    for year in (2024, 2025):
        for i in range(count):
            rows.append({
                "season": year, "game_id": i,
                "tip_utc": (datetime(year - 1, 11, 1, 20, tzinfo=timezone.utc)
                            + timedelta(days=15 * i // max(count // 4, 1))).isoformat(),
                "label": [80, 70],
                "forecasts": {
                    "candidate": {"scores": [81, 71]},
                    "naive": {"scores": [84, 74]},
                    "rolling": {"scores": [83, 73]},
                },
            })
    return {
        "schema": "bballbayes-development-evaluation-v1", "profile": "synthetic",
        "mode": "retrospective", "reporting_delay_hours": 24, "candidate": "candidate",
        "baselines": ["naive", "rolling"], "probabilistic": False, "rows": rows,
    }


class PointEvaluationTests(unittest.TestCase):
    def test_frozen_cohort_counts_omitted_forecast_rows(self):
        data = dataset()
        cohort = {"schema": "bballbayes-development-cohort-v1", "profile": "synthetic",
                  "rows": [{k: v for k, v in row.items() if k != "forecasts"} for row in data["rows"]]}
        data["rows"].pop(0)
        result = evaluation.evaluate(evaluation.assemble_cohort(data, cohort, SETTINGS), SETTINGS)
        counts = result["point"]["models"]["candidate"]["by_season"][2024]
        self.assertEqual((counts["eligible"], counts["scored"], counts["missing"]), (4, 3, 1))
        data["rows"][0]["season"] = 2026
        with self.assertRaisesRegex(ValueError, "outside the frozen cohort"):
            evaluation.assemble_cohort(data, cohort, SETTINGS)

    def test_comparison_bootstrap_and_replay(self):
        data = dataset()
        result = evaluation.evaluate(data, SETTINGS)
        self.assertFalse(result["release_eligible"])
        self.assertTrue(result["statistical_promotion_criteria_met"])
        self.assertEqual(result["probability"], {"status": "not_applicable"})
        point = result["point"]
        self.assertEqual(point["reference"], "rolling")
        self.assertAlmostEqual(point["relative_improvement"], 2 / 3)
        for interval in point["bootstrap"]:
            self.assertEqual(interval["valid_replicates"], 10000)
            for endpoint in interval["interval"]:
                self.assertAlmostEqual(endpoint, 2 / 3)
        pooled = point["common"]["candidate"]["pooled"]
        self.assertEqual((pooled["margin_mae"], pooled["total_bias"], pooled["total_rmse"]), (0, 2, 2))
        data["rows"].reverse()
        self.assertEqual(result, evaluation.evaluate(data, SETTINGS))
        data["reporting_delay_hours"] = 12
        self.assertFalse(evaluation.evaluate(data, SETTINGS)["statistical_promotion_criteria_met"])

    def test_missing_predictions_and_season_deterioration_fail(self):
        data = dataset()
        data["rows"][0]["forecasts"]["candidate"] = None
        for row in data["rows"][4:]:
            row["forecasts"]["candidate"]["scores"] = [84, 74]
        result = evaluation.evaluate(data, SETTINGS)
        point = result["point"]
        self.assertFalse(result["statistical_promotion_criteria_met"])
        self.assertFalse(point["criteria"]["candidate_coverage"])
        self.assertFalse(point["criteria"]["no_season_deterioration"])
        self.assertEqual(point["models"]["candidate"]["by_season"][2024]["missing"], 1)
        self.assertEqual(point["common"]["rolling"]["by_season"][2024]["scored"], 3)

    def test_relative_improvement_and_confidence_are_separate_criteria(self):
        data = dataset()
        for row in data["rows"]:
            row["forecasts"]["candidate"]["scores"] = [83, 73]
        point = evaluation.evaluate(data, SETTINGS)["point"]
        self.assertEqual(point["bootstrap"][0]["interval"], [0, 0])
        self.assertTrue(point["criteria"]["no_season_deterioration"])
        self.assertFalse(point["criteria"]["minimum_improvement"])
        self.assertFalse(point["criteria"]["positive_primary_interval"])
        # Pool improvement remains large on average, but uncertainty includes zero.
        for i, row in enumerate(data["rows"]):
            row["forecasts"]["candidate"]["scores"] = [80, 70] if i % 4 < 3 else [90, 80]
        point = evaluation.evaluate(data, SETTINGS)["point"]
        self.assertTrue(point["criteria"]["minimum_improvement"])
        self.assertFalse(point["criteria"]["positive_primary_interval"])

    def test_holdout_and_invalid_strict_evidence_rejected(self):
        data = dataset()
        data["rows"][0].update({"season": 2026, "label": "not inspected"})
        with self.assertRaisesRegex(ValueError, "development validation seasons"):
            evaluation.evaluate(data, SETTINGS)
        data = dataset()
        data.update({"mode": "verified", "reporting_delay_hours": None})
        with self.assertRaisesRegex(ValueError, "cutoff evidence"):
            evaluation.evaluate(data, SETTINGS)
        for row in data["rows"]:
            tip = evaluation.utc_time(row["tip_utc"])
            for prediction in row["forecasts"].values():
                prediction["inputs_verified_by_utc"] = (tip - timedelta(hours=2)).isoformat()
                prediction["forecast_frozen_at_utc"] = (tip - timedelta(minutes=45)).isoformat()
                prediction["input_manifest_sha256"] = "a" * 64
        self.assertTrue(evaluation.evaluate(data, SETTINGS)["statistical_promotion_criteria_met"])


class ProbabilityTests(unittest.TestCase):
    def test_calibration_reference_and_diagram(self):
        self.assertAlmostEqual(evaluation.crps([0, 2], 1), 0.5)
        data = dataset(count=20)
        data.update({"probabilistic": True, "probability_reference": "rolling"})
        for index, row in enumerate(data["rows"]):
            i = index % 20
            home, away = row["label"] = [80, 70] if i % 2 == 0 else [70, 80]
            offsets = [-1, 1] if i < 16 else [-1] + [1] * 19 if i < 19 else [1]
            for name in ("candidate", "rolling"):
                row["forecasts"][name].update({
                    "home_win_probability": 0.5,
                    "score_draws": [[home + x, away + 2 * x] for x in offsets],
                })
            row["subgroups"] = {"venue": "neutral" if i % 2 == 0 else "known_home"}
        result = evaluation.evaluate(data, SETTINGS)
        probability = result["probability"]
        self.assertTrue(all(probability["criteria"].values()))
        stats = probability["candidate"]
        self.assertEqual(stats["ece"], 0)
        self.assertEqual(stats["brier"], 0.25)
        self.assertEqual(stats["components"]["total"]["intervals"]["0.80"]["coverage"], 0.8)
        self.assertEqual(stats["components"]["margin"]["intervals"]["0.95"]["coverage"], 0.95)
        self.assertEqual(len(probability["subgroups"]), 4)
        self.assertIn("<circle", evaluation.reliability_svg(result))

    def test_infinite_log_loss_and_probability_applicability(self):
        data = dataset()
        data.update({"probabilistic": True, "probability_reference": "rolling"})
        for row in data["rows"]:
            for key in ("candidate", "rolling"):
                row["forecasts"][key].update({
                    "home_win_probability": 0 if key == "candidate" else 0.5,
                    "score_draws": [[80, 70]],
                })
        self.assertFalse(evaluation.evaluate(data, SETTINGS)["probability"]["criteria"]["log_loss_noninferior"])
        bad = deepcopy(data)
        bad["probabilistic"] = False
        with self.assertRaisesRegex(ValueError, "declared deterministic"):
            evaluation.evaluate(bad, SETTINGS)


class FreezeTests(unittest.TestCase):
    def test_pins_inputs_and_refuses_protected_training_manifest(self):
        with TemporaryDirectory() as folder:
            directory = Path(folder)
            contents = {
                "model-spec": "synthetic model", "parameters": "{}",
                "training-manifest": json.dumps({
                    "ending_seasons": list(range(2017, 2026)),
                    "fold_manifests": {
                        str(f["validation_season"]): {
                            "ending_seasons": list(range(f["train_start"], f["train_end"] + 1)),
                            "sha256": "b" * 64,
                        } for f in SETTINGS["folds"]
                    },
                }),
                "references": json.dumps({"rolling": "c" * 64}), "model-seeds": '{"fit":17}',
            }
            paths = {name: directory / name for name in contents}
            for name, content in contents.items():
                paths[name].write_text(content)
            settings_bytes = evaluation.CONFIG.read_bytes()
            result = evaluation.create_freeze(paths, settings_bytes)
            self.assertFalse(result["holdout_authorized"])
            self.assertEqual(result["validation_config_sha256"], sha256(settings_bytes).hexdigest())
            self.assertEqual(result["artifacts_sha256"]["parameters"], sha256(b"{}").hexdigest())
            self.assertEqual(result["model_seeds"], {"fit": 17})
            paths["training-manifest"].write_text('{"ending_seasons":[2026]}')
            paths["parameters"] = directory / "never-open"
            with self.assertRaisesRegex(ValueError, "authorized development"):
                evaluation.create_freeze(paths, settings_bytes)

    def test_cli_report_is_private_and_deterministic(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "synthetic.json"
            cohort = root / "cohort.json"
            data = dataset()
            cohort.write_text(json.dumps({
                "schema": "bballbayes-development-cohort-v1", "profile": "synthetic",
                "rows": [{k: v for k, v in row.items() if k != "forecasts"} for row in data["rows"]],
            }))
            data["cohort_sha256"] = sha256(cohort.read_bytes()).hexdigest()
            source.write_text(json.dumps(data))
            first, second = root / "one.json", root / "two.json"
            for destination in (first, second):
                result = subprocess.run([
                    sys.executable, str(Path(evaluation.__file__).resolve()), "score",
                    "--input", str(source), "--cohort", str(cohort), "--output", str(destination),
                ], capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(destination.stat().st_mode & 0o777, 0o600)
            self.assertEqual(first.read_bytes(), second.read_bytes())


if __name__ == "__main__":
    unittest.main()
