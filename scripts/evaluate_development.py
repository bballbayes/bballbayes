"""Score frozen-format development forecasts and prepare private freeze manifests."""

import argparse
from collections import defaultdict
from datetime import date, timedelta
from hashlib import sha256
from html import escape
import json
import math
from pathlib import Path
from random import Random
import statistics
import sys

if __package__:
    from .cbbd_cache import CacheError, canonical_json
    from .cbbd_normalization import FIRST_SEASON, LAST_SEASON, utc_time
    from .normalize_cbbd import outside_worktree, private_file
else:
    from cbbd_cache import CacheError, canonical_json
    from cbbd_normalization import FIRST_SEASON, LAST_SEASON, utc_time
    from normalize_cbbd import outside_worktree, private_file


CONFIG = Path(__file__).resolve().parents[1] / "docs" / "validation_config.json"
COMPONENTS = ("home", "away", "margin", "total")
SECONDARY_METRICS = tuple(f"{target}_{metric}" for target in ("margin", "total")
                          for metric in ("mae", "rmse", "bias"))


def digest(data):
    return sha256(data).hexdigest()


def is_digest(value):
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def outcomes(scores):
    if not isinstance(scores, list) or len(scores) != 2 or any(
        type(value) not in (int, float) or not math.isfinite(value) or value < 0 for value in scores
    ):
        raise ValueError("Scores must be a pair of finite nonnegative values.")
    home, away = scores
    return home, away, home - away, home + away


def validation_seasons(config):
    seasons = {fold["validation_season"] for fold in config["folds"]}
    if (not seasons <= set(range(FIRST_SEASON, LAST_SEASON + 1))
            or config["protected_ending_year"] != LAST_SEASON + 1):
        raise ValueError("The evaluation configuration must preserve the protected season.")
    if (config["primary_metric"] != "paired_team_score_mae"
            or tuple(config["secondary_metrics"]) != SECONDARY_METRICS):
        raise ValueError("The configuration does not match the implemented metrics.")
    return seasons


def assemble_cohort(data, cohort, config):
    if (cohort["schema"] != "bballbayes-development-cohort-v1"
            or cohort["profile"] != data["profile"]):
        raise ValueError("Use the frozen cohort for the same development profile.")
    seasons = validation_seasons(config)
    if {row["season"] for row in cohort["rows"]} != seasons:
        raise ValueError("The frozen cohort must contain exactly the development validation seasons.")
    keys = {(row["season"], str(row["game_id"])) for row in cohort["rows"]}
    if len(keys) != len(cohort["rows"]):
        raise ValueError("Duplicate game in the frozen cohort.")
    forecasts = {}
    for row in data["rows"]:
        key = row["season"], str(row["game_id"])
        if key not in keys or key in forecasts:
            raise ValueError("Forecast row is outside the frozen cohort or duplicated.")
        forecasts[key] = row["forecasts"]
    return {
        **data,
        "rows": [
            {**row, "forecasts": forecasts.get((row["season"], str(row["game_id"])), {})}
            for row in cohort["rows"]
        ],
    }


