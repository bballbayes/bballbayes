"""Reconcile local Kaggle 2025 men's results against the read-only CBBD cache."""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
import csv
from datetime import date, datetime, timedelta
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import re
import sqlite3
import stat
import sys
import unicodedata

if __package__:
    from .build_cbb_reference import integer
    from .cbbd_cache import CacheError, CbbdCache
    from .cbbd_normalization import FIRST_SEASON, LAST_SEASON, utc_time
    from .check_cbbd_coverage import (
        RESULT_CAP, CbbdClient, DiagnosticError, fetch_season, group_rows, participant_scores,
        provider_participant_scores, valid_id,
    )
    from .normalize_cbbd import NormalizationError, outside_worktree, prepare_output, private_file
else:
    from build_cbb_reference import integer
    from cbbd_cache import CacheError, CbbdCache
    from cbbd_normalization import FIRST_SEASON, LAST_SEASON, utc_time
    from check_cbbd_coverage import (
        RESULT_CAP, CbbdClient, DiagnosticError, fetch_season, group_rows, participant_scores,
        provider_participant_scores, valid_id,
    )
    from normalize_cbbd import NormalizationError, outside_worktree, prepare_output, private_file


COMPETITION = "https://www.kaggle.com/competitions/march-machine-learning-mania-2025"
PHASE_FILES = {
    "regular_including_conference_tournaments": "MRegularSeasonCompactResults.csv",
    "ncaa_tournament": "MNCAATourneyCompactResults.csv",
    "secondary_postseason": "MSecondaryTourneyCompactResults.csv",
}


def csv_rows(path, fields, hashes, *, season_column=None):
    if not outside_worktree(path.resolve()):
        raise ValueError("Kaggle inputs and review files must be outside Git worktrees.")
    if not stat.S_ISREG(path.stat().st_mode):
        raise ValueError(f"{path.name}: expected a regular file")
    data = path.read_bytes()
    hashes[path.name] = sha256(data).hexdigest()
    # Older competition spelling exports may contain Windows-1252 characters.
    try:
        content = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        if path.name != "MTeamSpellings.csv":
            raise
        content = data.decode("cp1252")
    reader = csv.DictReader(StringIO(content, newline=""), strict=True)
    header = reader.fieldnames or []
    if len(set(header)) != len(header) or not set(fields) <= set(header):
        raise ValueError(f"{path.name}: expected columns {', '.join(fields)}")
    for row in reader:
        location = f"{path.name}:{reader.line_num}"
        if None in row or any(value is None for value in row.values()):
            raise ValueError(f"{location}: wrong number of CSV fields")
        if season_column:
            season = integer(row[season_column], 1, location, season_column)
            if season > LAST_SEASON:
                raise ValueError(f"{location}: season outside the supported 2025 release")
        yield location, row


def name_key(name):
    if not isinstance(name, str):
        return ""
    name = unicodedata.normalize("NFKD", name.casefold())
    return re.sub(r"[^a-z0-9]", "", name)


