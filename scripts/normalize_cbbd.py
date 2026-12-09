"""Normalize development seasons from the private CBBD SQLite cache."""

import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack, closing
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from functools import cached_property
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import stat
import sys
from tempfile import TemporaryDirectory

if __package__:
    from . import cbbd_normalization as policy
    from .cbbd_cache import CacheError, CbbdCache, RECORD_KEYS, canonical_json, record_key, require_private
    from .check_cbbd_coverage import API_ORIGIN, RESULT_CAP, DiagnosticError, decode_rows, fetch_season
else:
    import cbbd_normalization as policy
    from cbbd_cache import CacheError, CbbdCache, RECORD_KEYS, canonical_json, record_key, require_private
    from check_cbbd_coverage import API_ORIGIN, RESULT_CAP, DiagnosticError, decode_rows, fetch_season

ENDPOINTS = ("/games", "/games/teams")
DATASETS = ("games.jsonl", "team_games.jsonl", "issues.jsonl")
DEFAULT_CACHE = Path("~/.local/share/bballbayes/cbbd")
DEFAULT_OUTPUT = Path("~/.local/share/bballbayes/normalized")


class NormalizationError(Exception):
    """A normalization failure with a safe, user-facing message."""


class UncachedWindow(NormalizationError):
    """A required request window has no saved response."""


@dataclass(frozen=True)
class Capture:
    id: int
    endpoint: str
    params_json: str
    received: str
    digest: str
    count: int

    @cached_property
    def time(self):
        return policy.utc_time(self.received)

    def as_json(self):
        return {
            "capture_id": self.id,
            "source": API_ORIGIN,
            "method": "GET",
            "endpoint": self.endpoint,
            "request_params": json.loads(self.params_json),
            "ingested_at_utc": policy.utc_text(self.time),
            "payload_sha256": self.digest,
            "row_count": self.count,
            "capped": self.count >= RESULT_CAP,
        }


@dataclass
class Version:
    row: dict
    digest: str
    observations: list = field(default_factory=list)

    def available_by(self):
        return min(capture.time for capture, _ in self.observations if capture.count < RESULT_CAP)

    def authoritative(self):
        return any(capture.count < RESULT_CAP for capture, _ in self.observations)

    def latest(self):
        return max(capture.time for capture, _ in self.observations if capture.count < RESULT_CAP)

    def as_json(self, cutoff=None):
        return {
            "record_sha256": self.digest,
            "observations": [
                {"capture_id": capture.id, "row_index": index}
                for capture, index in self.observations
                if cutoff is None or capture.time <= cutoff
            ],
        }


@dataclass(frozen=True)
class Options:
    start: int
    end: int
    mode: str = "snapshot"
    as_of: datetime | None = None
    delay: int = 24

    def validate(self):
        if not policy.FIRST_SEASON <= self.start <= self.end <= policy.LAST_SEASON:
            raise NormalizationError("Use an inclusive ending-year range within 2017–2025.")
        if self.mode not in ("snapshot", "verified", "retrospective"):
            raise NormalizationError("Unknown normalization mode.")
        if (self.mode == "snapshot") != (self.as_of is None):
            raise NormalizationError("Verified and retrospective modes each require an explicit UTC cutoff.")
        if self.as_of is not None and self.as_of.utcoffset() is None:
            raise NormalizationError("The cutoff must include a time zone.")
        if self.delay not in policy.DELAYS:
            raise NormalizationError("The reporting delay must be 12, 24, or 48 hours.")

    def permits(self, timing):
        return timing.permitted(self.mode, self.as_of, self.delay)


class CachedWindows:
    """Use the coverage diagnostic's exact window and split policy on metadata."""

    def __init__(self, captures):
        self.by_request = {}
        self.leaves = set()
        for capture in sorted(captures, key=lambda item: (item.time, item.id)):
            self.by_request[capture.endpoint, capture.params_json] = capture

    def get(self, endpoint, **params):
        capture = self.by_request.get((endpoint, canonical_json(params)))
        if capture is None:
            raise UncachedWindow(f"Missing cached {endpoint} window for season {params['season']}.")
        if capture.count < RESULT_CAP:
            self.leaves.add(capture.id)
        return [None] * capture.count


