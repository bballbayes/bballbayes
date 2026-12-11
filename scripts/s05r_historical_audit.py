"""Offline reconciliation and prior-appearance proxies for the historical research job."""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import stat

from scripts.cbbd_cache import CbbdCache, canonical_json, require_private
from scripts.cbbd_normalization import game_facts, utc_time
from scripts.check_cbbd_coverage import valid_id
from scripts.s05r_acquire import footprint, PLAYER_BOX, ROSTER, Stop
from scripts.s05r_historical import (
    PACKAGE, WORKSPACE_LIMIT, YEARS, immutable_json, pending_queries, private_workspace,
    read_attempts, read_plan, validate_rows, verify_artifacts,
)
from scripts.s05r_qualify import (
    audit_side, box_key, checked_manifest, counter_fields, finite_minutes, load_hashed,
    load_references, norm_name, text_id, unique_record, whole,
)


@dataclass(frozen=True)
class Appearance:
    season: int
    game: int
    team: int
    athlete: tuple
    minutes: float
    completed_or_proxy_at: datetime
    captured_at: datetime
    known_late_at: datetime | None = None
    completion_verified: bool = False


def prior_appearance_proxy(appearances, *, target_season, target_game, team, cutoff, delay_hours,
                           require_verified_version=False):
    """Return observed positive prior minutes, with current and prior-season evidence separate."""
    if (target_season not in YEARS or cutoff.tzinfo is None or cutoff.utcoffset() is None
            or delay_hours not in (12, 24, 48)):
        raise ValueError("Select an approved season, zoned cutoff and reporting delay.")
    start = datetime(target_season - 1, 7, 1, tzinfo=timezone.utc)
    stop = datetime(target_season, 7, 1, tzinfo=timezone.utc)
    if not start <= cutoff < stop:
        raise ValueError("Cutoff must lie inside the approved target season.")
    eligible = []
    sources = defaultdict(set)
    ids = defaultdict(set)
    for row in appearances:
        if (row.team != team or row.season not in YEARS
                or row.season not in (target_season - 1, target_season)
                or (row.season == target_season and row.game == target_game)
                or not finite_minutes(row.minutes) or row.minutes <= 0
                or row.completed_or_proxy_at + timedelta(hours=delay_hours) > cutoff
                or (row.known_late_at is not None and row.known_late_at > cutoff)
                or (require_verified_version and (row.captured_at > cutoff or not row.completion_verified))):
            continue
        eligible.append(row)
        athlete, source = row.athlete
        sources[athlete].add(source)
        ids[source].add(athlete)
    periods = {"same_season": Counter(), "previous_season": Counter()}
    for row in eligible:
        athlete, source = row.athlete
        if len(sources[athlete]) == len(ids[source]) == 1:
            bucket = "same_season" if row.season == target_season else "previous_season"
            periods[bucket][row.athlete] += row.minutes
    return periods


def audit_sources(plan, history):
    sources = defaultdict(list)
    for row in plan["pilot_captures"]:
        params = row["params"]
        if params["season"] not in YEARS or row["endpoint"] not in (PLAYER_BOX, ROSTER):
            raise Stop("Unexpected pilot source in frozen plan.")
        sources[params["season"]].append((True, row["endpoint"], params, row))
    for (endpoint, encoded), attempts in history.items():
        if endpoint not in (PLAYER_BOX, ROSTER):
            continue
        params = json.loads(encoded)
        for row in attempts:
            if row["outcome"] == "accepted":
                if row["path"] != f"raw/{row['id']}.json":
                    raise Stop("Accepted history has an invalid immutable path.")
                sources[params["season"]].append((False, endpoint, params, row))
    return sources


def projected_box(row):
    result = {key: row.get(key) for key in ("season", "gameId", "teamId", "gameMinutes")}
    result["players"] = [
        {key: player[key] for key in (
            "athleteId", "athleteSourceId", "name", "minutes", "points", "fouls", "starter",
            "twoPointFieldGoals", "threePointFieldGoals", "freeThrows",
        ) if key in player}
        for player in row["players"]
    ]
    return result


