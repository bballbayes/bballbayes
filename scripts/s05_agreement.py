"""Measure conditional approximation agreement with reference and simulation error."""
import csv
import ctypes as ct
from itertools import combinations
from math import isfinite, sqrt
from statistics import correlation, fmean, stdev
from time import perf_counter

from .evaluate_development import percentile
from . import run_development_point_models as archive
from .s05_pilot import chain_quality
from .s05_study import APPROXIMATIONS, FIXTURE_COUNT, good_quality

TRANSFORMS = ("home", "away", "margin", "total")
TAILS = ("margin_le_minus20", "margin_ge_20", "total_le_120", "total_ge_180")
INTERVALS = (.025, .10, .90, .975)
REPLICATES = 4
PARAMETERS = 2 + 3*FIXTURE_COUNT


def read_draws(path):
    chains = [[] for _ in range(4)]
    with path.open() as file:
        for row in csv.reader(file, delimiter="\t"):
            chains[int(row[0])].append(tuple(map(float, row[1:])))
    if len({len(chain) for chain in chains}) != 1 or not chains[0]:
        raise ValueError("Incomplete panel posterior")
    return chains


def parameter_stats(draws):
    dimensions = tuple(zip(*(row[:PARAMETERS] for row in draws)))
    stats = {}
    for i, items in enumerate(dimensions):
        ordered = sorted(items)
        stats["parameter_mean", i] = fmean(items)
        stats["parameter_sd", i] = stdev(items)
        for j in (.05, .95):
            stats["parameter_quantile", (i, j)] = percentile(ordered, j)
    for i, j in combinations(range(len(dimensions)), 2):
        stats["correlation", (i, j)] = correlation(dimensions[i], dimensions[j])
    return stats


def predictor(library, context):
    noise = [context[i] for i in (7, 8, 9, 6, 5)]
    sp, sg, se, beta, _ = noise
    noise.append((sp**2 + (sp*beta)**2 + sg**2 + se**2)/2)
    config = (ct.c_double * len(noise))(*noise)
    dll = ct.CDLL(str(library))
    fn = dll.s05_predict
    ds = ct.POINTER(ct.c_double)
    fn.argtypes = [ds, ds, ct.c_int, ct.c_ulonglong, ct.c_int, ds, ct.POINTER(ct.c_int)]
    fn.restype = ct.c_int

    def predict(draws, fixture, venue, seed):
        d = len(draws)
        i = PARAMETERS + 3*fixture
        states = (ct.c_double * (3*d))(*(v for row in draws for v in row[i:i+3]))
        output = (ct.c_double * (14*d))()
        scores = (ct.c_int * (2*REPLICATES*d))()
        if fn(states, config, venue, seed, d, output, scores):
            raise ArithmeticError("Predictive rates outside verified numerical support")
        samples = tuple(zip(scores[::2], scores[1::2]))
        if any(h == a or min(h, a) < 0 for h, a in samples):
            raise ArithmeticError("Invalid predictive score pair")
        if max(abs(win + loss - 1) for win, loss in zip(output[8::14], output[13::14])) > 1e-10:
            raise ArithmeticError("Win and loss probabilities failed normalization")
        return tuple(output[k::14] for k in range(13)), samples

    return predict


def predictive_stats(fixture, moments, draws):
    means = list(map(fmean, moments[:4]))
    stats = {}
    for i, name in enumerate(TRANSFORMS):
        stats["expected_score", (fixture, name)] = means[i]
        stats["predictive_variance", (fixture, name)] = fmean(moments[4+i]) - means[i]**2
    stats["win_probability", fixture] = fmean(moments[8])
    for i, name in enumerate(TAILS):
        value = fmean(moments[9+i])
        if not 0 <= value <= 1:
            raise ArithmeticError("Invalid predictive tail probability")
        stats["tail_probability", (fixture, name)] = value
    h, a = zip(*draws)
    combinations = h, a, [x-y for x, y in draws], [x+y for x, y in draws]
    for name, scores in zip(TRANSFORMS, combinations):
        ordered = sorted(scores)
        for endpoint in INTERVALS:
            stats["interval_endpoint", (fixture, name, endpoint)] = percentile(ordered, endpoint)
    return stats


def flatten(chains):
    return [value for chain in chains for value in chain]


