"""Run the frozen 2024–2025 component calibration development comparison."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import ctypes as ct
import gzip
from hashlib import sha256
import json
import math
import multiprocessing
from pathlib import Path
import resource
from threading import Event, Thread
from time import perf_counter, process_time

from . import evaluate_development as d04
from . import run_development_point_models as s04
from .s05_component import Kernel, MODEL, Unavailable, d04_probability, orientations
from .s05_component_benchmark import rss_tree
from .s05_component_preflight import make_forecast, score_ranks
from .s05_outer_diagnostics import dispersion, evaluate, group_label, independent_audit, parity
from .s05_outer_inputs import (
    AUDIT_PARTS, CHUNK, DRAWS, JOBS, MODES, POINT_MODELS, SETTINGS, YEARS, archived_json, freeze,
    key, load_fit, load_freeze, outcomes, pregame_inputs,
)
from .s05_residual_distribution import MODELS, packed_for_scores, seed_for

WORK = None
REFERENCE = MODELS[0]
CHAMPION = POINT_MODELS[-2]
DRAW_BYTES = DRAWS * 4


def chunks(mode, rows):
    return [(mode, number, rows[start:start+CHUNK])
            for number, start in enumerate(range(0, len(rows), CHUNK))]


def pack_path(output, mode, number):
    return output / f"{mode}-{number:03}.u16"


def forecast_chunk(task):
    mode, number, targets = task
    kernel, fits, output = WORK
    start_cpu, start_wall = process_time(), perf_counter()
    records = []
    digest = sha256()
    stages = Counter()
    written = 0
    path = pack_path(output, mode, number)
    with path.open("xb") as stream:
        for target in targets:
            started = perf_counter()
            laws, prediction = make_forecast(kernel, fits[mode], target)
            stages["summary"] += perf_counter()-started
            row = {"season": target["season"], "game_id": target["game_id"], **prediction}
            if laws is not None:
                try:
                    tick = perf_counter()
                    draws = kernel.draw(laws, seed_for(mode, target["season"], target["game_id"], MODEL, "outer"), DRAWS)
                    stages["simulation"] += perf_counter()-tick
                    tick = perf_counter()
                    packed = packed_for_scores(draws)
                    if len(packed) != DRAW_BYTES:
                        raise ValueError("Native draw output has the wrong size")
                    stream.write(packed)
                    digest.update(packed)
                    written += len(packed)
                    stages["writing"] += perf_counter()-tick
                except Unavailable as exc:
                    row["missing"] = str(exc)
            if "missing" in row:
                row["numerical_failure"] = target["components"] is not None
            records.append(row)
    if path.stat().st_size != written or written != DRAW_BYTES*sum("missing" not in r for r in records):
        raise ValueError("Issued artifact contains incomplete or excess draws")
    return mode, number, records, {"bytes": written, "sha256": digest.hexdigest(),
                    "wall_seconds": perf_counter()-start_wall, "cpu_seconds": process_time()-start_cpu,
                    "worker_stage_seconds": dict(stages)}


def score_chunk(task):
    mode, number, rows, targets, forecasts, pin = task
    kernel, fits, output = WORK
    start_cpu, start_wall = process_time(), perf_counter()
    payload = s04.verified_bytes(pack_path(output, mode, number), pin["sha256"])
    if len(payload) != pin["bytes"]:
        raise ValueError("Scoring encountered a truncated draw pack")
    consumed = 0
    results = []
    audit_error = 0
    checked = 0
    for row, target, forecast in zip(rows, targets, forecasts):
        if key(row) != key(forecast) or key(row) != key(target):
            raise ValueError("Scoring occurrence differs from the issued draw order")
        if "missing" in forecast:
            results.append(None)
            continue
        binary = payload[consumed:consumed+DRAW_BYTES]
        draws = (ct.c_uint16*(2*DRAWS)).from_buffer_copy(binary)
        consumed += DRAW_BYTES
        probability = forecast["home_win_probability"]
        ranked = kernel.ranks(draws, DRAWS)
        metrics = score_ranks(row["label"], probability, ranked)
        if not checked:
            laws = orientations(fits[mode], target["components"], target["venue"])
            replay = kernel.draw(laws, seed_for(mode, row["season"], row["game_id"], MODEL, "outer"), DRAWS)
            if packed_for_scores(replay) != binary:
                raise ValueError("Issued candidate draw stream failed seeded replay")
            audit_error = parity(row, forecast, draws, metrics, ("0.80", "0.95"), ranked)
            checked += 1
        results.append(metrics)
    if consumed != len(payload):
        raise ValueError("Scoring left unconsumed candidate draws")
    return number, results, {"audited": checked, "max_crps_error": audit_error, "bytes": consumed,
                            "wall_seconds": perf_counter()-start_wall, "cpu_seconds": process_time()-start_cpu}


def initialize_worker(library, fits, output):
    global WORK
    WORK = Kernel(library), fits, output


def pool_map(worker, tasks, library, fits, output):
    """Keep parent-side cohort and benchmark archives out of each worker's RSS."""
    import os
    pid = os.getpid()
    peak = [rss_tree(pid)]
    stopped = Event()

    def observe():
        while not stopped.wait(.05):
            peak[0] = max(peak[0], rss_tree(pid))

    with ProcessPoolExecutor(
            JOBS, mp_context=multiprocessing.get_context("spawn"),
            initializer=initialize_worker, initargs=(library, fits, output)) as pool:
        futures = [pool.submit(worker, task) for task in tasks]
        thread = Thread(target=observe, daemon=True)
        thread.start()
        try:
            for index, future in enumerate(futures, start=1):
                yield future.result(), peak
                if index % 60 == 0:
                    print(f"{worker.__name__}: {index}/{len(futures)} chunks verified", flush=True)
        finally:
            stopped.set()
            thread.join()


