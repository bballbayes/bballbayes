"""Historical CBBD field validation, possession estimation, and timing policy."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import math
import re

POLICY_VERSION = "cbbd-normalization-v1"
FIRST_SEASON = 2017
LAST_SEASON = 2025
DELAYS = (12, 24, 48)
MAX_EXACT_COUNT = (1 << 53) - 1
POSSESSION_DIFFERENCE_THRESHOLD = 10
INPUT_PATHS = {
    "fga": ("fieldGoals", "attempted"),
    "orb": ("rebounds", "offensive"),
    "turnovers": ("turnovers", "total"),
    "fta": ("freeThrows", "attempted"),
}
EXHIBITION = re.compile(r"\b(exhibitions?|scrimmages?)\b", re.IGNORECASE)
TIMING_EXCEPTION = re.compile(r"\b(postpon\w*|resum\w*|suspend\w*|cancel\w*|abandon\w*)\b", re.IGNORECASE)
ADMIN_RESULT = re.compile(r"\b(forfeit\w*|vacat\w*|no[ -]contest)\b", re.IGNORECASE)


def utc_time(value):
    if isinstance(value, str):
        try:
            result = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if result.tzinfo is not None:
                return result.astimezone(timezone.utc)
        except (ValueError, OverflowError):
            pass
    return None


def utc_text(value):
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds") if value is not None else None


def valid_id(value):
    return type(value) is int and value > 0


def integer_count(value):
    return type(value) is int and 0 <= value <= MAX_EXACT_COUNT or (
        type(value) is float and 0 <= value <= MAX_EXACT_COUNT and value.is_integer()
    )


def finite_number(value):
    return (type(value) is int and abs(value) <= MAX_EXACT_COUNT
            or type(value) is float and math.isfinite(value))


def nested(row, *path):
    for key in path:
        row = row.get(key) if isinstance(row, dict) else None
    return row


@dataclass(frozen=True)
class Timing:
    """The availability of one exact version or a value derived from several."""

    verified_by: datetime | None = None
    proxy_completion: datetime | None = None
    documented_completion: datetime | None = None

    def eligible_at(self, mode, delay):
        if mode == "verified":
            return self.verified_by
        completion = self.documented_completion or self.proxy_completion
        return completion + timedelta(hours=delay) if completion is not None else None

    def permitted(self, mode, as_of, delay):
        if as_of is None:
            return True
        eligible_at = self.eligible_at(mode, delay)
        return eligible_at is not None and eligible_at <= as_of

    def as_json(self):
        return {
            "verified_available_by_utc": utc_text(self.verified_by),
            "verified_source_available_at_utc": None,
            "documented_completion_utc": utc_text(self.documented_completion),
            "proxy_completion_utc": utc_text(self.proxy_completion),
            "retrospective_eligible_at_utc": {
                str(delay): utc_text(self.eligible_at("retrospective", delay)) for delay in DELAYS
            },
        }

    def with_inputs(self, *observed_at):
        verified_by = None
        if self.verified_by is not None and all(value is not None for value in observed_at):
            verified_by = max((self.verified_by, *observed_at))
        return Timing(verified_by, self.proxy_completion, self.documented_completion)


def availability(tip, observed_at, *, proxy_allowed, documented_completion=None):
    verified_by = observed_at
    if observed_at is not None and any(
        value is not None and observed_at < value for value in (tip, documented_completion)
    ):
        verified_by = None
    proxy = None
    if proxy_allowed and tip is not None and documented_completion is None:
        proxy = tip + timedelta(hours=6)
    return Timing(verified_by, proxy, documented_completion)


def score_is_valid(scores):
    return all(integer_count(score) for score in scores) and scores[0] != scores[1]


def game_facts(row, observed_at):
    flags = []
    status = row.get("status")
    status = status if isinstance(status, str) and status else None
    teams = (row.get("homeTeamId"), row.get("awayTeamId"))
    teams = tuple(team if valid_id(team) else None for team in teams)
    resolved = None not in teams and teams[0] != teams[1]
    if not resolved:
        flags.append("unresolved_participants")
    tip = utc_time(row.get("startDate"))
    season = row["season"]
    window_start = datetime(season - 1, 7, 1, tzinfo=timezone.utc)
    window_end = datetime(season, 7, 1, tzinfo=timezone.utc)
    outside_season = tip is not None and not window_start <= tip < window_end
    if outside_season:
        flags.append("tip_outside_season")
        tip = None
    reliable_tip = tip if row.get("startTimeTbd") is False else None
    if reliable_tip is None:
        flags.append("unverified_tip")
    phase = row.get("seasonType")
    phase = phase if phase in ("regular", "postseason") else None
    notes = " ".join(value for key in ("gameNotes", "tournament", "gameType", "seasonType")
                     if isinstance(value := row.get(key), str))
    exhibition = bool(EXHIBITION.search(notes))
    if exhibition:
        flags.append("exhibition_or_scrimmage")
    if phase is None:
        flags.append("unverified_competition_phase")
    admin = bool(ADMIN_RESULT.search(notes))
    if admin:
        flags.append("administrative_result_review")
    timing_exception = bool(TIMING_EXCEPTION.search(notes))
    if timing_exception:
        flags.append("completion_timing_review")
    scores = (row.get("homePoints"), row.get("awayPoints"))
    valid_scores = score_is_valid(scores)
    if status == "final" and not valid_scores:
        flags.append("invalid_final_scores")
    if status != "final":
        flags.append("nonfinal_game")
    if status is None:
        flags.append("missing_game_status")
    premature = tip is not None and observed_at is not None and observed_at < tip
    if status == "final" and premature:
        flags.append("final_observed_before_recorded_start")
    final = status == "final" and resolved and valid_scores and not (admin or premature or outside_season)
    timing = (availability(tip, observed_at, proxy_allowed=reliable_tip is not None and not timing_exception)
              if final else Timing())
    if final and timing.proxy_completion is None:
        flags.append("completion_proxy_unavailable")
    return status, teams, reliable_tip, phase, exhibition, scores, final, timing, flags


def field_quality(stats):
    """Normalize only the counts used by the possession estimator."""

    inputs = {}
    flags = set()
    for field, path in INPUT_PATHS.items():
        value = nested(stats, *path)
        inputs[field] = int(value) if integer_count(value) else None
        if inputs[field] is None:
            reason = "missing" if value is None else "invalid"
            flags.add(f"{field}_{reason}")

    for group, field in (
        ("fieldGoals", "fga"), ("twoPointFieldGoals", "fga"),
        ("threePointFieldGoals", "fga"), ("freeThrows", "fta"),
    ):
        made = nested(stats, group, "made")
        attempted = nested(stats, group, "attempted")
        if made is not None and not integer_count(made):
            flags.add(f"{group}_made_invalid")
            inputs[field] = None
        elif integer_count(made) and integer_count(attempted) and made > attempted:
            flags.add(f"{group}_made_exceeds_attempts")
            inputs[field] = None

    estimate_hundredths = None
    if all(value is not None for value in inputs.values()):
        # Integer arithmetic keeps 0.44 exact through subtraction and averaging.
        numerator = 100 * (inputs["fga"] - inputs["orb"] + inputs["turnovers"]) + 44 * inputs["fta"]
        if numerator > 0:
            estimate_hundredths = numerator
        else:
            flags.add("nonpositive_team_possession_estimate")
    return inputs, estimate_hundredths, flags


def reported_possessions(stats):
    value = nested(stats, "possessions")
    if value is None:
        return None, "missing"
    if not finite_number(value):
        return None, "invalid"
    return value, "valid" if value > 0 else "invalid"


def period_duration(row, scores, boxes):
    flags = []
    lines = row.get("homePeriodPoints"), row.get("awayPeriodPoints")
    valid = all(
        isinstance(periods, list) and len(periods) >= 2 and all(integer_count(p) for p in periods)
        and sum(periods) == score for periods, score in zip(lines, scores)
    ) and len(lines[0]) == len(lines[1])
    if not valid:
        return None, None, ["unverified_period_scores", "unverified_duration"]

    overtime = len(lines[0]) - 2
    if any(sum(lines[0][:end]) != sum(lines[1][:end]) for end in range(2, 2 + overtime)):
        return None, None, ["inconsistent_overtime_scores", "unverified_duration"]
    expected = 40 + 5 * overtime
    minutes = [box.get("gameMinutes") if box is not None else None for box in boxes]
    if any(value is None for value in minutes):
        flags.append("missing_game_minutes")
    if any(value is not None and (not integer_count(value) or value != expected) for value in minutes):
        flags.append("inconsistent_game_minutes")
    if flags:
        return overtime, None, [*flags, "unverified_duration"]
    return overtime, expected, []
