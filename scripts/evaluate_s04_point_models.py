"""Replay the locked S04 recipes on the outer development folds and score with D-04."""

import argparse
from collections import Counter, defaultdict
from dataclasses import asdict
from hashlib import sha256
import json
from math import fsum, isclose
from pathlib import Path
from statistics import mean

if __package__:
    from . import evaluate_development as evaluator, run_development_point_models as s04
else:
    import evaluate_development as evaluator
    import run_development_point_models as s04


def verify_selection(output, library):
    path = output / "selection.json"
    contents = path.read_bytes()
    selection = json.loads(contents)
    if selection["manifest"] != s04.source_manifest(library):
        raise ValueError("Locked recipes refer to different code, inputs, or runtime")
    if selection["grid"] != [asdict(recipe) for recipe in s04.GRID]:
        raise ValueError("Selection does not cover the approved grid")
    if set(selection["files"]) != set(map(str, s04.INNER)):
        raise ValueError("Selection does not cover every inner season")
    keys = {recipe.key for recipe in s04.GRID}
    for year, evidence in selection["files"].items():
        archive = output / f"inner-{year}"
        if set(evidence["forecasts"]) != keys:
            raise ValueError("Selection does not pin every candidate forecast artifact")
        for name, digest in {"input": evidence["input"], "labels": evidence["labels"],
                             **evidence["forecasts"]}.items():
            if s04.file_digest(archive / f"{name}.json.gz") != digest:
                raise ValueError("An inner artifact differs from the selection lock")
    return selection, sha256(contents).hexdigest()


def mode_key(mode, delay):
    return mode if delay is None else f"{mode}-{delay}"


def frozen_cohort(reference, mode, delay):
    cohort, baselines = [], {}
    for fold in reference["folds"]:
        run, = (run for run in fold["runs"] if (run["mode"], run["reporting_delay_hours"]) == (mode, delay))
        for row in run["forecasts"]:
            key = row["season"], row["game_id"]
            cohort.append({
                "season": key[0], "game_id": key[1], "tip_utc": row["scheduled_tip_utc"],
                "label": [row["label"][side] for side in ("home", "away")],
                "source": row["label_source"],
            })
            baselines[key] = row
    return cohort, baselines


def point_forecast(scores):
    home, away = scores
    return {"scores": [home, away], "margin": home - away, "total": home + away}


def reference_scores(row, model):
    prediction = row["predictions"][model]
    return point_forecast([prediction["home"], prediction["away"]]) if prediction else None


def point_metrics(rows, model):
    scored = [row for row in rows if row["forecasts"].get(model)]
    errors = [evaluator.point_errors(row, model) for row in scored]
    return {
        "targets": len(rows), "scored": len(scored), "coverage": len(scored) / len(rows) if rows else None,
        "paired_team_score_mae": mean((abs(e[0]) + abs(e[1])) / 2 for e in errors) if errors else None,
        **{side: s04.s03.distribution([e[index] for e in errors])
           for index, side in enumerate(evaluator.COMPONENTS)},
    }


def score_decomposition(rows, side):
    """Signed forecast bias on paired-label games; covariance uses population weights."""
    if not rows:
        return None
    pace_error, rate_error, pace_main, rate_main, interaction, observed_bias = [], [], [], [], [], []
    for obs, prediction in rows:
        p, h, a = prediction["components"]
        p_obs = obs["possessions"]
        q = (h, a, h + a)[side]
        score = (*obs["score"], sum(obs["score"]))[side]
        r_obs = score / p_obs
        ep, er = p_obs - p, r_obs - q
        pace_error.append(ep)
        rate_error.append(er)
        pace_main.append(-q * ep)
        rate_main.append(-p * er)
        interaction.append(-ep * er)
        observed_bias.append(p * q - score)
    mean_pace, mean_rate = mean(pace_error), mean(rate_error)
    covariance = mean((ep - mean_pace) * (er - mean_rate)
                      for ep, er in zip(pace_error, rate_error))
    bias = mean(observed_bias)
    result = {
        "games": len(rows), "observed_minus_forecast_pace": mean_pace,
        "observed_minus_forecast_rate": mean_rate, "residual_covariance_points": covariance,
        "covariance_contribution_to_bias": -covariance,
        "mean_residual_product_contribution_to_bias": -mean_pace * mean_rate,
        "pace_main_bias": mean(pace_main), "rate_main_bias": mean(rate_main),
        "interaction_bias": mean(interaction), "forecast_minus_actual_points": bias,
    }
    if not isclose(bias, fsum(result[k] for k in ("pace_main_bias", "rate_main_bias",
                                                 "interaction_bias")), abs_tol=1e-10):
        raise ArithmeticError("Score bias decomposition did not reproduce prediction bias")
    return result


