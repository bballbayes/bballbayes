"""Score the frozen paired residual reference on every eligible development target."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
import gzip
import json
from pathlib import Path
import platform
from statistics import fmean
import subprocess
from time import perf_counter

from . import evaluate_development as d04
from . import run_development_point_models as s04
from .s05_evidence import ARCHIVE_MANIFEST_SHA, CHAMPION, inner_forecasts
from .s05_probability import ResidualBank
from .s05_residual_distribution import (
    MODEL_SEED, MODELS, NativeBank, draw_counts, interval, packed_for_scores, score_draws, seed_for,
)
from .s05_residual_inputs import DELAYS, OUTER_MODES, checked_json, checked_manifest


DRAWS = (2048, 4096, 8192, 16384, 32768)
WORK = None


def input_bank(output, delay, earlier=False):
    content = s04.read_json(output / f"bank-{delay}.json.gz")
    if (content["delay"] != delay or content["mode"] != "retrospective"
            or content["model"] != CHAMPION or set(map(int, content["counts"])) != set(s04.INNER)):
        raise ValueError("Unexpected bank lineage")
    return ResidualBank.center((*row["error"], row["venue"]) for row in content["rows"]
                               if not earlier or row["season"] < s04.INNER[-1])


def run_pilot(archive, output, library):
    start = perf_counter()
    config = json.loads(s04.verified_bytes(d04.CONFIG, s04.CONFIG_SHA))
    levels = config["probabilistic"]["interval_coverage_tolerance"]
    differences = {size: 0 for size in DRAWS}
    per_mode = {}
    for delay in DELAYS:
        mode = f"retrospective-{delay}"
        bank = NativeBank(library, input_bank(output, delay, earlier=True))
        year = s04.INNER[-1]
        if delay == 24:
            _, (source,) = inner_forecasts(archive, year, CHAMPION)
        else:
            source = s04.read_json(output / f"inner-{year}-{delay}.json.gz")
        scored = [row for row in source["rows"] if row["forecast"] is not None]
        if len(scored) < 24:
            raise ValueError("Insufficient scored precision fixtures")
        fixtures = [scored[len(scored)*i//24] for i in range(24)]
        mode_discrepancies = {size: 0 for size in DRAWS}
        for row in fixtures:
            points = row["forecast"]
            group, _ = bank.setup(points, row["venue"])
            for index, model in enumerate(MODELS):
                id_ = row["game_id"]
                first = bank.draw(points, group, bool(index),
                                  seed_for(mode, year, id_, model, "pilot-A"), 2*DRAWS[-1])
                second = bank.draw(points, group, bool(index),
                                   seed_for(mode, year, id_, model, "pilot-B"), DRAWS[-1])
                for size in DRAWS:
                    a = draw_counts(first[:2*size])
                    b = draw_counts(first[:4*size])
                    c = draw_counts(second[:2*size])
                    gap = max(abs(x-y) for sa, sb, sc in zip(a, b, c) for level in levels
                              for x, u, v in zip(interval(sa, level), interval(sb, level),
                                                 interval(sc, level)) for y in (u, v))
                    mode_discrepancies[size] = max(mode_discrepancies[size], gap)
                    differences[size] = max(differences[size], gap)
        per_mode[mode] = mode_discrepancies
    draws = next((size for size in DRAWS if differences[size] <= 1), None)
    sources = (
        "docs/S05_RESIDUAL_PROTOCOL.md", "docs/S05_PROBABILISTIC_DESIGN.md",
        "docs/validation_config.json", "scripts/s05_residual_inputs.py",
        "scripts/s05_residual_replay.py", "scripts/s05_residual_distribution.py",
        "scripts/s05_residual_kernel.cpp", "scripts/s05_probability.py",
        "scripts/evaluate_development.py",
    )
    evidence = {
        "draws": draws, "maximum_interval_changes": differences, "by_mode": per_mode,
        "means_and_outcome_probabilities": "summed, no simulation error", "seed": MODEL_SEED,
        "seconds": perf_counter() - start, "s04_manifest_sha256": ARCHIVE_MANIFEST_SHA,
        "banks": {str(delay): s04.file_digest(output / f"bank-{delay}.json.gz") for delay in DELAYS},
        "cohorts": {mode: checked_manifest(archive)[f"{mode}/cohort.json"] for mode in OUTER_MODES},
        "library_sha256": s04.file_digest(library),
        "sources": {name: s04.file_digest(s04.ROOT / name) for name in sources},
        "python": platform.python_version(), "architecture": platform.machine(),
        "compiler": subprocess.check_output(["g++", "--version"], text=True).splitlines()[0],
    }
    s04.private_json(output / "freeze.json", evidence)
    if draws is None:
        raise ValueError("None of the predeclared draws met the interval precision check")
    print(f"Frozen {draws} draws after precision pilot in {evidence['seconds']:.2f}s", flush=True)


def outer_rows(archive, mode, files):
    cohort = checked_json(archive, f"{mode}/cohort.json", files)
    point = checked_json(archive, f"{mode}/{CHAMPION}-evaluator-input.json", files)
    if point["candidate"] != CHAMPION or point["cohort_sha256"] != files[f"{mode}/cohort.json"]:
        raise ValueError("S04 point artifact lost its exact cohort binding")
    if point["mode"] != ("verified" if mode == "verified" else "retrospective"):
        raise ValueError("Unexpected S04 timing mode")
    if mode != "verified" and point["reporting_delay_hours"] != int(mode.rsplit("-", 1)[1]):
        raise ValueError("Retrospective reporting delay mismatch")
    archived = {}
    for season in d04.validation_seasons(json.loads(d04.CONFIG.read_bytes())):
        directory = f"{mode}/{season}"
        labels = checked_json(archive, f"{directory}/labels.json.gz", files)["labels"]
        raw = checked_json(archive, f"{directory}/{CHAMPION}.json.gz", files)["rows"]
        if len(labels) != len(raw):
            raise ValueError("Outer S04 artifacts have mismatched row counts")
        for label, row in zip(labels, raw):
            key = season, row["game_id"]
            if label["season"] != season or label["game_id"] != row["game_id"] or key in archived:
                raise ValueError("Outer S04 artifacts failed occurrence reconciliation")
            archived[key] = label, row
    combined = d04.assemble_cohort(point, cohort, json.loads(d04.CONFIG.read_bytes()))
    rows, raw_rows = combined["rows"], []
    if len(rows) != len(archived):
        raise ValueError("Outer S04 archive does not cover the frozen cohort")
    for row in rows:
        label, raw = archived[row["season"], row["game_id"]]
        fields = label["score"], label["scheduled_tip_utc"], label["source"]
        if (row["label"], row["tip_utc"], row["source"]) != fields:
            raise ValueError("Outcome version differs from the frozen outer cohort")
        forecast = row["forecasts"].get(CHAMPION)
        if (forecast["scores"] if forecast else None) != raw["forecast"]:
            raise ValueError("S04 champion point values differ across frozen artifacts")
        history = min((side[0] for side in raw.get("history", ())), default=None)
        row["subgroups"] = {
            "venue": raw["venue"] or "unavailable", "phase": label["phase"],
            "duration": label["overtime_status"],
            "history": "unavailable" if history is None else
            "cold" if history == 0 else "first-five" if history < 5 else "established",
            "score_source": "score-only" if label["possessions"] is None else "paired-box",
        }
        raw_rows.append(raw)
    return combined, raw_rows


def forecast_batch(task):
    part, rows = task
    bank, name, count, levels, output = WORK
    records = []
    temp_path = output / f"{name}-{part:03}.u16.gz"
    with temp_path.open("xb") as stream, gzip.GzipFile(fileobj=stream, filename="", mode="wb",
                                                    compresslevel=1, mtime=0) as packed:
        for row, raw in rows:
            points = raw["forecast"]
            if points is None:
                records.append({"models": {}, "missing": raw["missing"]})
                continue
            group, summaries = bank.setup(points, raw["venue"])
            scores = {}
            for index, (model, forecast) in enumerate(zip(MODELS, summaries)):
                seed = seed_for(name, row["season"], row["game_id"], model, "outer")
                draws = bank.draw(points, group, bool(index), seed, count)
                packed.write(packed_for_scores(draws))
                scores[model] = {**forecast, "private_metrics":
                                 score_draws(row["label"], forecast["home_win_probability"],
                                             draws, levels)}
            records.append({"models": scores})
    return part, records


def summarize(records, settings):
    reports = {}
    for model in MODELS:
        predictions = [record["models"][model]["private_metrics"] for record in records
                       if model in record["models"]]
        report = d04.probability_report(predictions, len(records), settings)
        for name, values in report["components"].items():
            for level, interval_report in values["intervals"].items():
                interval_report["mean_width"] = fmean(row["components"][name]["width"][level]
                                                      for row in predictions)
        reports[model] = report
    return reports


def evaluate_mode(archive, output, mode, library, freeze, files, config, jobs):
    global WORK
    start = perf_counter()
    point, raw_rows = outer_rows(archive, mode, files)
    settings = config["probabilistic"]
    levels = settings["interval_coverage_tolerance"]
    point_check = d04.evaluate(point, config)
    prior = checked_json(archive, f"{mode}/{CHAMPION}-d04.json", files)
    if json.dumps(point_check, sort_keys=True) != json.dumps(prior, sort_keys=True):
        raise ValueError("Frozen S04 point evaluation did not reproduce")
    directory = output / mode
    directory.mkdir(mode=0o700)
    rows = point["rows"]
    if mode == "verified":
        results = [{"models": {}, "missing": "strict_bank_and_as_issued_reference_unavailable"}
                   for _ in rows]
    else:
        delay = point["reporting_delay_hours"]
        if s04.file_digest(output / f"bank-{delay}.json.gz") != freeze["banks"][str(delay)]:
            raise ValueError("Residual bank digest changed after precision freeze")
        bank = NativeBank(library, input_bank(output, delay))
        WORK = bank, mode, freeze["draws"], levels, directory
        indexed = list(zip(rows, raw_rows))
        tasks = [(part, indexed[start:start+64]) for part, start in
                 enumerate(range(0, len(indexed), 64))]
        results = []
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            for part, records in pool.map(forecast_batch, tasks):
                results.extend(records)
                if part % 40 == 0:
                    print(f"{mode}: scored {len(results)}/{len(rows)}", flush=True)
        WORK = None
    if len(results) != len(rows):
        raise ValueError("Residual evaluation changed the frozen denominator")
    groups = defaultdict(list)
    for row, record in zip(rows, results):
        record["season"] = row["season"]
        record["game_id"] = row["game_id"]
        groups["season", str(row["season"])].append(record)
        for group, value in row["subgroups"].items():
            groups[group, value].append(record)
    overall = summarize(results, settings)
    common = [row for row in results if all(model in row["models"] for model in MODELS)]
    subgroups = [{"dimension": dim, "value": value, "results": summarize(group, settings)}
                 for (dim, value), group in sorted(groups.items())]
    reference = overall[MODELS[0]]
    criteria = {
        "probabilistic_coverage": all(
            len([r for r in group if MODELS[0] in r["models"]])/len(group)
            >= config["minimum_season_coverage"] for (group_name, _), group in groups.items()
            if group_name == "season"),
        "ece": reference["ece"] is not None and reference["ece"] <= settings["maximum_ece"],
        "interval_calibration": bool(reference["scored"]) and all(
            abs(values["intervals"][level]["coverage"]-float(level)) <= tolerance+1e-15
            for values in reference["components"].values() for level, tolerance in levels.items()),
        "noninferiority": None,
    }
    combined = {
        model: {
            "mean_distribution_minus_point": [fmean(row["models"][model]["reference_distribution_mean"][i]
                                                  - row["models"][model]["scores"][i] for row in common)
                                              for i in (0, 1)],
            "empirical_tie_mass": fmean(row["models"][model]["empirical_prebreak_tie_mass"] for row in common),
            "empirical_clipping_mass": [fmean(row["models"][model]["empirical_boundary_mass_by_side"][i]
                                            for row in common) for i in (0, 1)],
        } for model in MODELS
    } if common else {}
    report = {"mode": mode, "point": point_check["point"], "probability": overall,
              "common": summarize(common, settings), "support": combined, "criteria": criteria,
              "subgroups": subgroups, "missing": dict(Counter(r["missing"] for r in results if "missing" in r)),
              "cohort_sha256": point["cohort_sha256"], "seconds": perf_counter() - start,
              "release_eligible": False, "draws": freeze["draws"] if common else None}
    s04.private_json(directory / "occurrences.json.gz", results)
    s04.private_json(directory / "report.json", report)
    print(f"{mode}: {reference['scored']}/{len(rows)} in {report['seconds']:.2f}s", flush=True)


def evaluate(archive, output, library, jobs):
    config = json.loads(s04.verified_bytes(d04.CONFIG, s04.CONFIG_SHA))
    freeze = s04.read_json(output / "freeze.json")
    files = checked_manifest(archive)
    if (freeze["draws"] not in DRAWS or s04.file_digest(library) != freeze["library_sha256"]
            or freeze["cohorts"] != {mode: files[f"{mode}/cohort.json"] for mode in OUTER_MODES}
            or any(s04.file_digest(s04.ROOT / name) != digest for name, digest in freeze["sources"].items())):
        raise ValueError("Reproduce the precision freeze before scoring outer outcomes")
    for mode in OUTER_MODES:
        evaluate_mode(archive, output, mode, library, freeze, files, config, jobs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("pilot", "evaluate"))
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--library", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    output = s04.private_directory(args.output)
    if args.stage == "pilot":
        run_pilot(args.archive, output, args.library)
    else:
        evaluate(args.archive, output, args.library, args.jobs)


if __name__ == "__main__":
    main()
