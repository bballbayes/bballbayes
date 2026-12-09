"""Run the approved S03.02 provider-proxy benchmarks from the read-only CBBD cache."""

import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from math import sqrt
from pathlib import Path
import sqlite3
from statistics import mean, quantiles

if __package__:
    from . import cbbd_normalization as policy, normalize_cbbd as normalizer
    from .build_development_features import Occurrence, eligible_timing, target_evidence
    from .cbbd_cache import CacheError, CbbdCache, canonical_json
    from .check_cbbd_coverage import DiagnosticError, fetch_season
else:
    import cbbd_normalization as policy
    import normalize_cbbd as normalizer
    from build_development_features import Occurrence, eligible_timing, target_evidence
    from cbbd_cache import CacheError, CbbdCache, canonical_json
    from check_cbbd_coverage import DiagnosticError, fetch_season


FOLDS = (2024, 2025)
RUNS = tuple(("retrospective", delay) for delay in policy.DELAYS) + (("verified", None),)
METHODS = ("naive", "rolling")
BLOCKING_TIMING_FLAGS = {"completion_timing_review", "administrative_result_review"}


def ignore_issue(*_):
    pass


class ObservationOptions(normalizer.Options):
    """Materialize selected records once per capture regime and gate their values per cutoff."""

    def permits(self, timing):
        return True


def roster_captures(connection, season):
    captures = [
        normalizer.Capture(*row) for row in connection.execute(
            """
            SELECT id, endpoint, params_json, retrieved_at_utc, payload_sha256, row_count
            FROM captures
            WHERE source = ? AND method = 'GET' AND endpoint = '/teams' AND params_json = ?
            ORDER BY retrieved_at_utc, id
            """, (normalizer.API_ORIGIN, canonical_json({"season": season})),
        )
    ]
    if not captures or any(capture.time is None or not 0 < capture.count < normalizer.RESULT_CAP
                           for capture in captures):
        raise normalizer.NormalizationError(f"Missing or invalid season-list captures for {season}.")
    rosters = []
    for capture in captures:
        rows = list(normalizer.read_observations(connection, capture))
        roster = {key[0] for _, key, _ in rows if key is not None}
        if len(roster) != len(rows):
            raise normalizer.NormalizationError(f"Invalid or duplicate season-list IDs for {season}.")
        rosters.append((capture.time, roster))
    return captures, sorted(rosters, key=lambda item: item[0])


class Season:
    def __init__(self, connection, year):
        normalizer.Options(year, year).validate()
        self.year = year
        groups, _, _, _, captures = normalizer.load_season(
            connection, year, normalizer.Options(year, year), ignore_issue,
        )
        roster_sources, self.rosters = roster_captures(connection, year)
        self.captures = sorted(captures, key=lambda c: (c.time, c.id))
        self.source_captures = [capture.as_json() for capture in sorted(
            captures + roster_sources, key=lambda c: c.id
        )]
        self.capture_times = sorted({capture.time for capture in captures + roster_sources})
        self.groups = groups

    def regime(self, cutoff):
        return bisect_right(self.capture_times, cutoff)

    def roster(self, mode, cutoff):
        known = [(time, roster) for time, roster in self.rosters if cutoff is None or time <= cutoff]
        if known:
            time = known[-1][0]
            choices = [roster for observed, roster in known if observed == time]
        elif mode == "retrospective":
            choices = [roster for time, roster in self.rosters if time == self.rosters[0][0]]
        else:
            return set()
        return choices[0] if all(roster == choices[0] for roster in choices) else set()

    def view(self, mode, cutoff=None):
        options = ObservationOptions(self.year, self.year, mode, cutoff)
        windows = normalizer.CachedWindows(
            [capture for capture in self.captures if cutoff is None or capture.time <= cutoff]
        )

        def records(endpoint):
            windows.leaves.clear()
            try:
                fetch_season(windows, endpoint, self.year)
            except normalizer.UncachedWindow:
                complete = False
            else:
                complete = True
            groups = self.groups[endpoint]
            present = {
                key for key, versions in groups.items()
                if any(capture.id in windows.leaves for version in versions.values()
                       for capture, _ in version.observations)
            } if complete else set()
            return normalizer.selected_records(groups, present, complete, options, ignore_issue)

        boxes = {key: (version, reason, versions)
                 for key, version, reason, versions in records("/games/teams")}
        games = {}
        for (game_id,), version, reason, versions in records("/games"):
            if version is None:
                games[game_id] = None
                continue
            normalized, _, _ = normalizer.make_game(
                self.year, game_id, version, versions, reason, boxes, options, ignore_issue,
            )
            flag = version.row.get("neutralSite")
            normalized["venue"] = (
                "neutral" if flag is True else "home" if flag is False else "unknown"
            )
            games[game_id] = normalized
        return games, self.roster(mode, cutoff)


