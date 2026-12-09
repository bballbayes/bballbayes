"""Build cutoff-bound game-history features from a pinned normalization bundle."""

import argparse
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import stat
import sys

if __package__:
    from . import cbbd_normalization as policy
    from .cbbd_cache import CacheError, require_private
    from .normalize_cbbd import NormalizationError, outside_worktree, prepare_output, private_file
else:
    import cbbd_normalization as policy
    from cbbd_cache import CacheError, require_private
    from normalize_cbbd import NormalizationError, outside_worktree, prepare_output, private_file


PROFILES = ("synthetic", "provider-proxy")
MODES = ("retrospective", "verified")


@dataclass(frozen=True)
class Occurrence:
    season: int
    game_id: int
    home_team_id: int
    away_team_id: int
    tip: datetime

    def __post_init__(self):
        if type(self.season) is not int or not policy.FIRST_SEASON <= self.season <= policy.LAST_SEASON:
            raise ValueError("Select a development ending year in 2017–2025.")
        if not all(policy.valid_id(value) for value in (self.game_id, self.home_team_id, self.away_team_id)):
            raise ValueError("Game and participant IDs must be positive integers.")
        if self.home_team_id == self.away_team_id:
            raise ValueError("The target requires two distinct participants.")
        start = datetime(self.season - 1, 7, 1, tzinfo=timezone.utc)
        end = datetime(self.season, 7, 1, tzinfo=timezone.utc)
        if self.tip is None or self.tip.utcoffset() is None or not start <= self.tip < end:
            raise ValueError("The target tip must have a timezone and fall in its development season.")

    @property
    def cutoff(self):
        return self.tip - timedelta(hours=1)

    def as_json(self):
        return {
            "season": self.season, "game_id": self.game_id, "home_team_id": self.home_team_id,
            "away_team_id": self.away_team_id, "scheduled_tip_utc": policy.utc_text(self.tip),
            "cutoff_utc": policy.utc_text(self.cutoff),
        }

    def matches(self, game):
        return (
            game["home_team_id"] == self.home_team_id and game["away_team_id"] == self.away_team_id
            and policy.utc_time(game["scheduled_tip_utc"]) == self.tip
        )


def read_bundle(bundle, season, mode, cutoff=None, delay=None):
    if type(season) is not int or not policy.FIRST_SEASON <= season <= policy.LAST_SEASON:
        raise ValueError("Select a development ending year in 2017–2025.")
    bundle = bundle.expanduser().resolve()
    if not outside_worktree(bundle):
        raise ValueError("Read normalized bundles outside Git worktrees.")
    require_private(bundle, stat.S_IFDIR)
    manifest_path = bundle / "manifest.json"
    require_private(manifest_path, stat.S_IFREG)
    encoded = manifest_path.read_bytes()
    bundle_id = sha256(encoded).hexdigest()
    if bundle.name != bundle_id:
        raise ValueError("The normalized manifest does not match its bundle ID.")
    manifest = json.loads(encoded)
    options = manifest["options"]
    start, end = options["start_season"], options["end_season"]
    if not policy.FIRST_SEASON <= start <= season <= end <= policy.LAST_SEASON:
        raise ValueError("The normalized bundle must cover the target within 2017–2025.")
    if manifest["policy_version"] != policy.POLICY_VERSION or options["mode"] != mode:
        raise ValueError("The normalized bundle has an incompatible policy version or mode.")
    if policy.utc_time(options["as_of_utc"]) != cutoff or (
        delay is not None and options["reporting_delay_hours"] != delay
    ):
        raise ValueError("The normalized bundle does not match the requested cutoff and delay.")

    games_path = bundle / "games.jsonl"
    require_private(games_path, stat.S_IFREG)
    games = {}
    digest = sha256()
    with games_path.open("rb") as stream:
        for line in stream:
            digest.update(line)
            row = json.loads(line)
            key = row["season"], row["game_id"]
            if (type(key[0]) is not int or not start <= key[0] <= end
                    or not policy.valid_id(key[1]) or key in games):
                raise ValueError("Unexpected season or invalid or duplicate game key in bundle.")
            games[key] = row
    if digest.hexdigest() != manifest["files_sha256"]["games.jsonl"]:
        raise ValueError("The games file failed normalized-bundle integrity verification.")
    return bundle_id, games


def eligible_timing(timing, mode, cutoff, delay):
    if not timing:
        return False
    value = (
        timing["verified_available_by_utc"] if mode == "verified"
        else timing["retrospective_eligible_at_utc"][str(delay)]
    )
    available = policy.utc_time(value)
    return available is not None and available <= cutoff


def target_evidence(target, game, mode):
    if game is None or game["source"] is None:
        return "target_schedule_unavailable"
    if not target.matches(game):
        return "target_schedule_changed"
    if game["countability"] == "exhibition_or_scrimmage" or game["status"] in (
        "canceled", "cancelled", "postponed", "suspended",
    ):
        return "target_schedule_ineligible"
    observed = policy.utc_time(game["schedule_record_available_by_utc"])
    if observed is not None and observed <= target.cutoff:
        return "captured_by_cutoff"
    return "reconstructed_schedule" if mode == "retrospective" else "target_schedule_unavailable"