def load_season(connection, season, options, issue):
    captures = [
        Capture(*record) for record in connection.execute(
            """
            SELECT id, endpoint, params_json, retrieved_at_utc, payload_sha256, row_count
            FROM captures
            WHERE source = ? AND method = 'GET' AND endpoint IN (?, ?)
              AND json_extract(params_json, '$.season') = ?
            ORDER BY id
            """,
            (API_ORIGIN, *ENDPOINTS, season),
        )
    ]
    if any(capture.time is None or capture.count < 0 for capture in captures):
        raise NormalizationError(f"Invalid cache capture metadata for season {season}.")
    if options.mode == "verified":
        captures = [capture for capture in captures if capture.time <= options.as_of]
    snapshot = [capture for capture in captures if options.as_of is None or capture.time <= options.as_of]
    windows = CachedWindows(snapshot)
    complete = {}
    for endpoint in ENDPOINTS:
        try:
            fetch_season(windows, endpoint, season)
        except UncachedWindow:
            if options.mode == "snapshot":
                raise
            complete[endpoint] = False
        else:
            complete[endpoint] = True

    groups = {endpoint: defaultdict(dict) for endpoint in ENDPOINTS}
    present = {endpoint: set() for endpoint in ENDPOINTS}
    counts = Counter()
    for capture in captures:
        rows = read_observations(connection, capture)
        endpoint = capture.endpoint
        for index, (row, key, digest) in enumerate(rows):
            counts[endpoint] += 1
            if key is None or row.get("season") != season:
                issue("invalid_record_key" if key is None else "record_season_mismatch",
                      endpoint, None, [{"record_sha256": digest, "observations": [
                          {"capture_id": capture.id, "row_index": index}
                      ]}])
                continue
            if capture.id in windows.leaves:
                present[endpoint].add(key)
            versions = groups[endpoint][key]
            if digest not in versions:
                versions[digest] = Version(row, digest)
            versions[digest].observations.append((capture, index))

    return groups, present, counts, complete, captures


def read_observations(connection, capture):
    result = connection.execute("SELECT body FROM payloads WHERE sha256 = ?", (capture.digest,)).fetchone()
    if result is None or sha256(result[0]).hexdigest() != capture.digest:
        raise NormalizationError(f"Payload SHA-256 verification failed for capture {capture.id}.")
    rows = decode_rows(capture.endpoint, result[0])
    stored = connection.execute(
        """
        SELECT row_index, record_key_json, record_sha256 FROM record_observations
        WHERE capture_id = ? ORDER BY row_index
        """, (capture.id,),
    ).fetchall()
    if len(rows) != capture.count or len(stored) != capture.count:
        raise NormalizationError(f"Record count verification failed for capture {capture.id}.")
    fields = RECORD_KEYS[capture.endpoint]
    for index, (row, (stored_index, key, digest)) in enumerate(zip(rows, stored)):
        if (stored_index != index or key != record_key(row, fields)
                or digest != sha256(canonical_json(row).encode("ascii")).hexdigest()):
            raise NormalizationError(f"Record SHA-256 or key verification failed for capture {capture.id}.")
        yield row, tuple(row[name] for name in fields) if key is not None else None, digest


def select_version(versions, options):
    candidates = [version for version in versions if version.authoritative()]
    if not candidates:
        return None, "capped_only_record"
    if options.as_of is None:
        available = candidates
        observed_at = lambda version: version.latest()
    else:
        available = [version for version in candidates if version.available_by() <= options.as_of]
        observed_at = lambda version: max(
            capture.time for capture, _ in version.observations
            if capture.count < RESULT_CAP and capture.time <= options.as_of
        )

    if not available:
        # A first postdated capture is reconstructed evidence; a later changed capture isn't.
        first_observed_at = min(version.available_by() for version in candidates)
        available = [version for version in candidates if version.available_by() == first_observed_at]
        if len(available) == 1:
            first, = available
            if options.mode == "retrospective":
                return first, None
        return None, "conflicting_source_versions" if len(available) > 1 else "version_after_cutoff"

    newest = max(observed_at(version) for version in available)
    latest = [version for version in available if observed_at(version) == newest]
    if len(latest) != 1:
        return None, "conflicting_source_versions"
    return latest[0], None


