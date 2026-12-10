"""Audit CBBD schedule and team box-score coverage across basketball seasons."""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from http.client import HTTPException, HTTPSConnection
import json
import math
import os
from pathlib import Path
import sqlite3
import sys
from urllib.parse import urlencode

if __package__:
    from .cbbd_cache import CacheError, CbbdCache
    from .cbbd_normalization import LAST_SEASON as DEVELOPMENT_LAST_SEASON, utc_time
else:
    from cbbd_cache import CacheError, CbbdCache
    from cbbd_normalization import LAST_SEASON as DEVELOPMENT_LAST_SEASON, utc_time


FIRST_SEASON = 2017
LAST_SEASON = DEVELOPMENT_LAST_SEASON
API_HOST = "api.collegebasketballdata.com"
API_ORIGIN = f"https://{API_HOST}"
MAX_CALLS = 250
RESULT_CAP = 3000
MILLISECOND = timedelta(milliseconds=1)
PREVIOUS_YEAR_BOUNDARY_MONTHS = (7, 9, 11)
ENDING_YEAR_BOUNDARY_MONTHS = (1, 3, 5, 7)
MATCHUP_TYPES = (
    "division_i_vs_division_i", "division_i_vs_non_division_i",
    "non_division_i_vs_non_division_i", "unknown_membership",
)
UNMATCHED_REASONS = (
    "invalid_key", "game_absent_from_schedule", "game_not_final",
    "unresolved_schedule_participants", "team_absent_from_final_matchup",
)
POSSESSION_INPUTS = (
    "teamStats.fieldGoals.attempted", "teamStats.freeThrows.attempted",
    "teamStats.rebounds.offensive", "teamStats.turnovers.total",
)
SAMPLE_LIMIT = 10
FINAL_SCORE_FIELDS = ("homePoints", "awayPoints")
CORE_STATS = (
    "points.total", "possessions", "fieldGoals.made", "fieldGoals.attempted",
    "threePointFieldGoals.made", "threePointFieldGoals.attempted",
    "freeThrows.made", "freeThrows.attempted",
    "rebounds.offensive", "rebounds.defensive", "turnovers.total",
)
OTHER_STATS = (
    "fieldGoals.pct", "twoPointFieldGoals.made", "twoPointFieldGoals.attempted",
    "twoPointFieldGoals.pct", "threePointFieldGoals.pct", "freeThrows.pct",
    "rebounds.total", "turnovers.teamTotal", "fouls.total", "fouls.technical",
    "fouls.flagrant", "points.fastBreak", "points.offTurnovers", "points.inPaint",
    "points.byPeriod", "points.largestLead", "fourFactors.freeThrowRate",
    "fourFactors.offensiveReboundPct", "fourFactors.turnoverRatio",
    "fourFactors.effectiveFieldGoalPct", "assists", "blocks", "steals",
    "rating", "trueShooting", "gameScore",
)
CORE_BOX_FIELDS = tuple(f"teamStats.{field}" for field in CORE_STATS)
BOX_FIELDS = ("gameMinutes", "pace") + tuple(
    f"{side}.{field}"
    for side in ("teamStats", "opponentStats")
    for field in CORE_STATS + OTHER_STATS
)


class DiagnosticError(Exception):
    """A failure whose message is safe to display."""


class MissingApiKey(DiagnosticError):
    """A cache miss requires a bearer token for retrieval."""