def read_inputs(source, seasons, overrides):
    hashes = {}
    spans = {}
    aliases = defaultdict(set)
    for location, row in csv_rows(source / "MTeams.csv",
                                  ("TeamID", "TeamName", "FirstD1Season", "LastD1Season"), hashes,
                                  season_column="LastD1Season"):
        team = integer(row["TeamID"], 1, location, "TeamID")
        first = integer(row["FirstD1Season"], 1, location, "FirstD1Season")
        last = int(row["LastD1Season"])
        if team in spans or first > last or not name_key(row["TeamName"]):
            raise ValueError(f"{location}: invalid or duplicate team span")
        spans[team] = first, last
        aliases[team].add(name_key(row["TeamName"]))
    for location, row in csv_rows(source / "MTeamSpellings.csv", ("TeamID", "TeamNameSpelling"), hashes):
        team = integer(row["TeamID"], 1, location, "TeamID")
        spelling = name_key(row["TeamNameSpelling"])
        if team not in spans or not spelling:
            raise ValueError(f"{location}: unknown team or empty spelling")
        aliases[team].add(spelling)

    starts = {}
    for location, row in csv_rows(source / "MSeasons.csv", ("Season", "DayZero"), hashes,
                                  season_column="Season"):
        year = int(row["Season"])
        if year in starts:
            raise ValueError(f"{location}: duplicate season")
        day_zero = row["DayZero"]
        starts[year] = (datetime.strptime(day_zero, "%m/%d/%Y").date() if "/" in day_zero
                        else date.fromisoformat(day_zero))
    if not set(seasons) <= starts.keys():
        raise ValueError("The season calendar does not cover every requested season.")

    contests = {season: [] for season in seasons}
    fields = ("Season", "DayNum", "WTeamID", "LTeamID", "WScore", "LScore")
    for phase, filename in PHASE_FILES.items():
        for location, row in csv_rows(source / filename, fields, hashes, season_column="Season"):
            year = int(row["Season"])
            if year not in contests:
                continue
            parsed = {field: integer(row[field], 0, location, field) for field in fields[1:]}
            day = starts[year] + timedelta(days=parsed["DayNum"])
            winner, loser = parsed["WTeamID"], parsed["LTeamID"]
            pairs = ((winner, parsed["WScore"]), (loser, parsed["LScore"]))
            if (not date(year - 1, 7, 1) <= day < date(year, 7, 1)
                    or winner not in spans or loser not in spans or winner == loser
                    or parsed["WScore"] <= parsed["LScore"]):
                raise ValueError(f"{location}: invalid contest date, participants or score")
            contests[year].append({
                "source_row": location, "phase": phase, "date": day.isoformat(),
                "secondary_event": row.get("SecondaryTourney") or None, "participants": pairs,
            })
    if overrides is not None and overrides.name in hashes:
        raise ValueError("Use a different basename for the reviewed crosswalk CSV.")
    reviewed = {season: {} for season in seasons}
    if overrides is not None:
        fields = ("season", "kaggle_team_id", "cbbd_team_id")
        for location, row in csv_rows(overrides, fields, hashes, season_column="season"):
            year, team, provider = (integer(row[field], 1, location, field) for field in fields)
            if year not in reviewed or team in reviewed[year] or provider in reviewed[year].values():
                raise ValueError(f"{location}: out-of-scope season or duplicate crosswalk ID")
            reviewed[year][team] = provider
    return spans, aliases, contests, reviewed, hashes


def team_crosswalk(year, spans, aliases, contests, teams, games, reviewed):
    names = defaultdict(set)
    provider_ids = set()

    def add_name(team, value):
        if valid_id(team):
            provider_ids.add(team)
            name = name_key(value)
            if name:
                names[name].add(team)

    for row in teams:
        add_name(row.get("id"), row.get("school"))
    for row in games:
        for side in ("home", "away"):
            add_name(row.get(f"{side}TeamId"), row.get(f"{side}Team"))
    observed = {team for contest in contests for team, _ in contest["participants"]}
    span_teams = {team for team, (first, last) in spans.items() if first <= year <= last}
    scope = span_teams | observed
    if not reviewed.keys() <= scope or not set(reviewed.values()) <= provider_ids:
        raise ValueError(f"{year}: reviewed mapping refers to an unknown team-season")
    reserved = set(reviewed.values())
    candidates = {
        team: set().union(*(names[alias] for alias in aliases[team])) - reserved
        for team in scope - reviewed.keys()
    }
    reverse = Counter(provider for ids in candidates.values() for provider in ids)
    mapping = dict(reviewed)
    rows = []
    for team in sorted(scope):
        ids = candidates.get(team, set())
        if team in reviewed:
            status = "reviewed"
        elif len(ids) == 1 and reverse[next(iter(ids))] == 1:
            mapping[team] = next(iter(ids))
            status = "unique_name_candidate"
        else:
            status = "ambiguous_name" if ids else "unmatched_name"
        rows.append({"kaggle_team_id": team, "cbbd_team_id": mapping.get(team), "status": status,
                     "candidates": sorted(ids), "in_kaggle_span": team in span_teams,
                     "observed_in_kaggle_results": team in observed})
    return mapping, rows


