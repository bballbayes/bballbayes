"""Measure the full conditional HMC target before authorizing an empirical replay."""

import argparse
from concurrent.futures import ProcessPoolExecutor
import ctypes as ct
from dataclasses import dataclass
import json
from math import exp, fsum, log, sqrt
from pathlib import Path
from random import Random
from resource import RUSAGE_SELF, getrusage
from statistics import NormalDist, correlation, fmean, median, variance
from time import perf_counter, process_time

from . import run_development_point_models as archive
from .s05_probability import PoissonPair


SELECTION_SHA = "deb7156337f558e625d2ef6986619ba79c67e517f4ca546121fa0b090519b6a2"
EARLIER_SEASON = 2023
SEEDS = (927883, 962649, 981611, 998327)


class Game(ct.Structure):
    _fields_ = [("home", ct.c_int), ("away", ct.c_int),
                ("log_pace", ct.c_double), ("home_score", ct.c_double),
                ("away_score", ct.c_double), ("venue", ct.c_double)]


class Context(ct.Structure):
    _fields_ = [("teams", ct.c_int), ("games", ct.c_int), ("drift", ct.c_int)] + [
        (name, ct.c_double) for name in (
            "log_pace_anchor", "log_rate_anchor", "venue", "beta", "pace_noise",
            "shared_noise", "side_noise", "offense_scale", "defense_scale", "team_pace_scale",
            "league_pace_scale", "league_rate_scale", "league_pace_prior", "league_rate_prior",
        )
    ]


@dataclass(frozen=True)
class Panel:
    kind: str
    teams: int
    games: tuple
    p0: float
    r0: float

    def conditional(self, drift, prior_multiplier=1.0):
        # Fixed representative prefix draw for a cost probe, not a fitted prefix posterior.
        return Context(self.teams, len(self.games), int(drift), log(self.p0), log(self.r0),
                       0.04, -0.20, 0.065, 0.04, 0.07, 0.085 * prior_multiplier,
                       0.07 * prior_multiplier, 0.037 * prior_multiplier,
                       0.025 * prior_multiplier, 0.04 * prior_multiplier, 0.0, 0.0)


def verified_inner(path, year):
    if year not in archive.INNER:
        raise ValueError("S05 pilot accepts earlier development seasons only")
    selection = archive.verified_bytes(path / "selection.json", SELECTION_SHA)
    metadata = json.loads(selection)
    evidence = metadata["files"][str(year)]
    if set(evidence) != {"input", "labels", "forecasts"}:
        raise ValueError("Unexpected selection manifest structure")
    return path / f"inner-{year}", evidence, metadata["winner"]


def inner_input(path, year):
    folder, evidence, _ = verified_inner(path, year)
    source = folder / "input.json.gz"
    if archive.file_digest(source) != evidence["input"]:
        raise ValueError("S04 inner input no longer matches its manifest")
    data = archive.read_json(source)
    if (data["year"] != year or data["mode"] != "retrospective" or data["delay"] != 24
            or [p["year"] for p in data["prefix"]] != list(range(2017, year))):
        raise ValueError("Earlier input does not match the approved pilot")
    return data


def empirical_panel(path, count):
    data = inner_input(path, EARLIER_SEASON)
    if len(data["regimes"]) != 1:
        raise ValueError("Pilot needs explicit treatment of revised capture regimes")
    regime, = data["regimes"]
    roster = {team: index for index, team in enumerate(regime["roster"])}
    selected = [event["game"] for event in regime["history"][:count]]
    if len(selected) != count:
        raise ValueError("Requested panel exceeds the available earlier window")
    training = [event["game"] for season in data["prefix"] for event in season["history"]]
    p0 = fmean(game["pace"] for game in training)
    r0 = fmean((g["points_home"] + g["points_away"]) / (2 * g["pace"]) for g in training)
    games = tuple((roster[g["home"]], roster[g["away"]], log(g["pace"]),
                   g["points_home"], g["points_away"], int(g["known_home"])) for g in selected)
    return Panel("earlier-2023-retrospective-24", len(roster), games, p0, r0)


