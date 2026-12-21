"""Positive historical selectors and minimum evidence for private DATA-07 retention."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import urlencode

from scripts.prospective.contracts import (
    CLASS_ROUTES, GAME_ROUTES, RATINGS, ROSTER, UTC, WINDOW_CAPS, Game, Rejected,
    ScopeViolation, checked_tip, integer, parse_stamp, stamp,
)
from scripts.prospective.historical_plan import DIRECTORY, TICK, YEARS, Query, day_window

ROUTES = ("/games", "/teams", DIRECTORY, ROSTER, *CLASS_ROUTES, RATINGS,
          "/games/teams", "/games/players", *GAME_ROUTES)


@dataclass(frozen=True)
class HistoricalQuery(Query):
    game_id: int | None = None

    def __post_init__(self):
        if type(self.season) is not int or self.season not in YEARS or self.route not in ROUTES:
            raise ScopeViolation("Unapproved historical selector.")
        if self.route in GAME_ROUTES:
            if (self.start or self.stop or not integer(self.game_id) or self.game_id >= 2**31
                    or (self.route != "/plays/game" and self.season < 2024)):
                raise ScopeViolation("Invalid historical event selector.")
        elif self.game_id is not None:
            raise ScopeViolation("Unexpected game argument.")
        elif self.route == "/games":
            Query("/games/teams", self.season, self.start, self.stop)
        elif self.route == "/teams":
            Query(ROSTER, self.season, self.start, self.stop)
        else:
            super().__post_init__()

    @property
    def params(self):
        if self.route == "/games":
            return Query("/games/teams", self.season, self.start, self.stop).params
        if self.route in GAME_ROUTES:
            return {}
        return super().params

    @property
    def target(self):
        if self.route in GAME_ROUTES:
            return f"{self.route}/{self.game_id}"
        return f"{self.route}?{urlencode(sorted(self.params.items()))}"

    def split(self):
        if self.route == "/games":
            parts = Query("/games/teams", self.season, self.start, self.stop).split()
            return tuple(HistoricalQuery("/games", self.season, p.start, p.stop) for p in parts)
        return super().split()


def schedules():
    for year in YEARS:
        start = datetime(year - 1, 7, 1, tzinfo=UTC)
        for _ in range(12):
            stop = (start + timedelta(days=32)).replace(day=1)
            yield HistoricalQuery("/games", year, stamp(start), stamp(stop))
            start = stop


def remaining_queries(games):
    for year in YEARS:
        yield HistoricalQuery("/teams", year)
        for route in (DIRECTORY, ROSTER, *CLASS_ROUTES):
            yield Query(route, year)
        dates = [game.tip.date() for (season, _), game in games.items()
                 if season == year and game.status == "final"]
        if dates:
            day, stop = min(dates), max(dates)
            while day <= stop:
                yield Query(RATINGS, year, day.isoformat())
                for route in ("/games/teams", "/games/players"):
                    yield day_window(route, year, day.isoformat())
                day += timedelta(days=1)
    for (year, key), game in sorted(games.items()):
        if game.status == "final":
            for route in GAME_ROUTES:
                if route == "/plays/game" or year >= 2024:
                    yield HistoricalQuery(route, year, game_id=key)


def attest(query, games):
    if type(query) not in (Query, HistoricalQuery):
        raise ScopeViolation("Unknown request type.")
    query.__post_init__()
    if query.route in GAME_ROUTES:
        game = games.get((query.season, query.game_id))
        if not game or game.status != "final" or game.game_id != query.game_id:
            raise ScopeViolation("Event lacks a positive historical final.")
        return game


def year_labels(document, season):
    pending = [document]
    while pending:
        item = pending.pop()
        if isinstance(item, list):
            pending.extend(item)
        elif isinstance(item, dict):
            for key, value in item.items():
                if key in ("season", "year") and (type(value) not in (int, float) or value != season):
                    raise ScopeViolation("Conflicting response partition.")
                if isinstance(value, (dict, list)):
                    pending.append(value)


def scoped_rows(query, document, games):
    """Reject unproven scope across the entire body before any write or schema decision."""
    game = attest(query, games)
    route = query.route
    year_labels(document, query.season)
    if route == DIRECTORY:
        if not isinstance(document, dict) or document.get("season") != query.season:
            raise ScopeViolation("Unproven directory season.")
        return document.get("teams")
    if not isinstance(document, list) or any(not isinstance(row, dict) for row in document):
        raise ScopeViolation("Unproven response envelope.")
    if route in WINDOW_CAPS:
        start, stop = parse_stamp(query.start), parse_stamp(query.stop)
    for row in document:
        # TeamInfo and event payloads may omit season. Their selectors carry the proof.
        if route not in (*GAME_ROUTES, "/teams"):
            field = "year" if route in CLASS_ROUTES else "season"
            if row.get(field) != query.season:
                raise ScopeViolation("Missing season or class year.")
        if route == RATINGS and row.get("date") != query.start:
            raise ScopeViolation("Rating date mismatch.")
        if route in WINDOW_CAPS:
            tip = checked_tip(row)
            if not start <= tip <= stop - TICK:
                raise ScopeViolation("Outside UTC window.")
            if route == "/games":
                game_id, _, _ = Game.identifiers(row)
                if game_id >= 2**31 or any((y, game_id) in games for y in YEARS if y != query.season):
                    raise ScopeViolation("Conflicting historical game identity.")
                continue
            key = row.get("gameId")
            game = games.get((query.season, key)) if integer(key) else None
            if not game or tip != game.tip:
                raise ScopeViolation("Unknown box game or date.")
        if game:
            if route != "/lineups/game" or "gameId" in row:
                if not integer(row.get("gameId")) or row["gameId"] != game.game_id:
                    raise ScopeViolation("Event game mismatch.")
            for key in ("startDate", "gameStartDate"):
                if key in row and checked_tip({"startDate": row[key]}) != game.tip:
                    raise ScopeViolation("Event tip mismatch.")
            for key in ("teamId", "opponentId"):
                value = row.get(key)
                if value is None and (route == "/plays/game" or (key == "opponentId" and route in GAME_ROUTES)):
                    continue
                if not integer(value) or value not in (game.home, game.away):
                    raise ScopeViolation("Team outside schedule.")
            if route in WINDOW_CAPS and (game.status != "final" or "isHome" in row):
                if type(row.get("isHome")) is not bool or row["isHome"] != (row["teamId"] == game.home):
                    raise ScopeViolation("Box orientation mismatch.")
            if row.get("teamId") is not None and row["teamId"] == row.get("opponentId"):
                raise ScopeViolation("Conflicting sides.")
    return document


def classify(query, document, games):
    """Only structural triage. Detailed provider schemas run offline."""
    rows = scoped_rows(query, document, games)
    if query.route == DIRECTORY and (not isinstance(rows, list)
                                     or not isinstance(document.get("conferences"), list)
                                     or not isinstance(document.get("seasonLabel"), str)):
        return "quarantined", 0
    if not rows:
        return "empty", 0
    if len(rows) >= WINDOW_CAPS.get(query.route, float("inf")):
        return "split", len(rows)
    if query.route == "/games":
        try:
            parsed = [Game.from_row(row) for row in rows]
        except Rejected:
            return "quarantined", len(rows)
        if len({game.game_id for game in parsed}) != len(parsed):
            return "quarantined", len(rows)
    keys = {"/teams": "id", DIRECTORY: "id", ROSTER: "teamId", RATINGS: "teamId",
            "/recruiting/players": "id", "/recruiting/teams": "teamId"}
    if query.route in keys and any(not isinstance(row, dict) or not integer(row.get(keys[query.route])) for row in rows):
        return "quarantined", len(rows)
    if query.route in (ROSTER, "/games/players") and any(not isinstance(row.get("players"), list) for row in rows):
        return "quarantined", len(rows)
    return "captured", len(rows)


def load_seed(rows):
    games = {}
    owners = {}
    for year, game_id, tip, home, away, status in rows:
        if (not integer(year) or year not in YEARS or not integer(game_id) or game_id >= 2**31
                or not integer(home) or not integer(away) or home == away
                or status not in ("final", "scheduled", "postponed", "cancelled", "in_progress")
                or game_id in owners):
            raise ScopeViolation("Invalid seed game.")
        when = parse_stamp(tip)
        if not datetime(year-1, 7, 1, tzinfo=UTC) <= when < datetime(year, 7, 1, tzinfo=UTC):
            raise ScopeViolation("Seed date escapes its season.")
        owners[game_id] = year
        games[year, game_id] = Game(game_id, when, home, away, status)
    return games


def add_schedule(games, year, rows):
    for row in rows:
        game = Game.from_row(row)
        if game.game_id >= 2**31 or any((other, game.game_id) in games for other in YEARS if other != year):
            raise ScopeViolation("Conflicting historical game identity.")
        games[year, game.game_id] = game
