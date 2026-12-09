"""Earlier-only numerical, simulation and calibration checks for S05.04."""

from collections import Counter, defaultdict
from dataclasses import asdict
from hashlib import sha256
import json
import platform
from math import exp, fsum, isfinite, log, sqrt
from statistics import NormalDist, correlation, fmean, stdev
import subprocess
from time import perf_counter

from . import evaluate_development as d04
from . import run_development_point_models as s04
from .s05_component import (
    DRAWS, LEVELS, MODEL, Unavailable, Oriented, covariance, d04_probability, fit_model,
    forward, orientations, residual,
)
from .s05_residual_distribution import interval, packed_for_scores, seed_for
from .s05_residual_inputs import DELAYS, checked_json

SOURCES = (
    "docs/S05_COMPONENT_CALIBRATION_SPEC.md", "docs/validation_config.json", "scripts/evaluate_development.py",
    "scripts/s05_component.py", "scripts/s05_component_kernel.cpp", "scripts/s05_component_inputs.py",
    "scripts/s05_component_preflight.py", "scripts/s05_component_benchmark.py", "scripts/run_s05_component.py",
    "tools/s05_component_reference.jl",
)
NORMAL = NormalDist()


def config():
    return json.loads(s04.verified_bytes(d04.CONFIG, s04.CONFIG_SHA))["probabilistic"]


def package(output, delay, kind="inputs"):
    if delay not in DELAYS or kind not in ("inputs", "labels"):
        raise ValueError("Only the pinned preflight modes and roles are supported")
    manifest = s04.read_json(output / "inputs-manifest.json")
    if manifest["limits"] != {"first_ending_year": 2017, "last_ending_year": 2023}:
        raise ValueError("Only earlier-development inputs are authorized")
    content = checked_json(output, f"{kind}-{delay}.json.gz", manifest["files"])
    targets = content if kind == "labels" else content["targets"]
    if any(t["season"] != 2023 for t in targets):
        raise ValueError("Only ending-year 2023 targets are authorized")
    ids = [t["game_id"] for t in targets]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate target occurrences")
    if kind == "inputs":
        if content["delay"] != delay or content["mode"] != f"retrospective-{delay}":
            raise ValueError("Mismatched preflight modes")
        blocks = {"covariance": {2019, 2020, 2021}, "preflight": {2022}, "frozen": {2022, 2023}}
        for block, years in blocks.items():
            rows = content["lineage"][block]
            if ({r["year"] for r in rows} != years or len({(r["year"], r["game_id"]) for r in rows}) != len(rows)
                    or sum(r["status"] == "complete" for r in rows) != len(content["training"][block])):
                raise ValueError("Invalid or mismatched training partition")
    return content


def training(data):
    sets = data["training"]
    sigma, cov_audit = covariance([response for _, response in sets["covariance"]])
    preflight, preflight_audit = fit_model(sigma, sets["preflight"])
    frozen, frozen_audit = fit_model(sigma, sets["frozen"])
    return preflight, frozen, {"covariance": cov_audit, "preflight": preflight_audit,
                               "frozen": frozen_audit, "block_counts": data["audit"]}


def make_forecast(kernel, fit, target):
    if target["components"] is None:
        return None, {"missing": target.get("missing") or "s04_components_unavailable"}
    if fit is None:
        return None, {"missing": "calibration_fit_unavailable"}
    row = {}
    try:
        laws = orientations(fit, target["components"], target["venue"])
        row = kernel.summarize(laws)
        row["home_win_probability"] = d04_probability(*row["log_win"])
        row["largest_feature"] = max(law.largest_feature for law in laws)
        row["leverage"] = max(law.leverage for law in laws)
        row["venue_unknown"] = target["venue"] == "unknown"
        row["s04_scores"] = target["s04_scores"]
        return laws, row
    except Unavailable as exc:
        return None, {**row, "missing": str(exc)}


def forecast_targets(kernel, output):
    for delay in DELAYS:
        start = perf_counter()
        data = package(output, delay)
        try:
            preflight, frozen, audit = training(data)
        except Unavailable as exc:
            preflight, frozen, audit = None, None, {"missing": str(exc)}
        rows = {}
        for target in data["targets"]:
            _, row = make_forecast(kernel, preflight, target)
            rows[target["game_id"]] = row
        s04.private_json(output / f"fit-{delay}.json", {
            "preflight": asdict(preflight) if preflight else None,
            "frozen_for_later_review": asdict(frozen) if frozen else None,
            "audit": audit,
        })
        s04.private_json(output / f"forecasts-{delay}.json.gz", rows)
        print(f"{delay}h: seeded-draw inputs frozen; deterministic forecast misses "
              f"{Counter(row['missing'] for row in rows.values() if 'missing' in row)}; "
              f"{perf_counter()-start:.2f}s", flush=True)


