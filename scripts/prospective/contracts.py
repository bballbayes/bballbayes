"""Typed requests and response scope checks shared by planning and dispatch."""

from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
import re
from urllib.parse import urlencode

from scripts.cbbd_cache import canonical_json

UTC = timezone.utc
SEASON = 2027
SEASON_START = datetime(2026, 7, 1, tzinfo=UTC)
SEASON_END = datetime(2027, 7, 1, tzinfo=UTC)
PARTITION = "prospective-2027"
WINDOW_CAPS = {"/games": 3000, "/games/teams": 3000, "/games/players": 1000}
GAME_ROUTES = ("/plays/game", "/substitutions/game", "/lineups/game")
CLASS_ROUTES = ("/recruiting/players", "/recruiting/teams")
PORTAL = "/recruiting/portal"
ROSTER = "/teams/roster"
RATINGS = "/ratings/history"
INFO = "/info"
ROUTES = (*WINDOW_CAPS, *GAME_ROUTES, *CLASS_ROUTES, PORTAL, ROSTER, RATINGS, INFO)
GAME_STATUSES = {"scheduled", "in_progress", "final", "postponed", "cancelled"}
MAX_BYTES = 16 * 1024**2


class Rejected(ValueError):
    """Input or evidence failed a fail-closed policy check."""


class ScopeViolation(Rejected):
    """A body may contain data from outside the authorized partition."""


class UnavailableGame(Rejected):
    """An earlier schedule attestation no longer supports postgame work."""


class ScopedSchemaViolation(Rejected):
    """A malformed response whose entire partition scope is known."""


def utc(value):
    if not isinstance(value, datetime) or value.utcoffset() != timedelta(0):
        raise Rejected("An explicit UTC timestamp is required.")
    return value.astimezone(UTC)


def stamp(value):
    return utc(value).isoformat(timespec="microseconds")


def parse_stamp(value):
    if not isinstance(value, str):
        raise Rejected("An explicit UTC timestamp is required.")
    return utc(datetime.fromisoformat(value.replace("Z", "+00:00")))


def decode_json(body):
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise Rejected("Duplicate JSON member.")
        return result

    def invalid_constant(_value):
        raise Rejected("Non-finite JSON number.")

    try:
        return json.loads(body, object_pairs_hook=unique, parse_constant=invalid_constant)
    except (ValueError, UnicodeError, RecursionError):
        raise Rejected("Invalid JSON document.") from None


def integer(value, minimum=1):
    return type(value) is int and value >= minimum


def field_names(value):
    return isinstance(value, tuple) and all(
        isinstance(name, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9]*", name) for name in value
    )


def digest(value):
    return sha256(canonical_json(value).encode("ascii")).hexdigest()