def selected_records(groups, present, complete, options, issue):
    for key, by_digest in sorted(groups.items()):
        versions = list(by_digest.values())
        version, reason = select_version(versions, options)
        if reason is None and complete and key not in present:
            reason = "absent_from_complete_schedule" if len(key) == 1 else "absent_from_complete_box_window"
        if reason:
            issue(reason, key, [item.as_json() for item in versions])
        yield key, version if reason is None else None, reason, versions


def lineage(versions, options, selected=None):
    if options.as_of is None:
        return [version.as_json() for version in versions]
    return [
        version.as_json(options.as_of if version.available_by() <= options.as_of else version.available_by())
        for version in versions if version.authoritative() and (
            version is selected or version.available_by() <= options.as_of
        )
    ]


def record_source(version, options):
    limit = None
    if options.as_of is not None:
        limit = max(options.as_of, version.available_by())
    return version.as_json(limit)


def postgame_box_observed_by(version, tip, options):
    limit = max(options.as_of, version.available_by()) if options.as_of is not None else None
    return min((
        capture.time for capture, _ in version.observations
        if capture.count < RESULT_CAP and (tip is None or capture.time >= tip)
        and (limit is None or capture.time <= limit)
    ), default=None)


def make_game(season, game_id, schedule, versions, reason, box_records, options, issue):
    game = {
        "provider": API_ORIGIN,
        "season": season,
        "game_id": game_id,
        "policy_version": policy.POLICY_VERSION,
        "source": record_source(schedule, options) if schedule else None,
        "source_versions": lineage(versions, options, schedule) if schedule else lineage(versions, options),
        "matchup_membership": "unknown_membership",
        "forecast_scope_eligible": False,
        "scored_target_scope_eligible": False,
        "training_scope": "withheld_unknown_membership",
        "status": None,
        "home_team_id": None,
        "away_team_id": None,
        "home_membership": "unknown",
        "away_membership": "unknown",
        "competition_phase_reported": None,
        "countability": "unverified",
        "scheduled_tip_utc": None,
        "schedule_record_available_by_utc": None,
        "forecast_input_cutoff_utc": None,
        "publication_deadline_utc": None,
        "home_points": None,
        "away_points": None,
        "final_result_valid": False,
        "quality_flags": [],
        "overtime_periods": None,
        "game_minutes": None,
        "possessions_estimated": None,
        "possessions_per_40": None,
        "possession_box_sources": [],
        "outcome_timing": policy.Timing().as_json(),
        "shared_possession_timing": None,
        "duration_timing": None,
    }
    if schedule is None:
        game["quality_flags"] = [reason, "unknown_membership"]
        return game, [], set()

    row = schedule.row
    status, teams, tip, phase, exhibition, scores, final, timing, flags = policy.game_facts(
        row, schedule.available_by()
    )
    flags.extend(("unknown_membership", "countability_unverified") if not exhibition
                 else ("unknown_membership",))
    allowed = final and options.permits(timing)
    if final and not allowed:
        flags.append("final_result_after_cutoff_or_unverified")
    team_rows = []
    own_estimates = []
    usable_boxes = []
    box_observations = []
    matched = set()

    for side, (team, opponent) in enumerate((teams, teams[::-1])):
        key = game_id, team
        box, box_reason, box_versions = box_records.get(key, (None, None, []))
        if any(value is None for value in teams) or team == opponent:
            box = None
        elif box is not None and (not policy.valid_id(box.row.get("opponentId"))
                                  or box.row["opponentId"] != opponent):
            issue("opponent_id_mismatch", key, lineage(box_versions, options, box))
            box = None
            box_reason = "opponent_id_mismatch"
        if box is None:
            usable_boxes.append(None)
            box_observations.append(None)
            if final:
                location = "home" if side == 0 else "away"
                flags.append(f"{location}_box_{box_reason or 'missing'}")
            continue

        matched.add(key)
        observed = postgame_box_observed_by(box, tip, options)
        box_observations.append(observed)
        team_timing = timing.with_inputs(observed)
        team_allowed = allowed and options.permits(team_timing) and observed is not None
        team_row, estimate = make_team(season, game_id, team, opponent, side, box, box_versions,
                                       team_allowed, scores[side], team_timing, options)
        if observed is None:
            team_row["quality_flags"].append("box_observed_before_recorded_start")
        team_rows.append(team_row)
        own_estimates.append(estimate)
        usable_boxes.append(box.row if team_allowed else None)

    overtime, minutes = None, None
    paired_timing = timing.with_inputs(*box_observations)
    if allowed:
        overtime, minutes, duration_flags = policy.period_duration(row, scores, usable_boxes)
        flags.extend(duration_flags)

    shared = None
    shared_exact = None
    possession_sources = []
    if len(own_estimates) == 2 and None not in own_estimates and options.permits(paired_timing):
        shared_exact = Decimal(sum(own_estimates)) / 200
        shared = float(shared_exact)
        possession_sources = [team_row["source"] for team_row in team_rows]
        if abs(own_estimates[0] - own_estimates[1]) >= 100 * policy.POSSESSION_DIFFERENCE_THRESHOLD:
            flags.append("team_possession_estimates_disagree")
    reported = [Decimal(str(team_row["possessions_reported"])) for team_row in team_rows
                if team_row["reported_possessions_status"] == "valid"]
    if len(reported) == 2 and abs(reported[0] - reported[1]) >= policy.POSSESSION_DIFFERENCE_THRESHOLD:
        flags.append("team_reported_possessions_disagree")
    if allowed and shared is None:
        flags.append("shared_possessions_unavailable")

    for team_row in team_rows:
        reported = team_row["possessions_reported"]
        residual = None
        if shared_exact is not None and team_row["reported_possessions_status"] == "valid":
            difference = shared_exact - Decimal(str(reported))
            residual = float(difference)
            if abs(difference) >= policy.POSSESSION_DIFFERENCE_THRESHOLD:
                team_row["quality_flags"].append("reported_possessions_disagree_with_estimate")
        points = scores[team_row.pop("side")] if allowed else None
        team_row.update({
            "final_points": points,
            "possessions_estimated": shared,
            "estimate_minus_reported": residual,
            "possessions_per_40": shared * 40 / minutes if shared is not None and minutes else None,
            "points_per_40": points * 40 / minutes if points is not None and minutes else None,
        })

    game.update({
        "status": status if status != "final" or allowed or not options.as_of else None,
        "home_team_id": teams[0], "away_team_id": teams[1],
        "competition_phase_reported": phase,
        "countability": "exhibition_or_scrimmage" if exhibition else "unverified",
        "scheduled_tip_utc": policy.utc_text(tip),
        "schedule_record_available_by_utc": policy.utc_text(schedule.available_by()),
        "forecast_input_cutoff_utc": policy.utc_text(tip - timedelta(hours=1)) if tip else None,
        "publication_deadline_utc": policy.utc_text(tip - timedelta(minutes=30)) if tip else None,
        "home_points": scores[0] if allowed else None, "away_points": scores[1] if allowed else None,
        "final_result_valid": allowed,
        "quality_flags": sorted(flags),
        "overtime_periods": overtime, "game_minutes": minutes,
        "possessions_estimated": shared,
        "possessions_per_40": shared * 40 / minutes if shared is not None and minutes else None,
        "possession_box_sources": possession_sources,
        "outcome_timing": timing.as_json(),
        "shared_possession_timing": paired_timing.as_json() if shared is not None else None,
        "duration_timing": paired_timing.as_json() if minutes is not None else None,
    })
    return game, team_rows, matched


