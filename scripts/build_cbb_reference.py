"""Build the coverage checker's reference JSON from local, reviewed CSVs."""

import argparse
import csv
from datetime import date
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import sys

if __package__:
    from .cbbd_normalization import FIRST_SEASON, LAST_SEASON
else:
    from cbbd_normalization import FIRST_SEASON, LAST_SEASON


MEMBERSHIP_COLUMNS = ("season", "reference_team_id", "division")
RESULT_COLUMNS = (
    "season", "reference_game_id", "date", "home_reference_team_id",
    "away_reference_team_id", "home_points", "away_points",
)
CROSSWALK_COLUMNS = ("season", "entity", "reference_id", "cbbd_id")
DIVISION_FIELDS = {"D1": "division_i_team_ids", "NON_D1": "non_division_i_team_ids"}
REFERENCE_MATCHUPS = {
    frozenset({"D1"}): "division_i_vs_division_i",
    frozenset({"D1", "NON_D1"}): "division_i_vs_non_division_i",
}


def read_csv(path, columns, seasons):
    content = path.read_bytes()
    reader = csv.DictReader(StringIO(content.decode("utf-8-sig"), newline=""), strict=True)
    if reader.fieldnames is None or sorted(reader.fieldnames) != sorted(columns):
        raise ValueError(f"{path}: expected CSV header with {', '.join(columns)}")
    rows = []
    for row in reader:
        location = f"{path}:{reader.line_num}"
        if None in row or any(value is None for value in row.values()):
            raise ValueError(f"{location}: wrong number of CSV fields")
        values = {field: value.strip() for field, value in row.items()}
        season = integer(values["season"], 2, location, "season")
        if season in seasons:
            rows.append((location, season, values))
    return rows, sha256(content).hexdigest()


def integer(value, minimum, location, field):
    if not value.isascii() or not value.isdecimal() or int(value) < minimum:
        raise ValueError(f"{location}: invalid {field}")
    return int(value)


def build_reference(
    membership_path, results_path, crosswalk_path, seasons, membership_source, results_source,
):
    membership_source = membership_source.strip()
    results_source = results_source.strip()
    if not membership_source or not results_source:
        raise ValueError("Provide a source and version for both the membership and results.")

    membership_rows, membership_hash = read_csv(membership_path, MEMBERSHIP_COLUMNS, seasons)
    result_rows, result_hash = read_csv(results_path, RESULT_COLUMNS, seasons)
    crosswalk_rows, crosswalk_hash = read_csv(crosswalk_path, CROSSWALK_COLUMNS, seasons)

    membership = {season: {} for season in seasons}
    for location, season, row in membership_rows:
        team_id = row["reference_team_id"]
        division = row["division"]
        if not team_id or team_id in membership[season] or division not in DIVISION_FIELDS:
            raise ValueError(f"{location}: missing or duplicate team ID, or invalid division")
        membership[season][team_id] = division

    results = {season: {} for season in seasons}
    for location, season, row in result_rows:
        game_id = row["reference_game_id"]
        if not game_id or game_id in results[season]:
            raise ValueError(f"{location}: missing or duplicate game ID")
        try:
            game_date = date.fromisoformat(row["date"])
        except ValueError:
            raise ValueError(f"{location}: invalid game date") from None
        if row["date"] != game_date.isoformat():
            raise ValueError(f"{location}: expected a YYYY-MM-DD game date")
        if not date(season - 1, 7, 1) <= game_date < date(season, 7, 1):
            raise ValueError(f"{location}: game date is outside season {season}")
        home = row["home_reference_team_id"]
        away = row["away_reference_team_id"]
        if home == away or not any(membership[season].get(team) == "D1" for team in (home, away)):
            raise ValueError(f"{location}: game requires distinct teams and a verified D1 participant")
        home_points = integer(row["home_points"], 0, location, "home_points")
        away_points = integer(row["away_points"], 0, location, "away_points")
        if home_points == away_points:
            raise ValueError(f"{location}: a completed basketball game requires a winner")
        results[season][game_id] = game_date, home, away, home_points, away_points

    entities = {"team": membership, "game": results}
    crosswalk = {entity: {season: {} for season in seasons} for entity in entities}
    mapped_ids = {entity: {season: set() for season in seasons} for entity in entities}
    for location, season, row in crosswalk_rows:
        entity = row["entity"]
        reference_id = row["reference_id"]
        if entity not in entities or reference_id not in entities[entity][season]:
            raise ValueError(f"{location}: crosswalk entry has no independent source record")
        cbbd_id = integer(row["cbbd_id"], 1, location, "cbbd_id")
        if reference_id in crosswalk[entity][season] or cbbd_id in mapped_ids[entity][season]:
            raise ValueError(f"{location}: duplicate crosswalk ID for {entity} in season {season}")
        crosswalk[entity][season][reference_id] = cbbd_id
        mapped_ids[entity][season].add(cbbd_id)

    reference = {}
    for season in seasons:
        classified = {field: [] for field in DIVISION_FIELDS.values()}
        team_lookup = crosswalk["team"][season]
        game_lookup = crosswalk["game"][season]
        for team_id, cbbd_id in team_lookup.items():
            classified[DIVISION_FIELDS[membership[season][team_id]]].append(cbbd_id)
        if not classified["division_i_team_ids"] or not results[season]:
            raise ValueError(f"Season {season} requires mapped D1 membership and completed results.")
        games = []
        for game_id, (game_date, home, away, home_points, away_points) in sorted(
            results[season].items()
        ):
            divisions = frozenset(membership[season].get(team) for team in (home, away))
            games.append({
                "reference_game_id": game_id,
                "cbbd_game_id": game_lookup.get(game_id),
                "matchup": REFERENCE_MATCHUPS.get(divisions, "unknown_membership"),
                "date": game_date.isoformat(),
                "participants": [[team_lookup.get(home), home_points],
                                 [team_lookup.get(away), away_points]],
            })
        reference[str(season)] = {
            "membership_source": f"{membership_source} (CSV SHA-256 {membership_hash})",
            **{field: sorted(ids) for field, ids in classified.items()},
            "final_schedule": {
                "source": f"{results_source} (CSV SHA-256 {result_hash})",
                "games": games,
            },
            "crosswalk_sha256": crosswalk_hash,
            "unmapped_division_i_teams": sum(
                division == "D1" and team_id not in team_lookup
                for team_id, division in membership[season].items()
            ),
        }
    return reference


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--membership", required=True, type=Path, help="Reviewed membership CSV")
    parser.add_argument("--results", required=True, type=Path, help="Independent completed-game CSV")
    parser.add_argument("--crosswalk", required=True, type=Path, help="Reviewed local ID mappings")
    parser.add_argument("--membership-source", required=True, help="Source URL and snapshot version")
    parser.add_argument("--results-source", required=True, help="Source URL, snapshot version and scope")
    parser.add_argument("--start-season", type=int, default=FIRST_SEASON, help="First ending year")
    parser.add_argument("--end-season", type=int, default=LAST_SEASON, help="Last ending year")
    parser.add_argument("--output", required=True, type=Path, help="New reference JSON file")
    args = parser.parse_args()
    if not 2 <= args.start_season <= args.end_season <= 9999:
        parser.error("Use an ordered, inclusive range of ending years from 2 through 9999.")

    try:
        reference = build_reference(
            args.membership, args.results, args.crosswalk,
            range(args.start_season, args.end_season + 1),
            args.membership_source, args.results_source,
        )
        descriptor = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as output:
            output.write(json.dumps(reference, indent=2) + "\n")
    except (OSError, ValueError, csv.Error) as error:
        print(f"Could not build reference. {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