def gaussian(home, away, spread_home, spread_away, rho):
    # Degenerate pace in analytic synthetic score panels is represented by the
    # zero first row. The projected bivariate distribution is nondegenerate.
    return Oriented([home, away], [0.0]*3,
                    [[0.0]*3, [spread_home, 0.0, 0.0],
                     [rho*spread_away, sqrt(1-rho*rho)*spread_away, 0.0]])


def synthetic_cases():
    ordinary = {
        "diagonal": gaussian(log(45), log(51), .15, .17, 0.0),
        "ordinary-correlated": gaussian(log(70), log(67), .14, .16, .35),
        "near-zero": gaussian(-2, -.7, .32, .4, .4),
        "integer-boundary": gaussian(log(2), log(3), .03, .04, -.2),
    }
    stress = {
        "positive-correlation": gaussian(log(45), log(46), .06, .06, .999),
        "negative-correlation": gaussian(log(45), log(46), .06, .06, -.999),
    }
    for exponent, z in [(4, 3.54), (12, 6.94), (30, 11.39)]:
        a, b = log(2) - .03*z, log(2.5)
        stress[f"rare-home-{exponent}"] = gaussian(a, b, .03, .008, 0)
        stress[f"rare-away-{exponent}"] = gaussian(b, a, .008, .03, 0)
    return ordinary, stress