def history_exclusion(game, target, mode, delay):
    if (game["season"], game["game_id"]) == (target.season, target.game_id):
        return "target_occurrence"
    if game["season"] > target.season:
        return "later_season"
    if not {target.home_team_id, target.away_team_id}.intersection(
        (game["home_team_id"], game["away_team_id"])
    ):
        return "outside_target_team_history"
    tip = policy.utc_time(game["scheduled_tip_utc"])
    if tip is None:
        return "unknown_prior_tip"
    if tip >= target.cutoff:
        return "at_or_after_cutoff"
    if game["countability"] == "exhibition_or_scrimmage":
        return "exhibition_or_scrimmage"
    if not game["final_result_valid"] or not eligible_timing(
        game["outcome_timing"], mode, target.cutoff, delay
    ):
        return "outcome_ineligible_at_cutoff"
    return None


def history_observation(game, team_id, possessions):
    home = game["home_team_id"] == team_id
    return {
        "season": game["season"], "game_id": game["game_id"], "tip_utc": game["scheduled_tip_utc"],
        "opponent_team_id": game["away_team_id"] if home else game["home_team_id"],
        "points_for": game["home_points"] if home else game["away_points"],
        "points_against": game["away_points"] if home else game["home_points"],
        "possessions": possessions,
    }


def build_features(bundle, target, profile, mode, delay):
    if profile not in PROFILES or mode not in MODES or delay not in policy.DELAYS:
        raise ValueError("Select an authorized development profile, cutoff mode and reporting delay.")
    bundle_id, games = read_bundle(bundle, target.season, mode, target.cutoff, delay)
    target_game = games.get((target.season, target.game_id))
    evidence = target_evidence(target, target_game, mode)
    ready = evidence in ("captured_by_cutoff", "reconstructed_schedule")
    excluded = Counter()
    lineage = []
    history = {side: {"same_season": [], "prior_seasons": []} for side in ("home", "away")}
    for game in games.values():
        reason = history_exclusion(game, target, mode, delay) if ready else "target_withheld"
        if reason:
            excluded[reason] += 1
            continue
        use_possessions = eligible_timing(game["shared_possession_timing"], mode, target.cutoff, delay)
        possessions = game["possessions_estimated"] if use_possessions else None
        lineage.append({
            "season": game["season"], "game_id": game["game_id"],
            "outcome_source": game["source"], "outcome_timing": game["outcome_timing"],
            "possession_sources": game["possession_box_sources"] if use_possessions else [],
            "possession_timing": game["shared_possession_timing"] if use_possessions else None,
            "division": "unknown", "countability": game["countability"],
            "quality_flags": game["quality_flags"],
        })
        partition = "same_season" if game["season"] == target.season else "prior_seasons"
        for side, team_id in (("home", target.home_team_id), ("away", target.away_team_id)):
            if team_id in (game["home_team_id"], game["away_team_id"]):
                history[side][partition].append(history_observation(game, team_id, possessions))

    for partitions in history.values():
        for observations in partitions.values():
            observations.sort(key=lambda item: (item["tip_utc"], item["season"], item["game_id"]))
    return {
        "schema": "development-features-v1", "profile": profile, "release_eligible": False,
        "mode": mode, "reporting_delay_hours": delay if mode == "retrospective" else None,
        "normalized_bundle_sha256": bundle_id, "target": target.as_json(),
        "target_schedule_status": evidence,
        "history": history,
        "audit": {"input_games": len(games), "eligible_history_games": len(lineage),
                  "excluded_games": dict(sorted(excluded.items())),
                  "target_schedule_source": target_game["source"] if ready else None,
                  "history_lineage": lineage},
    }


def read_outcome_label(bundle, target, profile):
    """Read a played label for the exact occurrence through a separate snapshot input."""
    if profile not in PROFILES:
        raise ValueError("Select an authorized development profile.")
    bundle_id, games = read_bundle(bundle, target.season, "snapshot")
    game = games.get((target.season, target.game_id))
    if (game is None or not target.matches(game) or not game["final_result_valid"]
            or game["countability"] == "exhibition_or_scrimmage"):
        return None
    return {"schema": "development-label-v1", "profile": profile, "release_eligible": False,
            "normalized_bundle_sha256": bundle_id, "target": target.as_json(),
            "home_points": game["home_points"], "away_points": game["away_points"],
            "outcome_source": game["source"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--profile", required=True, choices=PROFILES)
    parser.add_argument("--mode", required=True, choices=MODES)
    parser.add_argument("--reporting-delay", type=int, choices=policy.DELAYS, default=24)
    parser.add_argument("--season", required=True, type=int)
    parser.add_argument("--game-id", required=True, type=int)
    parser.add_argument("--home-team", required=True, type=int)
    parser.add_argument("--away-team", required=True, type=int)
    parser.add_argument("--tip", required=True, help="Requested fixture tip with a UTC offset")
    args = parser.parse_args()
    try:
        target = Occurrence(args.season, args.game_id, args.home_team, args.away_team,
                            policy.utc_time(args.tip))
        snapshot = build_features(args.bundle, target, args.profile, args.mode, args.reporting_delay)
        output = args.output.expanduser()
        directory = prepare_output(output.parent, args.bundle)
        with private_file(directory / output.name) as stream:
            stream.write(json.dumps(snapshot, sort_keys=True, indent=2, allow_nan=False) + "\n")
    except (OSError, KeyError, TypeError, ValueError, CacheError, NormalizationError) as error:
        parser.exit(1, f"Could not build development features: {error}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