def cohort_exclusion(game, roster):
    if game is None:
        return "unresolved_schedule"
    if game["countability"] == "exhibition_or_scrimmage":
        return "exhibition_or_scrimmage"
    if BLOCKING_TIMING_FLAGS.intersection(game["quality_flags"]):
        return "unresolved_timing_or_administrative_result"
    if not game["final_result_valid"]:
        return "no_valid_played_final"
    if not game["scheduled_tip_utc"]:
        return "unknown_tip"
    if game["competition_phase_reported"] not in ("regular", "postseason"):
        return "unresolved_phase"
    if not {game["home_team_id"], game["away_team_id"]} <= roster:
        return "outside_season_list_cohort"
    return None


def training_cutoff(fold):
    return datetime(fold - 1, 7, 1, tzinfo=timezone.utc)


@dataclass
class League:
    games: int = 0
    points: float = 0
    home_games: int = 0
    home_margin: float = 0
    paired_games: int = 0
    paired_points: float = 0
    possessions: float = 0

    def add(self, home, away, venue, possessions):
        self.games += 1
        self.points += home + away
        if venue == "home":
            self.home_games += 1
            self.home_margin += home - away
        if possessions is not None:
            self.paired_games += 1
            self.paired_points += home + away
            self.possessions += possessions

    def priors(self):
        return {
            "scoring_games": self.games,
            "paired_games": self.paired_games,
            "known_home_games": self.home_games,
            "score": self.points / (2 * self.games) if self.games else None,
            "margin_adjustment": self.home_margin / self.home_games if self.home_games else None,
            "pace": self.possessions / self.paired_games if self.paired_games else None,
            "efficiency": self.paired_points / (2 * self.possessions) if self.possessions else None,
        }


def add_training(totals, games, roster, cutoff, mode, delay):
    for game in games.values():
        if (cohort_exclusion(game, roster) is not None
                or policy.utc_time(game["scheduled_tip_utc"]) >= cutoff
                or not eligible_timing(game["outcome_timing"], mode, cutoff, delay)):
            continue
        paired = eligible_timing(game["shared_possession_timing"], mode, cutoff, delay)
        totals.add(game["home_points"], game["away_points"], game["venue"],
                   game["possessions_estimated"] if paired else None)


@dataclass
class TeamHistory:
    games: int = 0
    possessions: float = 0
    points_for: float = 0
    points_against: float = 0

    def add(self, possessions, points_for, points_against):
        self.games += 1
        self.possessions += possessions
        self.points_for += points_for
        self.points_against += points_against

    def rates(self, priors):
        if self.games:
            return (self.possessions / self.games, self.points_for / self.possessions,
                    self.points_against / self.possessions)
        return priors["pace"], priors["efficiency"], priors["efficiency"]


def history_events(games, roster, mode, delay):
    for game_id, game in games.items():
        if cohort_exclusion(game, roster) is not None or game["possessions_estimated"] is None:
            continue
        timing = game["shared_possession_timing"]
        if mode == "verified":
            available = policy.utc_time(timing["verified_available_by_utc"])
        else:
            available = policy.utc_time(timing["retrospective_eligible_at_utc"][str(delay)])
        if available is not None:
            tip = policy.utc_time(game["scheduled_tip_utc"])
            yield max(available, tip + timedelta(microseconds=1)), game_id