def make_team(season, game_id, team, opponent, side, box, versions, allowed, score, timing, options):
    flags = set()
    if allowed:
        stats = box.row.get("teamStats")
        inputs, estimate, flags = policy.field_quality(stats)
        reported_points = policy.nested(stats, "points", "total")
        if reported_points is not None and (
            not policy.integer_count(reported_points) or reported_points != score
        ):
            flags.add("box_points_disagree_with_final_score")
            estimate = None
        reported, reported_status = policy.reported_possessions(stats)
        if reported_status != "valid":
            flags.add(f"reported_possessions_{reported_status}")
    else:
        inputs = dict.fromkeys(policy.INPUT_PATHS)
        estimate, reported, reported_status = None, None, "withheld"
        flags.add("postgame_box_withheld")
    team_row = {
        "provider": API_ORIGIN,
        "season": season,
        "game_id": game_id,
        "team_id": team,
        "opponent_id": opponent,
        "side": side,
        "is_home": side == 0,
        "policy_version": policy.POLICY_VERSION,
        "membership": "unknown",
        "opponent_membership": "unknown",
        "quality_flags": sorted(flags),
        "source": record_source(box, options),
        "source_versions": lineage(versions, options, box),
        "possession_inputs": inputs,
        "possessions_estimated_own": estimate / 100 if estimate is not None else None,
        "possessions_reported": reported,
        "reported_possessions_status": reported_status,
        "own_box_timing": timing.as_json() if allowed else None,
    }
    return team_row, estimate


