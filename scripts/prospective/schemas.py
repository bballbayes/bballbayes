"""Version-1 structural checks for fields used by the prospective collector."""

import math

from scripts.prospective.contracts import ScopedSchemaViolation, integer, parse_stamp


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def nonnegative(value):
    return number(value) and value >= 0


def count(value):
    return integer(value, 0)


def text(value):
    return isinstance(value, str) and bool(value.strip())


def optional(check):
    return lambda value: value is None or check(value)


def mapping(value):
    return isinstance(value, dict)


def array_of(check):
    return lambda value: isinstance(value, list) and all(check(item) for item in value)


def clock_time(value):
    try:
        parse_stamp(value)
    except ValueError:
        return False
    return True


def record(**fields):
    return lambda value: mapping(value) and all(key in value and check(value[key]) for key, check in fields.items())


SIDE = {
    "team": text,
    "opponent": text,
    "isHome": lambda value: type(value) is bool,
    "gameMinutes": optional(nonnegative),
}
STATS = record(
    points=record(total=optional(count)),
    fieldGoals=record(made=optional(count), attempted=optional(count)),
    freeThrows=record(made=optional(count), attempted=optional(count)),
    rebounds=record(offensive=optional(count)),
    turnovers=record(total=optional(count)),
)
PLAYER = record(athleteId=integer, points=optional(count), minutes=optional(nonnegative))
ATHLETE = record(id=integer, name=text)
STINT = record(period=count, secondsRemaining=nonnegative, teamPoints=count, opponentPoints=count)


def lineup(value):
    return array_of(ATHLETE)(value) and len(value) == 5 and len({item["id"] for item in value}) == 5


def shot(value):
    if not isinstance(value, dict):
        return False
    location = value.get("location")
    return location is None or record(x=number, y=number)(location)


CHECKS = {
    "/games": record(
        startTimeTbd=lambda value: type(value) is bool,
        homePoints=optional(count), awayPoints=optional(count),
    ),
    "/games/teams": record(**SIDE, teamStats=STATS, opponentStats=STATS),
    "/games/players": record(**SIDE, players=array_of(PLAYER)),
    "/teams/roster": record(teamId=integer, team=text, players=array_of(record(id=integer, name=text))),
    "/ratings/history": record(
        teamId=integer, series=lambda value: value in ("published", "replay"), games=count,
        offensiveRating=optional(number), defensiveRating=optional(number),
        netRating=optional(number), srs=optional(number),
    ),
    "/plays/game": record(
        id=integer, gameStartDate=clock_time, playType=text, period=count, clock=text, secondsRemaining=count,
        homeScore=count, awayScore=count, participants=array_of(ATHLETE), onFloor=array_of(ATHLETE),
        shotInfo=shot, wallclock=optional(clock_time),
    ),
    "/substitutions/game": record(athleteId=integer, subIn=optional(STINT), subOut=optional(STINT)),
    "/lineups/game": record(
        idHash=text, athletes=lineup, totalSeconds=nonnegative, teamStats=mapping, opponentStats=mapping,
    ),
    "/recruiting/players": record(id=integer, name=text, stars=optional(count), rating=optional(number)),
    "/recruiting/teams": record(teamId=integer, ranking=count, rating=optional(number)),
    "/recruiting/portal": record(
        id=integer, firstName=text, lastName=text, origin=optional(mapping), destination=optional(mapping),
    ),
}


def check_rows(route, rows):
    if any(not CHECKS[route](row) for row in rows):
        raise ScopedSchemaViolation("Response failed its pinned endpoint field checks.")