def describe(predict, fixtures, path, reference):
    chains = read_draws(path)
    start = perf_counter()
    pooled = parameter_stats(flatten(chains))
    runs = [parameter_stats(c) for c in chains]
    quality, doubling = [], []
    native_seconds = 0.0
    for i, venue in enumerate(fixtures):
        start_predict = perf_counter()
        predictions = [predict(c, i, venue, seed + i) for c, seed in
                       zip(chains, (7198027, 8398001, 3459233, 9910027))]
        native_seconds += perf_counter() - start_predict
        moments, scores = zip(*predictions)
        series = tuple(zip(*moments))
        combined_scores = flatten(scores)
        combined_moments = tuple(map(flatten, series))
        combined = predictive_stats(i, combined_moments, combined_scores)
        pooled.update(combined)
        for run, (m, s) in zip(runs, predictions):
            run.update(predictive_stats(i, m, s))
        if reference:
            quality.extend(chain_quality(s) for s in (*series[:4], *series[8:]))
            half = predictive_stats(i, [flatten([c[:len(c)//2] for c in s]) for s in series],
                                    flatten([s[:len(s)//2] for s in scores]))
            doubling.extend(abs(half[k] - combined[k])
                            for k in combined if k[0] == "interval_endpoint")
    errors = {k: stdev(r[k] for r in runs)/sqrt(len(runs)) for k in pooled}
    return pooled, errors, {"analysis_seconds": perf_counter() - start,
                            "predict_seconds": native_seconds,
                            "predictive_quality": quality,
                            "max_interval_endpoint_change_on_doubling": max(doubling, default=None),
                            "score_draws_per_fixture": REPLICATES * sum(map(len, chains))}


def tolerance(key, base):
    kind, index = key
    if kind.startswith("parameter_"):
        parameter = index[0] if kind == "parameter_quantile" else index
        return {"parameter_mean": .15, "parameter_sd": .10,
                "parameter_quantile": .25}[kind] * base["parameter_sd", parameter]
    if kind == "predictive_variance":
        return .075 * base[key]
    if kind == "tail_probability":
        return min(.005, .2*base[key]) if base[key] >= .01 else .002
    return {"correlation": .10, "expected_score": .35, "win_probability": .01,
            "interval_endpoint": 2}[kind]


def agreement(base, base_error, candidate, candidate_error):
    details, summary = [], {}
    for key, ref in base.items():
        approx = candidate[key]
        gap = abs(ref - approx)
        ref_se, cand_se = base_error[key], candidate_error[key]
        limit = tolerance(key, base)
        # Four independent chains/runs per method. Use the conservative
        # t(3) multiplier and do not assume common random numbers reduce error.
        half_width = 3.182447 * sqrt(ref_se**2 + cand_se**2)
        if not isfinite(gap + half_width + limit) or limit <= 0:
            raise ArithmeticError("Invalid agreement statistic")
        status = "pass" if gap + half_width <= limit else (
            "fail" if gap - half_width > limit else "inconclusive")
        kind, index = key
        row = {"quantity": kind, "index": index, "reference": ref, "candidate": approx,
               "gap": gap, "limit": limit, "reference_mcse": ref_se, "candidate_mcse": cand_se,
               "lower_ratio": max(0, gap - half_width)/limit,
               "upper_ratio": (gap + half_width)/limit, "status": status}
        details.append(row)
        group = summary.setdefault(kind, {"maximum_gap": 0, "maximum_gap_over_limit": 0,
                                          "pass": 0, "fail": 0, "inconclusive": 0})
        group["maximum_gap"] = max(group["maximum_gap"], gap)
        group["maximum_gap_over_limit"] = max(group["maximum_gap_over_limit"], gap/limit)
        group[status] += 1
    return summary, details


def compare(directory, library):
    context = list(map(float, (directory / "context.tsv").read_text().split()))
    fixtures = [int(row.split()[2]) for row in (directory / "fixtures.tsv").read_text().splitlines()]
    predict = predictor(library, context)
    base, error, evidence = describe(predict, fixtures, directory / "hmc.tsv", reference=True)
    qualified = (archive.read_json(directory / "hmc.json")["qualified_parameters"]
                 and good_quality(evidence["predictive_quality"]))
    evidence["reference_converged"] = qualified
    evidence["score_mean_max_mcse"] = max(v for k, v in error.items()
                                          if k[0] == "expected_score" and k[1][1] in ("home", "away"))
    evidence["win_max_mcse"] = max(v for k, v in error.items() if k[0] == "win_probability")
    evidence["reference_predictive_precision"] = (
        evidence["score_mean_max_mcse"] <= .10 and evidence["win_max_mcse"] <= .002
        and evidence["max_interval_endpoint_change_on_doubling"] <= 1)
    evidence["candidates"] = {}
    if qualified:
        methods = APPROXIMATIONS
        numerical = directory / "numerical.log.tsv"
        if numerical.exists():
            chain_rows = numerical.read_text().splitlines()[1:]
            if len(chain_rows) == 4:
                methods = (*methods, "numerical")
        for method in methods:
            path = directory / f"{method}.tsv"
            if method == "smc":
                status = [row.split() for row in (directory / "approximation.tsv").read_text().splitlines()
                          if row.startswith("smc\t")]
                if len(status) != 4 or any(float(row[2]) != 1 for row in status):
                    evidence["candidates"][method] = {"error": "SMC did not reach final target temperature"}
                    continue
            if method == "numerical":
                candidate_chains = read_draws(path)
                parameters = [chain_quality(s) for s in zip(
                    *(zip(*(row[:PARAMETERS] for row in chain)) for chain in candidate_chains))]
                if (not good_quality(parameters)
                        or any(int(r.split()[-1]) for r in chain_rows)):
                    evidence["candidates"][method] = {
                        "error": "Quadrature HMC parameter diagnostics failed", "quality": parameters}
                    continue
            candidate, candidate_error, run = describe(predict, fixtures, path,
                                                       reference=method == "numerical")
            if method == "numerical" and not good_quality(run["predictive_quality"]):
                run["error"] = "Quadrature HMC predictive diagnostics failed"
                evidence["candidates"][method] = run
                continue
            run["summary"], run["details"] = agreement(base, error, candidate, candidate_error)
            evidence["candidates"][method] = run
    archive.private_json(directory / "agreement.json", evidence)
    print(directory.name, qualified, evidence["reference_predictive_precision"], flush=True)