def read_season(sources, workspace, ledger, programs):
    boxes, rosters = defaultdict(dict), defaultdict(dict)
    capture_times = {}
    raw_counts = Counter()
    for pilot, endpoint, params, source in sources:
        payload, _ = load_hashed((ledger if pilot else workspace) / source["path"], source["sha256"])
        validate_rows(endpoint, params, programs if not pilot else {
            str(row["teamId"]): params["team"] for row in payload
        }, payload)
        stamp = utc_time(source.get("captured_at_utc"))
        if stamp is None:
            raise Stop("Capture timestamp is missing.")
        for row in payload:
            # Compare full source-record versions before dropping unrelated attributes.
            digest = sha256(canonical_json(row).encode()).hexdigest()
            raw_counts[endpoint] += 1
            if endpoint == PLAYER_BOX:
                key = box_key(row)
                if digest not in boxes[key]:
                    boxes[key][digest] = projected_box(row)
                indexed = key, digest
                capture_times[indexed] = min(stamp, capture_times.get(indexed, stamp))
            else:
                team = row["teamId"]
                # Conference or display metadata changes do not determine player membership.
                projected = [{k: player[k] for k in ("id", "sourceId", "name", "startSeason", "endSeason")
                              if k in player} for player in row["players"]]
                memberships = sha256(canonical_json(sorted(projected, key=canonical_json)).encode()).hexdigest()
                rosters[team][memberships] = projected
    return boxes, rosters, capture_times, raw_counts


class Identities:
    def __init__(self):
        self.sources = defaultdict(set)
        self.ids = defaultdict(set)
        self.names = defaultdict(set)

    def observe(self, player, id_field, source_field):
        athlete, source = player.get(id_field), player.get(source_field)
        if valid_id(athlete) and text_id(source):
            self.sources[athlete].add(source)
            self.ids[source].add(athlete)
            if name := norm_name(player.get("name")):
                self.names[name].add((athlete, source))

    def conflicts(self):
        result = {key for key, values in self.sources.items() if len(values) > 1}
        result.update(key for values in self.ids.values() if len(values) > 1 for key in values)
        return result

    def name_collisions(self):
        return {identity for matches in self.names.values() if len(matches) > 1 for identity in matches}


def ratio(numerator, denominator, floor):
    return {"numerator": numerator, "denominator": denominator,
            "status": "insufficient_evidence" if denominator == 0 else
                      "pass" if numerator >= floor * denominator else "fail",
            "floor": floor}


