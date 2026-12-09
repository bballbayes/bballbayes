"""Independently audit the frozen reference metrics and export reliability plots."""

import argparse
import gzip
from math import fsum, isclose, log
from pathlib import Path
from random import Random

from scripts import evaluate_development as d04
from scripts import run_development_point_models as s04
from scripts.s05_residual_distribution import MODELS, decode_pairs, packed_for_scores, seed_for, NativeBank
from scripts.s05_residual_inputs import OUTER_MODES, checked_manifest
from scripts.s05_residual_replay import input_bank, outer_rows


def audit_mode(source, root, mode, files, library, freeze, config):
    point, raw = outer_rows(source, mode, files)
    directory = root / mode
    report = s04.read_json(directory / "report.json")
    records = s04.read_json(directory / "occurrences.json.gz")
    rows = point["rows"]
    if len(records) != len(rows) or [(r["season"], r["game_id"]) for r in rows] != [
            (r["season"], r["game_id"]) for r in records]:
        raise ValueError("Packed output lost the pinned target population")
    if mode == "verified":
        if any(record["models"] for record in records):
            raise ValueError("Unverified inputs were promoted to strict")
        return {"eligible": len(rows), "audited_issued_draws": 0}

    bank = input_bank(root, point["reporting_delay_hours"])
    native = NativeBank(library, bank)
    count = freeze["draws"]
    records_checked = 0
    maximum_probability_error = 0.0
    maximum_crps_error = 0.0
    for part in (0, 59, 119, (len(rows)-1)//64):
        start = part*64
        end = min(start+64, len(rows))
        offset = next(i for i in range(start, end) if records[i]["models"])
        position = sum(bool(records[i]["models"]) for i in range(start, offset))
        row, details = rows[offset], raw[offset]
        points = details["forecast"]
        chunk = gzip.decompress((directory / f"{mode}-{part:03}.u16.gz").read_bytes())
        if len(chunk) != 4*count*len(MODELS)*sum(bool(r["models"]) for r in records[start:end]):
            raise ValueError("Packed draw chunk length contradicts archived counts")
        for index, model in enumerate(MODELS):
            step = 4*count*(position*len(MODELS)+index)
            packed = chunk[step:step+4*count]
            before = records[offset]["models"][model]
            group, _ = native.setup(points, details["venue"])
            seed = seed_for(mode, row["season"], row["game_id"], model, "outer")
            if packed != packed_for_scores(native.draw(points, group, bool(index), seed, count)):
                raise ValueError("Issued packed forecast cannot be exactly replayed")
            pure = bank.for_game(points, details["venue"]).summarize(Random(5167), 1, bool(index))
            probability = before["home_win_probability"]
            maximum_probability_error = max(maximum_probability_error,
                                            abs(probability-pure["home_win_probability"]))
            if not all(isclose(a, b, rel_tol=0, abs_tol=1e-8) for a, b in
                       zip(before["reference_distribution_mean"], pure["reference_distribution_mean"])):
                raise ValueError("Native and independent Python predictive means disagree")
            check = {"label": row["label"], "forecasts": {model: {
                "home_win_probability": probability, "score_draws": decode_pairs(packed)}}}
            frozen = d04.probability_row(check, model, config["probabilistic"]["interval_coverage_tolerance"])
            actual = before["private_metrics"]
            for key in ("p", "win", "brier", "log_loss"):
                if frozen[key] != actual[key]:
                    raise ValueError("Packed scorer changed a frozen probability statistic")
            for key in d04.COMPONENTS:
                implied, stored = frozen["components"][key], actual["components"][key]
                if implied["hits"] != stored["hits"]:
                    raise ValueError("Packed scorer changed a frozen interval hit")
                maximum_crps_error = max(maximum_crps_error, abs(implied["crps"]-stored["crps"]))
            records_checked += 1
    if maximum_probability_error > 1e-10 or maximum_crps_error > 1e-11:
        raise ValueError("Known-answer numeric tolerance exceeded")
    for model in MODELS:
        probabilities, outcomes = zip(*[(result["models"][model]["home_win_probability"],
                                        row["label"][0] > row["label"][1])
                                       for row, result in zip(rows, records) if model in result["models"]])
        count_scored = len(probabilities)
        logged = report["probability"][model]
        actual_brier = fsum((p-y)**2 for p, y in zip(probabilities, outcomes))/count_scored
        actual_log = -fsum(log(p if y else 1-p) for p, y in zip(probabilities, outcomes))/count_scored
        if count_scored != logged["scored"] or any(not isclose(value, logged[name], abs_tol=1e-15)
                                                   for name, value in (("brier", actual_brier),
                                                                       ("log_loss", actual_log))):
            raise ValueError("Independent aggregate probability score audit failed")
    svg = d04.reliability_svg({"probability": {"status": "evaluated", "common": {
        role: report["common"][model] for role, model in zip(("candidate", "reference"), MODELS)}}})
    svg = svg.replace(">candidate<", ">Paired residual<").replace(">reference<", ">Independent diagnostic<")
    svg = svg.replace("candidate bin", "Paired residual bin").replace("reference bin", "Independent diagnostic bin")
    d04.write_private(directory / "reliability.svg", svg)
    return {"eligible": len(rows), "audited_issued_draws": records_checked*count,
            "maximum_python_win_probability_error": maximum_probability_error,
            "maximum_frozen_crps_error": maximum_crps_error}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--library", type=Path, required=True)
    args = parser.parse_args()
    freeze = s04.read_json(args.output / "freeze.json")
    config = s04.read_json(d04.CONFIG)
    files = checked_manifest(args.archive)
    result = {mode: audit_mode(args.archive, args.output, mode, files, args.library, freeze, config)
              for mode in OUTER_MODES}
    s04.private_json(args.output / "audit.json", result)
    print(result)


if __name__ == "__main__":
    main()