def components(rows, league):
    paired = [(obs, prediction) for obs, prediction in rows
              if obs["possessions"] is not None and prediction["forecast"] is not None]
    supported_labels = [obs for obs, _ in rows if obs["possessions"] is not None]
    missing_labels = [obs for obs, _ in rows if obs["possessions"] is None]
    result = {
        "targets": len(rows), "paired_box_targets": len(supported_labels), "paired_box_scored": len(paired),
        "without_pair": len(missing_labels),
        "observed_total_points": {
            "with_pair": mean(sum(row["score"]) for row in supported_labels) if supported_labels else None,
            "without_pair": mean(sum(row["score"]) for row in missing_labels) if missing_labels else None,
        },
    }
    pace_error = []
    rate_error = {"home": [], "away": []}
    for obs, prediction in paired:
        p, h, a = prediction["components"]
        actual_pace = obs["possessions"]
        pace_error.append(p - actual_pace)
        rate_error["home"].append(100 * (h - obs["score"][0] / actual_pace))
        rate_error["away"].append(100 * (a - obs["score"][1] / actual_pace))
    dist = s04.s03.distribution
    result.update({
        "pace_possessions": dist(pace_error),
        "offensive_points_per_100": {side: dist(values) for side, values in rate_error.items()},
        "defensive_points_allowed_per_100": {
            "home": dist(rate_error["away"]), "away": dist(rate_error["home"]),
        },
        "paired_efficiency_points_per_100": dist(rate_error["home"] + rate_error["away"]),
        "error_decomposition": {side: score_decomposition(paired, i) for i, side in enumerate(
            ("home", "away", "total")
        )},
        "anchor_drift": None,
    })
    if league and paired:
        p0, r0 = league
        result["anchor_drift"] = {
            "pace_anchor": p0, "rate_anchor": r0,
            "actual_pace_minus_anchor": mean(obs["possessions"] - p0 for obs, _ in paired),
            "actual_side_rate_minus_anchor": mean(sum(obs["score"]) / (2 * obs["possessions"]) - r0
                                                  for obs, _ in paired),
            "predicted_pace_minus_anchor": mean(pred["components"][0] - p0 for _, pred in paired),
            "predicted_side_rate_minus_anchor": mean(sum(pred["components"][1:]) / 2 - r0
                                                     for _, pred in paired),
        }
    return result


def diagnostic_slices(labels, predictions, point_rows, model, reference, league):
    groups = defaultdict(list)
    for i, (label, row) in enumerate(zip(labels, predictions)):
        groups["all"].append(i)
        groups["month/" + label["scheduled_tip_utc"][:7]].append(i)
        groups["phase/" + label["phase"]].append(i)
        groups["venue/" + (row["venue"] or "unavailable")].append(i)
        groups["duration/" + label["overtime_status"]].append(i)
        if row.get("history"):
            prior_games = min(component[0] for component in row["history"])
            history = "cold" if prior_games == 0 else "first-five" if prior_games < 5 else "established"
        else:
            history = "unavailable"
        groups["history/" + history].append(i)
    report = {}
    for name, indices in sorted(groups.items()):
        subset = [point_rows[i] for i in indices]
        candidate_reference = [row for row in subset if reference and row["forecasts"].get(model)
                               and row["forecasts"].get(reference)]
        report[name] = {
            "point_own": {method: point_metrics(subset, method) for method in (model, *s04.s03.METHODS)},
            "point_common": {method: point_metrics(candidate_reference, method)
                             for method in (model, reference)} if reference else None,
            "missing": dict(Counter(predictions[i]["missing"] for i in indices
                                    if predictions[i]["forecast"] is None)),
            "components": components([(labels[i], predictions[i]) for i in indices], league),
        }
    return report


def evaluator_data(cohort, data, mode, delay, model, cohort_digest):
    return {
        "schema": "bballbayes-development-evaluation-v1", "profile": "provider-proxy",
        "mode": mode, "reporting_delay_hours": delay, "candidate": model,
        "baselines": list(s04.s03.METHODS), "cohort_sha256": cohort_digest, "probabilistic": False,
        "rows": [{"season": c["season"], "game_id": c["game_id"], "forecasts": forecasts}
                 for c, forecasts in zip(cohort, data)],
    }