class CbbdClient:
    def __init__(self, api_key, cache=None, *, offline=False, refresh=False):
        self._api_key = api_key
        self.cache = cache
        self.offline = offline
        self.refresh = refresh
        self.attempts = Counter()
        self.successful_responses = 0
        self.quota_remaining = None
        self.cache_hits = 0
        self.captures = []

    def usage(self):
        return {
            "attempted_requests": self.attempts.total(),
            "attempts_by_endpoint": dict(self.attempts),
            "successful_metered_http_responses": self.successful_responses,
            "last_reported_account_quota_remaining": self.quota_remaining,
            "request_limit": MAX_CALLS,
        }

    def get(self, endpoint, **params):
        if self.cache is not None and not self.refresh:
            cached = self.cache.lookup(API_ORIGIN, endpoint, params)
            if cached is not None:
                capture_id, body = cached
                rows = decode_rows(endpoint, body)
                self.cache_hits += 1
                self.captures.append((capture_id, endpoint, len(rows)))
                return rows
        if self.offline:
            raise DiagnosticError(f"No cached response for {endpoint} with {urlencode(params)}.")
        if self.attempts.total() >= MAX_CALLS:
            raise DiagnosticError(f"Request limit reached before completing {endpoint}.")
        if not self._api_key or any(not 33 <= ord(char) <= 126 for char in self._api_key):
            raise MissingApiKey("Set CBBD_API_KEY to a valid bearer token to retrieve missing data.")

        self.attempts[endpoint] += 1
        try:
            # A single HTTPS request with no redirects, retries or response logging.
            with closing(HTTPSConnection(API_HOST, timeout=30)) as connection:
                connection.request(
                    "GET",
                    f"{endpoint}?{urlencode(params)}",
                    headers={
                        "Authorization": f"Bearer {self._api_key}",
                        "Accept": "application/json",
                    },
                )
                response = connection.getresponse()
                remaining = response.getheader("X-CallLimit-Remaining", "")
                if remaining.isascii() and remaining.isdecimal() and len(remaining) <= 12:
                    self.quota_remaining = int(remaining)
                if response.status != 200:
                    raise DiagnosticError(f"{endpoint} returned HTTP {response.status}.")
                self.successful_responses += 1
                body = response.read()
                retrieved_at = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        except (OSError, HTTPException, ValueError):
            raise DiagnosticError(f"{endpoint} request or JSON decoding failed.") from None

        rows = decode_rows(endpoint, body)
        if self.cache is not None:
            capture_id = self.cache.store(API_ORIGIN, endpoint, params, retrieved_at, body, rows)
            self.captures.append((capture_id, endpoint, len(rows)))
        return rows


def decode_rows(endpoint, body):
    try:
        rows = json.loads(body)
    except (ValueError, RecursionError):
        raise DiagnosticError(f"{endpoint} request or JSON decoding failed.") from None
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise DiagnosticError(f"{endpoint} did not return a JSON array of objects.")
    return rows


def window_boundaries(season):
    return tuple(
        datetime(year, month, 1, tzinfo=timezone.utc)
        for year, months in (
            (season - 1, PREVIOUS_YEAR_BOUNDARY_MONTHS),
            (season, ENDING_YEAR_BOUNDARY_MONTHS),
        )
        for month in months
    )


