"""Verify the S05.05 freeze and read only its archived development inputs."""

from bisect import bisect_right
from collections import Counter
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import platform
import subprocess

from . import evaluate_development as d04
from . import run_development_point_models as s04
from .s05_component import Fit, MODEL
from .s05_component_inputs import SENSITIVITY_MANIFEST_SHA
from .s05_component_preflight import SOURCES
from .s05_evidence import ARCHIVE_MANIFEST_SHA, CHAMPION
from .s05_residual_distribution import MODEL_SEED, MODELS
from .s05_residual_inputs import DELAYS

BASE = "b941760c6730737f4595930b9ae645b130d4d7a8"
S0504_SHA = "21ca998a462781c67da54d8d52c2a1fc8a202a855b066050509c6781873db58d"
YEARS = {2024: 5726, 2025: 5764}
MODES = {f"retrospective-{d}": d for d in DELAYS}
POINT_MODELS = (*s04.s03.METHODS, CHAMPION, MODELS[0])
DRAWS = 32768
CHUNK = 64
JOBS = 4
SETTINGS = {"max_seconds": 1800, "max_rss_bytes": 2**31, "max_artifact_bytes": 6*2**30,
            "absolute_win_error": 1e-10, "rare_log_error": 1e-6, "mean_points_error": 1e-6,
            "d04_export_log_error": 1e-6}
