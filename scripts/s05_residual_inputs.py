"""Build frozen 2019–2023 S04 residual banks using matched timing modes."""

import argparse
from collections import Counter
from dataclasses import asdict
import json
from pathlib import Path
from time import perf_counter

from . import run_development_point_models as s04
from .s05_evidence import ARCHIVE_MANIFEST_SHA, CHAMPION, inner_forecasts
from .s05_pilot import SELECTION_SHA

DELAYS = (12, 24, 48)
OUTER_MODES = ("retrospective-12", "retrospective-24", "retrospective-48", "verified")


def checked_manifest(root):
    raw = s04.verified_bytes(root / "ARCHIVE.sha256", ARCHIVE_MANIFEST_SHA)
    return dict((name, digest) for digest, name in (row.split() for row in raw.decode().splitlines()))


def checked_json(root, path, files):
    if s04.file_digest(root / path) != files[path]:
        raise ValueError(f"Frozen S04 artifact changed: {path}")
    return s04.read_json(root / path)


def residual_rows(year, delay, season_games, labels, point_rows):
    if len(labels) != len(point_rows):
        raise ValueError("Mismatched bank inputs")
    freeze = s04.s03.training_cutoff(s04.INNER[-1] + 1)
    for label, row in zip(labels, point_rows):
        game_id = label["game_id"]
        if label["season"] != year or row["game_id"] != game_id:
            raise ValueError("Unmatched chronological forecast and outcome")
        if row["forecast"] is None:
            continue
        game = season_games[game_id]
        timing = game["outcome_timing"]["retrospective_eligible_at_utc"][str(delay)]
        time = s04.s03.policy.utc_time(timing)
        if time is None or not s04.s03.policy.utc_time(label["cutoff_utc"]) < time <= freeze:
            raise ValueError("Bank outcome outside its reconstructed availability window")
        if label["score"] != [game["home_points"], game["away_points"]] or label["source"] != game["source"]:
            raise ValueError("Bank outcome version differs from the pinned normalized capture")
        h, a = (y - p for y, p in zip(label["score"], row["forecast"]))
        yield {"season": year, "game_id": game_id, "venue": row["venue"], "error": [h, a],
               "cutoff_utc": label["cutoff_utc"], "outcome_eligible_utc": timing,
               "outcome_source": label["source"], "roles": [label["home_team_id"], label["away_team_id"]]}


def prepare(root, destination, cache):
    start = perf_counter()
    files = checked_manifest(root)
    reference_path = root / "s03-reference.json"
    reference = json.loads(s04.verified_bytes(reference_path, s04.REFERENCE_SHA))
    selection = json.loads(s04.verified_bytes(root / "selection.json", SELECTION_SHA))
    recipe = s04.Recipe(**selection["winner"])
    if recipe.key != CHAMPION:
        raise ValueError("Locked champion changed")
    library = root / "solver.so"
    if s04.file_digest(library) != files["solver.so"]:
        raise ValueError("S04 solver differs from the archived build")
    manifest = s04.source_manifest(library)
    if manifest != selection["manifest"]:
        raise ValueError("The locked point model executable environment changed")
    solver = s04.Solver(library)
    seasons = {s.year: s for s in s04.open_seasons(cache, reference, s04.INNER[-1])}
    for delay in DELAYS:
        views, bank, lineage = {}, [], {}
        for year in s04.INNER:
            frozen_labels, (archived,) = inner_forecasts(root, year, CHAMPION)
            if delay == 24:
                labels, point_rows = frozen_labels, archived["rows"]
                lineage[year] = selection["files"][str(year)]
            else:
                fold, labels, excluded = s04.prepare_fold(seasons, year, "retrospective", delay, views)
                if labels != frozen_labels:
                    raise ValueError("Sensitivity replay changed the pinned inner outcome population")
                prefix = s04.fit_prefix(solver, fold, recipe)
                point_rows = list(s04.replay(solver, fold, recipe, prefix))
                name = f"inner-{year}-{delay}.json.gz"
                s04.private_json(destination / name, {
                    "input": s04.manifest_for_fold(fold, seasons), "excluded": excluded,
                    "recipe": asdict(recipe), "fold_fit": prefix[3], "rows": point_rows,
                })
                lineage[year] = {"replay": {"path": name, "sha256": s04.file_digest(destination / name)},
                                 "labels": selection["files"][str(year)]["labels"]}
            season_games, _ = seasons[year].view("snapshot")
            bank.extend(residual_rows(year, delay, season_games, labels, point_rows))
            print(f"{delay}h: prepared inner {year}", flush=True)
        s04.private_json(destination / f"bank-{delay}.json.gz", {
            "model": CHAMPION, "mode": "retrospective", "delay": delay, "rows": bank, "lineage": lineage,
            "selection_sha256": SELECTION_SHA, "counts": dict(Counter(row["season"] for row in bank)),
        })
    print(f"Prepared banks in {perf_counter() - start:.2f} seconds", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cache", type=Path, default=s04.s03.normalizer.DEFAULT_CACHE)
    args = parser.parse_args()
    prepare(args.archive, s04.private_directory(args.output), args.cache)


if __name__ == "__main__":
    main()
