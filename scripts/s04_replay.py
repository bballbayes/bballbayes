"""Cutoff replay and fold-start fitting for the S04 point models."""

from dataclasses import dataclass
from itertools import chain
from math import isfinite

if __package__:
    from . import run_development_baselines as s03
    from .s04_ratings import FitError, Game, Ratings, SeasonFit, anchors, fit_venue, matchup
else:
    import run_development_baselines as s03
    from s04_ratings import FitError, Game, Ratings, SeasonFit, anchors, fit_venue, matchup


@dataclass(frozen=True)
class History:
    available: float
    game: Game
    source: dict
    boxes: list


@dataclass(frozen=True)
class Target:
    occurrence: s03.Occurrence
    evidence: str
    venue: str | None
    schedule: dict | None


@dataclass(frozen=True)
class Regime:
    roster: tuple
    history: tuple
    targets: tuple


@dataclass(frozen=True)
class Fold:
    year: int
    mode: str
    delay: int | None
    prefix: tuple
    regimes: tuple


def history_event(game, available):
    return History(available.timestamp(), Game(
        game["home_team_id"], game["away_team_id"], game["venue"] == "home",
        s03.policy.utc_time(game["scheduled_tip_utc"]).timestamp(), game["possessions_estimated"],
        game["home_points"], game["away_points"],
    ), game["source"], game["possession_box_sources"])


def history_rows(games, roster, mode, delay):
    rows = []
    for available, game_id in sorted(s03.history_events(games, roster, mode, delay)):
        game = games[game_id]
        timing = game["outcome_timing"]
        score_available = (timing["verified_available_by_utc"] if mode == "verified"
                           else timing["retrospective_eligible_at_utc"][str(delay)])
        score_time = s03.policy.utc_time(score_available)
        if score_time is not None:
            rows.append(history_event(game, max(score_time, available)))
    return tuple(sorted(rows, key=lambda row: row.available))


def make_label(occurrence, game):
    return {
        **occurrence.as_json(), "score": [game["home_points"], game["away_points"]],
        "possessions": game["possessions_estimated"], "phase": game["competition_phase_reported"],
        "overtime_status": ("unknown" if game["game_minutes"] is None else
                            "overtime" if game["overtime_periods"] else "regulation"),
        "source": game["source"], "box_sources": game["possession_box_sources"],
    }


def make_target(occurrence, selected, roster, mode):
    evidence = s03.target_evidence(occurrence, selected, mode)
    ready = evidence in ("captured_by_cutoff", "reconstructed_schedule")
    if ready and not {occurrence.home_team_id, occurrence.away_team_id} <= roster:
        evidence, ready = "target_season_list_unavailable_or_outside", False
    if ready and (selected["competition_phase_reported"] not in ("regular", "postseason")
                  or s03.BLOCKING_TIMING_FLAGS.intersection(selected["quality_flags"])):
        evidence, ready = "target_phase_or_timing_ineligible", False
    return Target(occurrence, evidence, selected["venue"] if ready else None,
                  selected["source"] if ready else None)


def prepare_fold(seasons, year, mode, delay, view_cache):
    def view(season, cutoff=None):
        key = season.year, "snapshot" if cutoff is None else mode, (
            None if cutoff is None else season.regime(cutoff)
        )
        if key not in view_cache:
            view_cache[key] = season.view(key[1], cutoff)
        return view_cache[key]

    fold_start = s03.training_cutoff(year)
    prefix = []
    for previous in range(s03.policy.FIRST_SEASON, year):
        games, roster = view(seasons[previous], fold_start)
        eligible = (row for row in history_rows(games, roster, mode, delay)
                    if row.available <= fold_start.timestamp())
        prefix.append((tuple(sorted(roster)), tuple(eligible)))

    season = seasons[year]
    games, roster = view(season)
    targets, excluded = s03.ordered_targets(games, roster, year)
    labels = [make_label(occurrence, game) for occurrence, game in targets]
    regimes = []
    current = None
    for occurrence, _ in targets:
        key = season.regime(occurrence.cutoff)
        if current != key:
            games, roster = view(season, occurrence.cutoff)
            history = history_rows(games, roster, mode, delay)
            regimes.append((tuple(sorted(roster)), history, []))
            current = key
        regimes[-1][2].append(make_target(occurrence, games.get(occurrence.game_id), roster, mode))
    return Fold(year, mode, delay, tuple(prefix), tuple(
        Regime(teams, history, tuple(group)) for teams, history, group in regimes
    )), labels, excluded