AUDIT_PARTS = (0, 59, 119, (sum(YEARS.values())-1)//CHUNK)
RUNNER_SOURCES = ("scripts/s05_outer_inputs.py", "scripts/s05_outer_evaluation.py",
                  "scripts/s05_outer_diagnostics.py", "docs/S05_OUTER_EVALUATION_PROTOCOL.md")


def key(row):
    return row["season"], str(row["game_id"])


def approved_mode(mode):
    if mode not in MODES:
        raise ValueError("Only the three approved retrospective modes are supported")
    return MODES[mode]


def verified_manifest(folder, name, digest):
    raw = s04.verified_bytes(folder / name, digest)
    rows = [line.split() for line in raw.decode("ascii").splitlines()]
    return {path.removeprefix("./"): sha for sha, path in rows}


def selected(folder, manifest, names):
    verified = {}
    for name in names:
        if s04.file_digest(folder / name) != manifest[name]:
            raise ValueError(f"Archive pin mismatch: {name}")
        verified[name] = manifest[name]
    return verified


def archived_json(folder, pins, name):
    path = folder / name
    if s04.file_digest(path) != pins[name]:
        raise ValueError(f"Frozen input changed: {name}")
    return s04.read_json(path)


def s04_paths():
    for mode in MODES:
        for name in ("cohort.json", f"{CHAMPION}-evaluator-input.json", f"{CHAMPION}-d04.json"):
            yield f"{mode}/{name}"
        for year in YEARS:
            for name in ("input.json.gz", "labels.json.gz", f"{CHAMPION}.json.gz"):
                yield f"{mode}/{year}/{name}"


def residual_paths():
    yield "freeze.json"
    for mode, delay in MODES.items():
        yield f"bank-{delay}.json.gz"
        yield f"{mode}/occurrences.json.gz"
        yield f"{mode}/report.json"
        for part in AUDIT_PARTS:
            yield f"{mode}/{mode}-{part:03}.u16.gz"


def freeze(output, archive, residual, preflight, library):
    if library.parent.resolve() != output.resolve():
        raise ValueError("Keep the native build with the private freeze")
    started = datetime.now(timezone.utc)
    config = json.loads(s04.verified_bytes(d04.CONFIG, s04.CONFIG_SHA))
    if set(YEARS) != d04.validation_seasons(config):
        raise ValueError("Unapproved validation seasons")
    s04_pins = selected(archive, verified_manifest(archive, "ARCHIVE.sha256", ARCHIVE_MANIFEST_SHA), s04_paths())
    residual_pins = selected(residual, verified_manifest(residual, "ARCHIVE.sha256", SENSITIVITY_MANIFEST_SHA),
                             residual_paths())
    prior_files = verified_manifest(preflight, "EVIDENCE.sha256", S0504_SHA)
    needed = ("pilot.json", "reference.json", "benchmark.json", "inputs-manifest.json",
              *(f"fit-{delay}.json" for delay in DELAYS), *(f"inputs-{delay}.json.gz" for delay in DELAYS))
    prior = selected(preflight, prior_files, needed)
    pilot = archived_json(preflight, prior, "pilot.json")
    reference = archived_json(preflight, prior, "reference.json")
    benchmark = archived_json(preflight, prior, "benchmark.json")
    training = archived_json(preflight, prior, "inputs-manifest.json")
    native_hash = s04.file_digest(library)
    if (pilot["selected"] != DRAWS or pilot["native_sha256"] != native_hash or not pilot["simulation_pass"]
            or not reference["passed"] or not benchmark["acceptance"] or benchmark["draw_count"] != DRAWS
            or training["limits"] != {"first_ending_year": 2017, "last_ending_year": 2023}
            or training["s04_inner_input_sha256"] != verified_manifest(
                archive, "ARCHIVE.sha256", ARCHIVE_MANIFEST_SHA)["inner-2023/input.json.gz"]
            or prior["inputs-manifest.json"] != pilot["artifact_sha256"]["inputs-manifest.json"]):
        raise ValueError("S05.04 acceptance and fit lineage could not be verified")
    compiler = subprocess.check_output(["g++", "--version"], text=True).splitlines()[0]
    runtime = {"python": platform.python_version(), "architecture": platform.machine(),
               "libc": list(platform.libc_ver())}
    if compiler != pilot["compiler"] or runtime != pilot["runtime"]:
        raise ValueError("Native or Python runtime differs from the approved precision study")
    sources = {name: s04.file_digest(s04.ROOT / name) for name in (*SOURCES, *RUNNER_SOURCES,
        "scripts/s05_residual_distribution.py", "scripts/run_development_point_models.py",
        "scripts/run_development_baselines.py", "scripts/s05_component_benchmark.py",
    )}
    if any(sources[name] != pilot["sources"][name] for name in SOURCES):
        raise ValueError("Candidate and evaluator sources differ from the approved preflight")
    residual_freeze = archived_json(residual, residual_pins, "freeze.json")
    if residual_freeze["draws"] != DRAWS or residual_freeze["seed"] != MODEL_SEED:
        raise ValueError("Archived probability benchmark does not match its approved freeze")
    for mode, delay in MODES.items():
        if residual_freeze["cohorts"][mode] != s04_pins[f"{mode}/cohort.json"]:
            raise ValueError("The comparator is bound to a different cohort")
        if residual_freeze["banks"][str(delay)] != residual_pins[f"bank-{delay}.json.gz"]:
            raise ValueError("The comparator bank is bound to a different freeze")
        name = f"fit-{delay}.json"
        fit = archived_json(preflight, prior, name)
        if (prior[name] != pilot["artifact_sha256"][name]
                or training["files"][f"inputs-{delay}.json.gz"] != prior[f"inputs-{delay}.json.gz"]
                or not fit["frozen_for_later_review"] or fit["audit"]["frozen"]["count"] != 11187):
            raise ValueError("The frozen calibration parameters lost their approved training provenance")
        with (output / name).open("xb") as stream:
            stream.write(s04.verified_bytes(preflight / name, prior[name]))
    record = {
        "candidate": MODEL, "published_base": BASE, "profile": "provider-proxy",
        "release_eligible": False, "fit_closed_utc": "2023-07-01T00:00:00Z",
        "freeze_started_utc": started.isoformat(), "freeze_written_utc": datetime.now(timezone.utc).isoformat(),
        "years": YEARS, "modes": MODES, "point_models": POINT_MODELS, "probability_reference": MODELS[0],
        "settings": SETTINGS, "jobs": JOBS, "chunk": CHUNK, "audit_parts": AUDIT_PARTS,
        "seed": {"root": MODEL_SEED, "stream": "outer", "encoding": "s05_residual_distribution.seed_for",
                 "rng": pilot["generator"], "bootstrap": config["bootstrap"]},
        "draws": DRAWS, "native_sha256": native_hash, "compiler": compiler, "runtime": runtime,
        "sources": sources, "s04": s04_pins, "benchmark": residual_pins, "preflight": prior,
        "upstream_manifest_sha256": {"s04": ARCHIVE_MANIFEST_SHA, "benchmark": SENSITIVITY_MANIFEST_SHA,
                                     "preflight": S0504_SHA},
        "inputs_seconds": (datetime.now(timezone.utc)-started).total_seconds(),
    }
    s04.private_json(output / "freeze.json", record)
    digest = s04.file_digest(output / "freeze.json")
    with (output / "FREEZE.sha256").open("x") as stream:
        stream.write(digest + "\n")
    print(f"Frozen S05.05 input provenance and evaluation settings: {digest}", flush=True)


def load_freeze(output, library):
    digest = (output / "FREEZE.sha256").read_text().strip()
    freeze_record = json.loads(s04.verified_bytes(output / "freeze.json", digest))
    if (freeze_record["candidate"] != MODEL or freeze_record["published_base"] != BASE
            or freeze_record["draws"] != DRAWS or freeze_record["modes"] != MODES
            or freeze_record["settings"] != SETTINGS or freeze_record["jobs"] != JOBS
            or s04.file_digest(library) != freeze_record["native_sha256"]):
        raise ValueError("Outer evaluation differs from its approved freeze")
    selected(s04.ROOT, freeze_record["sources"], freeze_record["sources"])
    return freeze_record


def load_fit(output, freeze_record, mode):
    delay = approved_mode(mode)
    artifact = archived_json(output, freeze_record["preflight"], f"fit-{delay}.json")
    return Fit(**artifact["frozen_for_later_review"])


def pregame_inputs(archive, pins, mode):
    delay = approved_mode(mode)
    rows = []
    for year, count in YEARS.items():
        path = f"{mode}/{year}"
        manifest = archived_json(archive, pins, f"{path}/input.json.gz")
        if (manifest["year"], manifest["mode"], manifest["delay"]) != (year, "retrospective", delay):
            raise ValueError("Archived pregame input has incorrect season or mode")
        if ([p["year"] for p in manifest["prefix"]] != list(range(2017, year))
                or manifest["fit_cutoff_utc"] != s04.s03.policy.utc_text(s04.s03.training_cutoff(year))
                or any(not 2017 <= c["request_params"]["season"] <= year for c in manifest["source_captures"])):
            raise ValueError("S04 expanding prefix violates the pinned development chronology")
        source = archived_json(archive, pins, f"{path}/{CHAMPION}.json.gz")
        if s04.Recipe(**source["recipe"]).key != CHAMPION:
            raise ValueError("Archived S04 component recipe changed")
        joined = []
        for i, regime in enumerate(manifest["regimes"]):
            times = [event["available"] for event in regime["history"]]
            joined.extend((i, target, times) for target in regime["targets"])
        if len(joined) != len(source["rows"]) or len(joined) != count:
            raise ValueError("Archived S04 forecasts changed the frozen denominator")
        for (i, target, times), raw in zip(joined, source["rows"]):
            tip = s04.s03.policy.utc_time(target["scheduled_tip_utc"])
            cutoff = s04.s03.policy.utc_time(target["cutoff_utc"])
            if (target["season"] != year or target["game_id"] != raw["game_id"] or raw["regime"] != i
                    or target["venue"] != raw["venue"] or target["schedule_status"] != raw["schedule_status"]
                    or tip is None or cutoff != tip-timedelta(hours=1)):
                raise ValueError("Pregame cutoff, component or occurrence mismatch")
            if raw["forecast"] is not None:
                components = raw["components"]
                if (raw["history_end"] != bisect_right(times, cutoff.timestamp())
                        or [components[0]*v for v in components[1:]] != raw["forecast"]):
                    raise ValueError("S04 point identity or cutoff history failed")
            rows.append({**target, "components": raw.get("components"), "s04_scores": raw["forecast"],
                         "missing": raw.get("missing"), "history": min((h[0] for h in raw.get("history", [])), default=None)})
    if len({key(row) for row in rows}) != sum(YEARS.values()):
        raise ValueError("Unexpected duplicate archived occurrences")
    return rows


def outcomes(archive, pins, mode, config, targets):
    delay = approved_mode(mode)
    cohort_path = f"{mode}/cohort.json"
    cohort = archived_json(archive, pins, cohort_path)
    if Counter(row["season"] for row in cohort["rows"]) != YEARS:
        raise ValueError("Frozen cohort population changed")
    points = archived_json(archive, pins, f"{mode}/{CHAMPION}-evaluator-input.json")
    if (points["candidate"], points["mode"], points["reporting_delay_hours"], points["cohort_sha256"]) != (
            CHAMPION, "retrospective", delay, pins[cohort_path]):
        raise ValueError("S04 point forecasts are bound to a different cohort or timing mode")
    combined = d04.assemble_cohort(points, cohort, config)
    labels = {}
    for year in YEARS:
        content = archived_json(archive, pins, f"{mode}/{year}/labels.json.gz")
        for label in content["labels"]:
            if label["season"] != year or key(label) in labels:
                raise ValueError("Invalid outcome version occurrence")
            labels[key(label)] = label
    target_map = {key(row): row for row in targets}
    if set(target_map) != set(labels) or set(target_map) != {key(row) for row in combined["rows"]}:
        raise ValueError("Outer target, outcome and forecast populations disagree")
    archived_criteria = archived_json(archive, pins, f"{mode}/{CHAMPION}-d04.json")
    if json.loads(json.dumps(d04.evaluate(combined, config))) != archived_criteria:
        raise ValueError("Original S04 frozen evaluation did not reproduce")
    for row in combined["rows"]:
        label = labels[key(row)]
        target = target_map[key(row)]
        point = row["forecasts"].get(CHAMPION)
        if ((row["label"], row["tip_utc"], row["source"]) != (label["score"], label["scheduled_tip_utc"], label["source"])
                or any(target[f] != label[f] for f in ("scheduled_tip_utc", "cutoff_utc", "home_team_id", "away_team_id"))
                or (point["scores"] if point else None) != target["s04_scores"]):
            raise ValueError("S04 outcome/forecast provenance failed to reconcile")
    return combined, labels
