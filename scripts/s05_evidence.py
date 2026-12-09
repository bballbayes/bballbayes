"""S05 diagnostics that can run ahead of the complete modular posterior replay."""

import argparse
from bisect import bisect_right
from collections import Counter
from math import exp, fsum, log, sqrt
from pathlib import Path
from random import Random
from statistics import covariance, fmean, stdev, variance
import subprocess

from . import run_development_point_models as archive
from . import s05_pilot
from .evaluate_development import percentile
from .s05_probability import PoissonPair, ResidualBank


ARCHIVE_MANIFEST_SHA = "77da302ca1659f87a69e038344cf505c5cd4c60a0290bbac4d080022d98e9109"
CHAMPION = "A-hinf-r0.8-l4"
CONTRAST = "A-hinf-r0.8-l1"


def inner_forecasts(path, year, *recipes):
    folder, evidence, _ = s05_pilot.verified_inner(path, year)
    labels_path = folder / "labels.json.gz"
    if archive.file_digest(labels_path) != evidence["labels"]:
        raise ValueError("Inner outcome file does not match its frozen digest")
    labels = archive.read_json(labels_path)["labels"]
    if any(row["season"] != year for row in labels):
        raise ValueError("Unexpected outcome season")
    result = []
    for recipe in recipes:
        file = folder / f"{recipe}.json.gz"
        if archive.file_digest(file) != evidence["forecasts"][recipe]:
            raise ValueError("Inner forecasts do not match their frozen digest")
        content = archive.read_json(file)
        if [row["game_id"] for row in content["rows"]] != [row["game_id"] for row in labels]:
            raise ValueError("Inner forecasts differ from the pinned cohort")
        result.append(content)
    return labels, result


def bias_decomposition(history, league, side):
    p0, r0 = league
    total = side == 2
    r0 *= 2 if total else 1
    pace_residuals, rate_residuals, score_bias = [], [], []
    pace_main, rate_main, ridge = [], [], []
    for label, primary, weak in history:
        obs_p = label["possessions"]
        predicted_p, home, away = weak["components"]
        rate = (home, away, home + away)[side]
        actual = (label["score"][0], label["score"][1], sum(label["score"]))[side]
        actual_rate = actual / obs_p
        ep, er = obs_p - predicted_p, actual_rate - rate
        pace_residuals.append(ep)
        rate_residuals.append(er)
        pace_main.append(-rate * ep)
        rate_main.append(-predicted_p * er)
        predicted = (*primary["forecast"], sum(primary["forecast"]))[side]
        ridge.append(predicted - predicted_p * rate)
        score_bias.append(predicted - actual)

    pace_anchor = r0 * (p0 - fmean(row[0]["possessions"] for row in history))
    rate_anchor = p0 * (r0 - fmean(
        (sum(row[0]["score"]) if total else row[0]["score"][side]) / row[0]["possessions"]
        for row in history
    ))
    cov = covariance(pace_residuals, rate_residuals) * (len(history) - 1) / len(history)
    parts = {
        "league_pace_anchor_drift": pace_anchor, "league_rate_anchor_drift": rate_anchor,
        "pace_after_anchor": fmean(pace_main) - pace_anchor,
        "efficiency_after_anchor": fmean(rate_main) - rate_anchor,
        "negative_centered_covariance": -cov,
        "negative_mean_residual_product": -fmean(pace_residuals) * fmean(rate_residuals),
        "ridge_4_minus_1": fmean(ridge),
    }
    return {**parts, "bias": fmean(score_bias), "unexplained_closure": fmean(score_bias) - fsum(parts.values())}