def audit_benchmark(source, freeze_record, mode, rows, records):
    """Reconcile the archived residual per-game scores to pinned draw chunks."""
    by_key = {key(row): row for row in rows}
    largest = 0
    checked = 0
    for part in AUDIT_PARTS:
        subset = records[part*CHUNK:(part+1)*CHUNK]
        issued = [row for row in subset if row["models"]]
        name = f"{mode}/{mode}-{part:03}.u16.gz"
        path = source / name
        compressed = s04.verified_bytes(path, freeze_record["benchmark"][name])
        payload = gzip.decompress(compressed)
        if len(payload) != len(issued)*len(MODELS)*DRAW_BYTES:
            raise ValueError("Benchmark draw length does not match frozen issued rows")
        if issued:
            row = issued[0]
            model = row["models"][REFERENCE]
            pack = (ct.c_uint16*(2*DRAWS)).from_buffer_copy(payload[:DRAW_BYTES])
            largest = max(largest, parity(by_key[key(row)], model, pack, model["private_metrics"], ("0.80", "0.95")))
            checked += 1
    return {"audited": checked, "max_crps_error": largest}


def assemble(mode, data, labels, targets, forecasts, scores, archived):
    candidate = {key(forecast): (forecast, score) for forecast, score in zip(forecasts, scores)}
    by_target = {key(t): t for t in targets}
    paired = {key(row): row["models"].get(REFERENCE) for row in archived}
    if len(candidate) != sum(YEARS.values()) or len(paired) != len(archived) or set(paired) != set(candidate):
        raise ValueError("Frozen candidate and probability benchmark occurrence keys disagree")
    metrics = {}
    for row in data["rows"]:
        occurrence = key(row)
        forecast, current = candidate[occurrence]
        reference = paired[occurrence]
        row["subgroups"] = group_label(labels[occurrence], by_target[occurrence])
        row["forecasts"][MODEL] = None
        row["forecasts"][REFERENCE] = None
        metrics[occurrence] = {}
        if current is not None:
            row["forecasts"][MODEL] = {name: forecast[name] for name in ("scores", "home_win_probability")}
            metrics[occurrence][MODEL] = current
        if reference is not None:
            if reference["scores"] != by_target[occurrence]["s04_scores"]:
                raise ValueError("Archived residual reference changed the S04 point pair")
            row["forecasts"][REFERENCE] = {name: reference[name] for name in ("scores", "home_win_probability")}
            metrics[occurrence][REFERENCE] = reference["private_metrics"]
    data.update({"candidate": MODEL, "baselines": list(POINT_MODELS), "probabilistic": True,
                 "probability_reference": REFERENCE})
    return metrics


