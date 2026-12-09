"""Size frozen replay workloads from prior aggregate counts and a synthetic codec probe."""
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from random import Random
from resource import RUSAGE_SELF, getrusage
from statistics import fmean, median
from time import perf_counter

from . import evaluate_development as frozen

TARGETS = 11490
FIXTURES = 48


def projection(counts, stages):
    return {
        name: sum(stage["distinct_updated_histories"] * early +
                  (stage["game_rows_over_updates"] - 320*stage["distinct_updated_histories"])
                  * (late-early)/(5000-320) for stage in counts.values()) / 3600
        for name, (early, late) in stages.items()
    }


def replay_cost(study, count_file):
    def measure(panel):
        directory = study / panel
        hmc = json.loads((directory / ("hmc-2400.json" if panel == "early" else "hmc.json"))
                         .read_text())
        approx = [row.split() for row in (directory / "approximation.tsv").read_text().splitlines()]
        warm = [float(row.split()[1]) for row in (directory / "profile.tsv").read_text().splitlines()
                if row.startswith("warm\t")]

        def warm_runs(method):
            measured = [float(row[1]) for row in approx if row[0] == method]
            return len(measured) * median(measured[1:])

        return {
            "HMC wall": hmc["seconds"],
            "HMC CPU": hmc["cpu_seconds"],
            "Laplace warm conditional work": median(warm) + warm_runs("laplace"),
            "VI warm incremental work": warm_runs("vi"),
            "SMC warm incremental work": warm_runs("smc"),
        }

    early, late = map(measure, ("early", "late"))
    return projection(json.loads(count_file.read_text()), {k: (v, late[k]) for k, v in early.items()})


def synthetic_codec(draws):
    rng = Random(57982)
    bank = []
    while len(bank) < draws:
        h, a = rng.randrange(44, 116), rng.randrange(44, 116)
        if h != a:
            bank.append((h, a))
    points = tuple(map(fmean, zip(*bank)))
    win = fmean(h > a for h, a in bank)
    reversed_bank = [(a, h) for h, a in bank]
    rows = []
    for fixture in range(FIXTURES):
        season = 2024 + fixture % 2
        date = datetime(season-1, 11, 1, tzinfo=timezone.utc) + timedelta(days=fixture*3)
        rows.append({"season": season, "game_id": str(fixture), "tip_utc": date.isoformat(),
                     "label": [65, 63], "forecasts": {
                         "candidate": {"scores": points, "home_win_probability": win,
                                       "score_draws": bank},
                         "reference": {"scores": points[::-1], "home_win_probability": 1-win,
                                       "score_draws": reversed_bank}}})
    forecast = {"schema": "bballbayes-development-evaluation-v1", "profile": "synthetic",
                "mode": "retrospective", "reporting_delay_hours": 24, "candidate": "candidate",
                "baselines": ["reference"], "probability_reference": "reference",
                "probabilistic": True, "rows": rows}
    start = perf_counter()
    encoded = json.dumps(forecast, separators=(",", ":")).encode()
    write_time = perf_counter() - start
    start = perf_counter()
    decoded = json.loads(encoded)
    parse_time = perf_counter() - start
    start = perf_counter()
    report = frozen.evaluate(decoded, json.loads(frozen.CONFIG.read_bytes()))
    score_time = perf_counter() - start
    assert report["probability"]["status"] != "not_applicable"
    projected_pairs = 2 * TARGETS * draws
    return {
        "synthetic_fixtures": FIXTURES, "draws_per_forecast": draws,
        "json_bytes": len(encoded), "serialize_seconds": write_time, "parse_seconds": parse_time,
        "evaluator_seconds": score_time, "max_rss_kib": getrusage(RUSAGE_SELF).ru_maxrss,
        "full_cohort_packed_bytes_per_mode": 8 * projected_pairs,
        "full_cohort_json_bytes_per_mode": round(len(encoded)*TARGETS/FIXTURES),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--draws", type=int, default=2048)
    parser.add_argument("--study", type=Path)
    parser.add_argument("--counts", type=Path)
    args = parser.parse_args()
    result = (replay_cost(args.study, args.counts) if args.study else synthetic_codec(args.draws))
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
