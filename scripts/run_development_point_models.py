"""Benchmark, tune, and evaluate the approved offline S04 point models."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
from dataclasses import asdict
import gzip
from hashlib import sha256
from itertools import product
import json
from math import fsum
import multiprocessing
import os
from pathlib import Path
import platform
from tempfile import NamedTemporaryFile
from time import perf_counter

if __package__:
    from . import run_development_baselines as s03
    from .s04_ratings import FitError, Recipe, Solver, graph_diagnostics
    from .s04_replay import fit_prefix, prepare_fold, replay
else:
    import run_development_baselines as s03
    from s04_ratings import FitError, Recipe, Solver, graph_diagnostics
    from s04_replay import fit_prefix, prepare_fold, replay


ROOT = Path(__file__).resolve().parents[1]
REFERENCE_SHA = "8b88abb32bf214640effe899efff000e5d5c8d2a73f586308083d1e70f5c40ce"
CONFIG_SHA = "2ae0ab81ee56e7a18c10888864a947e50b4443feb85f1b48c212887e4763356c"
INNER = (2019, 2020, 2021, 2022, 2023)
GRID = tuple(Recipe(*values) for values in product(("A", "M"), (None, 60, 30), (0, .5, .8), (16, 4, 1)))
MINIMUM_COVERAGE = 0.995
WORKER = None


def verified_bytes(path, digest):
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"Input digest mismatch for {path.name}")
    return data


def file_digest(path):
    with path.open("rb") as stream:
        return sha256_stream(stream)


def sha256_stream(stream):
    digest = sha256()
    for block in iter(lambda: stream.read(1 << 20), b""):
        digest.update(block)
    return digest.hexdigest()


def private_json(path, value):
    compressed = path.suffix == ".gz"
    data = json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":")).encode("ascii")
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(gzip.compress(data, compresslevel=3, mtime=0) if compressed else data)
            stream.close()
            os.link(temporary, path)
        finally:
            temporary.unlink()


def read_json(path):
    data = path.read_bytes()
    return json.loads(gzip.decompress(data) if path.suffix == ".gz" else data)


def private_directory(path):
    path = path.resolve()
    if not s03.normalizer.outside_worktree(path):
        raise ValueError("Experiment outputs must be outside Git worktrees")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.stat().st_mode & 0o077:
        raise ValueError("Experiment output directory must be private")
    return path


def source_manifest(library):
    paths = [
        "scripts/run_development_point_models.py", "scripts/s04_ratings.py", "scripts/s04_replay.py",
        "scripts/s04_solver.cpp", "scripts/run_development_baselines.py",
        "scripts/build_development_features.py", "scripts/normalize_cbbd.py",
        "scripts/cbbd_normalization.py", "scripts/cbbd_cache.py", "scripts/check_cbbd_coverage.py",
        "scripts/evaluate_development.py", "docs/MODEL_SPEC.md", "docs/validation_config.json",
    ]
    verified_bytes(ROOT / "docs/validation_config.json", CONFIG_SHA)
    return {
        "release_eligible": False, "profile": "provider-proxy", "reference_sha256": REFERENCE_SHA,
        "source_sha256": {name: file_digest(ROOT / name) for name in paths},
        "native_sha256": file_digest(library), "python": platform.python_version(),
        "machine": platform.machine(), "runtime_libc": list(platform.libc_ver()),
    }


def open_seasons(cache_dir, reference, last):
    if last not in {INNER[-1], s03.FOLDS[-1]}:
        raise ValueError("Only the pinned inner and outer development folds may be opened")
    expected = {}
    for capture in reference["source_captures"]:
        year = capture["request_params"]["season"]
        if not s03.policy.FIRST_SEASON <= year <= s03.policy.LAST_SEASON:
            raise ValueError("Protected or unexpected capture season")
        expected.setdefault(year, {})[capture["capture_id"]] = capture
    with closing(s03.CbbdCache(cache_dir, offline=True)) as cache:
        cache.connection.execute("BEGIN")
        for year in range(s03.policy.FIRST_SEASON, last + 1):
            metadata = cache.connection.execute(
                """
                SELECT id, endpoint, params_json, retrieved_at_utc, payload_sha256, row_count
                FROM captures WHERE source = ? AND method = 'GET'
                AND endpoint IN ('/games', '/games/teams', '/teams')
                AND json_extract(params_json, '$.season') = ?
                """, (s03.normalizer.API_ORIGIN, year),
            )
            found = {row[0]: s03.normalizer.Capture(*row).as_json() for row in metadata}
            if found != expected.get(year):
                raise ValueError(f"Cache metadata do not match the approved S03 pin for ending year {year}")
            season = s03.Season(cache.connection, year)
            if {c["capture_id"]: c for c in season.source_captures} != found:
                raise ValueError(f"S03 replay changed its source captures in ending year {year}")
            yield season


def manifest_for_fold(fold, seasons):
    def source_rows(history):
        return [asdict(row) for row in history]

    return {
        "year": fold.year, "mode": fold.mode, "delay": fold.delay,
        "fit_cutoff_utc": s03.policy.utc_text(s03.training_cutoff(fold.year)),
        "source_captures": [capture for year in range(2017, fold.year + 1)
                            for capture in seasons[year].source_captures],
        "prefix": [{"year": year, "roster": roster, "history": source_rows(history)}
                   for year, (roster, history) in enumerate(fold.prefix, start=2017)],
        "regimes": [
            {"roster": regime.roster, "history": source_rows(regime.history), "targets": [
                {**t.occurrence.as_json(), "schedule": t.schedule, "venue": t.venue,
                 "schedule_status": t.evidence} for t in regime.targets
            ]} for regime in fold.regimes
        ],
    }


def benchmark(output, library, seasons, views):
    solver = Solver(library)
    bench = []
    for year in (INNER[0], INNER[-1]):
        start = perf_counter()
        fold, labels, _ = prepare_fold(seasons, year, "retrospective", 24, views)
        seconds = perf_counter() - start
        positions = [(r, i) for r, regime in enumerate(fold.regimes) for i in range(len(regime.targets))]
        sample = set(positions[::max(1, len(positions) // 40)])
        for recipe in (Recipe(family, half, retention, ridge) for family in ("A", "M")
                       for half, retention, ridge in ((30, .8, 1), (None, 0, 16))):
            start = perf_counter()
            prefix = fit_prefix(solver, fold, recipe)
            prefix_seconds = perf_counter() - start
            start = perf_counter()
            warm = list(replay(solver, fold, recipe, prefix))
            warm_seconds = perf_counter() - start
            start = perf_counter()
            cold = list(replay(solver, fold, recipe, prefix, cold=True, sample=sample))
            cold_seconds = perf_counter() - start
            warm_by_game = {row["game_id"]: row for row in warm}
            differences = []
            for c in cold:
                w = warm_by_game[c["game_id"]]
                if c["forecast"] is None or w["forecast"] is None:
                    if c["forecast"] != w["forecast"]:
                        raise FitError("Warm and cold replay disagree on forecast availability")
                    continue
                differences.extend(abs(a - b) for a, b in zip(w["forecast"], c["forecast"]))
            bench.append({
                "year": year, "recipe": recipe.key, "targets": len(labels),
                "prep_seconds": seconds, "prefix_seconds": prefix_seconds, "warm_seconds": warm_seconds,
                "cold_sample_seconds": cold_seconds, "cold_sample_targets": len(cold),
                "max_score_difference": max(differences, default=None),
                "missing": dict(Counter(row["missing"] for row in warm if row["forecast"] is None)),
            })
            if not differences or max(differences) > 0.001:
                raise FitError("Warm and cold benchmark forecasts differ by more than 0.001 points")
            print(json.dumps(bench[-1], sort_keys=True), flush=True)
    max_seconds = max(run["warm_seconds"] + run["prefix_seconds"] for run in bench)
    return {"runs": bench, "estimated_grid_core_seconds": max_seconds * len(INNER) * len(GRID)}


def run_recipe(recipe):
    library, fold, archive, labels = WORKER
    solver = Solver(library)
    try:
        prefix = fit_prefix(solver, fold, recipe)
    except FitError as error:
        prefix = None, None, None, {"unavailable": "fold_prefix_solver", "diagnostic": str(error)}
    rows = list(replay(solver, fold, recipe, prefix))
    if [row["game_id"] for row in rows] != [label["game_id"] for label in labels]:
        raise ValueError("Replay changed the target population or ordering")
    path = archive / f"{recipe.key}.json.gz"
    private_json(path, {
        "recipe": asdict(recipe), "league": prefix[0], "venue_effect": prefix[1],
        "terminal_prior_input": None if prefix[2] is None else asdict(prefix[2]),
        "fold_fit": prefix[3], "rows": rows,
    })
    return recipe, file_digest(path), [
        None if row["forecast"] is None else fsum(abs(p - y) for p, y in
                                                  zip(row["forecast"], label["score"])) / 2
        for row, label in zip(rows, labels)
    ]


def select(scores):
    coverage = {
        recipe: {year: sum(value is not None for value in losses) / len(losses)
                 for year, losses in by_year.items()} for recipe, by_year in scores.items()
    }
    eligible = [recipe for recipe in GRID if recipe in scores
                and all(value >= MINIMUM_COVERAGE for value in coverage[recipe].values())]
    common = {}
    if eligible:
        for year in INNER:
            common[year] = [i for i, values in enumerate(zip(*(scores[r][year] for r in eligible)))
                            if all(value is not None for value in values)]
    common_coverage = {year: len(indices) / len(scores[eligible[0]][year]) for year, indices in common.items()}
    losses = {}
    if common and min(common_coverage.values()) >= MINIMUM_COVERAGE:
        for recipe in eligible:
            season = {year: [scores[recipe][year][i] for i in indices] for year, indices in common.items()}
            losses[recipe] = {
                "pooled": fsum(value for values in season.values() for value in values) /
                sum(map(len, season.values())),
                "season": {year: fsum(values) / len(values) for year, values in season.items()},
            }
    ordered = sorted(losses, key=lambda recipe: losses[recipe]["pooled"])
    winner = ordered[0] if ordered else None
    challenger = next((recipe for recipe in ordered if recipe.family != winner.family), None)
    return {
        "coverage": {r.key: stats for r, stats in coverage.items()},
        "common_coverage": common_coverage,
        "scores": {r.key: {"own_season": {
            year: (fsum(v for v in row if v is not None) / count if
                   (count := sum(v is not None for v in row)) else None)
            for year, row in scores[r].items()}, "common": losses.get(r)} for r in scores},
        "winner": asdict(winner) if winner else None,
        "challenger": asdict(challenger) if challenger else None,
    }


def run_fold(library, fold, seasons, archive, labels, excluded, recipes, jobs):
    global WORKER
    archive.mkdir(mode=0o700)
    private_json(archive / "input.json.gz", manifest_for_fold(fold, seasons))
    private_json(archive / "labels.json.gz", {"labels": labels, "excluded": excluded})
    WORKER = library, fold, archive, labels
    try:
        if jobs == 1:
            return list(map(run_recipe, recipes))
        with ProcessPoolExecutor(max_workers=jobs, mp_context=multiprocessing.get_context("fork")) as pool:
            return list(pool.map(run_recipe, recipes))
    finally:
        WORKER = None


def tune(output, library, seasons, views, manifest, jobs):
    scores = {recipe: {} for recipe in GRID}
    files = {}
    for year in INNER:
        start = perf_counter()
        fold, labels, excluded = prepare_fold(seasons, year, "retrospective", 24, views)
        archive = output / f"inner-{year}"
        results = run_fold(library, fold, seasons, archive, labels, excluded, GRID, jobs)
        files[year] = {"input": file_digest(archive / "input.json.gz"),
                       "labels": file_digest(archive / "labels.json.gz"),
                       "forecasts": {recipe.key: digest for recipe, digest, _ in results}}
        for recipe, _, losses in results:
            scores[recipe][year] = losses
        print(f"Tuned {len(results)} recipes on {len(labels)} ending-year {year} targets "
              f"in {perf_counter() - start:.1f}s", flush=True)
    selection = select(scores)
    private_json(output / "selection.json", {
        "manifest": manifest, "files": files, "grid": [asdict(recipe) for recipe in GRID], **selection,
    })
    if selection["winner"] is None or selection["challenger"] is None:
        raise ValueError("The full inner grid could not lock valid recipes for both links")
    print("Locked recipes", selection["winner"], selection["challenger"], flush=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("phase", choices=("benchmark", "tune"))
    cli.add_argument("--solver", type=Path, required=True)
    cli.add_argument("--reference", type=Path, required=True)
    cli.add_argument("--output-dir", type=Path, required=True)
    cli.add_argument("--cache-dir", type=Path, default=s03.normalizer.DEFAULT_CACHE)
    cli.add_argument("--jobs", type=int, default=1)
    args = cli.parse_args()

    if args.jobs < 1:
        cli.error("--jobs must be positive")
    library = args.solver.resolve(strict=True)
    output = private_directory(args.output_dir)
    if output.is_relative_to(args.cache_dir.resolve()):
        cli.error("Experiment output must be separate from the read-only cache")
    manifest = source_manifest(library)
    if args.phase == "tune":
        measured = read_json(output / "benchmark.json")
        if measured["manifest"] != manifest:
            cli.error("Benchmark the pinned inputs and solver before starting the grid")
    reference = json.loads(verified_bytes(args.reference, REFERENCE_SHA))
    start = perf_counter()
    seasons = {season.year: season for season in open_seasons(args.cache_dir, reference, INNER[-1])}
    load_seconds = perf_counter() - start
    if args.phase == "benchmark":
        result = benchmark(output, library, seasons, {})
        private_json(output / "benchmark.json", {
            "manifest": manifest, "input_load_seconds": load_seconds, **result,
        })
        print(f"Estimated {result['estimated_grid_core_seconds']:.0f} core-seconds for the complete grid",
              flush=True)
    else:
        tune(output, library, seasons, {}, manifest, args.jobs)


if __name__ == "__main__":
    main()
