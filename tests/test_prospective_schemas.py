"""Synthetic checks for the reviewed OpenAPI v1.32.1 response fields."""

from datetime import datetime, timezone
import unittest

from scripts.prospective.contracts import ScopedSchemaViolation
from scripts.prospective.schemas import CHECKS, check_rows


def play_fixture(game_id, tip, **changes):
    """A complete synthetic PlayInfo DTO with nullable values and known game scope."""
    return {
        "id": 1, "sourceId": "fixture-play", "gameId": game_id, "gameSourceId": "fixture-game",
        "gameStartDate": tip.isoformat(), "season": 2027, "seasonType": "regular",
        "gameType": "standard", "tournament": None, "playType": "Fixture",
        "isHomeTeam": None, "teamId": None, "team": None, "conference": None, "teamSeed": None,
        "opponentId": None, "opponent": None, "opponentConference": None, "opponentSeed": None,
        "period": 1, "clock": "19:59", "secondsRemaining": 1199, "homeScore": 0, "awayScore": 0,
        "homeWinProbability": None, "scoringPlay": None, "shootingPlay": None, "scoreValue": None,
        "wallclock": None, "playText": None, "participants": [], "onFloor": [], "shotInfo": None,
    } | changes


def shot_fixture(location):
    return {
        "shooter": {"id": 9, "name": "Fixture shooter"}, "made": False, "range": "jumper",
        "assisted": False, "assistedBy": {"id": None, "name": None}, "location": location,
    }


class ProspectiveSchemaTests(unittest.TestCase):
    def test_play_validates_null_shot_and_independently_nullable_coordinates(self):
        route = "/plays/game"
        play = play_fixture(7, datetime(2026, 12, 6, tzinfo=timezone.utc))
        shots = (
            None, shot_fixture({"x": None, "y": None}), shot_fixture({"x": 13.5, "y": None}),
            shot_fixture({"x": None, "y": 3}), shot_fixture({"x": 0, "y": -2.75}),
        )
        check_rows(route, [play | {"shotInfo": shot} for shot in shots])

        invalid = (
            {key: value for key, value in play.items() if key != "shotInfo"},
            play | {"shotInfo": []},
            play | {"shotInfo": shot_fixture(None)},
            play | {"shotInfo": shot_fixture({"x": None})},
            play | {"shotInfo": shot_fixture({"x": "0", "y": None})},
            play | {"shotInfo": shot_fixture({"x": None, "y": True})},
            play | {"shotInfo": shot_fixture({"x": 1, "y": 2}) | {"assistedBy": None}},
            play | {"onFloor": [{"id": 9, "name": "Fixture player"}]},
        )
        for row in invalid:
            with self.subTest(row=row), self.assertRaises(ScopedSchemaViolation):
                check_rows(route, [row])

    def test_audited_endpoint_subsets_distinguish_valid_nested_values_and_failures(self):
        side = {"team": "Fixture home", "opponent": "Fixture away", "isHome": True, "gameMinutes": None}
        box_stats = {
            "points": {"total": 60.0}, "fieldGoals": {"made": 22.0, "attempted": 43.0},
            "freeThrows": {"made": None, "attempted": None},
            "rebounds": {"offensive": 2.0}, "turnovers": {"total": 4.0},
        }
        stint = {"period": 1, "secondsRemaining": 19, "teamPoints": 40, "opponentPoints": 36}
        shooting = {"made": 0, "attempted": 0, "pct": 0.0}
        lineup_stats = {
            "possessions": 1, "points": 0, "fieldGoals": shooting, "freeThrows": shooting,
            "threePointers": shooting,
            "twoPointers": shooting | {key: shooting for key in ("jumpers", "layups", "dunks", "tipIns")},
            "fourFactors": {key: 0.0 for key in (
                "freeThrowRate", "offensiveReboundPct", "turnoverRatio", "effectiveFieldGoalPct",
            )},
        }
        line = {
            "idHash": "fixture", "athletes": [{"id": i, "name": f"Fixture {i}"} for i in range(1, 6)],
            "totalSeconds": 0.25, "teamStats": lineup_stats, "opponentStats": lineup_stats,
        }
        cases = {
            "/games": ({"startTimeTbd": False, "homePoints": None, "awayPoints": 62}, {"homePoints": "0"}),
            "/games/teams": (side | {"teamStats": box_stats, "opponentStats": box_stats}, {"teamStats": None}),
            "/games/players": (
                side | {"players": [{"athleteId": 12, "points": 4.0, "minutes": None}]},
                {"players": [{"athleteId": 12, "points": False, "minutes": None}]},
            ),
            "/teams/roster": ({"teamId": 22, "team": "Fixture team", "players": []}, {"players": None}),
            "/ratings/history": ({
                "teamId": 22, "series": "published", "games": 0, "offensiveRating": None,
                "defensiveRating": None, "netRating": None, "srs": 0.25,
            }, {"games": True}),
            "/substitutions/game": ({"athleteId": 12, "subIn": stint, "subOut": stint}, {"subOut": None}),
            "/lineups/game": (line, {
                "teamStats": lineup_stats | {"twoPointers": lineup_stats["twoPointers"] | {"tipIns": None}},
            }),
            "/recruiting/players": ({"id": 99, "name": "Fixture recruit", "stars": 0, "rating": 0.0}, {"stars": None}),
            "/recruiting/teams": ({"teamId": 22, "ranking": 1, "rating": 0.0}, {"rating": None}),
            "/recruiting/portal": ({
                "id": 99, "firstName": "Fixture", "lastName": "Transfer",
                "origin": {"id": None, "name": "Fixture team", "conference": None}, "destination": None,
            }, {"origin": {"id": 22, "name": "Fixture team"}}),
        }
        self.assertEqual(set(cases) | {"/plays/game"}, set(CHECKS))
        for route, (row, invalid) in cases.items():
            with self.subTest(route=route):
                check_rows(route, [row])
                with self.assertRaises(ScopedSchemaViolation):
                    check_rows(route, [row | invalid])
                missing = {key: value for key, value in row.items() if key not in invalid}
                with self.assertRaises(ScopedSchemaViolation):
                    check_rows(route, [missing])


if __name__ == "__main__":
    unittest.main()