def compare_benchmark(additional, archived, mode, cohort):
    frozen = archived["probability"][REFERENCE]
    actual = additional["own"][REFERENCE]
    if archived["mode"] != mode or archived["cohort_sha256"] != cohort:
        raise ValueError("Earlier probabilistic evidence refers to a different mode or cohort")
    for field in ("scored", "eligible", "brier", "log_loss", "ece", "reliability"):
        if actual[field] != frozen[field]:
            raise ValueError(f"Frozen residual benchmark aggregate changed: {field}")
    if actual["components"] != frozen["components"]:
        raise ValueError("Frozen residual benchmark interval or CRPS aggregate changed")


def numerical_stats(forecasts):
    available = [row for row in forecasts if "missing" not in row]
    minimum_tail = min((min(row["log_win"]) for row in available), default=None)
    complements = [abs(math.log(1-row["home_win_probability"])-row["log_win"][1]) for row in available]
    for row in available:
        if (d04_probability(*row["log_win"]) != row["home_win_probability"]
                or abs(math.fsum(map(math.exp, row["log_win"]))-1) > SETTINGS["absolute_win_error"]
                or row["mean_error_bound_estimate"] > SETTINGS["mean_points_error"]/4
                or row["win_error_bound_estimate"] > SETTINGS["absolute_win_error"]/4):
            raise ValueError("Issued forecast failed approved numerical acceptance")
    return {
        "issued": len(available), "minimum_log_win": minimum_tail, "maximum_complement_log_error": max(complements, default=None),
        "maximum_bins": max((r["bins"] for r in available), default=None),
        "maximum_nodes": max((r["nodes"] for r in available), default=None),
        "largest_feature": max((r["largest_feature"] for r in available), default=None),
        "largest_leverage": max((r["leverage"] for r in available), default=None),
        "missing": dict(Counter(r["missing"] for r in forecasts if "missing" in r)),
        "numerical_failures": sum(r.get("numerical_failure", False) for r in forecasts),
    }