def fetch_window(client, endpoint, season, start, end):
    # CBBD's upper bound is inclusive. Disjoint windows use millisecond precision.
    rows = client.get(
        endpoint,
        season=season,
        startDateRange=start.isoformat(timespec="milliseconds"),
        endDateRange=(end - MILLISECOND).isoformat(timespec="milliseconds"),
    )
    if len(rows) < RESULT_CAP:
        return rows

    midpoint = start + ((end - start) // MILLISECOND // 2) * MILLISECOND
    if midpoint == start:
        raise DiagnosticError(f"{endpoint} reached its result cap in a 1 ms window.")
    return fetch_window(client, endpoint, season, start, midpoint) + fetch_window(
        client, endpoint, season, midpoint, end
    )


def fetch_season(client, endpoint, season):
    boundaries = window_boundaries(season)
    return [
        row
        for start, end in zip(boundaries, boundaries[1:])
        for row in fetch_window(client, endpoint, season, start, end)
    ]


def valid_id(value):
    return type(value) is int and value > 0


def group_rows(rows, *id_fields):
    groups = defaultdict(list)
    for row in rows:
        key = tuple(row.get(field) for field in id_fields)
        if all(valid_id(value) for value in key):
            groups[key].append(row)
    return groups


def record_counts(rows, groups):
    valid_rows = sum(map(len, groups.values()))
    return {
        "rows": len(rows),
        "unique_keys": len(groups),
        "duplicate_rows": valid_rows - len(groups),
        "invalid_key_rows": len(rows) - valid_rows,
    }


def numeric(value):
    return type(value) is int or (type(value) is float and math.isfinite(value))


def has_stat(row, field):
    value = row
    for part in field.split("."):
        value = value.get(part) if isinstance(value, dict) else None
    if field.endswith(".byPeriod"):
        return isinstance(value, list) and bool(value) and all(map(numeric, value))
    return numeric(value)


def missing_fields(groups, fields):
    return {
        key: {field for field in fields if any(not has_stat(row, field) for row in rows)}
        for key, rows in groups.items()
    }


def field_counts(missing_by_key, fields):
    counts = Counter(field for missing in missing_by_key.values() for field in missing)
    return {field: counts[field] for field in fields}


def coverage(covered, total):
    return {
        "covered": covered,
        "total": total,
        "percent": round(100 * covered / total, 2) if total else None,
    }


def load_reference(path, seasons):
    """Read a locally reviewed membership and optional final-schedule crosswalk."""
    try:
        reference = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        raise DiagnosticError("Could not read the reference JSON.") from None

    for season in seasons:
        entry = reference.get(str(season)) if isinstance(reference, dict) else None
        if not isinstance(entry, dict):
            raise DiagnosticError(f"Reference requires a membership entry for season {season}.")
        source = entry.get("membership_source")
        if not isinstance(source, str) or not source.strip():
            raise DiagnosticError(f"Reference requires a membership source for season {season}.")
        for field in ("division_i_team_ids", "non_division_i_team_ids"):
            ids = entry.get(field, [])
            if (not isinstance(ids, list) or not all(map(valid_id, ids))
                    or len(set(ids)) != len(ids)):
                raise DiagnosticError(f"Invalid {field} for season {season}.")
        division_i = set(entry.get("division_i_team_ids", []))
        non_division_i = set(entry.get("non_division_i_team_ids", []))
        if not division_i or division_i & non_division_i:
            raise DiagnosticError(f"Empty or conflicting Division I membership for season {season}.")

        schedule = entry.get("final_schedule")
        if schedule is None:
            continue
        source = schedule.get("source") if isinstance(schedule, dict) else None
        games = schedule.get("games") if isinstance(schedule, dict) else None
        if not isinstance(source, str) or not source.strip() or not isinstance(games, list):
            raise DiagnosticError(f"Invalid final schedule reference for season {season}.")
        reference_ids = set()
        cbbd_ids = set()
        for game in games:
            ref_id = game.get("reference_game_id") if isinstance(game, dict) else None
            if (not isinstance(ref_id, str) or not ref_id.strip() or ref_id in reference_ids
                    or "cbbd_game_id" not in game):
                raise DiagnosticError(f"Invalid or duplicate schedule reference game for {season}.")
            cbbd_id = game["cbbd_game_id"]
            if cbbd_id is not None:
                if not valid_id(cbbd_id) or cbbd_id in cbbd_ids:
                    raise DiagnosticError(f"Invalid or duplicate schedule CBBD game ID for {season}.")
                cbbd_ids.add(cbbd_id)
            if game.get("matchup", "unknown_membership") not in MATCHUP_TYPES:
                raise DiagnosticError(f"Invalid independent matchup class for season {season}.")
            if "participants" in game or "date" in game:
                validate_reference_contest(game, season)
            reference_ids.add(ref_id)
    return reference


def valid_points(value):
    return type(value) is int and value >= 0


def validate_reference_contest(game, season):
    try:
        day = date.fromisoformat(game.get("date"))
        if day.isoformat() != game["date"] or not date(season - 1, 7, 1) <= day < date(
            season, 7, 1
        ):
            raise ValueError
    except (TypeError, ValueError):
        raise DiagnosticError(f"Invalid independent contest date for season {season}.") from None
    participants = game.get("participants")
    if (not isinstance(participants, list) or len(participants) != 2
            or any(not isinstance(pair, list) or len(pair) != 2
                   or (pair[0] is not None and not valid_id(pair[0]))
                   or not valid_points(pair[1]) for pair in participants)
            or participants[0][1] == participants[1][1]
            or (participants[0][0] is not None and participants[0][0] == participants[1][0])):
        raise DiagnosticError(f"Invalid independent contest participants for season {season}.")


def participant_scores(pairs):
    if pairs is None or any(not valid_id(team) or not valid_points(points) for team, points in pairs):
        return None
    if pairs[0][0] == pairs[1][0] or pairs[0][1] == pairs[1][1]:
        return None
    return tuple(sorted(map(tuple, pairs)))


def provider_participant_scores(row):
    return participant_scores([
        (row.get("homeTeamId"), row.get("homePoints")),
        (row.get("awayTeamId"), row.get("awayPoints")),
    ])


def score_comparison(game, rows):
    expected = participant_scores(game.get("participants"))
    if expected is None or not rows:
        return "unverifiable"
    observed = {provider_participant_scores(row) for row in rows}
    if len(observed) != 1 or None in observed:
        return "unverifiable"
    return "agrees" if expected in observed else "conflicts"


def propose_game_matches(reference_games, final_games):
    """Propose exact-date, team and score matches for review, with no mapping writes."""
    def reference_key(game):
        scores = participant_scores(game.get("participants"))
        return (game["date"], scores) if scores is not None else None

    reference_keys = Counter(key for game in reference_games if (key := reference_key(game)))
    mapped = {game["cbbd_game_id"] for game in reference_games}
    provider_keys = defaultdict(set)
    for game_id, rows in final_games.items():
        for row in rows:
            scores = provider_participant_scores(row)
            tip = utc_time(row.get("startDate"))
            if tip is not None and row.get("startTimeTbd") is False and scores is not None:
                key = tip.date().isoformat(), scores
                provider_keys[key].add(game_id)

    candidates = []
    for game in reference_games:
        if game["cbbd_game_id"] is not None:
            continue
        key = reference_key(game)
        matching = provider_keys.get(key, set())
        if reference_keys[key] != 1 or len(matching) != 1 or matching & mapped:
            continue
        game_id = next(iter(matching))
        if len(final_games[game_id]) == 1:
            candidates.append({"entity": "game", "reference_id": game["reference_game_id"],
                               "cbbd_id": game_id})
    return candidates


def game_participants(rows):
    participants = []
    for field in ("homeTeamId", "awayTeamId"):
        ids = {row[field] for row in rows if valid_id(row.get(field))}
        if len(ids) == 1:
            participants.append(ids.pop())
    return set(participants)


def matchup_type(rows, division_i, non_division_i):
    participants = game_participants(rows)
    if len(participants) != 2 or any(
        not valid_id(row.get(field)) for row in rows for field in ("homeTeamId", "awayTeamId")
    ):
        return "unknown_membership"
    if participants <= division_i:
        return "division_i_vs_division_i"
    if participants <= non_division_i:
        return "non_division_i_vs_non_division_i"
    if participants <= division_i | non_division_i:
        return "division_i_vs_non_division_i"
    return "unknown_membership"


def diagnose_unmatched(boxes, box_groups, expected, schedule_ids, expected_by_game):
    counts = {reason: {"keys": 0, "rows": 0} for reason in UNMATCHED_REASONS}
    counts["invalid_key"]["rows"] = len(boxes) - sum(map(len, box_groups.values()))
    samples = []
    for game_id, team_id in sorted(box_groups.keys() - expected):
        if game_id not in schedule_ids:
            reason = "game_absent_from_schedule"
        elif game_id not in expected_by_game:
            reason = "game_not_final"
        elif len(expected_by_game[game_id]) != 2:
            reason = "unresolved_schedule_participants"
        else:
            reason = "team_absent_from_final_matchup"
        row_count = len(box_groups[game_id, team_id])
        counts[reason]["keys"] += 1
        counts[reason]["rows"] += row_count
        if len(samples) < SAMPLE_LIMIT:
            samples.append({"game_id": game_id, "team_id": team_id, "reason": reason})
    return counts, samples


def positive_possessions(row, field):
    stats = row.get(field)
    value = stats.get("possessions") if isinstance(stats, dict) else None
    return numeric(value) and value > 0


def possession_metrics(expected_by_game, matched, missing_stats):
    counts = Counter()
    samples = []
    usable = set()
    for game_id, pairs in sorted(expected_by_game.items()):
        for key in sorted(pairs):
            _, team_id = key
            rows = matched.get(key)
            if rows is None:
                reason = "missing_team_box"
            elif "teamStats.possessions" in missing_stats[key]:
                reason = "missing_or_nonnumeric_own_possessions"
            elif not all(positive_possessions(row, "teamStats") for row in rows):
                reason = "nonpositive_own_possessions"
            else:
                usable.add(key)
                continue
            counts[reason] += 1
            if rows is not None and missing_stats[key].isdisjoint(POSSESSION_INPUTS):
                counts["field_gaps_with_all_estimation_inputs"] += 1
            other_rows = matched.get(next(iter(pairs - {key}), None), [])
            if other_rows and all(
                row.get("opponentId") == team_id and positive_possessions(row, "opponentStats")
                for row in other_rows
            ):
                counts["gaps_with_reciprocal_opponent_possessions"] += 1
            if len(samples) < SAMPLE_LIMIT:
                samples.append({"game_id": game_id, "team_id": team_id, "reason": reason})
    return {
        "team_games_with_positive_own_possessions": coverage(
            len(usable), sum(map(len, expected_by_game.values()))
        ),
        "final_games_with_positive_own_possessions_for_both_teams": coverage(
            sum(len(pairs) == 2 and pairs <= usable for pairs in expected_by_game.values()),
            len(expected_by_game),
        ),
        **{reason: counts[reason] for reason in (
            "missing_team_box", "missing_or_nonnumeric_own_possessions",
            "nonpositive_own_possessions", "field_gaps_with_all_estimation_inputs",
            "gaps_with_reciprocal_opponent_possessions",
        )},
    }, samples


def summarize(season, games, teams, boxes, reference=None, *, propose_matches=False):
    reference = reference or {}
    division_i = set(reference.get("division_i_team_ids", []))
    non_division_i = set(reference.get("non_division_i_team_ids", []))
    game_groups = group_rows(games, "id")
    team_groups = group_rows(teams, "id")
    box_groups = group_rows(boxes, "gameId", "teamId")
    final_games = {
        game_id: [row for row in rows if row.get("status") == "final"]
        for (game_id,), rows in game_groups.items()
        if any(row.get("status") == "final" for row in rows)
    }
    missing_scores = missing_fields(final_games, FINAL_SCORE_FIELDS)

    expected_by_game = {
        game_id: {(game_id, team_id) for team_id in game_participants(rows)}
        for game_id, rows in final_games.items()
    }
    expected = {key for keys in expected_by_game.values() for key in keys}
    matched = {key: box_groups[key] for key in expected & box_groups.keys()}
    missing_box_stats = missing_fields(matched, BOX_FIELDS)
    core_complete = {
        key for key, missing in missing_box_stats.items() if missing.isdisjoint(CORE_BOX_FIELDS)
    }
    full_game_boxes = {
        game_id for game_id, keys in expected_by_game.items()
        if len(keys) == 2 and keys <= matched.keys()
    }
    full_core_game_boxes = {
        game_id for game_id, keys in expected_by_game.items()
        if len(keys) == 2 and keys <= core_complete
    }
    scored_games = {game_id for game_id, missing in missing_scores.items() if not missing}
    listed_teams = {team_id for (team_id,) in team_groups}
    final_teams = {team_id for _, team_id in expected}
    boxed_teams = {team_id for _, team_id in matched}
    schedule_ids = {game_id for (game_id,) in game_groups}
    box_game_ids = {game_id for game_id, _ in box_groups}

    unmatched, unmatched_samples = diagnose_unmatched(
        boxes, box_groups, expected, schedule_ids, expected_by_game
    )
    possessions, possession_samples = possession_metrics(
        expected_by_game, matched, missing_box_stats
    )
    schedule_matchups = defaultdict(set)
    final_matchups = defaultdict(set)
    for (game_id,), rows in game_groups.items():
        schedule_matchups[matchup_type(rows, division_i, non_division_i)].add(game_id)
    for game_id, rows in final_games.items():
        final_matchups[matchup_type(rows, division_i, non_division_i)].add(game_id)
    by_matchup = {}
    for kind in MATCHUP_TYPES:
        finals = final_matchups[kind]
        expected_subset = {game_id: expected_by_game[game_id] for game_id in finals}
        by_matchup[kind] = {
            "schedule_game_ids": len(schedule_matchups[kind]),
            "final_game_ids": len(finals),
            "final_games_with_both_scores": coverage(len(finals & scored_games), len(finals)),
            "final_games_with_both_team_boxes": coverage(
                len(finals & full_game_boxes), len(finals)
            ),
            "final_games_with_both_core_boxes": coverage(
                len(finals & full_core_game_boxes), len(finals)
            ),
            "possessions": possession_metrics(expected_subset, matched, missing_box_stats)[0],
        }

    internal = {
        "game_coverage": {
            "schedule_game_ids": len(game_groups),
            "final_game_ids": len(final_games),
            "final_games_with_both_scores": coverage(
                len(scored_games), len(final_games)
            ),
            "box_score_game_ids_absent_from_schedule": len(box_game_ids - schedule_ids),
            "final_games_without_two_resolved_team_ids": sum(
                len(keys) != 2 for keys in expected_by_game.values()
            ),
        },
        "team_coverage": {
            "listed_teams_with_final_game": coverage(
                len(listed_teams & final_teams), len(listed_teams)
            ),
            "listed_teams_with_matched_box": coverage(
                len(listed_teams & boxed_teams), len(listed_teams)
            ),
            "final_game_teams_absent_from_team_list": len(final_teams - listed_teams),
        },
        "box_score_completeness": {
            "expected_team_games_with_box": coverage(len(matched), len(expected)),
            "expected_team_games_with_core_stats": coverage(len(core_complete), len(expected)),
            "final_games_with_any_matching_box": coverage(
                len({game_id for game_id, _ in matched}), len(final_games)
            ),
            "final_games_with_both_team_boxes": coverage(len(full_game_boxes), len(final_games)),
            "final_games_with_both_core_boxes": coverage(len(full_core_game_boxes), len(final_games)),
            "unmatched_box_keys": len(box_groups.keys() - expected),
        },
        "by_matchup": by_matchup,
        "unmatched_box_records": unmatched,
        "possessions": possessions,
        "missing_statistical_fields": {
            "final_game_denominator": len(final_games),
            "final_game_counts": field_counts(missing_scores, FINAL_SCORE_FIELDS),
            "matched_team_box_denominator": len(matched),
            "team_box_counts": field_counts(missing_box_stats, BOX_FIELDS),
        },
        "record_counts": {
            "/games": record_counts(games, game_groups),
            "/teams": record_counts(teams, team_groups),
            "/games/teams": record_counts(boxes, box_groups),
        },
    }
    schedule = reference.get("final_schedule")
    independent = {"status": "no_independent_schedule"}
    if schedule is not None:
        schedule_games = schedule["games"]
        def compare(reference_games):
            mapped = {game["cbbd_game_id"] for game in reference_games} - {None}
            total = len(reference_games)
            score_counts = Counter(
                score_comparison(game, final_games.get(game["cbbd_game_id"]))
                for game in reference_games
            )
            return {
                "unmapped_reference_games": total - len(mapped),
                "mapped_reference_games_absent_from_cbbd_schedule": len(mapped - schedule_ids),
                "score_comparison": {
                    key: score_counts[key] for key in ("agrees", "conflicts", "unverifiable")
                },
                "metrics": {
                    key: coverage(len(mapped & ids), total)
                    for key, ids in (
                        ("reference_games_found_in_cbbd_schedule", schedule_ids),
                        ("reference_games_marked_final_in_cbbd", final_games.keys()),
                        ("reference_games_with_both_scores_in_cbbd", scored_games),
                        ("reference_games_with_both_team_boxes_in_cbbd", full_game_boxes),
                        ("reference_games_with_both_core_boxes_in_cbbd", full_core_game_boxes),
                    )
                },
            }

        independent = {
            "status": "compared_with_supplied_reference",
            "source": schedule["source"],
            **compare(schedule_games),
            "by_reference_matchup": {
                kind: compare([game for game in schedule_games
                               if game.get("matchup", "unknown_membership") == kind])
                for kind in MATCHUP_TYPES
            },
        }
        if propose_matches:
            independent["unreviewed_game_crosswalk_candidates"] = propose_game_matches(
                schedule_games, final_games
            )

    boundaries = window_boundaries(season)
    return {
        "season": season,
        "date_window_utc": {
            "start_inclusive": boundaries[0].isoformat(),
            "end_exclusive": boundaries[-1].isoformat(),
        },
        "membership_source": reference.get("membership_source"),
        "internal_completeness": internal,
        "independent_coverage": independent,
        "diagnostic_samples": {
            "unmatched_box_keys": unmatched_samples,
            "possession_gaps": possession_samples,
        },
    }


def aggregate_metrics(reports):
    """Pool count trees and recompute percentages from their summed denominators."""
    if "percent" in reports[0]:
        return coverage(
            sum(report["covered"] for report in reports),
            sum(report["total"] for report in reports),
        )
    return {
        key: (
            aggregate_metrics([report[key] for report in reports])
            if isinstance(value, dict) else sum(report[key] for report in reports)
        )
        for key, value in reports[0].items()
    }


def aggregate_seasons(reports):
    compared = {
        report["season"]: report["independent_coverage"]
        for report in reports if "metrics" in report["independent_coverage"]
    }
    independent = {
        "status": "no_independent_schedule",
        "seasons_compared": list(compared),
    }
    if compared:
        independent.update({
            "status": (
                "compared_with_supplied_reference" if len(compared) == len(reports)
                else "compared_for_subset_of_seasons"
            ),
            "unmapped_reference_games": sum(
                reference["unmapped_reference_games"] for reference in compared.values()
            ),
            "mapped_reference_games_absent_from_cbbd_schedule": sum(
                reference["mapped_reference_games_absent_from_cbbd_schedule"]
                for reference in compared.values()
            ),
            "metrics": aggregate_metrics([reference["metrics"] for reference in compared.values()]),
            "score_comparison": aggregate_metrics([
                reference["score_comparison"] for reference in compared.values()
            ]),
            "by_reference_matchup": aggregate_metrics([
                reference["by_reference_matchup"] for reference in compared.values()
            ]),
        })
    return {
        "internal_completeness": aggregate_metrics([
            report["internal_completeness"] for report in reports
        ]),
        "independent_coverage": independent,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start-season", type=int, default=FIRST_SEASON, help="First ending year")
    parser.add_argument("--end-season", type=int, default=LAST_SEASON, help="Last ending year")
    parser.add_argument("--reference", type=Path, help="Local reviewed membership and schedule JSON")
    parser.add_argument("--propose-game-matches", action="store_true",
                        help="Include unreviewed game crosswalk candidates in the private report")
    parser.add_argument("--cache-dir", type=Path, default=Path("~/.local/share/bballbayes/cbbd"),
                        help="Private directory outside Git (default ~/.local/share/bballbayes/cbbd)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--offline", action="store_true", help="Read from cache without making requests")
    mode.add_argument("--refresh", action="store_true", help="Retrieve fresh responses and retain history")
    args = parser.parse_args()
    if not FIRST_SEASON <= args.start_season <= args.end_season <= LAST_SEASON:
        parser.error(f"Use an ordered, inclusive development range within {FIRST_SEASON}–{LAST_SEASON}.")
    if args.propose_game_matches and (
        not args.reference or not args.offline or args.start_season < FIRST_SEASON
        or args.end_season > DEVELOPMENT_LAST_SEASON
    ):
        parser.error("Game crosswalk candidates require --reference, --offline and years 2017–2025.")
    seasons = range(args.start_season, args.end_season + 1)
    client = CbbdClient(os.environ.get("CBBD_API_KEY", ""), offline=args.offline, refresh=args.refresh)
    season = None
    try:
        reference = load_reference(args.reference, seasons) if args.reference else {}
        reports = []
        with closing(CbbdCache(args.cache_dir, offline=args.offline)) as cache:
            client.cache = cache
            base_calls = len(seasons) * (1 + 2 * (len(window_boundaries(args.start_season)) - 1))
            if (base_calls > MAX_CALLS and not args.offline
                    and (args.refresh or not cache.has_captures())):
                parser.error(f"The season range requires more than {MAX_CALLS} requests before splits.")
            for season in seasons:
                first_capture = len(client.captures)
                teams = client.get("/teams", season=season)
                games = fetch_season(client, "/games", season)
                boxes = fetch_season(client, "/games/teams", season)
                report = summarize(
                    season, games, teams, boxes, reference.get(str(season)),
                    propose_matches=args.propose_game_matches,
                )
                report["input_capture_ids"] = [
                    capture_id for capture_id, endpoint, row_count in client.captures[first_capture:]
                    if endpoint == "/teams" or row_count < RESULT_CAP
                ]
                reports.append(report)
    except (DiagnosticError, CacheError, OSError, sqlite3.Error) as error:
        message = str(error)
        if isinstance(error, FileNotFoundError) and args.offline:
            message = "The offline CBBD cache does not exist."
        elif isinstance(error, (OSError, sqlite3.Error)):
            message = "Could not open, read, or write the private CBBD cache."
        print(json.dumps({
            "error": message, "season": season, "api_calls": client.usage()
        }, indent=2), file=sys.stderr)
        return 2 if isinstance(error, MissingApiKey) else 1

    aggregate = aggregate_seasons(reports)
    report = {
        "start_season": args.start_season,
        "end_season": args.end_season,
        "report_type": (
            "internal_completeness_with_reference_comparison"
            if aggregate["independent_coverage"]["seasons_compared"] else "internal_completeness"
        ),
        "core_box_fields": CORE_BOX_FIELDS,
        "seasons": reports,
        "aggregate": aggregate,
        "api_calls": client.usage(),
        "cache": {
            "database": str(cache.path),
            "mode": "offline" if args.offline else ("refresh" if args.refresh else "cache_first"),
            "cache_hits": client.cache_hits,
        },
    }
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
