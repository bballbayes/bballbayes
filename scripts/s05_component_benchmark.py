"""Full-size 2023-and-earlier synthetic-outcome CPU workload proxy."""

from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
from statistics import median
import subprocess
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import perf_counter, process_time

from . import evaluate_development as d04
from . import run_development_point_models as s04
from .s05_component import Kernel, MODEL, Unavailable
from .s05_component_preflight import SOURCES, make_forecast, package, score_ranks, training
from .s05_residual_distribution import packed_for_scores, seed_for
from .s05_residual_inputs import DELAYS

FOLD_SIZES = (5726, 5764)
MAX_SECONDS = 1800
MAX_BYTES = 6 * 2**30
MAX_RSS = 2 * 2**30
CHUNK = 64
WORK = None


def worker_task(task):
    delay, start, stop, directory = task
    kernel, models, targets, count = WORK
    mode = f"retrospective-{delay}"
    fit, rows = models[delay], targets[delay]
    path = Path(directory) / f"{delay}-{start:05}.u16"
    stages = Counter()
    cpu = Counter()
    latency = []
    errors = Counter()
    bins = nodes = 0
    results = sha256()
    digest = sha256()
    with path.open("xb") as stream:
        for i in range(start, stop):
            began, tick = perf_counter(), process_time()
            row = rows[i % len(rows)]
            laws, forecast = make_forecast(kernel, fit, row)
            stages["integration"] += perf_counter()-began
            cpu["integration"] += process_time()-tick
            if laws is None:
                errors[forecast["missing"]] += 1
                results.update(json.dumps(forecast, sort_keys=True).encode())
                latency.append(perf_counter()-began)
                continue
            bins = max(bins, forecast["bins"])
            nodes = max(nodes, forecast["nodes"])
            fold = 1 if i < FOLD_SIZES[0] else 2
            key = f"synthetic-{fold}-{i:05}"
            a, b = perf_counter(), process_time()
            try:
                draws = kernel.draw(laws, seed_for(mode, 2023, key, MODEL, "outer"), count)
            except Unavailable as exc:
                errors[str(exc)] += 1
                results.update(str(exc).encode())
                latency.append(perf_counter()-began)
                continue
            stages["simulation"] += perf_counter()-a
            cpu["simulation"] += process_time()-b
            a, b = perf_counter(), process_time()
            # Synthetic outcome labels are generated after the forecast, with
            # no access to historical outcomes in this benchmark process.
            outcome = [52 + i % 47, 51 + (i*17) % 44]
            if outcome[0] == outcome[1]:
                outcome[0] += 1
            ranked = kernel.ranks(draws, count)
            report = score_ranks(outcome, forecast["home_win_probability"], ranked)
            if i == start:
                # Check the packed scorer against the existing frozen evaluator
                # on each chunk's first target. Compare arithmetic at tolerance.
                raw = {"label": outcome, "forecasts": {MODEL: {
                    "home_win_probability": forecast["home_win_probability"],
                    "score_draws": [[h, a] for h, a in zip(draws[::2], draws[1::2])]}}}
                exact = d04.probability_row(raw, MODEL, ("0.80", "0.95"))
                for k in ("p", "win", "brier", "log_loss"):
                    if exact[k] != report[k]:
                        raise ValueError("Frozen evaluator probability parity failed")
                for k, value in exact["components"].items():
                    observed = report["components"][k]
                    if value["hits"] != observed["hits"] or abs(value["crps"]-observed["crps"]) > 1e-12:
                        raise ValueError("Frozen evaluator draw parity failed")
            stages["frozen_scoring"] += perf_counter()-a
            cpu["frozen_scoring"] += process_time()-b
            a, b = perf_counter(), process_time()
            packed = packed_for_scores(draws)
            stream.write(packed)
            digest.update(packed)
            results.update(json.dumps((forecast, report), sort_keys=True, allow_nan=False).encode())
            stages["writing"] += perf_counter()-a
            cpu["writing"] += process_time()-b
            latency.append(perf_counter()-began)
    return {"path": path.name, "size": path.stat().st_size, "digest": digest.hexdigest(),
            "forecast_score_digest": results.hexdigest(), "stages": dict(stages), "cpu": dict(cpu),
            "latency": latency, "max_bins": bins, "max_nodes": nodes, "errors": errors}


def rss_tree(pid):
    try:
        node = Path(f"/proc/{pid}")
        children = (node / "task" / str(pid) / "children").read_text().split()
        resident = int((node / "statm").read_text().split()[1])*os.sysconf("SC_PAGE_SIZE")
    except (FileNotFoundError, ProcessLookupError):
        return 0
    return resident + sum(rss_tree(child) for child in map(int, children))


