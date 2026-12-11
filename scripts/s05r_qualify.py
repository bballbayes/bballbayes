"""Offline S05R.02 provider-proxy qualification of the pinned initial acquisition."""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
from datetime import timedelta
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import stat
import unicodedata

from scripts.cbbd_cache import CbbdCache, canonical_json, require_private
from scripts.cbbd_normalization import game_facts, utc_time
from scripts.check_cbbd_coverage import API_ORIGIN, valid_id
from scripts.s05r_acquire import PLAYER_BOX, PORTAL, RECRUITS, ROSTER, WORKSPACE_LIMIT, footprint, plan, response_rows
from scripts.s05r_freeze_panel import PANEL, SEASONS


PAIRS = ((2017, 2018), (2021, 2022), (2024, 2025))
ABSENT = object()


def load_hashed(path, expected):
    require_private(path, stat.S_IFREG)
    payload = path.read_bytes()
    if sha256(payload).hexdigest() != expected:
        raise ValueError("Private evidence checksum mismatch.")
    return json.loads(payload), len(payload)


def checked_manifest(root, name):
    checksum = root / f"{name}.sha256"
    require_private(checksum, stat.S_IFREG)
    digest = checksum.read_text().strip()
    return load_hashed(root / f"{name}.json", digest)[0], digest


def load_acquisition(root, panel, panel_digest):
    acquisition, digest = checked_manifest(root, "acquisition")
    expected = {(endpoint, canonical_json(params)) for endpoint, params in plan()}
    panel_ids = {(int(year), team): item["team_id"] for year, season in panel["seasons"].items()
                 for team, item in season["panel"].items()}
    if acquisition["panel_sha256"] != panel_digest or len(panel_ids) != 36:
        raise ValueError("Acquisition did not use the frozen panel.")
    ledger_path = root / "requests.sqlite3"
    require_private(ledger_path, stat.S_IFREG)
    with closing(sqlite3.connect(f"{ledger_path.as_uri()}?mode=ro", uri=True)) as ledger:
        attempts = ledger.execute(
            "SELECT id, quota_month, endpoint, params_json, metered, started_at_utc, result_json "
            "FROM requests WHERE work_package = 'S05R.02' ORDER BY id"
        ).fetchall()
    if (len(attempts) != acquisition["total_attempts"] or acquisition["sentinel_repeats_pending"] != 3
            or len(attempts) + 3 > 110 or acquisition["additional_spend_usd"] != 0):
        raise ValueError("Acquisition attempts, sentinel reservation or cost disagree.")
    observed = {}
    ledger_counts = Counter()
    accepted = Counter()
    info = []
    for request, month, endpoint, params, metered, started_at, encoded in attempts:
        if month != acquisition["quota_month_utc"] or not encoded or not utc_time(started_at):
            raise ValueError("Attempt month, time or disposition cannot be verified.")
        result = json.loads(encoded)
        ledger_counts[endpoint, result["outcome"]] += 1
        if endpoint == "/info" and params == "{}" and metered == 0 and result["outcome"] == "verified":
            info.append(result["account"]["tier"])
        elif (endpoint, params) in expected and metered == 1:
            if result["outcome"] == "accepted":
                if result["path"] != f"raw/{request}.json" or result["status"] != 200:
                    raise ValueError("Accepted result and request ID disagree.")
                accepted[endpoint, params] += 1
                observed[endpoint, params] = result
            elif result["outcome"] != "transient":
                raise ValueError("Unexpected capture disposition for this audit.")
        else:
            raise ValueError("Unexpected pilot request. No raw responses opened.")
    if info != ["Tier 6"] or observed.keys() != expected or set(accepted.values()) != {1}:
        raise ValueError("Pilot request coverage or authenticated entitlement mismatch.")
    data_attempts = Counter(endpoint for _, _, endpoint, _, metered, _, _ in attempts if metered)
    if data_attempts != acquisition["data_attempts_by_endpoint"]:
        raise ValueError("Endpoint attempt totals disagree.")
    captures = {}
    rows_by_endpoint = Counter()
    received_bytes = Counter()
    durations = Counter()
    for record in acquisition["captures"]:
        endpoint, params = record["endpoint"], record["params"]
        key = (endpoint, canonical_json(params))
        result = observed.get(key)
        if key in captures or result != {k: v for k, v in record.items() if k not in ("endpoint", "params")}:
            raise ValueError("Manifest and ledger capture disagree.")
        rows, size = load_hashed(root / result["path"], result["sha256"])
        if (response_rows(endpoint, params, panel_ids, json.dumps(rows)) != result["rows"]
                or size != result["decoded_bytes"] or size != result["received_bytes"]
                or size > 16 * 1024**2):
            raise ValueError("Raw response scope, shape or size disagrees with the request.")
        captures[key] = rows
        rows_by_endpoint[endpoint] += len(rows)
        received_bytes[endpoint] += size
        durations[endpoint] += result["duration_ms"]
    if (captures.keys() != expected or sum(not rows for rows in captures.values()) != acquisition["empty_responses"]
            or sum(received_bytes.values()) > 128 * 1024**2
            or acquisition["peak_observed_workspace_bytes"] > 512 * 1024**2):
        raise ValueError("Capture coverage or resource accounting disagrees.")
    raw_dir = root / "raw"
    require_private(raw_dir, stat.S_IFDIR)
    if {path.name for path in raw_dir.iterdir()} != {
        Path(result["path"]).name for result in observed.values()
    }:
        raise ValueError("Unmanifested raw capture or pending file.")
    evidence_digests = {acquisition["budget_evidence_sha256"]}
    evidence_digests.update(record["budget_evidence_sha256"] for record in acquisition["captures"])
    for evidence_digest in evidence_digests:
        if not re.fullmatch(r"[0-9a-f]{64}", evidence_digest):
            raise ValueError("Malformed private evidence digest.")
        evidence, _ = load_hashed(root / f"budget-{evidence_digest}.json", evidence_digest)
        if (not evidence["attestation"]["rights_and_limits_evidence"]
                or evidence["attestation"]["terms_effective_date"] != acquisition["terms_effective_date"]
                or evidence["attestation"]["additional_spend_usd"] != 0):
            raise ValueError("Acquisition rights or incremental cost could not be verified.")
    summary = {k: acquisition[k] for k in (
        "total_attempts", "data_attempts_by_endpoint", "raw_bytes_retained",
        "peak_observed_workspace_bytes", "empty_responses", "additional_spend_usd",
        "sentinel_repeats_pending", "terms_effective_date",
    )}
    summary.update(manifest_sha256=digest, response_rows=rows_by_endpoint, received_bytes=received_bytes,
                   request_duration_ms=durations,
                   ledger_outcomes={f"{route} {outcome}": count for (route, outcome), count in ledger_counts.items()})
    return captures, summary


