"""Frozen season-positive historical queries and the first bounded batch."""

from dataclasses import asdict, dataclass
from datetime import date, datetime, time, timedelta
import re
from urllib.parse import urlencode

from scripts.prospective.contracts import Rejected, ScopedSchemaViolation, ScopeViolation, UTC, digest, integer, parse_stamp, stamp
from scripts.prospective.configuration import exact_fields
from scripts.prospective.contracts import CLASS_ROUTES, RATINGS, ROSTER, WINDOW_CAPS
from scripts.prospective.schemas import check_rows

YEARS = range(2017, 2026)
PARTITION = "historical-2017-2025"
DIRECTORY = "/teams/directory"
WINDOW_ROUTES = {"/games/teams", "/games/players"}
ROUTES = (*sorted(WINDOW_ROUTES), ROSTER, DIRECTORY, RATINGS, *CLASS_ROUTES)
EXTRA_ROUTES = (DIRECTORY,)
MAX_DEPTH = 8
MAX_ATTEMPTS = 2000
WORKSPACE_BYTES = 6 * 1024**3
CURRENT_FLOOR = 7_224
HEX = re.compile(r"[0-9a-f]{64}")
FIRST_BATCH = "historical-core-bulk-v1"
TICK = timedelta(milliseconds=1)
EXTENT = timedelta(days=31)