def run(output, archive, residual_source, library):
    clock = perf_counter()
    frozen = load_freeze(output, library)
    config = json.loads(s04.verified_bytes(d04.CONFIG, s04.CONFIG_SHA))
    fits = {mode: load_fit(output, frozen, mode) for mode in MODES}
    targets = {mode: pregame_inputs(archive, frozen["s04"], mode) for mode in MODES}
    forecast_rows = {mode: [] for mode in MODES}
    manifests = {mode: {} for mode in MODES}
    rss_monitors = []
    all_tasks = [task for mode in MODES for task in chunks(mode, targets[mode])]
    forecast_start = perf_counter()
    for (mode, part, issued, stamp), peak in pool_map(forecast_chunk, all_tasks, library, fits, output):
        forecast_rows[mode].extend(issued)
        manifests[mode][part] = stamp
    rss_monitors.append(peak)
    forecast_seconds = perf_counter()-forecast_start
    for mode, issued in forecast_rows.items():
        if [key(r) for r in issued] != [key(r) for r in targets[mode]]:
            raise ValueError("Candidate output lost or reordered frozen occurrences")
        s04.private_json(output / f"{mode}-forecasts.json.gz", issued)
    s04.private_json(output / "issuance.json", {
        "freeze_sha256": s04.file_digest(output / "freeze.json"), "draw_pack": "little-endian uint16 home/away pairs",
        "forecasts": {mode: s04.file_digest(output / f"{mode}-forecasts.json.gz") for mode in MODES},
        "chunks": manifests,
    })
    print("All candidate issues and draw chunks fixed before loading any scoring labels", flush=True)

    summaries = {}
    for mode, delay in MODES.items():
        start = perf_counter()
        issued = archived_json(output, {f"{mode}-forecasts.json.gz":
            s04.read_json(output / "issuance.json")["forecasts"][mode]}, f"{mode}-forecasts.json.gz")
        data, labels = outcomes(archive, frozen["s04"], mode, config, targets[mode])
        by_key = {key(r): r for r in data["rows"]}
        archived = archived_json(residual_source, frozen["benchmark"], f"{mode}/occurrences.json.gz")
        bench = archived_json(residual_source, frozen["benchmark"], f"{mode}/report.json")
        comparator_audit = audit_benchmark(residual_source, frozen, mode, data["rows"], archived)
        scores, score_audit = [], []
        instructions = []
        for mode_key, part, subset in chunks(mode, targets[mode]):
            index = part*CHUNK
            instructions.append((mode_key, part, [{"season": t["season"], "game_id": t["game_id"],
                    "label": by_key[key(t)]["label"]} for t in subset], subset, issued[index:index+CHUNK],
                    manifests[mode][part]))
        for (part, outcomes_scored, stats), peak in pool_map(score_chunk, instructions, library, fits, output):
            if part != len(score_audit):
                raise ValueError("Packed scorer reordered issued chunks")
            scores.extend(outcomes_scored)
            score_audit.append(stats)
        rss_monitors.append(peak)
        if len(scores) != len(issued):
            raise ValueError("Packed scoring changed the frozen forecast population")
        metrics = assemble(mode, data, labels, targets[mode], issued, scores, archived)
        official, additional = evaluate(data, config, metrics)
        compare_benchmark(additional, bench, mode, data["cohort_sha256"])
        audit = independent_audit(data, official, metrics, config)
        stats = numerical_stats(issued)
        analysis = dispersion(data["rows"], {key(t): t for t in targets[mode]}, labels, fits[mode])
        artifact = {"retrospective_delay_hours": delay, "d04": official, "supplement": additional,
                    "dispersion": analysis, "numerical": stats, "audit": {
                        **audit, "candidate": {"audited": sum(r["audited"] for r in score_audit),
                                               "max_crps_error": max(r["max_crps_error"] for r in score_audit)},
                        "benchmark": comparator_audit}, "score_seconds": perf_counter()-start,
                    "scoring_worker_cpu_seconds": math.fsum(r["cpu_seconds"] for r in score_audit)}
        s04.private_json(output / f"{mode}-report.json", artifact)
        s04.private_json(output / f"{mode}-paired.json.gz", {
            "cohort_sha256": data["cohort_sha256"], "issued_sha256": s04.file_digest(output / f"{mode}-forecasts.json.gz"),
            "rows": [{**row, "packed_metrics": metrics[key(row)]} for row in data["rows"]],
        })
        svg = d04.reliability_svg(official)
        svg = svg.replace(">candidate<", ">Component calibration<").replace(">reference<", ">Paired residual<")
        d04.write_private(output / f"{mode}-reliability.svg", svg)
        summaries[mode] = {"d04": official["statistical_promotion_criteria_met"], "issued": stats["issued"],
                           "numerical_failures": stats["numerical_failures"]}
        print(f"{mode}: scored {stats['issued']}/{len(issued)}, completed in {perf_counter()-start:.1f}s", flush=True)
    artifacts = sum(path.stat().st_size for path in output.iterdir() if path.is_file())
    observed_rss = max(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024, *(item[0] for item in rss_monitors))
    seconds = perf_counter()-clock+frozen["inputs_seconds"]
    computational = {
        "freeze_inputs_seconds": frozen["inputs_seconds"], "end_to_end_seconds": seconds,
        "forecast_seconds": forecast_seconds, "worker_count": JOBS,
        "forecast_worker_cpu_seconds": math.fsum(v["cpu_seconds"] for m in manifests.values() for v in m.values()),
        "packed_bytes": sum(v["bytes"] for m in manifests.values() for v in m.values()),
        "private_artifact_bytes": artifacts, "peak_aggregate_rss_bytes": observed_rss,
        "passes": seconds <= SETTINGS["max_seconds"] and artifacts <= SETTINGS["max_artifact_bytes"]
                  and observed_rss <= SETTINGS["max_rss_bytes"],
    }
    s04.private_json(output / "result.json", {"modes": summaries, "computational": computational,
        "numerical_passes": not any(item["numerical_failures"] for item in summaries.values()),
        "freeze_sha256": s04.file_digest(output / "freeze.json")})
    if not computational["passes"] or any(item["numerical_failures"] for item in summaries.values()):
        raise ValueError("S05.05 numerical or resource gate failed; frozen results were retained")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("freeze", "run"))
    for argument in ("output", "archive", "residual", "library"):
        parser.add_argument(f"--{argument}", type=Path, required=True)
    parser.add_argument("--preflight", type=Path)
    args = parser.parse_args()
    output = s04.private_directory(args.output)
    if args.stage == "freeze":
        if args.preflight is None:
            parser.error("freeze requires the audited S05.04 private evidence")
        freeze(output, args.archive, args.residual, args.preflight, args.library)
    else:
        run(output, args.archive, args.residual, args.library)


if __name__ == "__main__":
    main()