def run_once(output, library, count, workers):
    global WORK
    began = perf_counter()
    start_cpu = process_time()
    peak = [rss_tree(os.getpid())]
    stop = Event()

    def observe():
        while not stop.wait(.05):
            peak[0] = max(peak[0], rss_tree(os.getpid()))

    # Start RSS monitoring after the worker pool has forked.
    watcher = Thread(target=observe, daemon=True)
    stages, worker_cpu = Counter(), Counter()
    errors = Counter()
    latencies = []
    throughput = sum(FOLD_SIZES)*len(DELAYS)
    models, targets = {}, {}
    evidence_bytes = sum(path.stat().st_size for path in output.iterdir() if path.is_file())
    try:
        for delay in DELAYS:
            tick = perf_counter()
            data = package(output, delay)
            targets[delay] = data["targets"]
            stages["manifest_validation"] += perf_counter()-tick
            tick = perf_counter()
            _, models[delay], _ = training(data)
            stages["fitting"] += perf_counter()-tick
            peak[0] = max(peak[0], rss_tree(os.getpid()))
        WORK = Kernel(library), models, targets, count
        del data
        with TemporaryDirectory(prefix="component-proxy-", dir=output) as scratch:
            tasks = [(delay, start, min(start+CHUNK, sum(FOLD_SIZES)), scratch)
                     for delay in DELAYS for start in range(0, sum(FOLD_SIZES), CHUNK)]
            if workers == 1:
                watcher.start()
                reports = [worker_task(task) for task in tasks]
            else:
                import multiprocessing
                with ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("fork")) as pool:
                    futures = [pool.submit(worker_task, task) for task in tasks]
                    watcher.start()
                    reports = [future.result() for future in futures]
            tick = perf_counter()
            storage = 0
            manifest = {}
            for row in reports:
                path = Path(scratch) / row["path"]
                if s04.file_digest(path) != row["digest"] or path.stat().st_size != row["size"]:
                    raise ValueError("Packed output verification failed")
                storage += row["size"]
                manifest[row["path"]] = [row["size"], row["digest"], row["forecast_score_digest"]]
                stages.update(row["stages"])
                worker_cpu.update(row["cpu"])
                latencies.extend(row["latency"])
                errors.update(row["errors"])
            if storage != (throughput - sum(errors.values()))*count*4 or len(latencies) != throughput:
                raise ValueError("Packed output contains missing, truncated or extra draws")
            combined = sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
            stages["verification"] = perf_counter()-tick
    finally:
        stop.set()
        if watcher.ident is not None:
            watcher.join()
        WORK = None
    runtime = perf_counter()-began
    issued = throughput - sum(errors.values())
    latencies.sort()
    return {"workers": workers, "wall": runtime, "parent_cpu": process_time()-start_cpu,
            "worker_cpu_by_stage": worker_cpu, "stage_wall_summed": stages, "targets": throughput,
            "mode_targets": sum(FOLD_SIZES), "fold_sizes": FOLD_SIZES,
            "issued": issued, "missing": errors, "targets_per_second": throughput/runtime,
            "latency_seconds": {str(q): d04.percentile(latencies, q) for q in (.5,.95,.99)},
            "rss_bytes": peak[0], "packed_bytes": storage, "private_artifact_bytes": storage+evidence_bytes,
            "artifact_sha256": combined,
            "artifact_manifest": manifest, "max_bins": max(r["max_bins"] for r in reports),
            "max_nodes": max(r["max_nodes"] for r in reports),
            "passes_resource_limits": runtime <= MAX_SECONDS and storage+evidence_bytes <= MAX_BYTES and peak[0] <= MAX_RSS}


def benchmark(output, library):
    pilot = s04.read_json(output / "pilot.json")
    if pilot["selected"] is None or not pilot["simulation_pass"]:
        raise ValueError("The approved benchmark requires a passing frozen draw count")
    if any(s04.file_digest(s04.ROOT / n) != pilot["sources"][n] for n in SOURCES):
        raise ValueError("Source differs from the precision freeze")
    if (s04.file_digest(library) != pilot["native_sha256"]
            or any(s04.file_digest(output / n) != h for n, h in pilot["artifact_sha256"].items())):
        raise ValueError("Artifact differs from the precision freeze")
    reports = []
    available = min(4,len(os.sched_getaffinity(0)))
    for name, workers in [("warmup", 1), *((f"single-{i}", 1) for i in (1,2,3)),
                          *((f"parallel-{i}", available) for i in (1,2,3))]:
        row = run_once(output, library, pilot["selected"], workers)
        s04.private_json(output / f"benchmark-{name}.json", row)
        reports.append(row)
        print(f"{name}: {row['wall']:.1f}s, {row['rss_bytes']/2**20:.1f} MiB, "
              f"{row['packed_bytes']/2**30:.3f} GiB, misses={row['missing']}", flush=True)
    measured = reports[1:]
    same = len({r["artifact_sha256"] for r in reports}) == 1
    result = {"draw_count": pilot["selected"], "parity": same, "hardware": platform.machine(),
              "cpu": next((l.split(":",1)[1].strip() for l in Path("/proc/cpuinfo").read_text().splitlines()
                          if l.startswith("model name")), platform.processor()),
              "cpu_affinity": len(os.sched_getaffinity(0)), "python": platform.python_version(),
              "runtime_libc": platform.libc_ver(),
              "compiler": subprocess.check_output(["g++", "--version"], text=True).splitlines()[0],
              "acceptance": same and all(r["passes_resource_limits"] and not r["missing"] for r in measured),
              "warmup_wall": reports[0]["wall"], "single_median": median(r["wall"] for r in measured[:3]),
              "parallel_median": median(r["wall"] for r in measured[3:]),
              "maximum_wall": max(r["wall"] for r in measured), "maximum_bytes": max(r["private_artifact_bytes"] for r in measured),
              "maximum_rss": max(r["rss_bytes"] for r in measured)}
    s04.private_json(output / "benchmark.json", result)