def unique_record(groups, key):
    records = groups.get(key, ())
    if not records or any(row != records[0] for row in records[1:]):
        return None
    return records[0]


def load_references(cache, panel, *, allowed_seasons=SEASONS):
    refs = defaultdict(lambda: defaultdict(list))
    capture_counts = Counter()
    for year, season in panel["seasons"].items():
        for capture in season["captures"]:
            if (json.loads(capture["params_json"]).get("season") != int(year)
                    or int(year) not in allowed_seasons or capture["endpoint"] not in ("/teams", "/games", "/games/teams")):
                raise ValueError("Pinned reference requests out-of-scope data.")
            observed = cache.connection.execute(
                "SELECT c.params_json, c.retrieved_at_utc, c.payload_sha256, p.body "
                "FROM captures c JOIN payloads p ON c.payload_sha256 = p.sha256 "
                "WHERE c.id = ? AND c.endpoint = ? AND c.source = ? AND c.method = 'GET'",
                (capture["id"], capture["endpoint"], API_ORIGIN),
            ).fetchone()
            if (observed is None or observed[:3] !=
                    (capture["params_json"], capture["retrieved_at_utc"], capture["sha256"])
                    or sha256(observed[3]).hexdigest() != capture["sha256"]):
                raise ValueError("Pinned reference capture could not be verified.")
            capture_counts["total"] += 1
            if not capture["used_for_reference"]:
                continue
            capture_counts["selected"] += 1
            endpoint = capture["endpoint"]
            rows = json.loads(observed[3])
            if endpoint != "/teams" and any(row.get("season") != int(year) for row in rows):
                raise ValueError("Pinned reference response has unexpected season.")
            for row in rows:
                if endpoint == "/games/teams":
                    key = (int(year), row.get("gameId"), row.get("teamId"))
                else:
                    key = (int(year), row.get("id"))
                refs[endpoint][key].append(row)
    return refs, capture_counts