def validate_input(data, config):
    if data["schema"] != "bballbayes-development-evaluation-v1":
        raise ValueError("Unsupported development evaluation input schema.")
    if data["profile"] not in ("synthetic", "provider-proxy", "qualified-development"):
        raise ValueError("Use a development profile.")
    mode, delay = data["mode"], data["reporting_delay_hours"]
    if not ((mode == "verified" and delay is None)
            or (mode == "retrospective" and delay in config["retrospective_delay_hours"])):
        raise ValueError("Select one timing mode and its approved reporting delay.")
    seasons = validation_seasons(config)
    rows = data["rows"]
    # Refuse even mixed-partition inputs before inspecting any score or forecast.
    if {row["season"] for row in rows} != seasons:
        raise ValueError("Use exactly the frozen development validation seasons.")
    names = [data["candidate"], *data["baselines"]]
    if not data["baselines"] or any(not isinstance(name, str) or not name.strip() for name in names):
        raise ValueError("Declare a candidate and at least one named frozen baseline.")
    if len(set(names)) != len(names):
        raise ValueError("Candidate and frozen baseline names must be unique.")
    by_season = defaultdict(list)
    seen = set()
    for row in rows:
        season = row["season"]
        key = season, str(row["game_id"])
        tip = utc_time(row["tip_utc"])
        if (key in seen or tip is None or not date(season - 1, 7, 1) <= tip.date() < date(season, 7, 1)):
            raise ValueError("Duplicate occurrence or invalid tip date.")
        seen.add(key)
        scores = outcomes(row["label"])
        if scores[0] == scores[1]:
            raise ValueError("Full-game outcome labels must have a winner.")
        if not row["forecasts"].keys() <= set(names):
            raise ValueError("Forecast belongs to an undeclared model.")
        for forecast in row["forecasts"].values():
            if forecast is None:
                continue
            outcomes(forecast["scores"])
            if mode == "verified":
                cutoff = tip - timedelta(hours=1)
                inputs = utc_time(forecast.get("inputs_verified_by_utc"))
                frozen = utc_time(forecast.get("forecast_frozen_at_utc"))
                evidence = forecast.get("input_manifest_sha256", "")
                if (inputs is None or frozen is None or not inputs <= cutoff <= frozen <= tip - timedelta(minutes=30)
                        or not is_digest(evidence)):
                    raise ValueError("Verified forecasts require cutoff evidence and a timely frozen issue.")
        by_season[season].append(row)
    return {year: sorted(subset, key=lambda row: (utc_time(row["tip_utc"]), str(row["game_id"])))
            for year, subset in sorted(by_season.items())}


def scored(rows, model):
    return [row for row in rows if row["forecasts"].get(model) is not None]


def point_errors(row, model):
    return [p - y for p, y in zip(outcomes(row["forecasts"][model]["scores"]), outcomes(row["label"]))]


def loss(row, model):
    home, away, _, _ = point_errors(row, model)
    return (abs(home) + abs(away)) / 2


def point_report(rows, model):
    available = scored(rows, model)
    count = len(available)
    report = {"eligible": len(rows), "scored": count, "missing": len(rows) - count,
              "coverage": count / len(rows) if rows else None, "paired_team_score_mae": None}
    report.update(dict.fromkeys(SECONDARY_METRICS))
    if available:
        errors = [point_errors(row, model) for row in available]
        report["paired_team_score_mae"] = math.fsum(abs(e[0]) + abs(e[1]) for e in errors) / (2 * count)
        for component, index in (("margin", 2), ("total", 3)):
            values = [e[index] for e in errors]
            report[f"{component}_mae"] = math.fsum(map(abs, values)) / count
            report[f"{component}_rmse"] = math.sqrt(math.fsum(value ** 2 for value in values) / count)
            report[f"{component}_bias"] = math.fsum(values) / count
    return report


def coverage_pass(seasons, model, minimum):
    return all(len(scored(rows, model)) / len(rows) >= minimum for rows in seasons.values())


def select_reference(seasons, baselines, minimum):
    candidates = [b for b in baselines if coverage_pass(seasons, b, minimum)]
    common = [row for rows in seasons.values() for row in rows
              if candidates and all(row["forecasts"].get(b) is not None for b in candidates)]
    if not common or {row["season"] for row in common} != seasons.keys():
        return None, {"scored": len(common), "mae": {}}
    mae = {b: point_report(common, b)["paired_team_score_mae"] for b in candidates}
    return min(mae, key=lambda b: (mae[b], b)), {"scored": len(common), "mae": mae}


def percentile(sorted_values, probability):
    rank = probability * (len(sorted_values) - 1)
    lo, hi = math.floor(rank), math.ceil(rank)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (rank - lo)


