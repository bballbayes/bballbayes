"""D-04 packed draw adapter and descriptive diagnostics for S05.05."""

from collections import defaultdict
from datetime import date
import math
from random import Random
from statistics import fmean
from unittest.mock import patch

from . import evaluate_development as d04
from .s05_component import MODEL, forward, residual
from .s05_component_preflight import component_diagnostic
from .s05_outer_inputs import POINT_MODELS, YEARS, key
from .s05_residual_distribution import MODELS, interval


def parity(row, prediction, draws, metrics, levels, ranked=None):
    """Compare the packed scorer with raw D-04 on an independently loaded draw slice."""
    payload = {"label": row["label"], "forecasts": {MODEL: {
        "home_win_probability": prediction["home_win_probability"],
        "score_draws": [[h, a] for h, a in zip(draws[::2], draws[1::2])],
    }}}
    reference = d04.probability_row(payload, MODEL, levels)
    if any(reference[name] != metrics[name] for name in ("p", "win", "log_loss", "brier")):
        raise ValueError("Packed Brier or log loss disagrees with the frozen evaluator")
    maximum_crps = 0
    home, away = draws[::2], draws[1::2]
    samples = [home, away, [h-a for h, a in zip(home, away)], [h+a for h, a in zip(home, away)]]
    for index, name in enumerate(d04.COMPONENTS):
        raw = reference["components"][name]
        packed = metrics["components"][name]
        maximum_crps = max(maximum_crps, abs(raw["crps"]-packed["crps"]))
        if raw["hits"] != packed["hits"] or maximum_crps > 1e-11:
            raise ValueError("Packed intervals or CRPS disagree with the frozen evaluator")
        ordered = sorted(samples[index])
        for level in levels:
            bounds = interval(ordered, level)
            if bounds[1]-bounds[0] != packed["width"][level]:
                raise ValueError("Packed interval widths disagree with the frozen evaluator")
            if ranked is not None and interval(ranked[index], level) != bounds:
                raise ValueError("Packed interval endpoints disagree with the frozen evaluator")
    return maximum_crps


def report_probability(predictions, model, rows, settings):
    available = [predictions[key(row)][model] for row in rows if model in predictions[key(row)]]
    report = d04.probability_report(available, len(rows), settings)
    for name, component in report["components"].items():
        for level, coverage in component["intervals"].items():
            coverage["mean_width"] = fmean(p["components"][name]["width"][level] for p in available)
    return report


def grouped(rows):
    groups = defaultdict(list)
    for row in rows:
        groups["season", str(row["season"])].append(row)
        for dimension, value in row["subgroups"].items():
            groups[dimension, value].append(row)
    return groups


def group_label(label, target):
    games = target["history"]
    return {"venue": target["venue"] or "unavailable", "phase": label["phase"],
            "duration": label["overtime_status"],
            "history": "unavailable" if games is None else "cold" if games == 0 else
                "first-five" if games < 5 else "established",
            "score_source": "score-only" if label["possessions"] is None else "paired-box"}


def score_bias(rows, model):
    errors = [d04.point_errors(row, model) for row in d04.scored(rows, model)]
    return [fmean(component) for component in zip(*errors)] if errors else None


def evaluate(data, settings, metrics):
    """Delegate model selection, gates, coverage and metrics to unchanged D-04."""
    candidate = data["candidate"]
    benchmark = data["probability_reference"]
    if candidate != MODEL or benchmark != MODELS[0] or tuple(data["baselines"]) != POINT_MODELS:
        raise ValueError("Evaluator model IDs differ from the predeclared comparison")

    def packed_probability_row(row, model, levels):
        if tuple(levels) != tuple(settings["probabilistic"]["interval_coverage_tolerance"]):
            raise ValueError("Packed scoring attempted with a different interval configuration")
        forecast = row["forecasts"].get(model)
        packed = metrics[key(row)].get(model)
        if (forecast is None) != (packed is None):
            raise ValueError("Packed and point forecast availability disagree")
        if forecast is not None and forecast["home_win_probability"] != packed["p"]:
            raise ValueError("Packed scoring probability differs from the archived forecast")
        return packed

    # The patch is scoped to this offline call. All D-04 report, reference,
    # selection, interval, coverage and threshold logic runs unmodified.
    with patch.object(d04, "probability_row", packed_probability_row):
        report = d04.evaluate(data, settings)

    probabilities = settings["probabilistic"]
    rows = data["rows"]
    own = {model: report_probability(metrics, model, rows, probabilities) for model in (candidate, benchmark)}
    common = [row for row in rows if all(m in metrics[key(row)] for m in (candidate, benchmark))]
    common_reports = {m: report_probability(metrics, m, common, probabilities) for m in (candidate, benchmark)}
    for role, model in (("candidate", candidate), ("reference", benchmark)):
        if common_reports[model]["scored"] != report["probability"]["common"][role]["scored"]:
            raise ValueError("Packed common set changed between reports")
    groups = [{"dimension": dimension, "value": value, "eligible": len(group),
               "point": {model: d04.point_report(group, model) for model in (candidate, POINT_MODELS[-2])},
               "point_bias_h_a_margin_total": {m: score_bias(group, m) for m in (candidate, POINT_MODELS[-2])},
               "probability": {m: report_probability(metrics, m, group, probabilities) for m in (candidate, benchmark)}}
              for (dimension, value), group in sorted(grouped(rows).items())]
    return report, {"own": own, "common": common_reports, "groups": groups,
                    "point_bias_h_a_margin_total": {m: score_bias(rows, m) for m in (candidate, POINT_MODELS[-2])}}