def write_record(stream, record):
    stream.write(json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n")


def emit_season(connection, season, options, streams):
    issue_counts = Counter()

    def issue(reason, endpoint, key, versions):
        issue_counts[reason] += 1
        write_record(streams["issues.jsonl"], {
            "provider": API_ORIGIN,
            "season": season,
            "endpoint": endpoint,
            "key": key,
            "reason": reason,
            "source_versions": versions,
            "policy_version": policy.POLICY_VERSION,
        })

    groups, present, input_counts, complete, captures = load_season(connection, season, options, issue)
    schedules, team_boxes = ENDPOINTS

    def records(endpoint):
        return selected_records(
            groups[endpoint], present[endpoint], complete[endpoint], options,
            lambda reason, key, versions: issue(reason, endpoint, key, versions),
        )

    boxes = {key: (version, reason, versions) for key, version, reason, versions in records(team_boxes)}
    accounted_boxes = set()
    counts = Counter()
    statuses = Counter()
    game_flags = Counter()
    team_flags = Counter()
    memberships = Counter()

    def report_box_issue(reason, key, versions):
        accounted_boxes.add(key)
        issue(reason, team_boxes, key, versions)

    for (game_id,), schedule, reason, versions in records(schedules):
        game, team_rows, matched = make_game(
            season, game_id, schedule, versions, reason, boxes, options, report_box_issue,
        )
        write_record(streams["games.jsonl"], game)
        accounted_boxes.update(matched)
        statuses[game["status"] or "withheld_or_unknown"] += 1
        memberships[game["matchup_membership"]] += 1
        game_flags.update(game["quality_flags"])
        counts["games"] += 1
        counts["valid_final_results"] += game["final_result_valid"]
        counts["shared_possession_estimates"] += game["possessions_estimated"] is not None
        counts["overtime_games"] += (game["overtime_periods"] or 0) > 0
        counts["verified_durations"] += game["game_minutes"] is not None
        counts["verified_division_i_games"] += game["forecast_scope_eligible"]
        counts["team_games"] += len(team_rows)
        for team in team_rows:
            counts["own_possession_estimates"] += team["possessions_estimated_own"] is not None
            counts["valid_reported_possessions"] += team["reported_possessions_status"] == "valid"
            write_record(streams["team_games.jsonl"], team)
            team_flags.update(team["quality_flags"])

    for key, (version, _, versions) in boxes.items():
        if version is not None and key not in accounted_boxes:
            issue("unmatched_team_box", team_boxes, key, lineage(versions, options, version))

    summary = {
        "season": season,
        **{name: counts[name] for name in (
            "games", "valid_final_results", "team_games", "own_possession_estimates",
            "shared_possession_estimates", "valid_reported_possessions", "overtime_games",
            "verified_durations", "verified_division_i_games",
        )},
        "source_observations": {endpoint: input_counts[endpoint] for endpoint in ENDPOINTS},
        "complete_windows_at_cutoff": complete,
        "statuses": dict(statuses),
        "matchup_membership": dict(memberships),
        "game_flags": dict(game_flags),
        "team_flags": dict(team_flags),
        "issues": dict(issue_counts),
    }
    return summary, [capture.as_json() for capture in captures]


def outside_worktree(path):
    project = Path(__file__).resolve().parents[1]
    markers = (parent / ".git" for parent in (path, *path.parents))
    return not path.is_relative_to(project) and not any(
        marker.is_file() or (marker / "HEAD").is_file() for marker in markers
    )


def prepare_output(directory, cache_dir):
    directory = directory.expanduser().resolve()
    cache_dir = cache_dir.expanduser().resolve()
    if not outside_worktree(directory):
        raise NormalizationError("Choose an output directory outside Git worktrees.")
    if directory.is_relative_to(cache_dir) or cache_dir.is_relative_to(directory):
        raise NormalizationError("Keep the normalized output and raw cache in separate directories.")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    require_private(directory, stat.S_IFDIR)
    return directory


def digest_file(path):
    with path.open("rb") as stream:
        digest = sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
        return digest.hexdigest()


def private_file(path):
    return open(
        path, "x", encoding="utf-8", newline="\n",
        opener=lambda filename, flags: os.open(filename, flags, 0o600),
    )


def publish_bundle(staging, destination, manifest, options):
    manifest["policy_version"] = policy.POLICY_VERSION
    manifest["options"] = {
        "start_season": options.start,
        "end_season": options.end,
        "mode": options.mode,
        "as_of_utc": policy.utc_text(options.as_of),
        "reporting_delay_hours": options.delay,
    }
    manifest["files_sha256"] = {name: digest_file(staging / name) for name in DATASETS}
    encoded = canonical_json(manifest).encode("ascii") + b"\n"
    bundle_id = sha256(encoded).hexdigest()
    with private_file(staging / "manifest.json") as stream:
        stream.write(encoded.decode("ascii"))
    bundle = destination / bundle_id
    try:
        staging.rename(bundle)
        return bundle, False
    except OSError:
        if not bundle.exists():
            raise
    require_private(bundle, stat.S_IFDIR)
    for name in (*DATASETS, "manifest.json"):
        require_private(bundle / name, stat.S_IFREG)
    if ((bundle / "manifest.json").read_bytes() != encoded
            or any(digest_file(bundle / name) != digest for name, digest in manifest["files_sha256"].items())):
        raise NormalizationError("An existing normalized bundle failed integrity verification.")
    return bundle, True


def normalize(cache_dir, output_dir, options, progress=None):
    options.validate()
    destination = prepare_output(output_dir, cache_dir)
    manifest = {"seasons": [], "source_captures": []}
    with closing(CbbdCache(cache_dir, offline=True)) as cache, TemporaryDirectory(
        prefix=".normalizing-", dir=destination
    ) as temp:
        cache.connection.execute("BEGIN")
        staging = Path(temp) / "bundle"
        staging.mkdir(mode=0o700)
        with ExitStack() as stack:
            streams = {name: stack.enter_context(private_file(staging / name)) for name in DATASETS}
            for season in range(options.start, options.end + 1):
                summary, captures = emit_season(cache.connection, season, options, streams)
                manifest["seasons"].append(summary)
                manifest["source_captures"].extend(captures)
                if progress is not None:
                    progress(summary)
        bundle, reused = publish_bundle(staging, destination, manifest, options)
    return bundle, reused, manifest["seasons"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--start-season", type=int, default=policy.FIRST_SEASON)
    parser.add_argument("--end-season", type=int, default=policy.LAST_SEASON)
    parser.add_argument("--mode", choices=("snapshot", "verified", "retrospective"), default="snapshot")
    parser.add_argument("--as-of", help="Prediction input cutoff with a UTC offset, required outside snapshot mode")
    parser.add_argument("--reporting-delay", type=int, choices=policy.DELAYS, default=24)
    args = parser.parse_args()
    as_of = policy.utc_time(args.as_of)
    if args.as_of is not None and as_of is None:
        parser.error("--as-of requires a valid timestamp with a UTC offset.")
    options = Options(args.start_season, args.end_season, args.mode, as_of, args.reporting_delay)

    def progress(summary):
        print(
            f"{summary['season']}: {summary['games']:,} games, {summary['team_games']:,} team-games, "
            f"{summary['shared_possession_estimates']:,} shared estimates, "
            f"{sum(summary['issues'].values()):,} audit issues",
            file=sys.stderr, flush=True,
        )

    try:
        bundle, reused, summaries = normalize(args.cache_dir, args.output_dir, options, progress)
    except (NormalizationError, CacheError, DiagnosticError) as error:
        print(str(error), file=sys.stderr)
        return 1
    except (OSError, sqlite3.Error, ValueError, OverflowError):
        print("Could not read the private cache or publish the normalized bundle.", file=sys.stderr)
        return 1
    print(json.dumps({"bundle": str(bundle), "reused": reused, "seasons": summaries}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