@dataclass(frozen=True)
class Manifest:
    start: datetime
    stop: datetime
    contract_sha256: str
    code_sha256: str
    policy: str
    routes: tuple[str, ...]
    roster_teams: tuple[str, ...] = ()
    portal_cycle: int | None = None
    split_depth: int = 5
    cycle_start: date | None = None
    cycle_stop: date | None = None
    portal_fields: tuple[str, ...] = ()
    portal_team_fields: tuple[str, ...] = ()
    schema_version: str = "foundation"

    def __post_init__(self):
        if self.schema_version not in {"foundation", "cbbd-v1"}:
            raise Rejected("Unknown endpoint schema version.")
        if not SEASON_START <= utc(self.start) < utc(self.stop) <= SEASON_END:
            raise Rejected("Manifest must stay inside the 2027 season envelope.")
        if (not isinstance(self.routes, tuple) or not self.routes
                or len(set(self.routes)) != len(self.routes)
                or not set(self.routes) <= set(ROUTES)
                or not isinstance(self.roster_teams, tuple)
                or any(not isinstance(team, str) or not team.strip() for team in self.roster_teams)
                or type(self.split_depth) is not int or not 0 <= self.split_depth <= 8):
            raise Rejected("Invalid manifest allowlist.")
        if any(not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value)
               for value in (self.contract_sha256, self.code_sha256)):
            raise Rejected("Manifest must pin the contract and code.")
        if not isinstance(self.policy, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", self.policy):
            raise Rejected("Invalid policy identity.")
        if PORTAL in self.routes:
            if (not integer(self.portal_cycle) or self.portal_cycle != SEASON
                    or type(self.cycle_start) is not date or type(self.cycle_stop) is not date
                    or not self.start.date() <= self.cycle_start < self.cycle_stop <= self.stop.date()
                    or not field_names(self.portal_fields) or "year" not in self.portal_fields
                    or not field_names(self.portal_team_fields)):
                raise Rejected("Portal requires an approved 2027 cycle window and field contract.")
        elif (any(value is not None for value in (self.portal_cycle, self.cycle_start, self.cycle_stop))
              or self.portal_fields or self.portal_team_fields):
            raise Rejected("Portal scope supplied without an approved route.")

    def document(self):
        value = asdict(self) | {"partition": PARTITION, "start": stamp(self.start), "stop": stamp(self.stop)}
        if self.cycle_start is not None:
            value.update(cycle_start=self.cycle_start.isoformat(), cycle_stop=self.cycle_stop.isoformat())
        if self.schema_version == "foundation":
            del value["schema_version"]  # Preserve the published S07.P02 manifest identity.
        return value

    @property
    def sha256(self):
        return digest(self.document())


@dataclass(frozen=True)
class Request:
    route: str
    selector: int | None = None
    start: datetime | None = None
    stop: datetime | None = None
    day: date | None = None
    team: str | None = None
    game_id: int | None = None

    def encoded(self):
        value = asdict(self)
        for field in ("start", "stop", "day"):
            if value[field] is not None:
                value[field] = value[field].isoformat()
        return canonical_json({name: data for name, data in value.items() if data is not None})

    @classmethod
    def decode(cls, value):
        fields = decode_json(value)
        if not isinstance(fields, dict) or set(fields) - set(cls.__dataclass_fields__):
            raise Rejected("Unexpected request arguments.")
        try:
            for field in ("start", "stop"):
                if field in fields:
                    fields[field] = parse_stamp(fields[field])
            if "day" in fields:
                fields["day"] = date.fromisoformat(fields["day"])
            return cls(**fields)
        except (ValueError, TypeError):
            raise Rejected("Invalid request shape.") from None

    def bind(self, manifest, lookup_game):
        route = self.route
        if route not in manifest.routes:
            raise Rejected("Route is outside the manifest.")
        params = {}
        game = None
        expected = set()
        if route in WINDOW_CAPS:
            expected = {"selector", "start", "stop"}
            if not manifest.start <= utc(self.start) < utc(self.stop) <= manifest.stop:
                raise Rejected("Window is outside the manifest.")
            # Retain the shared boundary for inclusive provider timestamps.
            upper = min(self.stop, manifest.stop - timedelta(microseconds=1))
            params = {"season": SEASON, "startDateRange": stamp(self.start), "endDateRange": stamp(upper)}
        elif route == RATINGS:
            expected = {"selector", "day"}
            if type(self.day) is not date or not manifest.start.date() <= self.day < manifest.stop.date():
                raise Rejected("Rating date is outside the manifest.")
            params = {"season": SEASON, "date": self.day.isoformat()}
        elif route == ROSTER:
            expected = {"selector"}
            params = {"season": SEASON}
            if self.team is not None:
                expected.add("team")
                if self.team not in manifest.roster_teams:
                    raise Rejected("Team is outside the roster allowlist.")
                params["team"] = self.team
        elif route in (*CLASS_ROUTES, PORTAL):
            expected = {"selector"}
            params = {"year": SEASON}
        elif route in GAME_ROUTES:
            expected = {"game_id"}
            if not integer(self.game_id) or self.game_id > 2147483647:
                raise Rejected("Invalid provider game ID.")
        supplied = {key for key, value in asdict(self).items() if key != "route" and value is not None}
        if supplied != expected or ("selector" in expected and
                                    (type(self.selector) is not int or self.selector != SEASON)):
            raise Rejected("Request arguments do not match the approved partition.")
        if route in GAME_ROUTES:
            game = lookup_game(self.game_id)
            if game is None or game.status != "final" or not manifest.start <= game.tip < manifest.stop:
                raise UnavailableGame("Game is missing an accepted 2027 final schedule observation.")
        path = f"{route}/{self.game_id}" if game else route
        target = f"{path}?{urlencode(sorted(params.items()))}" if params else path
        return BoundRequest(self, target, params, game, manifest.portal_fields,
                            manifest.portal_team_fields, manifest.schema_version)

    def bisect(self):
        middle = self.start + (self.stop - self.start) // 2
        if middle in (self.start, self.stop):
            raise Rejected("Window cannot be split further.")
        return (Request(self.route, SEASON, self.start, middle),
                Request(self.route, SEASON, middle, self.stop))


@dataclass(frozen=True)
class Game:
    game_id: int
    tip: datetime
    home: int
    away: int
    status: str

    @staticmethod
    def identifiers(row):
        ids = (row.get("id"), row.get("homeTeamId"), row.get("awayTeamId"))
        if not all(integer(value) for value in ids) or ids[1] == ids[2]:
            raise ScopeViolation("Schedule identity is unknown.")
        return ids

    @classmethod
    def from_row(cls, row):
        ids = cls.identifiers(row)
        tip = checked_tip(row)
        status = row.get("status")
        if not isinstance(status, str) or status not in GAME_STATUSES:
            raise ScopedSchemaViolation("Schedule status is unknown.")
        return cls(ids[0], tip, ids[1], ids[2], status)


def checked_tip(row):
    try:
        return parse_stamp(row.get("startDate"))
    except ValueError:
        raise ScopeViolation("Response time scope is unknown.") from None


@dataclass(frozen=True)
class BoundRequest:
    request: Request
    target: str
    params: dict
    game: Game | None
    portal_fields: tuple[str, ...]
    portal_team_fields: tuple[str, ...]
    schema_version: str

    @property
    def namespace(self):
        route = self.request.route
        if route == PORTAL:
            return "portal-2027"
        if route in CLASS_ROUTES:
            return "class-2027"
        return "season-2027"

    def validate(self, body, lookup_game):
        rows = decode_json(body)
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise Rejected("Expected an array of records.")
        route = self.request.route
        for row in rows:
            self.check_scope(row, lookup_game)
        if route == "/games":
            identifiers = [Game.from_row(row).game_id for row in rows]
            if len(identifiers) != len(set(identifiers)):
                raise ScopedSchemaViolation("Schedule body contains duplicate game identifiers.")
        if self.schema_version == "cbbd-v1":
            from scripts.prospective.schemas import check_rows
            check_rows(route, rows)
        saturated = route in WINDOW_CAPS and len(rows) >= WINDOW_CAPS[route]
        return rows, saturated

    def check_scope(self, row, lookup_game):
        request = self.request
        route = request.route
        verify_year_labels(row)
        if route in (*CLASS_ROUTES, PORTAL):
            if not ending_year(row.get("year")):
                raise ScopeViolation("Class or portal cycle is unknown.")
            if route == PORTAL:
                self.check_portal_fields(row)
            return
        if route in (*WINDOW_CAPS, ROSTER, RATINGS) and not ending_year(row.get("season")):
            raise ScopeViolation("Response season is unknown.")
        if route in WINDOW_CAPS:
            tip = checked_tip(row)
            if not request.start <= tip <= parse_stamp(self.params["endDateRange"]):
                raise ScopeViolation("Response starts outside the pinned 2027 window.")
            if route == "/games":
                Game.identifiers(row)
            else:
                game_id = row.get("gameId")
                game = lookup_game(game_id) if integer(game_id) else None
                if (game is None or game.tip != tip or not integer(row.get("teamId"))
                        or not integer(row.get("opponentId"))
                        or {row["teamId"], row["opponentId"]} != {game.home, game.away}):
                    raise ScopeViolation("Box does not match an accepted 2027 schedule game.")
        elif route in GAME_ROUTES:
            if (("gameId" in row or route != "/lineups/game")
                    and (not integer(row.get("gameId")) or row["gameId"] != self.game.game_id)):
                raise ScopeViolation("Response game does not match the request.")
            # Neutral plays may have no team. Substitutions and lineups must identify a side.
            team = row.get("teamId")
            if (team is not None or route != "/plays/game") and (
                    not integer(team) or team not in (self.game.home, self.game.away)):
                raise ScopeViolation("Response side does not match the trusted game.")
            for field in ("startDate", "gameStartDate"):
                if field in row and checked_tip({"startDate": row[field]}) != self.game.tip:
                    raise ScopeViolation("Response tip does not match the trusted game.")
        elif route == RATINGS and row.get("date") != request.day.isoformat():
            raise ScopeViolation("Response rating date does not match the request.")
        elif route == ROSTER and request.team is not None and row.get("team") != request.team:
            raise ScopeViolation("Response team does not match the request.")

    def check_portal_fields(self, row):
        if set(row) - set(self.portal_fields):
            raise ScopeViolation("Portal response includes an unapproved field.")
        for key, value in row.items():
            if key in {"origin", "destination"} and value is not None:
                if (not isinstance(value, dict) or set(value) - set(self.portal_team_fields)
                        or any(isinstance(item, (dict, list)) for item in value.values())):
                    raise ScopeViolation("Portal team object is outside its approved field contract.")
            elif isinstance(value, (dict, list)):
                raise ScopeViolation("Portal response includes an unapproved nested object.")


def verify_year_labels(value):
    if isinstance(value, dict):
        for name, child in value.items():
            if name in {"season", "year"} and not ending_year(child):
                raise ScopeViolation("Response explicitly crosses the 2027 partition.")
            if isinstance(child, (dict, list)):
                verify_year_labels(child)
    elif isinstance(value, list):
        for child in value:
            if isinstance(child, (dict, list)):
                verify_year_labels(child)


def ending_year(value):
    # The provider roster schema declares a JSON number rather than an integer.
    return type(value) in (int, float) and value == SEASON