def home_shift(venue, priors):
    return priors["margin_adjustment"] / 2 if venue == "home" else 0.0


def point_scores(home, away):
    return {"home": home, "away": away, "margin": home - away, "total": home + away}


def forecasts(home, away, venue, priors):
    result = dict.fromkeys(METHODS)
    # Without observed non-neutral training games there is no fitted venue adjustment.
    if priors["margin_adjustment"] is None and venue == "home":
        return result
    shift = home_shift(venue, priors)
    if priors["score"] is not None:
        result["naive"] = point_scores(priors["score"] + shift, priors["score"] - shift)
    pace_home, offense_home, defense_home = home.rates(priors)
    pace_away, offense_away, defense_away = away.rates(priors)
    if None not in (pace_home, offense_home, defense_home, pace_away, offense_away, defense_away):
        pace = (pace_home + pace_away) / 2
        result["rolling"] = point_scores(
            pace * (offense_home + defense_away) / 2 + shift,
            pace * (offense_away + defense_home) / 2 - shift,
        )
    return result


def ordered_targets(games, roster, year):
    targets = []
    excluded = Counter()
    for game_id, game in games.items():
        reason = cohort_exclusion(game, roster)
        if reason:
            excluded[reason] += 1
            continue
        occurrence = Occurrence(year, game_id, game["home_team_id"], game["away_team_id"],
                                policy.utc_time(game["scheduled_tip_utc"]))
        targets.append((occurrence, game))
    targets.sort(key=lambda item: (item[0].cutoff, item[0].game_id))
    return targets, dict(sorted(excluded.items()))


def predict_targets(season, targets, mode, delay, priors, view_for):
    history = defaultdict(TeamHistory)
    event_index = 0
    active_regime = None
    for target, label in targets:
        regime = season.regime(target.cutoff)
        if regime != active_regime:
            games, roster = view_for(mode, target.cutoff)
            events = sorted(history_events(games, roster, mode, delay))
            # Rebuilding at capture changes removes corrected or deleted records from future history.
            history.clear()
            active_regime, event_index = regime, 0
        while event_index < len(events) and events[event_index][0] <= target.cutoff:
            _, game_id = events[event_index]
            game = games[game_id]
            venue = game["venue"]
            if venue != "home" or priors["margin_adjustment"] is not None:
                shift = home_shift(venue, priors)
                home, away = game["home_points"] - shift, game["away_points"] + shift
                history[game["home_team_id"]].add(game["possessions_estimated"], home, away)
                history[game["away_team_id"]].add(game["possessions_estimated"], away, home)
            event_index += 1

        selected = games.get(target.game_id)
        evidence = target_evidence(target, selected, mode)
        ready = evidence in ("captured_by_cutoff", "reconstructed_schedule")
        if ready and not {target.home_team_id, target.away_team_id} <= roster:
            evidence, ready = "target_season_list_unavailable_or_outside", False
        if ready and (selected["competition_phase_reported"] not in ("regular", "postseason")
                      or BLOCKING_TIMING_FLAGS.intersection(selected["quality_flags"])):
            evidence, ready = "target_phase_or_timing_ineligible", False
        venue = selected["venue"] if ready else None
        home, away = history[target.home_team_id], history[target.away_team_id]
        yield {
            **target.as_json(), "schedule_status": evidence, "venue": venue,
            "quality_flags": ["unknown_venue"] if venue == "unknown" else [],
            "schedule_source": selected["source"] if ready else None,
            "label_source": label["source"],
            "history_games": [home.games, away.games] if ready else None,
            "label": point_scores(label["home_points"], label["away_points"]),
            "predictions": forecasts(home, away, venue, priors) if ready else dict.fromkeys(METHODS),
        }