def sample_targets(content, forecasts):
    available = [row for row in content["targets"] if "missing" not in forecasts[str(row["game_id"])]]
    available.sort(key=lambda row: (row["scheduled_tip_utc"], row["game_id"]))
    if len(available) < 24:
        raise ValueError("Fewer than 24 issued targets in a mode")
    return [available[j*(len(available)-1)//23] for j in range(24)]


def reference(kernel, output, julia):
    ordinary, stress = synthetic_cases()
    cases = {name: law.score_normal() for name, law in (ordinary | stress).items()}
    # Check an issued ordinary forecast from each retrospective mode, including
    # both orientations if the predeclared middle fixture is symmetric.
    for delay in DELAYS:
        data = package(output, delay)
        # Use the preflight coefficients even though the frozen fit is also checked.
        fit = training(data)[0]
        sample = sample_targets(data, s04.read_json(output / f"forecasts-{delay}.json.gz"))[12]
        for index, law in enumerate(orientations(fit, sample["components"], sample["venue"])):
            cases[f"preflight-{delay}-{index}"] = law.score_normal()
    request = "".join(name + " " + " ".join(str(v) for row in values for v in row) + "\n"
                      for name, values in cases.items())
    script = s04.ROOT / "tools/s05_component_reference.jl"
    start = perf_counter()
    expected = {}
    with subprocess.Popen([str(julia), "--startup-file=no", str(script)], text=True,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
        process.stdin.write(request)
        process.stdin.close()
        for line in process.stdout:
            name, *answer = line.split()
            expected[name] = answer
            print(f"Independent rectangle sums completed for {name}", flush=True)
        if process.wait():
            raise RuntimeError("High-precision reference process failed")
    if set(expected) != set(cases):
        raise ValueError("High-precision reference did not resolve the exact panel")
    results = {}
    for name, values in cases.items():
        away, home, h, a, tie, bins, nodes, error, mean_error = kernel.normal_summary(*values)
        truth = list(map(float, expected[name]))
        pairs = ((home, truth[0]), (away, truth[1]), (tie, truth[4]))
        probabilities = [abs(exp(x)-exp(y)) for x, y in pairs]
        rare = [abs(x-y) for x, y in pairs if y < log(1e-4)]
        means = [abs(h-truth[2]), abs(a-truth[3])]
        passed = (max(probabilities) <= 1e-10 and max(rare, default=0) <= 1e-6 and max(means) <= 1e-6
                  and all(map(isfinite, (home, away))) and abs(exp(home)+exp(away)-1) <= 1e-10)
        results[name] = {"passed": passed, "probability_abs": probabilities, "rare_log_abs": rare,
                         "point_abs": means, "reference_decimal": expected[name], "log_win": [home, away],
                         "bins": int(bins), "nodes": int(nodes), "error": error, "mean_error": mean_error}
    result = {"cases": results, "passed": all(r["passed"] for r in results.values()),
              "elapsed_seconds": perf_counter()-start, "julia": subprocess.check_output(
                  [str(julia), "--version"], text=True).strip(), "precision_bits": 256}
    s04.private_json(output / "reference.json", result)
    print(f"High-precision reference: {len(results)} cases, passed={result['passed']}, "
          f"{result['elapsed_seconds']:.1f}s", flush=True)
    if not result["passed"]:
        raise ValueError("Independent numerical acceptance failed")


def pilot_fixture(kernel, laws, mode, key, actual, forecast):
    start = seed_for(mode, 2023, key, MODEL, "pilot-A")
    a = kernel.draw(laws, start, 2*DRAWS[-1])
    b = kernel.draw(laws, seed_for(mode, 2023, key, MODEL, "pilot-B"), DRAWS[-1])
    if bytes(a) != bytes(kernel.draw(laws, start, 2*DRAWS[-1])):
        raise ValueError("Nonreproducible draws")
    if bytes(a)[:4*DRAWS[0]] != bytes(kernel.draw(laws, start, DRAWS[0])):
        raise ValueError("Nonreproducible draw prefixes")
    maxima, crps = {}, {}
    for count in DRAWS:
        ranks, doubled, independent = (kernel.ranks(a, count), kernel.ranks(a, 2*count), kernel.ranks(b, count))
        maxima[count] = max(abs(x-y) for left, right, other in zip(ranks, doubled, independent)
                            for level in LEVELS for x, y1, y2 in zip(interval(left, level),
                                interval(right, level), interval(other, level)) for y in (y1, y2))
        crps[count] = max(abs(base.crps(v)-alt.crps(v)) for base, right, other, v
                          in zip(ranks, doubled, independent, d04.outcomes(actual)) for alt in (right, other))
    sample = a[::2], a[1::2]
    win_sample = [h > v for h, v in zip(*sample)]
    samples = (*sample, win_sample)
    values = [*forecast["scores"], exp(forecast["log_win"][0])]
    errors = [abs(fmean(draws)-truth) for draws, truth in zip(samples, values)]
    bounds = [5*stdev(draws)/sqrt(len(draws)) + tolerance
              for draws, tolerance in zip(samples, (1e-6, 1e-6, 1e-10))]
    return {"interval_gap": maxima, "crps_gap": crps, "simulation_error": errors,
            "simulation_bound": bounds, "simulation_pass": all(a <= b for a, b in zip(errors, bounds)),
            "draw_sha256": sha256(packed_for_scores(a)).hexdigest()}


def pilot(kernel, output, library):
    per_mode = {}
    for delay in DELAYS:
        data = package(output, delay)
        fit = training(data)[0]
        forecast = s04.read_json(output / f"forecasts-{delay}.json.gz")
        panel = sample_targets(data, forecast)
        labels = {row["game_id"]: row["score"] for row in package(output, delay, "labels")}
        per_mode[str(delay)] = {
            str(row["game_id"]): pilot_fixture(kernel, orientations(fit, row["components"], row["venue"]),
                                               data["mode"], row["game_id"], labels[row["game_id"]],
                                               forecast[str(row["game_id"])]) for row in panel}
    ordinary, _ = synthetic_cases()
    per_mode["synthetic"] = {name: pilot_fixture(kernel, [law], "synthetic", name, [2, 3], kernel.summarize([law]))
                             for name, law in ordinary.items()}
    reports = [r for group in per_mode.values() for r in group.values()]
    worst = {n: max(r["interval_gap"][n] for r in reports) for n in DRAWS}
    m = next((n for n in DRAWS if worst[n] <= 1), None)
    result = {
        "selected": m, "max_interval_gap": worst, "max_crps_gap": {n: max(r["crps_gap"][n] for r in reports) for n in DRAWS},
        "simulation_pass": all(r["simulation_pass"] for r in reports), "panels": per_mode,
        "sources": {name: s04.file_digest(s04.ROOT / name) for name in SOURCES},
        "artifact_sha256": {name: s04.file_digest(output / name) for name in ["inputs-manifest.json",
                             *(f"{kind}-{d}.{suffix}" for d in DELAYS for kind, suffix in
                               (("fit", "json"), ("forecasts", "json.gz")))]},
        "native_sha256": s04.file_digest(library), "generator": "SplitMix64 and Box-Muller, v1",
        "compiler": subprocess.check_output(["g++", "--version"], text=True).splitlines()[0],
        "runtime": {"python": platform.python_version(), "architecture": platform.machine(),
                    "libc": platform.libc_ver()},
    }
    s04.private_json(output / "pilot.json", result)
    print(f"Draw pilot: selected={m}, maximum interval changes={worst}; simulation agreement "
          f"{result['simulation_pass']}", flush=True)
    return result


def score_ranks(actual, probability, ranked):
    values = d04.outcomes(actual)
    win = int(values[0] > values[1])
    components = {}
    for name, y, order in zip(d04.COMPONENTS, values, ranked):
        intervals = {level: interval(order, level) for level in LEVELS}
        components[name] = {"crps": order.crps(y), "hits": {lv: lo <= y <= hi for lv, (lo, hi) in intervals.items()},
                            "width": {lv: hi-lo for lv, (lo, hi) in intervals.items()}}
    return {"p": probability, "win": win, "brier": (probability-win)**2,
            "log_loss": -log(probability if win else 1-probability), "components": components}


def component_diagnostic(rows):
    if not rows:
        return {"n": 0, "sparse": True}
    triplets = list(zip(*rows))
    mean = list(map(fmean, triplets))
    second = [fmean(x*x for x in values) for values in triplets]
    sd = [stdev(values) if len(values) > 1 else 0 for values in triplets]
    corr = [correlation(triplets[i], triplets[j]) if sd[i]*sd[j] else None for i, j in ((0,1), (0,2), (1,2))]
    distances = sorted(fsum(v*v for v in row) for row in rows)
    qq = [.01, .05, .1, .25, .5, .75, .9, .95, .99]
    return {"n": len(rows), "sparse": len(rows) < 50, "mean": mean, "second_moment": second, "sd": sd,
            "correlations": corr, "flag": len(rows) >= 50 and (any(not .75 <= x <= 1.25 for x in second)
                or any(abs(x) > .15 for x in corr if x is not None)),
            "mahalanobis": [d04.percentile(distances, q) for q in (.5,.9,.99)],
            "chi_square_3_reference": [2.365973884, 6.251388631, 11.34486673],
            "marginal_qq": [[q, NORMAL.inv_cdf(q), *[d04.percentile(sorted(v), q) for v in triplets]] for q in qq]}


def diagnostics(kernel, output, m):
    settings = config()
    for delay in DELAYS:
        data = package(output, delay)
        fit = training(data)[0]
        forecast = s04.read_json(output / f"forecasts-{delay}.json.gz")
        labels = {row["game_id"]: row for row in package(output, delay, "labels")}
        if set(labels) != set(row["game_id"] for row in data["targets"]):
            raise ValueError("Forecast and scoring cohort differ")
        issued = [r for r in data["targets"] if "missing" not in forecast[str(r["game_id"])]]
        factors = list(zip(*[(t["components"][0], sum(t["s04_scores"]), abs(t["s04_scores"][0]-t["s04_scores"][1]))
                             for t in issued]))
        cuts = [[d04.percentile(sorted(values), q) for q in (.25,.5,.75)] for values in factors]
        groups = defaultdict(list)
        scoring = defaultdict(list)
        errors = defaultdict(list)
        eligible, missing = Counter(), Counter()
        for target in data["targets"]:
            key = target["game_id"]
            label, row = labels[key], forecast[str(key)]
            source = "score_only" if label["possessions"] is None else "paired"
            eligible[source] += 1
            if "missing" in row:
                missing[row["missing"]] += 1
                continue
            laws = orientations(fit, target["components"], target["venue"])
            if label["possessions"] is not None:
                observed = residual(target["components"], label["possessions"], label["score"])
                white = forward(laws[0].lower, [a-b for a,b in zip(observed,laws[0].mean)])
                groups["all"].append(white)
                groups[target["venue"]].append(white)
                groups["cold" if target["cold"] else "history"].append(white)
                groups[label["overtime_status"] if label["overtime_status"] != "unknown" else "duration_unknown"].append(white)
                context = (target["components"][0], sum(target["s04_scores"]), abs(target["s04_scores"][0]-target["s04_scores"][1]))
                for name, value, boundaries in zip(("pace", "total", "abs_margin"), context, cuts):
                    groups[f"{name}_q{1+sum(value > b for b in boundaries)}"].append(white)
            if m is not None:
                draws = kernel.draw(laws, seed_for(data["mode"], 2023, key, MODEL, "outer"), m)
                score = score_ranks(label["score"], row["home_win_probability"], kernel.ranks(draws, m))
                scoring[source].append(score)
            errors[source].append([p-y for p,y in zip([*row["scores"], row["margin"], row["total"]], d04.outcomes(label["score"]))])
        report = {"eligible": eligible, "missing": missing, "quartiles": cuts,
                  "component": {name: component_diagnostic(groups[name]) for name in
                      ["all", "home", "neutral", "unknown", "cold", "history", "overtime", "regulation", "duration_unknown",
                       *(f"{c}_q{i}" for c in ("pace", "total", "abs_margin") for i in range(1,5))]},
                  "coverage_by_source": {source: {"eligible": eligible[source], "issued": len(errors[source]),
                          "score_bias": list(map(fmean, zip(*errors[source]))) if errors[source] else None,
                          "score_mae": [fmean(map(abs, x)) for x in zip(*errors[source])],
                          "score_report": d04.probability_report(scoring[source], eligible[source], settings) if m else None}
                      for source in ("paired", "score_only")},
                  "maximum_bins": max((r["bins"] for r in forecast.values() if "bins" in r), default=0),
                  "maximum_nodes": max((r["nodes"] for r in forecast.values() if "nodes" in r), default=0)}
        s04.private_json(output / f"diagnostics-{delay}.json", report)
        print(f"{delay}h diagnostics: {eligible}, missing={missing}", flush=True)