def block_interval(pairs, days, config):
    blocks = []
    for year, subset in pairs.items():
        start = date(year - 1, 7, 1)
        chunks = defaultdict(lambda: [0.0, 0.0])
        for tip, candidate_loss, reference_loss in subset:
            block = chunks[(tip - start).days // days]
            block[0] += candidate_loss
            block[1] += reference_loss
        blocks.append([chunks[index] for index in sorted(chunks)])
    result = {"block_days": days, "blocks_per_season": [len(s) for s in blocks],
              "replicates": config["replicates"], "valid_replicates": 0, "interval": None}
    if not all(len(sample) >= 2 for sample in blocks):
        return result
    random = Random(config["seed"])
    improvements = []
    for _ in range(config["replicates"]):
        indices = (sample[random.randrange(len(sample))] for sample in blocks for _ in sample)
        left, right = 0.0, 0.0
        for a, b in indices:
            left += a
            right += b
        if right > 0:
            improvements.append((right - left) / right)
    result["valid_replicates"] = len(improvements)
    if len(improvements) == config["replicates"]:
        alpha = (1 - config["confidence_level"]) / 2
        improvements.sort()
        result["interval"] = [percentile(improvements, alpha), percentile(improvements, 1 - alpha)]
    return result


def point_comparison(seasons, data, config):
    model = data["candidate"]
    minimum = config["minimum_season_coverage"]
    reference, selection = select_reference(seasons, data["baselines"], minimum)
    all_rows = [row for rows in seasons.values() for row in rows]
    names = [model, *data["baselines"]]
    unpaired = {name: {
        "pooled": point_report(all_rows, name),
        "by_season": {year: point_report(rows, name) for year, rows in seasons.items()},
    } for name in names}
    report = {"models": unpaired, "reference": reference, "reference_selection": selection,
              "common": None, "relative_improvement": None, "bootstrap": [],
              "criteria": {"candidate_coverage": coverage_pass(seasons, model, minimum),
                           "applicable_reference": reference is not None,
                           "minimum_improvement": False, "no_season_deterioration": False,
                           "positive_primary_interval": False}}
    if reference is None:
        return report

    common = {year: scored(scored(rows, model), reference) for year, rows in seasons.items()}
    pooled = [row for rows in common.values() for row in rows]
    report["common"] = {name: {
        "pooled": point_report(pooled, name),
        "by_season": {year: point_report(rows, name) for year, rows in common.items()},
    } for name in (model, reference)}
    if not all(common.values()):
        return report
    pairs = {year: [(utc_time(row["tip_utc"]).date(), loss(row, model), loss(row, reference))
                    for row in rows] for year, rows in common.items()}
    candidate_mae = report["common"][model]["pooled"]["paired_team_score_mae"]
    reference_mae = report["common"][reference]["pooled"]["paired_team_score_mae"]
    improvement = (reference_mae - candidate_mae) / reference_mae if reference_mae > 0 else None
    report["relative_improvement"] = improvement
    settings = config["bootstrap"]
    report["bootstrap"] = [block_interval(pairs, days, settings)
                           for days in (settings["block_days"], *settings["sensitivity_days"])]
    primary = report["bootstrap"][0]["interval"]
    report["criteria"].update({
        "minimum_improvement": improvement is not None and improvement >= config["minimum_relative_improvement"],
        "no_season_deterioration": all(
            math.fsum(pair[1] - pair[2] for pair in rows) <= 0 for rows in pairs.values()
        ),
        "positive_primary_interval": primary is not None and primary[0] > 0,
    })
    return report


def crps(sorted_draws, outcome):
    count = len(sorted_draws)
    return (math.fsum(abs(draw - outcome) for draw in sorted_draws) / count
            - math.fsum((2 * i - count + 1) * draw for i, draw in enumerate(sorted_draws)) / count ** 2)


def probability_row(row, model, levels):
    forecast = row["forecasts"].get(model)
    if forecast is None:
        return None
    p, draws = forecast.get("home_win_probability"), forecast.get("score_draws")
    if p is None and draws is None:
        return None
    if type(p) not in (int, float) or not 0 <= p <= 1 or not isinstance(draws, list) or not draws:
        raise ValueError("Probabilistic forecasts require a home win probability and joint score draws.")
    actual = outcomes(row["label"])
    win = int(actual[0] > actual[1])
    samples = [outcomes(draw) for draw in draws]
    if any(sample[0] == sample[1] for sample in samples):
        raise ValueError("Full-game predictive score draws must have a winner.")
    components = {}
    for name, observed, values in zip(COMPONENTS, actual, zip(*samples)):
        ordered = sorted(values)
        interval_hits = {}
        for level in levels:
            tail = (1 - float(level)) / 2
            interval_hits[level] = percentile(ordered, tail) <= observed <= percentile(ordered, 1 - tail)
        components[name] = {"crps": crps(ordered, observed), "hits": interval_hits}
    q = p if win else 1 - p
    return {"p": p, "win": win, "brier": (p - win) ** 2,
            "log_loss": -math.log(q) if q > 0 else math.inf, "components": components}


def wilson(hits, count):
    z = statistics.NormalDist().inv_cdf(0.975)
    rate = hits / count
    divisor = 1 + z * z / count
    center = (rate + z * z / (2 * count)) / divisor
    radius = z * math.sqrt(rate * (1 - rate) / count + z * z / (4 * count ** 2)) / divisor
    return [max(0, center - radius), min(1, center + radius)]


def probability_report(predictions, eligible, settings):
    edges = settings["reliability_bin_edges"]
    levels = settings["interval_coverage_tolerance"]
    bins = [[] for _ in edges[1:]]
    for row in predictions:
        index = next(i for i, ceiling in enumerate(edges[1:])
                     if row["p"] < ceiling or ceiling == 1)
        bins[index].append(row)
    reliability = []
    for lower, upper, rows in zip(edges, edges[1:], bins):
        count = len(rows)
        wins = sum(row["win"] for row in rows)
        reliability.append({
            "lower": lower, "upper": upper, "count": count,
            "mean_probability": statistics.mean(row["p"] for row in rows) if rows else None,
            "win_rate": wins / count if count else None,
            "wilson_95": wilson(wins, count) if count else None,
        })
    count = len(predictions)
    result = {"eligible": eligible, "scored": count, "missing": eligible - count,
              "coverage": count / eligible if eligible else None, "reliability": reliability,
              "ece": None, "brier": None, "log_loss": None, "infinite_log_loss": False,
              "components": {}}
    if count:
        result["brier"] = statistics.mean(row["brier"] for row in predictions)
        result["infinite_log_loss"] = any(math.isinf(row["log_loss"]) for row in predictions)
        if not result["infinite_log_loss"]:
            result["log_loss"] = statistics.mean(row["log_loss"] for row in predictions)
        result["ece"] = math.fsum(b["count"] * abs(b["mean_probability"] - b["win_rate"])
                                  for b in reliability if b["count"]) / count
        for component in COMPONENTS:
            rows = [row["components"][component] for row in predictions]
            intervals = {}
            for level in levels:
                hits = sum(row["hits"][level] for row in rows)
                intervals[level] = {"hits": hits, "coverage": hits / count, "wilson_95": wilson(hits, count)}
            result["components"][component] = {"crps": statistics.mean(row["crps"] for row in rows),
                                               "intervals": intervals}
    return result


def probabilistic_comparison(seasons, data, config):
    if type(data["probabilistic"]) is not bool:
        raise ValueError("Declare whether the candidate is probabilistic.")
    name, reference = data["candidate"], data.get("probability_reference")
    rows = [row for subset in seasons.values() for row in subset]
    settings = config["probabilistic"]
    levels = settings["interval_coverage_tolerance"]
    if not data["probabilistic"]:
        if any(any((row["forecasts"].get(name) or {}).get(field) is not None
                   for field in ("home_win_probability", "score_draws")) for row in rows):
            raise ValueError("Candidate has probabilistic outputs but is declared deterministic.")
        return {"status": "not_applicable"}
    if reference not in data["baselines"]:
        raise ValueError("Declare a frozen probabilistic reference from the baseline list.")
    predictions = [(row, probability_row(row, name, levels), probability_row(row, reference, levels))
                   for row in rows]

    def summarize(records, index):
        available = [item[index] for item in records if item[index] is not None]
        return probability_report(available, len(records), settings)

    overall = summarize(predictions, 1)
    groups = defaultdict(list)
    for item in predictions:
        row = item[0]
        groups["season", str(row["season"])].append(item)
        subgroups = row.get("subgroups", {})
        if not isinstance(subgroups, dict):
            raise ValueError("Subgroups must be a mapping of dimensions to labels.")
        for key, val in subgroups.items():
            if key == "season" or not isinstance(val, str) or not val:
                raise ValueError("Use a nonempty string label for each subgroup other than season.")
            groups[key, val].append(item)
    common = [item for item in predictions if item[1] is not None and item[2] is not None]
    current, prior = summarize(common, 1), summarize(common, 2)
    coverage = config["minimum_season_coverage"]
    per_season = [group for (key, _), group in groups.items() if key == "season"]
    return {
        "status": "evaluated", "reference": reference, "candidate": overall,
        "subgroups": [{"dimension": key, "value": val, "candidate": summarize(group, 1),
                       "reference": summarize(group, 2)} for (key, val), group in sorted(groups.items())],
        "common": {"candidate": current, "reference": prior},
        "criteria": {
            "probabilistic_coverage": all(
                sum(item[1] is not None for item in group) / len(group) >= coverage for group in per_season
            ),
            "reference_coverage": all(
                sum(item[2] is not None for item in group) / len(group) >= coverage for group in per_season
            ),
            "brier_noninferior": bool(common) and current["brier"] <= prior["brier"],
            "log_loss_noninferior": bool(common) and not current["infinite_log_loss"] and (
                prior["infinite_log_loss"] or current["log_loss"] <= prior["log_loss"]
            ),
            "ece": overall["ece"] is not None and overall["ece"] <= settings["maximum_ece"],
            "interval_calibration": bool(overall["scored"]) and all(
                abs(component["intervals"][level]["coverage"] - float(level)) <= tolerance
                or math.isclose(abs(component["intervals"][level]["coverage"] - float(level)),
                                tolerance, rel_tol=0, abs_tol=1e-15)
                for component in overall["components"].values() for level, tolerance in levels.items()
            ),
        },
    }


def evaluate(data, settings):
    seasons = validate_input(data, settings)
    point = point_comparison(seasons, data, settings)
    probability = probabilistic_comparison(seasons, data, settings)
    primary = (data["mode"] == "verified"
               or data["reporting_delay_hours"] == settings["primary_retrospective_delay_hours"])
    return {
        "schema": "bballbayes-development-evaluation-report-v1",
        "profile": data["profile"], "mode": data["mode"],
        "reporting_delay_hours": data["reporting_delay_hours"],
        "primary_timing_run": primary,
        "release_eligible": False, "point": point, "probability": probability,
        "statistical_promotion_criteria_met": primary and all(point["criteria"].values())
        and all(probability.get("criteria", {}).values()),
    }


def reliability_svg(report):
    probability = report["probability"]
    if probability["status"] == "not_applicable":
        raise ValueError("A reliability diagram requires probabilistic forecasts.")
    series = [(key, probability["common"][key]["reliability"], color)
              for key, color in (("candidate", "#176c91"), ("reference", "#9e4521"))]
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 480 455" role="img" '
        'aria-label="Home-win reliability diagram on common scored games">',
        '<rect width="480" height="455" fill="white"/>',
        '<path d="M60 42V382H400" fill="none" stroke="#333"/>',
        '<path d="M60 382L400 42" stroke="#888" stroke-dasharray="5 5"/>',
        '<g font-family="sans-serif" font-size="12" fill="#222">',
        '<text x="60" y="24">Home-win reliability on common scored games</text>',
        '<text x="146" y="423">Mean predicted home win probability</text>',
        '<text x="16" y="284" transform="rotate(-90 16 284)">Observed home win frequency</text>',
    ]
    for i in range(0, 11, 2):
        x, y = 60 + 34 * i, 382 - 34 * i
        parts.append(f'<text x="{x-8}" y="400">{i/10:.1f}</text>')
        parts.append(f'<text x="34" y="{y+4}">{i/10:.1f}</text>')
    for index, (name, bins, color) in enumerate(series):
        parts.append(f'<text x="{90 + 130 * index}" y="443" fill="{color}">{escape(name)}</text>')
        for b in bins:
            if b["count"]:
                x, y = 60 + 340 * b["mean_probability"], 382 - 340 * b["win_rate"]
                low, high = b["wilson_95"]
                parts.append(f'<path d="M{x} {382-340*low} V{382-340*high}" stroke="{color}"/>')
                parts.append(f'<circle cx="{x}" cy="{y}" r="4" fill="{color}"><title>'
                             f'{name} bin, n={b["count"]}</title></circle>')
    return "\n".join([*parts, "</g></svg>", ""])