def residual_evidence(path):
    bank = []
    for year in (2019, 2020, 2021, 2022):
        labels, (data,) = inner_forecasts(path, year, CHAMPION)
        for label, row in zip(labels, data["rows"]):
            if row["forecast"] is not None:
                bank.append((*[y-p for y, p in zip(label["score"], row["forecast"])], row["venue"]))
    reference = ResidualBank.center(bank)
    labels, (primary, weak) = inner_forecasts(path, 2023, CHAMPION, CONTRAST)
    history = [(label, row, other) for label, row, other in zip(labels, primary["rows"], weak["rows"])
               if label["possessions"] and row["forecast"] is not None and other["forecast"] is not None]
    panel = list(zip(labels, primary["rows"]))[:: max(1, len(labels) // 24)]
    diagnostics = {name: [] for name in ("paired", "independent")}
    for i, (label, row) in enumerate(panel):
        if row["forecast"] is None:
            continue
        forecast = reference.for_game(row["forecast"], row["venue"])
        for name in diagnostics:
            summary = forecast.summarize(Random(572371 + i), 2048, independent=name == "independent")
            actual = label["score"]
            margin_draws = sorted(home - away for home, away in summary["score_draws"])
            total_draws = sorted(home + away for home, away in summary["score_draws"])
            diagnostics[name].append({
                "s04_point_scores": summary["scores"],
                "reference_distribution_mean": summary["reference_distribution_mean"],
                "home_win_probability": summary["home_win_probability"],
                "paired_score_shift": sum(summary["reference_distribution_mean"]) - sum(summary["scores"]),
                "predictive_score_covariance": covariance(*zip(*summary["score_draws"])),
                "margin_in_95": percentile(margin_draws, 0.025) <= actual[0] - actual[1]
                <= percentile(margin_draws, 0.975),
                "total_in_95": percentile(total_draws, 0.025) <= sum(actual)
                <= percentile(total_draws, 0.975),
            })
    return {
        "reference_bank_entries": len(bank),
        "panel_sizes": {k: len(v) for k, v in diagnostics.items()},
        "reference_panel": diagnostics,
        "decomposition_n": len(history),
        "decomposition": {name: bias_decomposition(history, weak["league"], side)
                          for side, name in enumerate(("home", "away", "total"))},
    }


def replay_counts(path):
    checksum = archive.verified_bytes(path / "ARCHIVE.sha256", ARCHIVE_MANIFEST_SHA)
    digests = {line.split()[1]: line.split()[0] for line in checksum.decode("ascii").splitlines()}
    mode_counts = {}
    for mode in ("retrospective-12", "retrospective-24", "retrospective-48"):
        for year in (2024, 2025):
            name = f"{mode}/{year}/input.json.gz"
            file = path / name
            if archive.file_digest(file) != digests[name]:
                raise ValueError("Outer cutoff schedule no longer matches the S04 manifest")
            data = archive.read_json(file)
            if data["year"] != year or data["mode"] != "retrospective":
                raise ValueError("Unexpected schedule metadata")
            counts = Counter()
            for regime in data["regimes"]:
                times = [event["available"] for event in regime["history"]]
                states = {bisect_right(times, archive.s03.policy.utc_time(row["cutoff_utc"]).timestamp())
                          for row in regime["targets"] if row["venue"] is not None}
                counts.update(n for n in states if n)
            mode_counts[f"{mode}/{year}"] = counts
    return mode_counts


def cost_projection(counts, probes):
    def modeled(games, early, late):
        fraction = (games - 320) / (5000 - 320)
        return max(0.0, early + fraction * (late - early))

    totals = {}
    early, late = probes
    for mode, frequencies in counts.items():
        cpu = fsum(repeats * modeled(games, early["cpu_seconds"], late["cpu_seconds"])
                   for games, repeats in frequencies.items())
        wall = fsum(repeats * modeled(games, early["seconds"], late["seconds"])
                    for games, repeats in frequencies.items())
        totals[mode] = {"distinct_updated_histories": sum(frequencies.values()),
                        "game_rows_over_updates": sum(g * r for g, r in frequencies.items()),
                        "conditional_cpu_hours_one_prefix_draw": cpu / 3600,
                        "conditional_wall_hours_one_prefix_draw": wall / 3600}
    return totals


def hypothetical_draws(seed, n, scenario):
    rng = Random(seed)
    side_h, side_a, scale = scenario
    samples = []
    for _ in range(n):
        z, g, h, a = (rng.gauss(0, 1) for _ in range(4))
        u = 0.065 * z
        volume = 70 * exp(u - 0.065**2 / 2)
        common = exp(-0.2 * u + scale * 0.04 * g)
        rates = [volume * q * common * exp(scale * 0.07 * side)
                 for q, side in ((side_h, h), (side_a, a))]
        law = PoissonPair(*rates)
        wins, means = law.summarize()
        samples.append((wins, means, law.draw(rng)))
    return samples


def precision_evidence(max_draws):
    cases = {"balanced": (1.05, 1.05, 1), "favorite": (1.22, 0.87, 1),
             "wide": (1.10, 0.95, 1.55)}
    packet = {}
    for name, scenario in cases.items():
        streams = [hypothetical_draws(seed, max_draws, scenario) for seed in (738827, 951193)]
        settings = []

        def stats(stream, n):
            win, scores, draws = zip(*stream[:n])
            win_h = [entry[0] for entry in win]
            means = [list(s) for s in zip(*scores)]
            by_component = [*map(list, zip(*draws)),
                            [h - a for h, a in draws], [h + a for h, a in draws]]
            endpoints = [percentile(sorted(component), q)
                         for component in by_component for q in (0.025, 0.10, 0.90, 0.975)]
            return {
                "win_mcse": stdev(win_h) / sqrt(n),
                "win_probability": fmean(win_h),
                "score_mean_mcse": max(stdev(v) / sqrt(n) for v in means),
                "score_pair": [fmean(component) for component in means],
                "draw_dispersion": [variance(component) for component in by_component],
                "interval_endpoints": endpoints,
            }

        for n in (2048, 4096, 8192, 16384):
            if 2 * n > max_draws:
                break
            first, second = [stats(stream, n) for stream in streams]
            doubled = [stats(stream, 2 * n) for stream in streams]
            max_delta = max(abs(a - b) for shorter, longer in zip((first, second), doubled)
                            for a, b in zip(shorter["interval_endpoints"], longer["interval_endpoints"]))
            settings.append({
                "draws": n, "stream_summary": [first, second],
                "max_endpoint_change_under_doubling": max_delta,
                "win_probability_stream_gap": abs(first["win_probability"] - second["win_probability"]),
                "meets_targets": (max_delta <= 1 and max(r["win_mcse"] for r in (first, second)) <= .002
                                  and max(r["score_mean_mcse"] for r in (first, second)) <= .10),
            })
        packet[name] = settings
    return packet


def rank_evidence(root, directory, julia):
    output = {}
    for n in (320, 5000):
        panel = s05_pilot.empirical_panel(root, n)
        table = directory / f"rank-input-{n}.tsv"
        table.touch(mode=0o600, exist_ok=False)
        with table.open("w") as stream:
            for h, a, log_p, _, _, venue in panel.games:
                print(h + 1, a + 1, venue, log_p - log(panel.p0) + .065**2 / 2,
                      sep="\t", file=stream)
        try:
            for mode in ("fixed", "drift"):
                result = subprocess.run([str(julia), "--startup-file=no", "--threads=1",
                                         str(archive.ROOT / "tools/s05_numeric.jl"), "diagnose",
                                         str(panel.teams), str(table), mode], check=True,
                                        capture_output=True, text=True,
                                        env={"OPENBLAS_NUM_THREADS": "4", "PATH": "/usr/bin:/bin"})
                output[f"{n}/{mode}"] = result.stdout
        finally:
            table.unlink()
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("precision", "rank", "residual", "cost"))
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--julia", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--early-probe", type=Path)
    parser.add_argument("--late-probe", type=Path)
    parser.add_argument("--max-draws", type=int, default=16384)
    args = parser.parse_args()
    directory = archive.private_directory(args.output.parent)
    if args.kind != "precision" and not args.archive:
        parser.error("This diagnostic requires the pinned private S04 archive")
    if args.kind == "precision":
        evidence = precision_evidence(args.max_draws)
    elif args.kind == "rank":
        evidence = rank_evidence(args.archive, directory, args.julia)
    elif args.kind == "residual":
        evidence = residual_evidence(args.archive)
    else:
        evidence = cost_projection(replay_counts(args.archive),
                                   [archive.read_json(path) for path in (args.early_probe, args.late_probe)])
    archive.private_json(directory / args.output.name, evidence)


if __name__ == "__main__":
    main()