def reconcile_games(contests, games, mapping, reviewed):
    by_pair_date = defaultdict(set)
    provider_games = group_rows(games, "id")
    mapped_ids = set(mapping.values())
    visible_finals = set()
    for (game_id,), rows in provider_games.items():
        for row in rows:
            home, away = row.get("homeTeamId"), row.get("awayTeamId")
            if not (valid_id(home) and valid_id(away) and home != away
                    and home in mapped_ids and away in mapped_ids):
                continue
            pair = tuple(sorted((home, away)))
            if row.get("status") == "final":
                visible_finals.add(game_id)
            tip = utc_time(row.get("startDate"))
            if tip is None or row.get("startTimeTbd") is not False:
                continue
            by_pair_date[pair, tip.date().isoformat()].add(game_id)
            # A late US local date can be the preceding UTC calendar day.
            if tip.hour < 10:
                previous = (tip.date() - timedelta(days=1)).isoformat()
                by_pair_date[pair, previous].add(game_id)

    candidates = []
    for contest in contests:
        pairs = [(mapping.get(team), points) for team, points in contest["participants"]]
        scores = participant_scores(pairs)
        ids = set() if scores is None else by_pair_date[
            tuple(team for team, _ in scores), contest["date"]
        ]
        candidates.append((scores, ids))

    reverse = Counter(game_id for _, ids in candidates for game_id in ids)
    rows = []
    for contest, (scores, ids) in zip(contests, candidates):
        game_id = None
        if scores is None:
            status = "unresolved_team"
        elif not ids:
            status = "no_pair_date_candidate"
        elif len(ids) > 1 or reverse[next(iter(ids))] > 1:
            status = "ambiguous_contest"
        else:
            game_id = next(iter(ids))
            provider_rows = provider_games[(game_id,)]
            finals = [row for row in provider_rows if row.get("status") == "final"]
            observed = {provider_participant_scores(row) for row in finals}
            if len(provider_rows) != 1:
                status = "duplicate_provider_game"
            elif not finals:
                status = "provider_not_final"
            elif None in observed:
                status = "invalid_provider_scores"
            else:
                status = "scores_agree" if scores in observed else "score_conflict"
        rows.append({
            **contest, "cbbd_game_id": game_id, "candidates": sorted(ids), "status": status,
            "both_team_mappings_reviewed": all(team in reviewed for team, _ in contest["participants"]),
        })

    return rows, sorted(visible_finals - reverse.keys())


def run(source, cache_dir, seasons, overrides=None):
    spans, aliases, contests, reviewed, hashes = read_inputs(source, seasons, overrides)
    reports = []
    with closing(CbbdCache(cache_dir, offline=True)) as cache:
        cache.connection.execute("BEGIN")
        reader = CbbdClient("", cache=cache, offline=True)
        for season in seasons:
            first_capture = len(reader.captures)
            teams = reader.get("/teams", season=season)
            games = fetch_season(reader, "/games", season)
            mapping, team_rows = team_crosswalk(
                season, spans, aliases, contests[season], teams, games, reviewed[season]
            )
            rows, unmatched_finals = reconcile_games(
                contests[season], games, mapping, reviewed[season]
            )
            by_phase = {}
            for phase in PHASE_FILES:
                selected = [row for row in rows if row["phase"] == phase]
                by_phase[phase] = {
                    "source_rows": len(selected),
                    "statuses": dict(Counter(row["status"] for row in selected)),
                    "score_agreements_with_reviewed_teams": sum(
                        row["status"] == "scores_agree" and row["both_team_mappings_reviewed"]
                        for row in selected
                    ),
                }
            reports.append({
                "season": season, "team_crosswalk": team_rows, "games": rows, "by_phase": by_phase,
                "provider_finals_without_pair_date_candidate": unmatched_finals,
                "cbbd_capture_ids": [
                    capture_id for capture_id, endpoint, count in reader.captures[first_capture:]
                    if endpoint == "/teams" or count < RESULT_CAP
                ],
            })
    return {"scope": "kaggle_2025_supplemental_score_reconciliation", "source": COMPETITION,
            "input_sha256": hashes, "cbbd_api_attempts": reader.usage()["attempted_requests"],
            "seasons": reports}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--reviewed-teams", type=Path)
    parser.add_argument("--cache-dir", type=Path, default=Path("~/.local/share/bballbayes/cbbd"))
    parser.add_argument("--start-season", type=int, default=FIRST_SEASON)
    parser.add_argument("--end-season", type=int, default=LAST_SEASON)
    args = parser.parse_args()
    if not FIRST_SEASON <= args.start_season <= args.end_season <= LAST_SEASON:
        parser.error("Use an ordered range of ending years inside 2017–2025.")
    try:
        output_dir = prepare_output(args.output.expanduser().parent, args.cache_dir)
        report = run(args.source_dir.expanduser(), args.cache_dir,
                     range(args.start_season, args.end_season + 1),
                     args.reviewed_teams.expanduser() if args.reviewed_teams else None)
        with private_file(output_dir / args.output.name) as stream:
            json.dump(report, stream, indent=2, sort_keys=True)
            stream.write("\n")
    except (OSError, ValueError, csv.Error, sqlite3.Error, CacheError, DiagnosticError,
            NormalizationError) as error:
        print(f"Reconciliation failed. {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