def create_freeze(paths, config_bytes):
    settings = json.loads(config_bytes)
    validation_seasons(settings)
    manifest = paths["training-manifest"].read_bytes()
    training = json.loads(manifest)
    years = training["ending_seasons"]
    if (not isinstance(years, list) or not years
            or any(type(y) is not int or not FIRST_SEASON <= y <= LAST_SEASON for y in years)):
        raise ValueError("Training manifest must list only authorized development seasons.")
    folds = training["fold_manifests"]
    if not isinstance(folds, dict) or set(folds) != {
        str(fold["validation_season"]) for fold in settings["folds"]
    }:
        raise ValueError("Pin each approved validation fold training manifest.")
    for fold in settings["folds"]:
        entry = folds[str(fold["validation_season"])]
        expected = list(range(fold["train_start"], fold["train_end"] + 1))
        if entry["ending_seasons"] != expected or not is_digest(entry["sha256"]):
            raise ValueError("A fold training manifest has an invalid partition or hash.")
    seed_bytes = paths["model-seeds"].read_bytes()
    seeds = json.loads(seed_bytes)
    if not isinstance(seeds, dict) or not seeds or any(type(seed) is not int for seed in seeds.values()):
        raise ValueError("Record a named integer seed for every model RNG or deterministic run.")
    reference_bytes = paths["references"].read_bytes()
    references = json.loads(reference_bytes)
    if (not isinstance(references, dict) or not references
            or any(not key or not is_digest(value) for key, value in references.items())):
        raise ValueError("Record each frozen reference ID and its manifest SHA-256.")
    reviewed_bytes = {"training-manifest": manifest, "model-seeds": seed_bytes, "references": reference_bytes}
    artifacts = {key: digest(reviewed_bytes[key] if key in reviewed_bytes else path.read_bytes())
                 for key, path in paths.items()}
    return {"schema": "bballbayes-freeze-v1", "holdout_authorized": False,
            "validation_config_sha256": digest(config_bytes),
            "evaluator_sha256": digest(Path(__file__).read_bytes()),
            "time_policy_sha256": digest(Path(__file__).with_name("cbbd_normalization.py").read_bytes()),
            "python_version": sys.version.split()[0],
            "bootstrap_seed": settings["bootstrap"]["seed"], "model_seeds": seeds,
            "artifacts_sha256": artifacts}