@dataclass(frozen=True)
class Query:
    route: str
    season: int
    start: str = ""
    stop: str = ""

    def __post_init__(self):
        if self.route not in ROUTES or type(self.season) is not int or self.season not in YEARS:
            raise ScopeViolation("Historical routes require an explicit development season.")
        lower = datetime(self.season - 1, 7, 1, tzinfo=UTC)
        upper = datetime(self.season, 7, 1, tzinfo=UTC)
        if self.route in WINDOW_ROUTES:
            start, stop = parse_stamp(self.start), parse_stamp(self.stop)
            if (not lower <= start < stop <= upper or stop - start > EXTENT
                    or start.microsecond % 1000 or stop.microsecond % 1000):
                raise ScopeViolation("Historical time window escapes the reviewed season or span.")
        elif self.route == RATINGS:
            when = date.fromisoformat(self.start)
            if self.stop or self.start != when.isoformat() or not lower.date() <= when < upper.date():
                raise ScopeViolation("Ratings date escapes the reviewed historical season.")
        elif self.start or self.stop:
            raise ScopeViolation("Season-wide operations accept no date parameters.")

    @property
    def params(self):
        if self.route in CLASS_ROUTES:
            return {"year": self.season}
        params = {"season": self.season}
        if self.route == RATINGS:
            params["date"] = self.start
        elif self.route in WINDOW_ROUTES:
            params.update(startDateRange=parse_stamp(self.start).isoformat(timespec="milliseconds"),
                          endDateRange=(parse_stamp(self.stop) - TICK).isoformat(timespec="milliseconds"))
        return params

    @property
    def target(self):
        return f"{self.route}?{urlencode(sorted(self.params.items()))}"

    @property
    def request(self):
        return self

    def split(self):
        if self.route not in WINDOW_ROUTES:
            raise Rejected("The route has no reviewed safe subdivision.")
        start, stop = parse_stamp(self.start), parse_stamp(self.stop)
        cut = start + ((stop-start)//TICK//2) * TICK
        if cut <= start:
            raise Rejected("The smallest reviewed window is still saturated.")
        return (Query(self.route, self.season, self.start, stamp(cut)),
                Query(self.route, self.season, stamp(cut), self.stop))


@dataclass(frozen=True)
class AccountQuery:
    route: str = "/info"
    target: str = "/info"

    @property
    def params(self):
        return {}

    @property
    def request(self):
        return self


def day_window(route, season, day):
    start = datetime.combine(date.fromisoformat(day), time.min, UTC)
    return Query(route, season, stamp(start), stamp(start + timedelta(days=1)))


def read_plan(document):
    exact_fields(document, ("batch", "partition", "scope_sha256", "contract_sha256", "queries", "sentinels"))
    if (document["batch"] != FIRST_BATCH or document["partition"] != PARTITION
            or not all(isinstance(document[k], str) and HEX.fullmatch(document[k])
                       for k in ("scope_sha256", "contract_sha256"))
            or not isinstance(document["queries"], list) or not isinstance(document["sentinels"], list)):
        raise Rejected("A frozen historical batch and private source pins are required.")
    queries = tuple(Query(**exact_fields(row, ("route", "season", "start", "stop"))) for row in document["queries"])
    sentinels = tuple(document["sentinels"])
    eras = lambda q: (q.route, (q.season >= 2022) - (q.season <= 2019))
    expected = dict.fromkeys(eras(query) for query in queries)
    for index, query in enumerate(queries):
        key = eras(query)
        if expected[key] is None:
            expected[key] = index
    if (not queries or len(queries) + 2 > MAX_ATTEMPTS or len(set(queries)) != len(queries)
            or not all(type(value) is int for value in sentinels)
            or sentinels != tuple(sorted(expected.values()))):
        raise Rejected("The batch requires one sentinel per represented route and era.")
    return queries, sentinels


def inventory(scope, contract_sha256):
    if scope.get("season_range") != [2017, 2025] or set(scope.get("season_inventory", {})) != set(map(str, YEARS)):
        raise ScopeViolation("Expected the nine-season private development inventory.")
    queries = set()
    for season in YEARS:
        entry = scope["season_inventory"][str(season)]
        games = entry["provider_proxy_final_dates"]
        if not games:
            raise Rejected("A positive schedule baseline is required.")
        for route, fields in (
            ("/games/teams", ("missing_team_box_sides",)),
            ("/games/players", ("empty_player_box_sides", "missing_player_box_sides")),
        ):
            queries.update(day_window(route, season, games[str(game)])
                           for field in fields for game, _ in entry[field])
        if entry["missing_or_empty_roster_program_ids"]:
            queries.add(Query(ROSTER, season))
        queries.update(Query(route, season) for route in (DIRECTORY, *CLASS_ROUTES))
        days = [date.fromisoformat(value) for value in games.values()]
        day, stop = min(days), max(days)
        while day <= stop:
            queries.add(Query(RATINGS, season, day.isoformat()))
            day += timedelta(days=1)
    ordered = sorted(queries, key=lambda q: (q.route not in WINDOW_ROUTES and q.route != ROSTER,
                                              q.route == RATINGS, q.season, q.route, q.start))
    groups = {}
    for index, q in enumerate(ordered):
        groups.setdefault((q.route, (q.season >= 2022) - (q.season <= 2019)), index)
    document = {"batch": FIRST_BATCH, "partition": PARTITION, "scope_sha256": digest(scope),
                "contract_sha256": contract_sha256, "queries": [asdict(q) for q in ordered],
                "sentinels": sorted(groups.values())}
    read_plan(document)
    return document


class HistoricalScopeViolation(ScopeViolation):
    def __init__(self, reason):
        super().__init__("Historical game side escapes the positive schedule or window.")
        self.reason = reason


def final_side(row, games, begin, end, nonfinal):
    if not integer(row.get("gameId")) or not integer(row.get("teamId")):
        raise HistoricalScopeViolation("invalid-side-id")
    try:
        tip = parse_stamp(row.get("startDate"))
    except (ValueError, OverflowError):
        raise HistoricalScopeViolation("invalid-utc-tip") from None
    if not begin <= tip < end:
        raise HistoricalScopeViolation("outside-window")
    game_id = str(row["gameId"])
    if game_id in games:
        if games[game_id] != tip.date().isoformat():
            raise HistoricalScopeViolation("final-date-mismatch")
        return True
    entry = nonfinal.get(f"{row['season']}/{game_id}")
    if entry is None:
        raise HistoricalScopeViolation("game-outside-positive-schedule")
    expected, home, away, status = entry
    if (expected != stamp(tip) or status not in ("scheduled", "postponed", "cancelled")
            or not integer(home) or not integer(away) or home == away
            or not integer(row.get("opponentId")) or type(row.get("isHome")) is not bool
            or (row["teamId"], row["opponentId"]) != ((home, away) if row["isHome"] else (away, home))):
        raise HistoricalScopeViolation("nonfinal-side-mismatch")
    return False


def validate_response(query, document, scope, *, nonfinal=None):
    """Validate explicit scope before retaining any provider payload."""
    if query.route == DIRECTORY:
        if (not isinstance(document, dict) or type(document.get("season")) is not int
                or document["season"] != query.season):
            raise ScopeViolation("Directory season is absent or outside the request.")
        if set(document) != {"season", "seasonLabel", "teams", "conferences"}:
            raise Rejected("Unexpected directory envelope.")
        if not all(isinstance(document.get(field), list) and all(isinstance(row, dict) for row in document[field])
                   for field in ("teams", "conferences")):
            raise Rejected("Historical directory shape did not verify.")
        if any("season" in row or "year" in row for key in ("teams", "conferences") for row in document[key]):
            raise ScopeViolation("Unexpected nested season in directory.")
        if not isinstance(document.get("seasonLabel"), str):
            raise ScopedSchemaViolation("Historical directory season label is invalid.")
        names = ("sourceId", "mascot", "abbreviation", "displayName", "shortDisplayName")
        for row in document["teams"]:
            exact_fields(row, ("id", "school", "conferenceId", *names))
            if (not integer(row["id"]) or not integer(row["conferenceId"], 0)
                    or not isinstance(row["school"], str)
                    or any(row[key] is not None and not isinstance(row[key], str) for key in names)):
                raise ScopedSchemaViolation("Historical directory team shape did not verify.")
        for row in document["conferences"]:
            exact_fields(row, ("id", "name", "abbreviation"))
            if not integer(row["id"], 0) or not all(isinstance(row[key], str) for key in ("name", "abbreviation")):
                raise ScopedSchemaViolation("Historical directory conference shape did not verify.")
        return document["teams"], False
    if not isinstance(document, list) or not all(isinstance(row, dict) for row in document):
        raise Rejected("Historical endpoint requires an array of records.")
    field = "year" if query.route in CLASS_ROUTES else "season"
    if any(type(row.get(field)) is not int or row[field] != query.season for row in document):
        raise ScopeViolation("Historical response included unapproved or unproven season data.")
    rows = document
    if query.route in WINDOW_ROUTES:
        games = scope["season_inventory"][str(query.season)]["provider_proxy_final_dates"]
        begin, end = parse_stamp(query.start), parse_stamp(query.stop)
        # Prove the entire envelope before schema quarantine. Only finals count.
        rows = [row for row in document if final_side(row, games, begin, end, nonfinal or {})]
    if query.route == RATINGS and any(row.get("date") != query.start for row in document):
        raise HistoricalScopeViolation("ratings-date-mismatch")
    check_rows(query.route, document)
    return rows, len(document) >= WINDOW_CAPS.get(query.route, float("inf"))


def projection_metadata(query, document, rows):
    if query.route == DIRECTORY:
        return {"conference_rows": len(document["conferences"])}
    if query.route in WINDOW_ROUTES and len(document) != len(rows):
        positions = {id(row): i for i, row in enumerate(document)}
        return {"excluded_nonfinal": len(document) - len(rows),
                "source_ordinals": [positions[id(row)] for row in rows]}
    return {}


def verify_projection(query, result, document, rows):
    keys = ("conference_rows", "excluded_nonfinal", "source_ordinals")
    if {k: result[k] for k in keys if k in result} != projection_metadata(query, document, rows):
        raise Rejected("Historical projection does not reproduce the original receipt.")