def synthetic_panel(teams, games, correlation=0.0):
    rng = Random(80809)
    p0, r0 = 70, 1.05
    offense = [rng.gauss(0, 0.085) for _ in range(teams)]
    defense = [rng.gauss(0, 0.07) for _ in range(teams)]
    pace = [rng.gauss(0, 0.037) for _ in range(teams)]
    cases = []
    for _ in range(games):
        h, a = rng.sample(range(teams), 2)
        venue = int(rng.random() < 0.9)
        z, g, eh, ea = (rng.gauss(0, 1) for _ in range(4))
        if correlation:
            qh, qa = 0.08 * eh, 0.08 * (correlation * eh + sqrt(1 - correlation**2) * ea)
        else:
            qh, qa = 0.04 * g + 0.07 * eh, 0.04 * g + 0.07 * ea
        u = 0.065 * z
        log_pace = log(p0) + (pace[h] + pace[a]) / 2 + u - 0.065**2 / 2
        common = log(r0) + log_pace - 0.20 * u
        pair = PoissonPair(exp(common + offense[h] - defense[a] + 0.04 * venue + qh),
                           exp(common + offense[a] - defense[h] - 0.04 * venue + qa))
        hs, as_ = pair.draw(rng)
        cases.append((h, a, log_pace, hs, as_, venue))
    return Panel("synthetic", teams, tuple(cases), p0, r0)


class Native:
    def __init__(self, library):
        self.dll = ct.CDLL(str(library.resolve(strict=True)))
        doubles = ct.POINTER(ct.c_double)
        ints = ct.POINTER(ct.c_int)
        dataset = [ct.POINTER(Context), ct.POINTER(Game), doubles]
        self.dll.s05_count.argtypes = [ct.c_double, ct.c_double, doubles]
        self.dll.s05_count.restype = None
        self.dll.s05_gradient.argtypes = dataset + [doubles, doubles]
        self.dll.s05_gradient.restype = ct.c_double
        self.dll.s05_chain.argtypes = dataset + [ct.c_ulonglong, ct.c_int, ct.c_int, ints,
                                                  ct.c_int, doubles, doubles]
        self.dll.s05_chain.restype = None
        if hasattr(self.dll, "s05_metric_chain"):
            self.dll.s05_metric_chain.argtypes = self.dll.s05_chain.argtypes
            self.dll.s05_metric_chain.restype = None

    def gradient(self, panel, drift, state):
        c = panel.conditional(drift)
        games = (Game * c.games)(*(Game(*values) for values in panel.games))
        d = 3 * c.teams + 2 * c.drift + 2 * c.games
        raw = (ct.c_double * d)(*state)
        values = (ct.c_double * d)()
        prior = (ct.c_double * (3 * c.teams))()
        score = self.dll.s05_gradient(ct.byref(c), games, prior, raw, values)
        return score, tuple(values)


def chain(task):
    binary, panel, drift, prior_multiplier, warmup, samples, seed, *additional = task
    c = panel.conditional(drift, prior_multiplier)
    games = (Game * c.games)(*(Game(*values) for values in panel.games))
    prior = (ct.c_double * (3 * panel.teams))()
    columns = {
        "log_density": -1, "offense_0_raw": 0, "defense_0_raw": c.teams,
        "pace_0_raw": 2 * c.teams,
        "shared_0_raw": 3 * c.teams + 2 * c.drift,
        "side_0_raw": 3 * c.teams + 2 * c.drift + 1,
    }
    if drift:
        columns["league_pace_raw"] = 3 * c.teams
        columns["league_rate_raw"] = 3 * c.teams + 1
    if additional:
        columns.update(additional[0])
    indices = (ct.c_int * len(columns))(*columns.values())
    values = (ct.c_double * (len(columns) * samples))()
    stats = (ct.c_double * 4)()
    solver = Native(binary)
    start, cpu = perf_counter(), process_time()
    sampler = solver.dll.s05_metric_chain if len(additional) > 1 and additional[1] else solver.dll.s05_chain
    sampler(ct.byref(c), games, prior, seed, warmup, samples, indices, len(columns), values, stats)
    seconds, cpu_seconds = perf_counter() - start, process_time() - cpu
    return {
        "seconds": seconds, "cpu_seconds": cpu_seconds, "evaluations": int(stats[2]),
        "acceptance": stats[0], "divergences": int(stats[1]), "step": stats[3],
        "max_rss_kib": getrusage(RUSAGE_SELF).ru_maxrss,
        "monitors": {name: tuple(values[k::len(columns)]) for k, name in enumerate(columns)},
    }


def split(chains):
    half = len(chains[0]) // 2
    return [part for row in chains for part in (row[:half], row[-half:])]


def normalize_ranks(chains):
    n = len(chains[0])
    ranked = sorted((value, i, j) for i, row in enumerate(chains) for j, value in enumerate(row))
    ranked_chains = [[0.0] * n for _ in chains]
    start = 0
    while start < len(ranked):
        end = start + 1
        while end < len(ranked) and ranked[end][0] == ranked[start][0]:
            end += 1
        average_rank = (start + 1 + end) / 2
        normal = NormalDist().inv_cdf((average_rank - 3 / 8) / (len(ranked) + 1 / 4))
        for _, i, j in ranked[start:end]:
            ranked_chains[i][j] = normal
        start = end
    return ranked_chains