def write_private(path, text):
    path = path.expanduser()
    directory = path.parent.resolve()
    if not outside_worktree(directory):
        raise ValueError("Choose an output outside Git worktrees.")
    with private_file(directory / path.name) as stream:
        stream.write(text)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    score = commands.add_parser("score")
    score.add_argument("--input", required=True, type=Path)
    score.add_argument("--cohort", required=True, type=Path)
    score.add_argument("--output", required=True, type=Path)
    score.add_argument("--reliability-svg", type=Path)
    freeze = commands.add_parser("freeze")
    artifact_args = ("model-spec", "parameters", "training-manifest", "references", "model-seeds")
    for key in artifact_args:
        freeze.add_argument(f"--{key}", required=True, type=Path)
    freeze.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        config_bytes = CONFIG.read_bytes()
        svg = None
        if args.command == "score":
            data = args.input.expanduser().read_bytes()
            cohort = args.cohort.expanduser().read_bytes()
            settings = json.loads(config_bytes)
            inputs = json.loads(data)
            if inputs["cohort_sha256"] != digest(cohort):
                raise ValueError("Forecast input does not match its frozen cohort hash.")
            result = evaluate(assemble_cohort(inputs, json.loads(cohort), settings), settings)
            result.update({"input_sha256": digest(data), "cohort_sha256": digest(cohort),
                           "validation_config_sha256": digest(config_bytes),
                           "evaluator_sha256": digest(Path(__file__).read_bytes())})
            if args.reliability_svg:
                svg = reliability_svg(result)
        else:
            result = create_freeze({key: getattr(args, key.replace("-", "_")).expanduser()
                                    for key in artifact_args}, config_bytes)
            result["freeze_sha256"] = digest(canonical_json(result).encode("ascii"))
        write_private(args.output, json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n")
        if svg is not None:
            write_private(args.reliability_svg, svg)
    except (OSError, TypeError, KeyError, ValueError, CacheError) as error:
        parser.exit(1, f"Development evaluation failed: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