def compare(mode_dir, cohort, baselines, recipes, fold_labels, settings, mode, delay):
    cohort_path = mode_dir / "cohort.json"
    s04.private_json(cohort_path, {"schema": "bballbayes-development-cohort-v1",
                                 "profile": "provider-proxy", "rows": cohort})
    cohort_digest = s04.file_digest(cohort_path)
    results = {}
    for recipe in recipes:
        method = recipe.key
        forecasts, paired_by_year = [], {}
        for year, labels in fold_labels.items():
            evidence = s04.read_json(mode_dir / str(year) / f"{method}.json.gz")
            paired_by_year[year] = labels, evidence
            for label, row in zip(labels, evidence["rows"]):
                reference = baselines[(year, label["game_id"])]
                if row["schedule_status"] != reference["schedule_status"]:
                    raise ValueError("Candidate replay disagrees with the frozen target occurrence")
                if mode == "verified" and row["forecast"] is not None:
                    raise ValueError("Strict promotion requires original contemporaneous S04 forecasts")
                forecasts.append({**{ref: reference_scores(reference, ref) for ref in s04.s03.METHODS},
                                  method: point_forecast(row["forecast"]) if row["forecast"] else None})
        data = evaluator_data(cohort, forecasts, mode, delay, method, cohort_digest)
        s04.private_json(mode_dir / f"{method}-evaluator-input.json", data)
        full = evaluator.assemble_cohort(data, s04.read_json(cohort_path), settings)
        report = evaluator.evaluate(full, settings)
        s04.private_json(mode_dir / f"{method}-d04.json", report)
        results[method] = {"d04": report, "season": {}}
        for year, (labels, evidence) in paired_by_year.items():
            point_rows = [row for row in full["rows"] if row["season"] == year]
            results[method]["season"][year] = diagnostic_slices(
                labels, evidence["rows"], point_rows, method, report["point"]["reference"],
                evidence["league"],
            )
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--solver", type=Path, required=True)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--cache-dir", type=Path, default=s04.s03.normalizer.DEFAULT_CACHE)
    args = parser.parse_args()
    output = s04.private_directory(args.output_dir)
    library = args.solver.resolve(strict=True)
    selection, selection_sha = verify_selection(output, library)
    winner, challenger = [s04.Recipe(**selection[key]) for key in ("winner", "challenger")]
    if winner not in s04.GRID or challenger not in s04.GRID or challenger.family == winner.family:
        raise ValueError("The selection lock needs two approved recipes from distinct families")
    reference = json.loads(s04.verified_bytes(args.reference, s04.REFERENCE_SHA))
    settings = json.loads(s04.verified_bytes(evaluator.CONFIG, s04.CONFIG_SHA))
    seasons = {season.year: season for season in s04.open_seasons(args.cache_dir, reference, 2025)}
    views = {}
    final = {"selection_sha256": selection_sha, "winner": winner.key, "challenger": challenger.key,
             "config_sha256": s04.CONFIG_SHA, "reference_sha256": s04.REFERENCE_SHA,
             "report_code_sha256": s04.file_digest(Path(__file__)), "results": {}}
    for mode, delay in s04.s03.RUNS:
        key = mode_key(mode, delay)
        mode_dir = output / key
        mode_dir.mkdir(mode=0o700)
        cohort, baselines = frozen_cohort(reference, mode, delay)
        fold_labels = {}
        expected = {(row["season"], row["game_id"]): row for row in cohort}
        for year in s04.s03.FOLDS:
            fold, labels, excluded = s04.prepare_fold(seasons, year, mode, delay, views)
            independent = [row for row in cohort if row["season"] == year]
            if [row["game_id"] for row in labels] != [row["game_id"] for row in independent]:
                raise ValueError("S04 target population does not match the frozen S03 cohort")
            for row in labels:
                base = expected[(year, row["game_id"])]
                if (row["score"], row["source"], row["scheduled_tip_utc"]) != (
                    base["label"], base["source"], base["tip_utc"],
                ):
                    raise ValueError("S04 outcome lineage does not match the frozen S03 cohort")
            fold_labels[year] = labels
            s04.run_fold(library, fold, seasons, mode_dir / str(year), labels, excluded, (winner, challenger), 1)
        final["results"][key] = compare(mode_dir, cohort, baselines, (winner, challenger),
                                       fold_labels, settings, mode, delay)
        print(f"Scored {key} against the frozen comparator cohort", flush=True)
    s04.private_json(output / "outer-report.json", final)


if __name__ == "__main__":
    main()