def variance_estimates(chains):
    n = len(chains[0])
    means = [fmean(row) for row in chains]
    within = fmean(variance(row) for row in chains)
    marginal = (n - 1) / n * within + variance(means)
    return means, within, marginal


def effective_samples(chains):
    n = len(chains[0])
    means, within, marginal = variance_estimates(chains)
    if marginal <= 0:
        return 0.0
    centered = [[v - location for v in row] for row, location in zip(chains, means)]

    def auto(lag):
        covariance = fmean(fsum(a * b for a, b in zip(row, row[lag:])) / n for row in centered)
        return 1 - (within - covariance) / marginal

    previous = float("inf")
    sum_pairs = 0.0
    for lag in range(0, n - 1, 2):
        current = (1 if lag == 0 else auto(lag)) + auto(lag + 1)
        if current <= 0:
            break
        previous = min(previous, current)
        sum_pairs += previous
    return min(len(chains) * n, len(chains) * n / max(1, -1 + 2 * sum_pairs))


def chain_quality(chains):
    parts = split(chains)
    ordered = sorted(x for row in parts for x in row)
    center = median(ordered)
    ranked = normalize_ranks(parts)
    folded = normalize_ranks([[abs(value - center) for value in row] for row in parts])
    r_hats = []
    for sample in (ranked, folded):
        _, within, marginal = variance_estimates(sample)
        r_hats.append(sqrt(marginal / within) if within else None)
    tails = [ordered[int(q * len(ordered))] for q in (0.05, 0.95)]
    indicators = [[[float(v <= threshold) for v in row] for row in parts] for threshold in tails]
    return {
        "rank_rhat": max(r_hats) if all(r is not None for r in r_hats) else None,
        "bulk_ess": effective_samples(ranked),
        "tail_ess": min(map(effective_samples, indicators)),
        "mean": fmean(ordered),
        "sd": sqrt(variance(ordered)),
    }


def run(panel, library, drift, prior_multiplier, jobs, warmup, samples):
    tasks = [(library, panel, drift, prior_multiplier, warmup, samples, seed) for seed in SEEDS]
    start = perf_counter()
    if jobs == 1:
        results = list(map(chain, tasks))
    else:
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            results = list(pool.map(chain, tasks))
    elapsed = perf_counter() - start
    names = list(results[0]["monitors"])
    posterior = {name: [row["monitors"][name] for row in results] for name in names}
    flattened = {name: [x for row in samples for x in row] for name, samples in posterior.items()}
    correlations = {
        f"{a}/{b}": correlation(flattened[a], flattened[b])
        for i, a in enumerate(names) for b in names[i + 1:]
        if variance(flattened[a]) > 0 and variance(flattened[b]) > 0
    }
    return {
        "dataset": panel.kind, "teams": panel.teams, "paired_games": len(panel.games),
        "drift": drift, "prior_multiplier": prior_multiplier,
        "jobs": jobs, "warmup": warmup, "samples": samples, "seeds": SEEDS,
        "dimension": 3 * panel.teams + 2 * int(drift) + 2 * len(panel.games),
        "seconds": elapsed, "cpu_seconds": fsum(r["cpu_seconds"] for r in results),
        "chains": [{k: v for k, v in r.items() if k != "monitors"} for r in results],
        "quality": {name: chain_quality(rows) for name, rows in posterior.items()},
        "parameter_correlations": correlations,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--solver", type=Path, required=True)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--games", type=int, required=True)
    parser.add_argument("--teams", type=int, default=20)
    parser.add_argument("--jobs", type=int, choices=(1, 2, 4), default=4)
    parser.add_argument("--warmup", type=int, default=150)
    parser.add_argument("--samples", type=int, default=300)
    parser.add_argument("--fixed-anchor", action="store_true")
    parser.add_argument("--prior-multiplier", type=float, default=1)
    args = parser.parse_args()
    if min(args.games, args.warmup) < 1 or args.samples < 40:
        parser.error("Need positive panel and warmup sizes and at least 40 draws for diagnostics")
    output = archive.private_directory(args.output.parent) / args.output.name
    panel = (empirical_panel(args.archive, args.games) if args.archive
             else synthetic_panel(args.teams, args.games))
    evidence = run(panel, args.solver, not args.fixed_anchor, args.prior_multiplier,
                   args.jobs, args.warmup, args.samples)
    archive.private_json(output, evidence)
    print(f"{panel.kind}: {panel.teams} teams, {len(panel.games)} games, {evidence['seconds']:.2f}s "
          f"wall, {evidence['cpu_seconds']:.2f}s total CPU", flush=True)


if __name__ == "__main__":
    main()