def independent_audit(data, report, metrics, settings):
    """Independent game-level point, probability and block-bootstrap reconciliation."""
    candidate = data["candidate"]
    probability_reference = data["probability_reference"]
    reference = report["point"]["reference"]
    paired = [row for row in data["rows"] if row["forecasts"].get(candidate) is not None and
              row["forecasts"].get(reference) is not None]

    def errors(row, model):
        return sum(abs(a-b) for a, b in zip(row["label"], row["forecasts"][model]["scores"]))/2

    check = {}
    boot = settings["bootstrap"]
    for model in (candidate, reference):
        value = math.fsum(errors(row, model) for row in paired)/len(paired) if paired else None
        official = (report["point"]["common"] or {}).get(model, {}).get("pooled", {}).get("paired_team_score_mae")
        if value is not None and (official is None or not math.isclose(value, official, abs_tol=1e-12, rel_tol=0)):
            raise ValueError("Independent common-set point MAE disagrees")
        check[model] = value
    for role, model in (("candidate", candidate), ("reference", probability_reference)):
        matched = [r for r in data["rows"] if candidate in metrics[key(r)] and probability_reference in metrics[key(r)]]
        if not matched:
            continue
        probabilities = [metrics[key(row)][model]["p"] for row in matched]
        actual = [int(row["label"][0] > row["label"][1]) for row in matched]
        brier = fmean((p-y)**2 for p, y in zip(probabilities, actual))
        log_loss = -fmean(math.log(p if y else 1-p) for p, y in zip(probabilities, actual))
        official = report["probability"]["common"][role]
        if len(actual) != official["scored"] or any(abs(value-official[m]) > 1e-14 for m, value in
                                                  (("brier", brier), ("log_loss", log_loss))):
            raise ValueError("Independent common-set event metrics disagree")
    ci_max = 0
    for result in report["point"]["bootstrap"]:
        by_block = defaultdict(list)
        for row in sorted(paired, key=lambda r: (d04.utc_time(r["tip_utc"]), str(r["game_id"]))):
            year = row["season"]
            day = d04.utc_time(row["tip_utc"]).date()
            block = (day.toordinal()-date(year-1, 7, 1).toordinal()) // result["block_days"]
            by_block[year, block].append((errors(row, candidate), errors(row, reference)))
        blocks = [[tuple(map(math.fsum, zip(*pairs))) for (y, _), pairs in sorted(by_block.items()) if y == year]
                  for year in YEARS]
        if [len(values) for values in blocks] != result["blocks_per_season"]:
            raise ValueError("Independent bootstrap block populations disagree")
        if result["interval"] is None:
            continue
        random = Random(boot["seed"])
        improvements = []
        for _ in range(boot["replicates"]):
            selected = [values[random.randrange(len(values))] for values in blocks for _ in values]
            left, right = map(math.fsum, zip(*selected))
            if right:
                improvements.append(1-left/right)
        if len(improvements) != result["valid_replicates"]:
            raise ValueError("Independent usable bootstrap replicate count disagrees")
        improvements.sort()
        tail = (1-boot["confidence_level"])/2
        ci_max = max(ci_max, *(abs(d04.percentile(improvements, level)-limit)
                              for level, limit in zip((tail, 1-tail), result["interval"])))
    if ci_max > 1e-12:
        raise ValueError("Independent bootstrap confidence intervals disagree")
    return {"common_point_mae": check, "maximum_bootstrap_endpoint_error": ci_max}


def dispersion(rows, targets, labels, fit):
    available = [row for row in rows if row["forecasts"].get(MODEL) is not None]
    context = {}
    for row in available:
        current = targets[key(row)]
        h, a = current["s04_scores"]
        context[key(row)] = (current["components"][0], h+a, abs(h-a))
    cuts = [[d04.percentile(sorted(values), q) for q in (.25, .5, .75)]
            for values in zip(*context.values())]
    groups = defaultdict(list)
    excluded = defaultdict(int)
    for row in available:
        occurrence = key(row)
        target = targets[occurrence]
        label = labels[occurrence]
        if label["possessions"] is None:
            excluded["score-only"] += 1
            continue
        observed = residual(target["components"], label["possessions"], label["score"])
        law = fit.predict(target["components"])
        sample = forward(law.lower, [a-b for a, b in zip(observed, law.mean)])
        groups["overall"].append(sample)
        groups[f"season/{row['season']}"].append(sample)
        for dimension in ("duration", "history", "phase", "venue"):
            value = row["subgroups"][dimension]
            groups[f"{dimension}/{value}"].append(sample)
            groups[f"season/{row['season']}/{dimension}/{value}"].append(sample)
        for name, value, boundaries in zip(("pace", "total", "abs_margin"), context[occurrence], cuts):
            groups[f"{name}/q{1+sum(value>b for b in boundaries)}"].append(sample)
    return {"quartile_cutoffs": cuts, "excluded": dict(excluded), "groups": {
        group: component_diagnostic(values) for group, values in sorted(groups.items())}}