def summarize_year(year, programs, refs, boxes, rosters, stamps, conflicts):
    games = {key: unique_record(refs["/games"], key) for key in refs["/games"]}
    finals = {key: row for key, row in games.items() if row is not None and row["status"] == "final"}
    if len(finals) != sum(any(row.get("status") == "final" for row in group) for group in refs["/games"].values()):
        raise Stop("Frozen final schedule has ambiguous versions.")
    final_sides = set()
    entries = defaultdict(list)
    chosen = {key: list(versions.values()) for key, versions in boxes.items()}
    metrics = defaultdict(Counter)
    differences = defaultdict(Counter)
    strata = defaultdict(lambda: defaultdict(Counter))
    roster_members = defaultdict(dict)
    team_year = {team: defaultdict(Counter) for team in programs}
    nonempty_rosters = 0
    for team in programs:
        alternatives = rosters.get(team, {})
        expected_roster = next(iter(alternatives.values())) if len(alternatives) == 1 else []
        nonempty_rosters += bool(expected_roster)
        for row in expected_roster:
            if valid_id(row.get("id")):
                roster_members[team].setdefault(row["id"], []).append(row.get("sourceId"))
            coherent = (valid_id(row.get("id")) and row["id"] not in conflicts
                        and whole(row.get("startSeason")) and whole(row.get("endSeason"))
                        and row["startSeason"] <= year <= row["endSeason"])
            team_year[team]["roster_id_and_bounds"]["valid" if coherent else "invalid"] += 1
        if not expected_roster:
            bucket = "conflicting_revision" if len(alternatives) > 1 else "empty" if alternatives else "missing"
            metrics["roster_state"][bucket] += 1
    observed = defaultdict(lambda: defaultdict(set))
    appearances = defaultdict(set)
    recorded_prior_minutes = Counter()
    appearance_events = defaultdict(list)
    players = []
    for (_, game_id), schedule in finals.items():
        for side in ("homeTeamId", "awayTeamId"):
            team = schedule[side]
            if team not in programs:
                metrics["scope"]["unresolved_team_side"] += 1
                metrics["coverage"]["unresolved_team_side"] += 1
                for name in ("points_to_final", "points_to_team_box", "minutes_qualified", "fouls"):
                    metrics[name]["no_comparison"] += 1
                continue
            key = year, game_id, team
            final_sides.add(key)
            local_metrics = team_year[team]
            rows = audit_side(year, str(team), key, schedule, chosen, refs, conflicts,
                              local_metrics, differences, strata,
                              unique_box_version=len(boxes.get(key, ())) <= 1)
            facts = game_facts(schedule, None)
            league_phase = facts[3]
            is_exhibition = facts[4]
            if league_phase is not None and not is_exhibition:
                entries[team].append(schedule)
            clock = facts[7].proxy_completion if league_phase is not None and not is_exhibition else None
            duplicate_ids = Counter(row.get("athleteId") for row in rows)
            for member in rows:
                athlete, source = member.get("athleteId"), member.get("athleteSourceId")
                if valid_id(athlete):
                    observed[team][athlete].add(source)
                else:
                    local_metrics["same_season_join"]["unresolved_player_row"] += 1
                identifier = ((athlete, source) if valid_id(athlete) and athlete not in conflicts
                              and text_id(source) and duplicate_ids[athlete] == 1 else None)
                if finite_minutes(member.get("minutes")):
                    recorded_prior_minutes[identifier] += member["minutes"]
                if identifier is not None:
                    appearances[identifier].add(team)
                # Proxy namespace checks use only evidence eligible at its cutoff.
                candidate = valid_id(athlete) and text_id(source) and duplicate_ids[athlete] == 1
                if candidate and finite_minutes(member.get("minutes")) and clock is not None and len(boxes[key]) == 1:
                    version = next(iter(boxes[key]))
                    appearance_events[team].append(
                        Appearance(year, game_id, team, (athlete, source), member["minutes"],
                                   clock, stamps[key, version])
                    )
    for team, local in team_year.items():
        for athlete, sources in observed[team].items():
            candidates = roster_members[team].get(athlete, [])
            linked = (athlete not in conflicts and len(sources) == 1 and len(candidates) == 1
                      and text_id(candidates[0]) and candidates[0] in sources)
            local["same_season_join"]["linked" if linked else "unresolved"] += 1
        for measure, counts in local.items():
            metrics[measure].update(counts)
    for versions in boxes.values():
        for box in versions.values():
            players.extend(box["players"])
    fields = counter_fields(players, {
        "athleteId": lambda value: valid_id(value) and value not in conflicts,
        "athleteSourceId": text_id, "minutes": finite_minutes,
        "starter": lambda value: type(value) is bool, "points": whole, "fouls": whole,
    })
    point_lines = Counter()
    duplicate_rows = 0
    for versions in boxes.values():
        for box in versions.values():
            ids = Counter(p.get("athleteId") for p in box["players"] if valid_id(p.get("athleteId")))
            duplicate_rows += sum(count - 1 for count in ids.values())
            for row in box["players"]:
                makes = [(row.get(group) or {}).get("made")
                         for group in ("twoPointFieldGoals", "threePointFieldGoals", "freeThrows")]
                if whole(row.get("points")) and all(whole(value) for value in makes):
                    point_lines[2 * makes[0] + 3 * makes[1] + makes[2] - row["points"]] += 1
                else:
                    metrics["scoring_line"]["no_comparison"] += 1
    metrics["scoring_line"]["agree"] = point_lines[0]
    metrics["scoring_line"]["disagree"] = sum(point_lines.values()) - point_lines[0]
    differences["scoring_line"] = point_lines
    thresholds = {
        "coverage": ("covered", .98), "five_starters": ("agree", .98), "points_to_final": ("agree", .98),
        "points_to_team_box": ("agree", .95), "minutes_qualified": ("agree", .95), "fouls": ("agree", .95),
        "roster_id_and_bounds": ("valid", .99), "same_season_join": ("linked", .98),
    }
    results = {name: ratio(metrics[name][state], sum(metrics[name].values()), threshold)
               for name, (state, threshold) in thresholds.items()}
    for field, states in fields.items():
        results[f"player_field:{field}"] = ratio(
            states.get("valid", 0) + states.get("zero", 0), len(players),
            {"athleteId": .995, "athleteSourceId": .98}.get(field, .99),
        )
    results["nonempty_rosters"] = ratio(nonempty_rosters, len(programs), 1)
    results["participant_recall"] = ratio(0, 0, .98)
    totals = {
        "final_games": len(finals), "expected_final_sides": 2 * len(finals),
        "rows_outside_frozen_finals": sum(key not in final_sides for key in boxes),
        "conflicting_revisions": sum(len(versions) > 1 for versions in boxes.values()),
        "duplicate_player_rows": duplicate_rows,
        "roster_members_without_observed_appearance": sum(
            athlete not in observed[team] for team, members in roster_members.items() for athlete in members
        ),
        "metrics": metrics, "field_states": fields, "thresholds": results, "signed_differences": differences,
        "strata": strata, "program_metrics": team_year,
        "independent_box_slots_available": 0,
    }
    return totals, appearances, appearance_events, entries, recorded_prior_minutes