def fit_prefix(solver, fold, recipe, venue_cache=None):
    prefix = [(roster, [row.game for row in history]) for roster, history in fold.prefix]
    all_history = list(chain.from_iterable(games for _, games in prefix))
    if not all_history:
        return None, None, None, {"unavailable": "no_eligible_fold_prefix"}
    league = anchors(all_history)
    p0, r0 = league
    if p0 <= 0 or r0 <= 0:
        return None, None, None, {"unavailable": "nonpositive_league_anchor"}

    key = recipe.family, recipe.ridge
    if venue_cache is not None and key in venue_cache:
        venue, evidence = venue_cache[key]
    else:
        venue, evidence = fit_venue(solver, prefix, league, recipe)
        if venue_cache is not None:
            venue_cache[key] = venue, evidence
    audit = {"venue": evidence, "terminal": []}
    previous = None
    if recipe.retention:
        for year, (roster, games) in enumerate(prefix, start=s03.policy.FIRST_SEASON):
            if not games:
                previous = None
                continue
            reference_time = max(game.tip for game in games)
            fit = SeasonFit(solver, roster, league, recipe, venue, previous, len(games), reference_time)
            for game in games:
                fit.add(game)
            pace, rates = fit.fit(reference_time)
            n = len(roster)
            supported = [i for i, count in enumerate(fit.count) if count]
            previous = Ratings.from_state(
                [fit.teams[i] for i in supported], [pace[i] for i in supported],
                [rates[i] for i in supported] + [rates[n + i] for i in supported],
            )
            audit["terminal"].append({
                "year": year, "games": len(games), "reference_time": reference_time,
                "solver": fit.diagnostics, "prior_projection": fit.projections,
            })
    return league, venue, previous, audit


def replay(solver, fold, recipe, prefix, cold=False, sample=None):
    league, venue, previous, audit = prefix
    for r_index, regime in enumerate(fold.regimes):
        fit = None
        if league and regime.roster:
            origin = s03.training_cutoff(fold.year + 1).timestamp()
            fit = SeasonFit(solver, regime.roster, league, recipe, venue, previous,
                            len(regime.history), origin)
        position = 0
        for target_index, target in enumerate(regime.targets):
            if sample is not None and (r_index, target_index) not in sample:
                continue
            occurrence = target.occurrence
            row = {
                "game_id": occurrence.game_id, "regime": r_index, "schedule_status": target.evidence,
                "venue": target.venue, "history_end": None, "forecast": None,
            }
            if target.venue is None or fit is None:
                if target.venue is not None:
                    row["missing"] = audit["unavailable"]
                else:
                    row["missing"] = target.evidence
                yield row
                continue
            cutoff = occurrence.cutoff.timestamp()
            while position < len(regime.history) and regime.history[position].available <= cutoff:
                fit.add(regime.history[position].game)
                position += 1
            row["history_end"] = position
            try:
                pace, rates = fit.fit(cutoff, cold)
            except FitError:
                row["missing"] = "unavailable_solver"
                yield row
                continue
            home, away = occurrence.home_team_id, occurrence.away_team_id
            n = len(fit.teams)

            def effects(team):
                index = fit.index[team]
                return rates[index], rates[n + index], pace[index]

            home_effects, away_effects = effects(home), effects(away)
            components = matchup(recipe.family, league, venue if target.venue == "home" else 0,
                                 home_effects, away_effects)
            p, h, a = components
            scores = p * h, p * a
            if not all(isfinite(val) and val > 0 for val in (*components, *scores)):
                raise FitError("S04 fit returned invalid forecasts")
            row.update({
                "forecast": scores, "components": components, "rating_effects": [home_effects, away_effects],
                "history": [fit.team_diagnostics(team, cutoff) for team in (home, away)],
                "solver": fit.diagnostics, "prior_projection": fit.projections,
                "missing": None,
            })
            yield row
