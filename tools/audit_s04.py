"""Recalculate key S04 metrics from the private archive and rerun locked fits cold."""

import argparse
from collections import defaultdict
from datetime import date, datetime
import json
from math import isclose
from pathlib import Path
from random import Random
from statistics import fmean
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import run_development_point_models as experiment
from scripts.s04_ratings import Game, Recipe, Solver, graph_diagnostics
from scripts.s04_replay import Fold, History, Regime, Target, fit_prefix, replay, s03


def loss(pair, label):
    return (abs(pair[0] - label[0]) + abs(pair[1] - label[1])) / 2


def near(actual, expected, tolerance=1e-12):
    if not isclose(actual, expected, rel_tol=0, abs_tol=tolerance):
        raise ArithmeticError(f"Archive audit differs ({actual!r}, {expected!r})")


def independent_selection(root, selection):
    losses = defaultdict(dict)
    for year in experiment.INNER:
        folder = root / f"inner-{year}"
        labels = experiment.read_json(folder / "labels.json.gz")["labels"]
        for recipe in experiment.GRID:
            rows = experiment.read_json(folder / f"{recipe.key}.json.gz")["rows"]
            if [row["game_id"] for row in rows] != [label["game_id"] for label in labels]:
                raise ValueError("Inner archive alignment failed")
            values = [loss(row["forecast"], label["score"]) if row["forecast"] else None
                      for row, label in zip(rows, labels)]
            present = [value for value in values if value is not None]
            near(len(present) / len(labels), selection["coverage"][recipe.key][str(year)])
            if present:
                near(fmean(present), selection["scores"][recipe.key]["own_season"][str(year)])
            losses[recipe.key][year] = values
    eligible = [recipe.key for recipe in experiment.GRID if min(selection["coverage"][recipe.key].values()) >= .995]
    means = defaultdict(list)
    for year in experiment.INNER:
        rows = list(zip(*(losses[recipe][year] for recipe in eligible)))
        complete = [row for row in rows if None not in row]
        near(len(complete) / len(rows), selection["common_coverage"][str(year)])
        for recipe, values in zip(eligible, zip(*complete)):
            near(fmean(values), selection["scores"][recipe]["common"]["season"][str(year)])
            means[recipe].extend(values)
    ordering = []
    for key, values in means.items():
        pooled = fmean(values)
        near(pooled, selection["scores"][key]["common"]["pooled"])
        ordering.append((pooled, eligible.index(key), key))
    ordering.sort()
    winner = Recipe(**selection["winner"]).key
    challenger = Recipe(**selection["challenger"]).key
    if (ordering[0][2], next(row[2] for row in ordering if row[2][0] != winner[0])) != (winner, challenger):
        raise ValueError("Independent inner ranking differs from the locked recipes")
    return sum(len(rows) for by_year in losses.values() for rows in by_year.values())


def reconstructed_fold(data):
    def history(rows):
        return tuple(History(row["available"], Game(**row["game"]), row["source"], row["boxes"])
                     for row in rows)

    def target(row):
        occurrence = s03.Occurrence(row["season"], row["game_id"], row["home_team_id"],
                                    row["away_team_id"], s03.policy.utc_time(row["scheduled_tip_utc"]))
        return Target(occurrence, row["schedule_status"], row["venue"], row["schedule"])

    prefix = tuple((tuple(season["roster"]), history(season["history"])) for season in data["prefix"])
    regimes = tuple(Regime(tuple(row["roster"]), history(row["history"]),
                           tuple(target(item) for item in row["targets"])) for row in data["regimes"])
    return Fold(data["year"], data["mode"], data["delay"], prefix, regimes)