def by_transition(prior, current, prior_minutes, collisions):
    classes = Counter()
    minutes = Counter()
    for identity, old_teams in prior.items():
        next_teams = current.get(identity)
        if identity in collisions or len(old_teams) != 1 or (next_teams and len(next_teams) != 1):
            kind = "collision_or_multi_program_candidate"
        elif not next_teams:
            kind = "no_focal_appearance"
        elif old_teams == next_teams:
            kind = "same_program_candidate"
        else:
            kind = "cross_program_candidate"
        classes[kind] += 1
        minutes[kind] += prior_minutes[identity]
    minutes["unresolved_box_athlete"] = prior_minutes[None]
    return {"prior_identities": len(prior), "focal_identities": len(current), "candidate_classes": classes,
            "recorded_minutes_by_candidate_class": minutes,
            "independently_reviewed_prior_minutes": ratio(0, sum(prior_minutes.values()), .95),
            "independent_cases": {"continuity": 0, "cross_team": 0, "collision_or_nonmatch": 0},
            "independent_resolution_status": ratio(0, 0, .95),
            "known_collision_review_status": "candidate_quarantine_only",
            "historical_availability_inferred": False}


def proxy_summary(year, team_schedules, current, prior):
    summary = defaultdict(Counter)
    for team, schedules in team_schedules.items():
        ordered = sorted((tip, row["id"], row.get("conferenceGame") is True)
                         for row in schedules if row.get("startTimeTbd") is False
                         and (tip := utc_time(row.get("startDate"))) is not None)
        if not ordered:
            summary["unresolved"]["teams_without_reliable_cached_tip"] += 1
            continue
        club = prior.get(team, []) + current.get(team, [])
        reviewed_targets = (("first", ordered[0]), ("last", ordered[-1]),
                            ("first_conference", next((row for row in ordered if row[2]), None)))
        for name, target in reviewed_targets:
            if target is None:
                summary["unresolved"]["teams_without_conference_cutoff"] += 1
                continue
            tip, game, _ = target
            cutoff = tip - timedelta(minutes=60)
            for delay in (12, 24, 48):
                proxy = prior_appearance_proxy(club, target_season=year, target_game=game,
                                               team=team, cutoff=cutoff, delay_hours=delay)
                bucket = summary[f"{name}:{delay}h"]
                bucket["slots"] += 1
                bucket["same_season_candidate_identities"] += len(proxy["same_season"])
                bucket["previous_season_candidate_identities"] += len(proxy["previous_season"])
                bucket["empty_same_season_proxy"] += not proxy["same_season"]
                bucket["exact_roster_versions_verified"] += 0
    return summary


