"""Build a pinned component preflight package without opening outer-season records."""

from collections import Counter
from datetime import timedelta

from . import run_development_point_models as s04
from .s05_component import Unavailable, features, residual
from .s05_evidence import CHAMPION, inner_forecasts
from .s05_pilot import inner_input
from .s05_residual_inputs import DELAYS, checked_json

SENSITIVITY_MANIFEST_SHA = "8da2a7f89db6480d112455f91540f7a6740aaa92e58cd226944f929a860920ce"


def source_for(archive, sensitivity, files, year, delay):
    if year not in s04.INNER or delay not in DELAYS:
        raise ValueError("Component input only accepts 2019–2023 and the pinned delay modes")
    labels, (point,) = inner_forecasts(archive, year, CHAMPION)
    if delay == 24:
        manifest = inner_input(archive, year)
    else:
        artifact = checked_json(sensitivity, f"inner-{year}-{delay}.json.gz", files)
        if s04.Recipe(**artifact["recipe"]).key != CHAMPION:
            raise ValueError("Unexpected sensitivity point recipe")
        point, manifest = artifact, artifact["input"]
    if (manifest["year"], manifest["mode"], manifest["delay"]) != (year, "retrospective", delay):
        raise ValueError("Unexpected archive forecast mode, delay or season")
    targets = [target for regime in manifest["regimes"] for target in regime["targets"]]
    if not len(targets) == len(labels) == len(point["rows"]):
        raise ValueError("Unmatched component forecast, occurrence and label populations")
    keys = ("game_id", "season", "scheduled_tip_utc", "cutoff_utc", "home_team_id", "away_team_id")
    for target, label, row in zip(targets, labels, point["rows"]):
        if (tuple(label[k] for k in keys) != tuple(target[k] for k in keys)
                or label["game_id"] != row["game_id"] or row["venue"] != target["venue"]
                or row["schedule_status"] != target["schedule_status"]):
            raise ValueError("Archive occurrence, forecast or schedule lineage mismatch")
        if row["forecast"] is not None:
            if "components" not in row or [row["components"][0]*q for q in row["components"][1:]] != list(row["forecast"]):
                raise ValueError("Stored S04 component/point identity failed")
        yield target, label, row


def outcome_at_close(target, game, available, close):
    if game is None:
        return "no_selected_outcome_version"
    if any(game[k] != target[k] for k in ("home_team_id", "away_team_id", "scheduled_tip_utc")):
        return "outcome_occurrence_mismatch"
    if not game["final_result_valid"]:
        return "invalid_final"
    if game["possessions_estimated"] is None:
        return "score_only_at_block_close"
    if available is None or not s04.s03.policy.utc_time(target["scheduled_tip_utc"]).timestamp() < available < close.timestamp():
        return "paired_outcome_not_eligible_at_close"
    return None


def build_inputs(archive, sensitivity, cache, output):
    raw = s04.verified_bytes(sensitivity / "ARCHIVE.sha256", SENSITIVITY_MANIFEST_SHA)
    files = {name.removeprefix("./"): digest for digest, name in (line.split() for line in raw.decode().splitlines())}
    early = inner_input(archive, 2023)
    seasons = {s.year: s for s in s04.open_seasons(cache, early, last=2023)}
    views = {}
    for delay in DELAYS:
        training = {block: [] for block in ("covariance", "preflight", "frozen")}
        lineage = {block: [] for block in training}
        audit = {block: Counter() for block in training}
        targets, labels = [], []
        input_captures = {}
        for year in s04.INNER:
            # The 2022 coefficient row deliberately uses different block closes for the two fits.
            closing = (("covariance", 2022),) if year <= 2021 else (
                (("preflight", 2023), ("frozen", 2024)) if year == 2022 else (("frozen", 2024),))
            blocks = []
            for block, following in closing:
                close = s04.s03.training_cutoff(following)
                key = year, following
                if key not in views:
                    views[key] = seasons[year].view("retrospective", close - timedelta(microseconds=1))
                games, roster = views[key]
                # Reuse S04's joint history timing, including the score and paired-box availability.
                # The corresponding game ID comes from the normalized record, not a source key.
                available = {}
                for event, game_id in s04.s03.history_events(games, roster, "retrospective", delay):
                    timing = games[game_id]["outcome_timing"]["retrospective_eligible_at_utc"][str(delay)]
                    score_time = s04.s03.policy.utc_time(timing)
                    if score_time is not None:
                        available[game_id] = max(event, score_time).timestamp()
                blocks.append((block, close, games, available))
            input_captures[year] = seasons[year].source_captures
            for target, label, point in source_for(archive, sensitivity, files, year, delay):
                game_id = target["game_id"]
                if year == 2023:
                    targets.append({**target, "components": point.get("components"),
                                    "s04_scores": point["forecast"], "missing": point.get("missing"),
                                    "cold": any(h[0] == 0 for h in point.get("history", []))})
                    labels.append(label)
                for block, close, games, available in blocks:
                    game = games.get(game_id)
                    reason = point.get("missing") if point["forecast"] is None else outcome_at_close(
                        target, game, available.get(game_id), close)
                    if point["forecast"] is None and not reason:
                        reason = "unavailable_s04_forecast"
                    row = {"year": year, "game_id": game_id, "tip": target["scheduled_tip_utc"],
                           "cutoff": target["cutoff_utc"], "schedule": target["schedule"],
                           "block_close": s04.s03.policy.utc_text(close), "status": reason or "complete"}
                    if reason is None:
                        row.update({"outcome": game["source"], "boxes": game["possession_box_sources"],
                                    "availability": available[game_id]})
                        try:
                            response = residual(point["components"], game["possessions_estimated"],
                                                [game["home_points"], game["away_points"]])
                            training[block].append([features(point["components"]), response])
                        except Unavailable as exc:
                            row["status"] = str(exc)
                    audit[block][row["status"]] += 1
                    lineage[block].append(row)
        # Keep all outcome labels physically separate from the prediction entry point.
        s04.private_json(output / f"labels-{delay}.json.gz", labels)
        s04.private_json(output / f"inputs-{delay}.json.gz", {
            "profile": "provider-proxy", "release_eligible": False, "mode": f"retrospective-{delay}", "delay": delay,
            "target_ending_year": 2023, "source_captures": input_captures, "targets": targets,
            "training": training, "lineage": lineage, "audit": audit,
        })
        print(f"{delay}h: {len(targets)} preflight targets; complete blocks "
              f"{[len(rows) for rows in training.values()]}", flush=True)
    paths = [output / f"{kind}-{delay}.json.gz" for kind in ("inputs", "labels") for delay in DELAYS]
    s04.private_json(output / "inputs-manifest.json", {
        "files": {p.name: s04.file_digest(p) for p in paths},
        "sensitivity_manifest": SENSITIVITY_MANIFEST_SHA,
        "s04_inner_input_sha256": s04.file_digest(archive / "inner-2023" / "input.json.gz"),
        "limits": {"first_ending_year": 2017, "last_ending_year": 2023},
    })