def replay_audit(folder, recipe, solver, with_rank):
    fold = reconstructed_fold(experiment.read_json(folder / "input.json.gz"))
    archived = experiment.read_json(folder / f"{recipe.key}.json.gz")
    prefix = fit_prefix(solver, fold, recipe)
    reconstructed = list(replay(solver, fold, recipe, prefix))
    if json.dumps(reconstructed, sort_keys=True) != json.dumps(archived["rows"], sort_keys=True):
        raise ValueError("Warm replay differs from the archived predictions")
    cold = replay(solver, fold, recipe, prefix, cold=True)
    differences = []
    for a, b in zip(reconstructed, cold, strict=True):
        if a["game_id"] != b["game_id"] or (a["forecast"] is None) != (b["forecast"] is None):
            raise ValueError("Cold replay changed availability or occurrence")
        if a["forecast"]:
            differences.extend(abs(x - y) for x, y in zip(a["forecast"], b["forecast"]))
    if differences and max(differences) > 0.001:
        raise ValueError("Cold replay differs from the archived predictions by more than 0.001 points")

    rank = []
    if with_rank:
        for index in sorted({len(reconstructed) * i // 5 for i in range(5)} | {len(reconstructed) - 1}):
            row = reconstructed[index]
            phase = fold.regimes[row["regime"]]
            sample = [event.game for event in phase.history[:row["history_end"] or 0]]
            rank.append({"target_offset": index, "eligible_games": len(sample),
                         **graph_diagnostics(phase.roster, sample)})
    return {"targets": len(reconstructed), "scored": len(differences) // 2,
            "max_abs_cold_score_delta": max(differences, default=None), "rank_snapshots": rank}


def bootstrap(paired, days, seed):
    by_season = []
    for year, rows in sorted(paired.items()):
        groups = defaultdict(list)
        for day, left, right in rows:
            groups[(day - date(year - 1, 7, 1)).days // days].append((left, right))
        by_season.append([(sum(pair[0] for pair in groups[i]), sum(pair[1] for pair in groups[i]))
                          for i in sorted(groups)])
    rng = Random(seed)
    ratios = []
    for _ in range(10000):
        buckets = [values[rng.randrange(len(values))] for values in by_season for _ in values]
        left, right = (sum(column) for column in zip(*buckets))
        ratios.append(1 - left / right)
    ratios.sort()

    def linear_quantile(q):
        location = (len(ratios) - 1) * q
        index = int(location)
        return ratios[index] * (1 - location % 1) + ratios[index + 1] * (location % 1)

    return [linear_quantile(0.025), linear_quantile(0.975)]


def independent_outer(folder, recipe, report, settings):
    cohort = experiment.read_json(folder / "cohort.json")["rows"]
    inputs = experiment.read_json(folder / f"{recipe.key}-evaluator-input.json")
    if len(cohort) != 11490 or inputs["cohort_sha256"] != experiment.file_digest(folder / "cohort.json"):
        raise ValueError("Outer cohort is different from the S03 pin")
    reference = report["d04"]["point"]["reference"]
    if reference is None:
        if any(row["forecasts"][recipe.key] is not None for row in inputs["rows"]):
            raise ValueError("Expected zero strict results")
        return {"scored": 0}
    paired = defaultdict(list)
    for label, row in zip(cohort, inputs["rows"], strict=True):
        if (label["season"], label["game_id"]) != (row["season"], row["game_id"]):
            raise ValueError("Outer archive alignment failed")
        candidate, control = row["forecasts"][recipe.key], row["forecasts"][reference]
        if candidate:
            home, away = candidate["scores"]
            near(candidate["margin"], home - away)
            near(candidate["total"], home + away)
        if candidate and control:
            day = datetime.fromisoformat(label["tip_utc"].replace("Z", "+00:00")).date()
            paired[label["season"]].append((day, loss(candidate["scores"], label["label"]),
                                            loss(control["scores"], label["label"])))
    point = report["d04"]["point"]
    for year, rows in paired.items():
        near(fmean(row[1] for row in rows),
             point["common"][recipe.key]["by_season"][str(year)]["paired_team_score_mae"])
        near(fmean(row[2] for row in rows),
             point["common"][reference]["by_season"][str(year)]["paired_team_score_mae"])
        observed = experiment.read_json(folder / str(year) / "labels.json.gz")["labels"]
        forecast = experiment.read_json(folder / str(year) / f"{recipe.key}.json.gz")["rows"]
        paired_components = [(obs, pred) for obs, pred in zip(observed, forecast)
                             if obs["possessions"] is not None and pred["forecast"]]
        for index, side in enumerate(("home", "away", "total")):
            pace_residuals, rate_residuals, score_bias = [], [], []
            for obs, pred in paired_components:
                p_obs = obs["possessions"]
                p_pred, h_pred, a_pred = pred["components"]
                actual = (*obs["score"], sum(obs["score"]))[index]
                rate_pred = (h_pred, a_pred, h_pred + a_pred)[index]
                pace_residuals.append(p_obs - p_pred)
                rate_residuals.append(actual / p_obs - rate_pred)
                score_bias.append(p_pred * rate_pred - actual)
            covariance = (fmean(p * r for p, r in zip(pace_residuals, rate_residuals))
                          - fmean(pace_residuals) * fmean(rate_residuals))
            evidence = report["season"][str(year)]["all"]["components"]["error_decomposition"][side]
            near(covariance, evidence["residual_covariance_points"])
            near(fmean(score_bias), evidence["forecast_minus_actual_points"])
    pooled = [row for rows in paired.values() for row in rows]
    ratio = 1 - sum(row[1] for row in pooled) / sum(row[2] for row in pooled)
    near(ratio, point["relative_improvement"])
    for item in point["bootstrap"]:
        interval = bootstrap(paired, item["block_days"], settings["bootstrap"]["seed"])
        for actual, expected in zip(interval, item["interval"]):
            near(actual, expected)
    return {"scored": len(pooled), "independent_relative_mae_improvement": ratio}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--solver", type=Path, required=True)
    cli.add_argument("--archive", type=Path, required=True)
    args = cli.parse_args()
    root = experiment.private_directory(args.archive)
    selection = experiment.read_json(root / "selection.json")
    settings = json.loads(experiment.verified_bytes(experiment.ROOT / "docs/validation_config.json",
                                                     experiment.CONFIG_SHA))
    report = experiment.read_json(root / "outer-report.json")
    if experiment.file_digest(root / "selection.json") != report["selection_sha256"]:
        raise ValueError("Outer report does not use the recorded lock")
    solver = Solver(args.solver)
    audit = {"inner_rows_checked": independent_selection(root, selection), "outer": {}}
    for mode, result in report["results"].items():
        for role in ("winner", "challenger"):
            recipe = Recipe(**selection[role])
            folder = root / mode
            metrics = independent_outer(folder, recipe, result[recipe.key], settings)
            audit["outer"].setdefault(mode, {})[recipe.key] = {
                "metrics": metrics,
                "replay": {year: replay_audit(folder / str(year), recipe, solver, role == "winner")
                           for year in s03.FOLDS},
            }
        print(f"Independently checked {mode} metrics and reran both recipes cold", flush=True)
    experiment.private_json(root / "audit.json", audit)
    print(f"Independently checked {audit['inner_rows_checked']:,} inner forecast rows", flush=True)


if __name__ == "__main__":
    main()