def make_audit(workspace, ledger, cache_dir):
    plan, digest = read_plan(workspace)
    require_private(ledger / "requests.sqlite3", stat.S_IFREG)
    with closing(sqlite3.connect((ledger / "requests.sqlite3").as_uri() + "?mode=ro", uri=True)) as db:
        binding = db.execute("SELECT plan_sha256 FROM acquisition_plan_binding WHERE work_package=?",
                             (PACKAGE,)).fetchone()
        if binding != (digest,):
            raise Stop("No executed historical job is bound to this frozen plan.")
        history, count = read_attempts(db)
    pending = pending_queries(plan, history)
    verify_artifacts(workspace, history)
    _, pilot_digest = checked_manifest(ledger, "acquisition")
    if pilot_digest != plan["pilot_manifest_sha256"]:
        raise Stop("Pilot reuse evidence differs from the frozen plan.")
    sources = audit_sources(plan, history)
    identity = Identities()
    for year in YEARS:
        programs = plan["seasons"][str(year)]["programs"]
        boxes, rosters, _, _ = read_season(sources[year], workspace, ledger, programs)
        for versions in boxes.values():
            for box in versions.values():
                for player in box["players"]:
                    identity.observe(player, "athleteId", "athleteSourceId")
        for versions in rosters.values():
            for roster in versions.values():
                for player in roster:
                    identity.observe(player, "id", "sourceId")
    conflicts = identity.conflicts()
    collisions = identity.name_collisions()
    summaries, transitions, cutoffs = {}, {}, {}
    prior_members, prior_events, prior_minutes = {}, {}, Counter()
    ledger_captures = [item for attempts in history.values() for item in attempts if item["outcome"] == "accepted"]
    if not ledger_captures:
        raise Stop("No historical data responses are available to audit.")
    evidence = max(ledger_captures, key=lambda row: row["id"])["budget_evidence_sha256"]
    approval, _ = load_hashed(workspace / f"approval-{evidence}.json", evidence)
    with closing(CbbdCache(cache_dir, offline=True)) as cache:
        for year in YEARS:
            reference = plan["seasons"][str(year)]
            pins = {"seasons": {str(year): reference}}
            ref, _ = load_references(cache, pins, allowed_seasons=YEARS)
            boxes, rosters, stamps, counts = read_season(sources[year], workspace, ledger, reference["programs"])
            programs = {int(team) for team in reference["programs"]}
            totals, members, events, schedules, observed_minutes = summarize_year(
                year, programs, ref, boxes, rosters, stamps, conflicts,
            )
            if totals["final_games"] != reference["finals"]:
                raise Stop("Frozen schedule denominator changed.")
            totals["raw_acquired_rows"] = counts
            summaries[year] = totals
            cutoffs[year] = proxy_summary(year, schedules, events, prior_events)
            if year != YEARS[0]:
                transitions[f"{year-1}-{year}"] = by_transition(prior_members, members, prior_minutes, collisions)
            primary_slots = sum(count["slots"] for label, count in cutoffs[year].items() if label.endswith(":24h"))
            totals["historical_as_of"] = {
                "proposed_proxy_slots": primary_slots, "qualified_roster_slots": 0,
                "exact_version_timing_status": ratio(0, 0, 1),
                "proposed_proxy_slot_qualification": ratio(0, primary_slots, .90),
            }
            prior_members, prior_events, prior_minutes = members, events, observed_minutes
    return {
        "schema": "s05r-historical-audit-v2", "plan_sha256": digest, "attempts": count,
        "unfinished_queries": len(pending), "evidence": "retrospective provider-proxy research only",
        "approved_workspace_bytes": approval["approved_workspace_bytes"],
        "seasons": summaries, "transitions": transitions, "prior_appearance_proxies": cutoffs,
        "private_quarantine": {"namespace_ids": sorted(conflicts), "same_name_candidates": sorted(collisions)},
        "independent_as_of_coverage": "insufficient_evidence",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--ledger-dir", type=Path, required=True)
    parser.add_argument("--cache-dir", type=Path, required=True)
    parser.add_argument("--report-name", default="historical-audit.json")
    args = parser.parse_args()
    os.umask(0o077)
    os.environ.pop("CBBD_API_KEY", None)
    try:
        workspace = private_workspace(args.workspace)
        ledger = private_workspace(args.ledger_dir)
        if Path(args.report_name).name != args.report_name or not args.report_name.startswith("historical-audit"):
            raise Stop("Choose a private historical-audit filename.")
        report = json.loads(json.dumps(make_audit(workspace, ledger, args.cache_dir)))
        size = len(canonical_json(report).encode()) + 4096
        if footprint(workspace) + size > min(WORKSPACE_LIMIT, report["approved_workspace_bytes"]):
            raise Stop("Historical audit would exceed the proposed workspace ceiling.")
        immutable_json(workspace / args.report_name, report)
        print("Offline historical audit saved. Prior appearances remain research proxies.")
    except (Stop, OSError, ValueError, KeyError, sqlite3.Error) as error:
        message = str(error) if isinstance(error, Stop) else "Historical research evidence failed validation."
        parser.exit(1, f"Historical audit stopped. {message}\n")


if __name__ == "__main__":
    main()
