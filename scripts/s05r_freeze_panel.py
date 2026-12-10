"""Freeze the S05R.02 provider-proxy panel using the read-only CBBD cache."""

import argparse
from collections import Counter
from datetime import timedelta
from pathlib import Path
import stat

from scripts.cbbd_cache import CbbdCache, canonical_json, require_private
from scripts.check_cbbd_coverage import API_ORIGIN, RESULT_CAP, CbbdClient, fetch_season, valid_id
from scripts.cbbd_normalization import utc_time


PANEL = ("Duke", "Texas A&M", "Gonzaga", "Saint Mary's", "VCU", "Vermont")
SEASONS = (2017, 2018, 2021, 2022, 2024, 2025)
FOCAL_SEASONS = (2018, 2022, 2025)


def select_finals(games, team_ids):
    finals = {}
    for game in games:
        if game.get("status") != "final":
            continue
        if not team_ids.intersection((game.get("homeTeamId"), game.get("awayTeamId"))):
            continue
        game_id = game.get("id")
        if not valid_id(game_id) or (game_id in finals and finals[game_id] != game):
            raise ValueError("Panel schedule has an invalid ID or conflicting final revisions.")
        finals[game_id] = game
    return finals


def select_cutoffs(games):
    ordered = sorted(games, key=lambda game: (
        utc_time(game.get("startDate")) is None, utc_time(game.get("startDate")), game["id"],
    ))
    conference = [game for game in ordered if game.get("conferenceGame") is True]
    for slot, game in (
        ("first_final", next(iter(ordered), None)),
        ("first_conference_final", next(iter(conference), None)),
        ("last_final", ordered[-1] if ordered else None),
    ):
        if game is None:
            yield {"slot": slot, "game_id": None, "cached_cutoff_proxy_utc": None}
            continue
        tip = utc_time(game.get("startDate"))
        if game.get("startTimeTbd") is not False:
            tip = None
        yield {
            "slot": slot,
            "game_id": game["id"],
            "cached_cutoff_proxy_utc": (tip - timedelta(minutes=60)).isoformat() if tip else None,
        }


def freeze(cache):
    client = CbbdClient("", cache, offline=True)
    manifest = {"schema": "bballbayes-s05r02-panel-v1", "profile": "provider-proxy", "seasons": {}}
    for season in SEASONS:
        start = len(client.captures)
        teams = client.get("/teams", season=season)
        school_ids = {}
        for school in PANEL:
            matches = [row.get("id") for row in teams if row.get("school") == school]
            if len(matches) != 1 or not valid_id(matches[0]):
                raise ValueError(f"Expected one exact match for {school} in {season}.")
            school_ids[school] = matches[0]
        if len(set(school_ids.values())) != len(PANEL):
            raise ValueError(f"Panel team IDs collide in {season}.")
        games = fetch_season(client, "/games", season)
        boxes = fetch_season(client, "/games/teams", season)
        if any(row.get("season") != season for row in (*games, *boxes)):
            raise ValueError("Cached schedule or team boxes contain an unexpected ending year.")
        finals = select_finals(games, set(school_ids.values()))
        panel_games = {school: [] for school in PANEL}
        for game in finals.values():
            side_ids = {game.get("homeTeamId"), game.get("awayTeamId")}
            for school, team_id in school_ids.items():
                if team_id in side_ids:
                    panel_games[school].append(game)
        box_counts = Counter((box.get("gameId"), box.get("teamId")) for box in boxes)
        captures = []
        for capture_id, endpoint, row_count in client.captures[start:]:
            params, retrieved_at, digest = cache.connection.execute(
                "SELECT params_json, retrieved_at_utc, payload_sha256 FROM captures "
                "WHERE id = ? AND source = ? AND endpoint = ?", (capture_id, API_ORIGIN, endpoint),
            ).fetchone()
            captures.append({
                "id": capture_id, "endpoint": endpoint, "params_json": params,
                "retrieved_at_utc": retrieved_at, "sha256": digest,
                "used_for_reference": endpoint == "/teams" or row_count < RESULT_CAP,
            })
        manifest["seasons"][season] = {
            "captures": captures,
            "panel": {
                school: {
                    "team_id": team_id,
                    "finals": [
                        [game["id"], box_counts[game["id"], team_id]]
                        for game in sorted(panel_games[school], key=lambda row: row["id"])
                    ],
                    "cutoff_slots": list(select_cutoffs(panel_games[school]))
                    if season in FOCAL_SEASONS else [],
                }
                for school, team_id in school_ids.items()
            },
        }
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    output_dir = args.output.parent.resolve()
    git_markers = [parent / ".git" for parent in (output_dir, *output_dir.parents)]
    if any(marker.is_file() or (marker / "HEAD").is_file() for marker in git_markers):
        parser.error("Write the private manifest outside Git worktrees.")
    require_private(output_dir, stat.S_IFDIR)
    cache = CbbdCache(args.cache_dir, offline=True)
    try:
        manifest = freeze(cache)
    finally:
        cache.close()
    with (output_dir / args.output.name).open("x", encoding="utf-8") as output:
        output.write(canonical_json(manifest) + "\n")


if __name__ == "__main__":
    main()