def distribution(errors):
    if not errors:
        return dict.fromkeys(("mae", "rmse", "bias", "abs_error_quantiles"))
    absolute = list(map(abs, errors))
    percentiles = quantiles(absolute, n=100, method="inclusive") if len(absolute) > 1 else absolute * 99
    return {
        "mae": mean(absolute), "rmse": sqrt(mean(error ** 2 for error in errors)),
        "bias": mean(errors),
        "abs_error_quantiles": {"p50": percentiles[49], "p90": percentiles[89],
                                "p95": percentiles[94], "max": max(absolute)},
    }


def metrics(rows, method):
    errors = {name: [] for name in ("home", "away", "margin", "total")}
    paired_errors = []
    for row in rows:
        prediction = row["predictions"][method]
        if prediction is None:
            continue
        for name in errors:
            errors[name].append(prediction[name] - row["label"][name])
        paired_errors.append((abs(errors["home"][-1]) + abs(errors["away"][-1])) / 2)
    scored = len(paired_errors)
    return {
        "targets": len(rows), "scored": scored, "missing": len(rows) - scored,
        "coverage": scored / len(rows) if rows else None,
        "paired_team_score_mae": mean(paired_errors) if scored else None,
        **{name: distribution(values) for name, values in errors.items()},
    }


def run(cache_dir):
    totals = {(fold, mode, delay): League() for fold in FOLDS for mode, delay in RUNS}
    output = {"schema": "development-baselines-v1", "profile": "provider-proxy",
              "release_eligible": False, "normalization_policy": policy.POLICY_VERSION,
              "source_captures": [], "folds": []}
    with closing(CbbdCache(cache_dir, offline=True)) as cache:
        cache.connection.execute("BEGIN")
        for year in range(policy.FIRST_SEASON, policy.LAST_SEASON + 1):
            season = Season(cache.connection, year)
            output["source_captures"].extend(season.source_captures)
            memo = {}

            def view_for(mode, cutoff):
                key = mode, season.regime(cutoff)
                if key not in memo:
                    # Retain only one regime per mode so many source revisions do not grow memory.
                    for old in list(memo):
                        if old[0] == mode:
                            del memo[old]
                    memo[key] = season.view(mode, cutoff)
                return memo[key]

            if year in FOLDS:
                games, roster = season.view("snapshot")
                if not roster:
                    raise normalizer.NormalizationError(f"Conflicting season lists for {year}.")
                targets, excluded = ordered_targets(games, roster, year)
                fold = {"validation_season": year, "training_seasons": [policy.FIRST_SEASON, year - 1],
                        "fit_cutoff_utc": policy.utc_text(training_cutoff(year)),
                        "label_scope_games": len(games), "excluded_from_cohort": excluded, "runs": []}
                for mode, delay in RUNS:
                    priors = totals[year, mode, delay].priors()
                    rows = list(predict_targets(season, targets, mode, delay, priors, view_for))
                    common = [row for row in rows if all(row["predictions"].values())]
                    fold["runs"].append({
                        "mode": mode, "reporting_delay_hours": delay, "training_priors": priors,
                        "schedule_statuses": dict(Counter(row["schedule_status"] for row in rows)),
                        "unknown_venue_targets": sum(row["venue"] == "unknown" for row in rows),
                        "methods": {method: metrics(rows, method) for method in METHODS},
                        "common_scored": {method: metrics(common, method) for method in METHODS},
                        "forecasts": rows,
                    })
                output["folds"].append(fold)

            for (fold_year, mode, delay), total in totals.items():
                if year < fold_year:
                    cutoff = training_cutoff(fold_year)
                    games, roster = view_for(mode, cutoff)
                    add_training(total, games, roster, cutoff, mode, delay)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir", type=Path, default=normalizer.DEFAULT_CACHE)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        path = args.output.expanduser()
        directory = normalizer.prepare_output(path.parent, args.cache_dir)
        result = run(args.cache_dir)
        with normalizer.private_file(directory / path.name) as stream:
            normalizer.write_record(stream, result)
    except (OSError, ValueError, CacheError, sqlite3.Error, DiagnosticError,
            normalizer.NormalizationError) as error:
        parser.exit(1, f"Could not run development baselines: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
