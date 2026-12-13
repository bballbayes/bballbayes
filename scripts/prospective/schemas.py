"""Version-1 structural checks for fields used by the prospective collector."""

from sys import float_info

from scripts.prospective.contracts import ScopedSchemaViolation, integer, parse_stamp


def number(value):
    return type(value) in (int, float) and -float_info.max <= value <= float_info.max


def nonnegative(value):
    return number(value) and value >= 0


def count(value):
    return integer(value, 0)


def string(value):
    return isinstance(value, str)


def text(value):
    return string(value) and bool(value.strip())


def int32(value):
    return integer(value, -(1 << 31)) and value < (1 << 31)


def nullable(check):
    return lambda value: value is None or check(value)


def boolean(value):
    return type(value) is bool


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
    "isHome": boolean,
    "gameMinutes": nullable(nonnegative),
}
# Box count fields are published as nullable doubles.
BOX_COUNT = nullable(nonnegative)
STATS = record(
    points=record(total=BOX_COUNT),
    fieldGoals=record(made=BOX_COUNT, attempted=BOX_COUNT),
    freeThrows=record(made=BOX_COUNT, attempted=BOX_COUNT),
    rebounds=record(offensive=BOX_COUNT),
    turnovers=record(total=BOX_COUNT),
)
PLAYER = record(athleteId=integer, points=BOX_COUNT, minutes=nullable(nonnegative))
ATHLETE = record(id=integer, name=text)
FLOOR_ATHLETE = record(id=integer, name=text, team=text)
SHOT_ATHLETE = record(id=nullable(int32), name=nullable(string))
SHOT_RANGES = {"rim", "jumper", "three_pointer", "free_throw"}
SHOT = record(
    shooter=SHOT_ATHLETE, made=boolean,
    range=lambda value: isinstance(value, str) and value in SHOT_RANGES,
    assisted=boolean, assistedBy=SHOT_ATHLETE,
    location=record(x=nullable(number), y=nullable(number)),
)
STINT = record(period=count, secondsRemaining=count, teamPoints=count, opponentPoints=count)
SHOOTING_FIELDS = {"made": count, "attempted": count, "pct": number}
SHOOTING = record(**SHOOTING_FIELDS)
LINEUP_STATS = record(
    possessions=count, points=count, fieldGoals=SHOOTING, freeThrows=SHOOTING, threePointers=SHOOTING,
    twoPointers=record(**SHOOTING_FIELDS, jumpers=SHOOTING, layups=SHOOTING, dunks=SHOOTING, tipIns=SHOOTING),
    fourFactors=record(freeThrowRate=number, offensiveReboundPct=number, turnoverRatio=number,
                       effectiveFieldGoalPct=number),
)
TRANSFER_SIDE = record(id=nullable(int32), name=nullable(string), conference=nullable(string))


def lineup(value):
    return array_of(ATHLETE)(value) and len(value) == 5 and len({item["id"] for item in value}) == 5


CHECKS = {
    "/games": record(startTimeTbd=boolean, homePoints=nullable(count), awayPoints=nullable(count)),
    "/games/teams": record(**SIDE, teamStats=STATS, opponentStats=STATS),
    "/games/players": record(**SIDE, players=array_of(PLAYER)),
    "/teams/roster": record(teamId=integer, team=text, players=array_of(ATHLETE)),
    "/ratings/history": record(
        teamId=integer, series=lambda value: value in ("published", "replay"), games=count,
        offensiveRating=nullable(number), defensiveRating=nullable(number),
        netRating=nullable(number), srs=nullable(number),
    ),
    "/plays/game": record(
        id=integer, gameStartDate=clock_time, playType=text, period=count, clock=text, secondsRemaining=count,
        homeScore=count, awayScore=count, participants=array_of(ATHLETE), onFloor=array_of(FLOOR_ATHLETE),
        shotInfo=nullable(SHOT), wallclock=nullable(clock_time),
    ),
    "/substitutions/game": record(athleteId=integer, subIn=STINT, subOut=STINT),
    "/lineups/game": record(
        idHash=text, athletes=lineup, totalSeconds=nonnegative, teamStats=LINEUP_STATS, opponentStats=LINEUP_STATS,
    ),
    "/recruiting/players": record(id=integer, name=text, stars=count, rating=number),
    "/recruiting/teams": record(teamId=integer, ranking=count, rating=number),
    "/recruiting/portal": record(
        id=integer, firstName=text, lastName=text, origin=nullable(TRANSFER_SIDE), destination=nullable(TRANSFER_SIDE),
    ),
}


def check_rows(route, rows):
    if any(not CHECKS[route](row) for row in rows):
        raise ScopedSchemaViolation("Response failed its pinned endpoint field checks.")