def whole(value):
    return type(value) is int and value >= 0


def finite_minutes(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def text_id(value):
    return isinstance(value, str) and bool(value.strip())


def label(value, valid):
    if value is ABSENT:
        return "absent"
    if value is None:
        return "null"
    if not valid(value):
        return "invalid"
    return "zero" if type(value) in (int, float) and value == 0 else "valid"


def counter_fields(records, fields):
    return {field: dict(Counter(label(row.get(field, ABSENT), check) for row in records))
            for field, check in fields.items()}


def norm_name(value):
    if not text_id(value):
        return ""
    text = unicodedata.normalize("NFKD", value.casefold())
    return "".join(ch for ch in text if ch.isascii() and ch.isalnum())


def group_rows(captures):
    grouped = defaultdict(list)
    for (endpoint, encoded), payload in captures.items():
        params = json.loads(encoded)
        grouped[endpoint, params.get("season", params.get("year")), params.get("team")].extend(payload)
    return grouped


def source_conflicts(players, roster):
    sources = defaultdict(set)
    athlete_ids = defaultdict(set)
    for athlete, source in [(row.get("athleteId"), row.get("athleteSourceId")) for row in players] + [
        (row.get("id"), row.get("sourceId")) for row in roster
    ]:
        if valid_id(athlete) and text_id(source):
            sources[athlete].add(source)
            athlete_ids[source].add(athlete)
    conflicts = {athlete for athlete, values in sources.items() if len(values) > 1}
    conflicts.update(athlete for values in athlete_ids.values() if len(values) > 1 for athlete in values)
    return conflicts


def metric(out, name, state):
    out[name][state] += 1


def all_sum(players, name, check):
    return sum(row[name] for row in players) if players and all(check(row.get(name)) for row in players) else None


def signed_comparison(actual, expected, diffs):
    if actual is None or not whole(expected):
        return "no_comparison"
    delta = actual - expected
    diffs[delta] += 1
    return "agree" if delta == 0 else "disagree"


def audited_duration(schedule):
    home, away = schedule.get("homePeriodPoints"), schedule.get("awayPeriodPoints")
    # The documented 2018 NIT experiment used four regulation quarters.
    regulation_periods = 4 if schedule.get("season") == 2018 and schedule.get("tournament") == "NIT" else 2
    if (not isinstance(home, list) or not isinstance(away, list) or len(home) != len(away)
            or len(home) < regulation_periods or not all(whole(value) for value in home + away)
            or sum(home) != schedule.get("homePoints") or sum(away) != schedule.get("awayPoints")
            or any(sum(home[:i]) != sum(away[:i]) for i in range(regulation_periods, len(home)))
            or sum(home) == sum(away)):
        return None
    return 40 + 5 * (len(home) - regulation_periods)


def stats_value(box, group, field):
    return (box or {}).get("teamStats", {}).get(group, {}).get(field)


def box_key(row):
    return row["season"], row["gameId"], row["teamId"]


def player_identity(row, conflicts):
    athlete, source = row.get("athleteId"), row.get("athleteSourceId")
    return (athlete, source) if valid_id(athlete) and athlete not in conflicts and text_id(source) else None


def audit_side(year, team, key, schedule, captures, refs, conflicts, totals, diffs, strata,
               *, unique_box_version=True):
    side = "home" if key[2] == schedule["homeTeamId"] else "away"
    other = "away" if side == "home" else "home"
    ref_box = unique_record(refs["/games/teams"], key)
    period_points = stats_value(ref_box, "points", "byPeriod")
    schedule_periods = schedule.get(f"{side}PeriodPoints")
    period_conflict = bool(period_points and schedule_periods and period_points != schedule_periods)
    metric(totals, "period_scores", "conflicting_revision" if period_conflict else
           "agree" if period_points and schedule_periods else "no_comparison")
    duration = None if period_conflict else audited_duration(schedule)
    groups = (
        ("phase", schedule.get("seasonType") or "unknown"),
        ("venue", "neutral" if schedule.get("neutralSite") is True else
         side if schedule.get("neutralSite") is False else "unknown"),
        ("opponent", "provider_listed" if (year, schedule.get(f"{other}TeamId")) in refs["/teams"] else "unlisted"),
        ("overtime", "unknown" if duration is None else "overtime" if duration > 40 else "regulation"),
    )
    source_boxes = captures.get(key, ())
    box = unique_record(captures, key) if unique_box_version else None
    players = box["players"] if box else []
    covered = any(item["players"] for item in source_boxes)
    metric(totals, "coverage", "covered" if covered else "empty" if box else
           "conflicting_revision" if source_boxes else "missing")
    if covered:
        starters = sum(row.get("starter") is True for row in players)
        metric(totals, "five_starters", "agree" if starters == 5 else
               "no_comparison" if not box else "disagree")
    athlete_ids = Counter(row.get("athleteId") for row in players if valid_id(row.get("athleteId")))
    if any(count > 1 for count in athlete_ids.values()):
        metric(totals, "scoring_ambiguity", "duplicate_player_id")
    points = all_sum(players, "points", whole)
    fouls = all_sum(players, "fouls", whole)
    minutes = all_sum(players, "minutes", finite_minutes)
    box_points = stats_value(ref_box, "points", "total")
    final_points = schedule.get(f"{side}Points")
    metrics = {
        "points_to_final": signed_comparison(points, final_points, diffs["points_to_final"]),
        "points_to_team_box": signed_comparison(points, box_points, diffs["points_to_team_box"]),
        "schedule_to_team_box": signed_comparison(box_points, final_points, diffs["schedule_to_team_box"]),
        "fouls": signed_comparison(fouls, stats_value(ref_box, "fouls", "total"), diffs["fouls"]),
    }
    if duration is not None and minutes is not None:
        diff = minutes - 5 * duration
        diffs["minutes"][diff] += 1
        metrics["minutes_exact_diagnostic"] = "agree" if diff == 0 else "disagree"
        metrics["minutes_within_2_diagnostic"] = "agree" if abs(diff) <= 2 else "disagree"
    else:
        metrics["minutes_exact_diagnostic"] = metrics["minutes_within_2_diagnostic"] = "no_comparison"
    metrics["minutes_qualified"] = "unknown_clock_semantics" if duration is not None and minutes is not None else "no_comparison"
    if duration is not None:
        for name, record in (("player_box_game_minutes", box), ("team_box_game_minutes", ref_box)):
            exposed = (record or {}).get("gameMinutes")
            metric(totals, name, "agree" if exposed == duration else "regulation_default" if
                   exposed == 40 and duration > 40 else "no_comparison" if exposed is None else "disagree")
    for name, value in metrics.items():
        metric(totals, name, value)
    for dimension, group in groups:
        row = strata[dimension][group]
        row["finals"] += 1
        row["covered"] += covered
        for name, state in metrics.items():
            row[f"{name}:{state}"] += 1
    return players


def audit_teams(panel, grouped, refs, conflicts):
    audit = {}
    games = {}
    for year in SEASONS:
        captured = defaultdict(list)
        for team in PANEL:
            for box in grouped[PLAYER_BOX, year, team]:
                captured[box_key(box)].append(box)
        team_results = {}
        for team, team_panel in panel["seasons"][str(year)]["panel"].items():
            team_id = team_panel["team_id"]
            team_group = grouped[PLAYER_BOX, year, team]
            roster = [row for box in grouped[ROSTER, year, team] for row in box["players"]]
            players = [row for box in team_group for row in box["players"]]
            metrics = defaultdict(Counter)
            diffs = defaultdict(Counter)
            strata = defaultdict(lambda: defaultdict(Counter))
            schedule_keys = {key for key, rows in refs["/games"].items()
                             if key[0] == year and any(team_id in (g["homeTeamId"], g["awayTeamId"]) for g in rows)
                             and any(g["status"] == "final" for g in rows)}
            expected = {item[0] for item in team_panel["finals"]}
            if {key[1] for key in schedule_keys} != expected:
                raise ValueError("Pinned finals do not reproduce from the schedule.")
            duplicate_rows = 0
            for game_id, box_count in team_panel["finals"]:
                key = (year, game_id, team_id)
                schedule = unique_record(refs["/games"], key[:2])
                if schedule is None or len(refs["/games/teams"].get(key, ())) != box_count:
                    raise ValueError("Pinned schedule/box reconciliation reference changed.")
                rows = audit_side(year, team, key, schedule, captured, refs, conflicts, metrics, diffs, strata)
                games[year, team, game_id] = (schedule, rows)
            for box in team_group:
                counts = Counter(row["athleteId"] for row in box["players"] if valid_id(row.get("athleteId")))
                duplicate_rows += sum(count - 1 for count in counts.values())
            roster_by_id = defaultdict(list)
            for row in roster:
                if valid_id(row.get("id")):
                    roster_by_id[row["id"]].append(row)
                coherent = (valid_id(row.get("id")) and whole(row.get("startSeason")) and whole(row.get("endSeason"))
                            and row["startSeason"] <= year <= row["endSeason"])
                metric(metrics, "roster_id_and_bounds", "valid" if coherent else "invalid")
            appearances = defaultdict(set)
            for index, row in enumerate(players):
                athlete = row.get("athleteId")
                if valid_id(athlete):
                    appearances[athlete].add(row.get("athleteSourceId"))
                elif text_id(row.get("athleteSourceId")):
                    appearances[("source_only", row["athleteSourceId"])].add(row["athleteSourceId"])
                else:
                    appearances[("unidentified_row", index)].add(None)
            for athlete, sources in appearances.items():
                candidates = roster_by_id.get(athlete, ())
                matched = (len(candidates) == 1 and athlete not in conflicts and len(sources) == 1
                           and text_id(candidates[0].get("sourceId")) and candidates[0]["sourceId"] in sources)
                metric(metrics, "same_season_join", "linked" if matched else
                       "roster_missing" if not candidates else "ambiguous_or_source_conflict")
            for row in players:
                makes = [row.get(stat, {}).get("made") for stat in (
                    "twoPointFieldGoals", "threePointFieldGoals", "freeThrows",
                )]
                points = row.get("points")
                total = sum(w * v for w, v in zip((2, 3, 1), makes)) if all(map(whole, makes)) else None
                metric(metrics, "scoring_line", signed_comparison(total, points, diffs["scoring_line"]))
            fields = counter_fields(players, {
                "athleteId": lambda value: valid_id(value) and value not in conflicts,
                "athleteSourceId": text_id, "minutes": finite_minutes,
                "starter": lambda value: type(value) is bool, "points": whole, "fouls": whole,
            })
            team_results[team] = {
                "finals": len(expected), "player_rows": len(players), "field_states": fields,
                "roster_rows": len(roster), "metrics": metrics, "signed_differences": diffs, "strata": strata,
                "roster_members_without_appearance": len(roster_by_id.keys() - appearances.keys()),
                "duplicate_player_rows_beyond_first": duplicate_rows,
                "duplicate_box_rows_beyond_first": sum(len(captured[key]) - 1 for key in captured if key[2] == team_id),
                "outside_frozen_finals": {
                    "in_schedule_not_final": sum(box["gameId"] not in expected and
                                                 (year, box["gameId"]) in refs["/games"] for box in team_group),
                    "absent_from_schedule": sum((year, box["gameId"]) not in refs["/games"] for box in team_group),
                },
            }
        audit[year] = team_results
    return audit, games


def transition_audit(grouped, games, conflicts, portal):
    results = {}
    quarantined_aliases = set()
    for preceding, focal in PAIRS:
        old = defaultdict(set)
        new = defaultdict(set)
        names = defaultdict(set)
        minutes = defaultdict(Counter)
        unknown = 0
        unknown_rows = 0
        for year, identities in ((preceding, old), (focal, new)):
            for team in PANEL:
                for box in grouped[PLAYER_BOX, year, team]:
                    for row in box["players"]:
                        key = player_identity(row, conflicts)
                        value = row.get("minutes")
                        if key:
                            identities[key].add(team)
                            name = norm_name(row.get("name"))
                            if name:
                                names[key].add(name)
                            if year == preceding and finite_minutes(value):
                                minutes[key][team] += value
                        elif year == preceding:
                            unknown_rows += 1
                            if finite_minutes(value):
                                unknown += value
        aliases = defaultdict(set)
        for identity, variants in names.items():
            for name in variants:
                aliases[name].add(identity)
        alias_conflicts = {identity for identities in aliases.values() if len(identities) > 1
                           for identity in identities}
        quarantined_aliases.update(alias_conflicts)
        classes = Counter()
        minute_classes = Counter(unresolved=unknown)
        switches = []
        for key, prior_teams in old.items():
            current_teams = new.get(key, set())
            if key in alias_conflicts or len(prior_teams) != 1 or len(current_teams) > 1:
                classification = "ambiguous_provider_candidate"
            elif not current_teams:
                classification = "no_focal_panel_appearance"
            elif prior_teams == current_teams:
                classification = "same_team_candidate"
            else:
                classification = "cross_team_candidate"
                switches.append((names[key], next(iter(prior_teams)), next(iter(current_teams))))
            classes[classification] += 1
            minute_classes[classification] += sum(minutes[key].values())
        connections = Counter()
        for names_found, origin, destination in switches:
            candidates = [item for year in (preceding, focal) for item in portal.get(year, ())
                          if item[0] in names_found and item[1:3] == (origin, destination)]
            connections["unverified_same_direction_candidate" if len(candidates) == 1 else
                        "ambiguous_portal_candidate" if candidates else "no_portal_candidate"] += 1
        pinned_missing = sum(not rows or any(not finite_minutes(row.get("minutes")) for row in rows)
                             for (year, _, _), (_, rows) in games.items() if year == preceding)
        results[f"{preceding}-{focal}"] = {
            "provider_distinct_prior_identities": len(old), "provider_distinct_focal_identities": len(new),
            "provider_identity_classes": classes, "provider_minute_classes": minute_classes,
            "unresolved_prior_rows_without_compatible_keys": unknown_rows,
            "all_recorded_prior_minutes": sum(minute_classes.values()),
            "independently_reviewed_prior_minutes": 0, "prior_pinned_games_with_missing_minutes": pinned_missing,
            "observed_panel_change_portal_attribution": dict(connections) if preceding in portal else None,
            "independently_confirmed_matches": 0, "independent_review_cases": {
                "continuity": 0, "cross_team": 0, "collision_or_nonmatch": 0,
            },
        }
    return results, quarantined_aliases


def audit_optional(grouped, panel):
    ids_to_team = {entry["team_id"]: team for year in panel["seasons"].values()
                   for team, entry in year["panel"].items()}
    recruits = {}
    portal = {}
    candidates = {}

    def panel_side(side):
        return ids_to_team.get((side or {}).get("id"))

    def team_object(value):
        return isinstance(value, dict) and valid_id(value.get("id")) and text_id(value.get("name"))

    for year in (2017, 2021, 2024):
        rows = [row for team in PANEL for row in grouped[RECRUITS, year, team]]
        focal = {team: {row["athleteId"] for box in grouped[PLAYER_BOX, year + 1, team]
                        for row in box["players"] if valid_id(row.get("athleteId"))} for team in PANEL}
        linked = sum(row.get("athleteId") in focal.get(panel_side(row.get("committedTo")), set())
                     for row in rows if valid_id(row.get("athleteId")))
        recruits[year] = {
            "rows": len(rows), "valid_id_and_year": sum(valid_id(row.get("id")) and row.get("year") == year
                                                      for row in rows),
            "same_program_focal_appearance_candidates": linked,
            "without_same_program_focal_candidate": len(rows) - linked,
            "independently_verified_links": 0,
            "empty_team_responses": sum(not grouped[RECRUITS, year, team] for team in PANEL),
            "field_states": counter_fields(rows, {
                "id": valid_id, "athleteId": valid_id, "year": lambda value: type(value) is int and value == year,
                "committedTo": team_object, "ranking": valid_id, "rating": finite_minutes,
                "eventDate": lambda value: utc_time(value) is not None,
            }),
        }
    for year in (2021, 2022, 2024, 2025):
        payload = grouped[PORTAL, year, None]
        in_scope = []
        directions = Counter()
        candidates[year] = []
        for row in payload:
            origin = panel_side(row.get("origin"))
            destination = panel_side(row.get("destination"))
            if origin is None and destination is None:
                continue
            in_scope.append(row)
            other_end = "panel" if origin and destination else "out_or_unknown"
            directions["both_panel" if other_end == "panel" else "outbound" if origin else "inbound"] += 1
            candidate_name = norm_name(" ".join(row.get(field) or "" for field in ("firstName", "lastName")))
            candidates[year].append((candidate_name, origin, destination))
        portal[year] = {
            "response_rows": len(payload), "scope_rows": len(in_scope), "outside_scope_rows": len(payload) - len(in_scope),
            "directions_by_reported_program": directions,
            "valid_id_and_year": sum(valid_id(row.get("id")) and row.get("year") == year for row in in_scope),
            "independently_verified_links": 0,
            "field_states": counter_fields(in_scope, {
                "id": valid_id, "sourceId": text_id, "year": lambda value: type(value) is int and value == year,
                "origin": team_object, "destination": team_object, "eligibility": text_id, "yearsRemaining": whole,
                "eventDate": lambda value: utc_time(value) is not None,
            }),
        }
    return recruits, portal, candidates


def cutoff_audit(panel, games):
    records = {}
    for preceding, focal in PAIRS:
        result = []
        unique = set()
        for team, team_panel in panel["seasons"][str(focal)]["panel"].items():
            team_games = [(year, game_id, schedule, rows)
                          for (year, school, game_id), (schedule, rows) in games.items()
                          if school == team and year in (preceding, focal)]
            for slot in team_panel["cutoff_slots"]:
                cutoff = utc_time(slot["cached_cutoff_proxy_utc"])
                target = slot["game_id"]
                if target is not None:
                    unique.add(target)
                counts = {}
                for delay in (12, 24, 48):
                    audit = Counter()
                    for year, game_id, schedule, rows in team_games:
                        if year == focal and game_id == target:
                            continue
                        timing = game_facts(schedule, None)[7]
                        proxy = timing.proxy_completion
                        is_eligible = cutoff is not None and proxy is not None and proxy + timedelta(hours=delay) <= cutoff
                        if not is_eligible:
                            continue
                        portion = "prior" if year == preceding else "earlier_focal"
                        audit[f"{portion}_pinned_games"] += 1
                        if portion == "prior":
                            duration = audited_duration(schedule)
                            if duration is not None:
                                audit["prior_pinned_team_clock_minutes"] += 5 * duration
                            else:
                                audit["prior_pinned_unresolved_duration_games"] += 1
                        if not rows:
                            continue
                        audit[f"{portion}_games"] += 1
                        audit[f"{portion}_recorded_minutes"] += sum(row["minutes"] for row in rows
                                                                    if finite_minutes(row.get("minutes")))
                    counts[delay] = dict(audit)
                missing_prior = sum(year == preceding and (not rows or not all(
                    finite_minutes(row.get("minutes")) for row in rows
                )) for year, _, _, rows in team_games)
                primary = counts[24].get("prior_recorded_minutes", 0)
                result.append({
                    "team": team, "slot": slot["slot"], "cached_cutoff_proxy_available": cutoff is not None,
                    "original_tip_version_verified": False, "dated_roster": False, "availability": "absent",
                    "verified_roster_status_versions_used": 0, "strict_minutes_documented": 0,
                    "prior_recorded_minutes_proxy_denominator": primary,
                    "prior_pinned_team_clock_minutes": counts[24].get("prior_pinned_team_clock_minutes", 0),
                    "prior_pinned_unresolved_duration_games": counts[24].get("prior_pinned_unresolved_duration_games", 0),
                    "preceding_games_without_complete_minutes": missing_prior,
                    "retrospective_delay_sensitivities": counts,
                })
        records[focal] = {"slots": result, "distinct_targets": len(unique),
                          "independent_box_comparison_slots": 0, "qualifying_slots": 0}
    return records


def season_totals(audit):
    totals = {}
    for year, teams in audit.items():
        season = Counter()
        fields = defaultdict(Counter)
        metrics = defaultdict(Counter)
        diffs = defaultdict(Counter)
        for team in teams.values():
            for key in ("finals", "player_rows", "roster_rows", "roster_members_without_appearance",
                        "duplicate_player_rows_beyond_first", "duplicate_box_rows_beyond_first"):
                season[key] += team[key]
            season["nonempty_rosters"] += bool(team["roster_rows"])
            season.update(team["outside_frozen_finals"])
            for key, by_state in team["field_states"].items():
                fields[key].update(by_state)
            for key, by_state in team["metrics"].items():
                metrics[key].update(by_state)
            for key, values in team["signed_differences"].items():
                diffs[key].update(values)
        totals[year] = dict(season, field_states=fields, metrics=metrics, signed_differences=diffs)
    return totals


def make_report(root, cache_dir):
    require_private(root, stat.S_IFDIR)
    panel, digest = checked_manifest(root, "panel")
    if set(panel["seasons"]) != {str(year) for year in SEASONS} or any(
        set(value["panel"]) != set(PANEL) for value in panel["seasons"].values()
    ):
        raise ValueError("Frozen panel scope does not match the approved years and teams.")
    captures, acquisition = load_acquisition(root, panel, digest)
    with closing(CbbdCache(cache_dir, offline=True)) as cache:
        refs, pins = load_references(cache, panel)
    grouped = group_rows(captures)
    conflicts = source_conflicts(
        [row for (route, _, _), boxes in grouped.items() if route == PLAYER_BOX
         for box in boxes for row in box["players"]],
        [row for (route, _, _), rosters in grouped.items() if route == ROSTER
         for roster in rosters for row in roster["players"]],
    )
    teams, games = audit_teams(panel, grouped, refs, conflicts)
    recruits, portal, portal_candidates = audit_optional(grouped, panel)
    pairs, aliases = transition_audit(grouped, games, conflicts, portal_candidates)
    cutoffs = cutoff_audit(panel, games)
    if len(games) != 1194 or sum(len(row["slots"]) for row in cutoffs.values()) != 54:
        raise ValueError("Frozen game or cutoff denominator changed.")
    return {
        "schema": "bballbayes-s05r02-qualification-v1", "profile": "provider-proxy",
        "panel_sha256": digest, "acquisition": acquisition, "pinned_reference_captures": pins,
        "team_seasons": teams, "season_totals": season_totals(teams), "transitions": pairs,
        "recruiting": recruits, "portal": portal, "cutoffs": cutoffs,
        "quarantine": {"namespace_conflicts": sorted(conflicts), "same_name_candidate_collisions": sorted(aliases)},
        "independent_evidence": {
            "approved_official_boxes": 0, "reviewed_identity_cases": 0, "dated_roster_editions": 0,
            "dated_status_versions": 0, "known_release_or_revision_lag_intervals": 0,
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger-dir", type=Path, required=True)
    parser.add_argument("--cache-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    root = args.ledger_dir.expanduser().resolve()
    out = args.output.expanduser().absolute()
    git_markers = [parent / ".git" for parent in (root, *root.parents)]
    if (out.parent.resolve() != root
            or any(marker.is_file() or (marker / "HEAD").is_file() for marker in git_markers)):
        parser.error("Keep this report in the private acquisition workspace outside Git.")
    report = make_report(root, args.cache_dir)
    normalized = json.loads(json.dumps(report))
    payload = (canonical_json(normalized) + "\n").encode()
    if footprint(root) + len(payload) + 4096 > WORKSPACE_LIMIT:
        raise ValueError("Qualification report would exceed the private workspace cap.")
    with out.open("xb") as file:
        file.write(payload)
    print("Offline pilot audit written to private storage.")


if __name__ == "__main__":
    main()
