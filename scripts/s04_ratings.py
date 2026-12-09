"""Opponent-adjusted full-game pace and efficiency fits for the approved S04 families."""

import ctypes as ct
from dataclasses import dataclass
from math import exp, fsum


class FitError(RuntimeError):
    """The deterministic retry also failed the solver's acceptance checks."""


@dataclass(frozen=True)
class Recipe:
    family: str
    half_life: int | None
    retention: float
    ridge: int

    @property
    def key(self):
        half_life = self.half_life if self.half_life is not None else "inf"
        return f"{self.family}-h{half_life}-r{self.retention:g}-l{self.ridge}"


@dataclass(frozen=True)
class Game:
    home: int
    away: int
    known_home: bool
    tip: float
    pace: float
    points_home: float
    points_away: float


@dataclass(frozen=True)
class Ratings:
    teams: tuple
    offense: tuple
    defense: tuple
    pace: tuple

    @classmethod
    def from_state(cls, teams, pace, rates):
        size = len(teams)
        return cls(tuple(teams), tuple(rates[:size]), tuple(rates[size:]), tuple(pace))


class Row(ct.Structure):
    _fields_ = [
        ("first", ct.c_int), ("second", ct.c_int),
        ("first_coefficient", ct.c_double), ("second_coefficient", ct.c_double),
        ("venue", ct.c_double), ("weight", ct.c_double), ("weighted_response", ct.c_double),
    ]


IntPointer = ct.POINTER(ct.c_int)
DoublePointer = ct.POINTER(ct.c_double)


class Solver:
    def __init__(self, library):
        native = ct.CDLL(str(library.resolve()))
        native.s04_fit.argtypes = [
            ct.c_int, ct.c_int, ct.c_int, ct.c_int, ct.c_int, ct.c_double, ct.c_double, ct.c_double,
            ct.POINTER(Row), DoublePointer, IntPointer, IntPointer, DoublePointer, DoublePointer,
        ]
        native.s04_fit.restype = ct.c_int
        native.s04_project.argtypes = [
            ct.c_int, ct.c_int, ct.c_double, DoublePointer, IntPointer, IntPointer, DoublePointer,
        ]
        native.s04_project.restype = ct.c_int
        self.native = native

    def fit(self, row_buffer, count, recipe, venue, block, active, prior, warm, pace, weight=1.0):
        prior_buffer = (ct.c_double * len(prior))(*prior)
        starts = (warm, prior) if warm is not None else (prior,)
        for attempt, start in enumerate(starts):
            values = (ct.c_double * len(prior))(*start)
            diagnostic = (ct.c_double * 5)()
            status = self.native.s04_fit(len(block), count, recipe.family == "M", pace,
                                        venue is None, 0 if venue is None else venue, recipe.ridge, weight,
                                        row_buffer, prior_buffer, block, active, values, diagnostic)
            if status == 0:
                return list(values), [*diagnostic, attempt]
        raise FitError(f"S04 solver status {status}, diagnostics {list(diagnostic)}")

    def project_prior(self, values, size, pace, venue):
        params = (ct.c_double * len(values))(*values)
        zeros = (ct.c_double * len(values))()
        blocks = (ct.c_int * size)()
        active = (ct.c_int * len(values))(*([1] * len(values)))
        binding = self.native.s04_project(size, pace, venue, zeros, blocks, active, params)
        if binding < 0:
            raise FitError("S04 additive offseason prior projection failed")
        return list(params) if binding else values, binding


def anchors(pairs):
    return (fsum(game.pace for game in pairs) / len(pairs),
            fsum((game.points_home + game.points_away) / (2 * game.pace)
                 for game in pairs) / len(pairs))


def multiplier(family, value):
    return exp(value) if family == "M" else 1 + value


def matchup(family, league, venue, home, away):
    offense_home, defense_home, pace_home = home
    offense_away, defense_away, pace_away = away
    p0, r0 = league
    pace = p0 * multiplier(family, (pace_home + pace_away) / 2)
    rate_home = r0 * multiplier(family, offense_home - defense_away + venue)
    rate_away = r0 * multiplier(family, offense_away - defense_home - venue)
    return pace, rate_home, rate_away


def prior_values(teams, previous, retention):
    supported = set()
    offsets = {} if previous is None else {team: i for i, team in enumerate(previous.teams)}
    shared = [team for team in teams if team in offsets and retention]
    supported.update(shared)
    priors = []
    for component in ("pace", "offense", "defense"):
        deltas = {team: retention * getattr(previous, component)[offsets[team]] for team in shared}
        shift = fsum(deltas.values()) / len(deltas) if deltas else 0
        priors.append([deltas[team] - shift if team in supported else 0 for team in teams])
    return priors[0], priors[1] + priors[2], supported


class SparseRows:
    """Aggregate exactly the two sufficient sums per distinct linear predictor."""

    def __init__(self, capacity):
        self.buffer = (Row * capacity)()
        self.keys = {}

    def add(self, first, second, sign, weight, response, pace):
        key = first, second, sign
        index = self.keys.get(key)
        if index is None:
            index = self.keys[key] = len(self.keys)
            self.buffer[index] = Row(first, second, 0.5 if pace else 1, 0.5 if pace else -1, sign, 0, 0)
        row = self.buffer[index]
        row.weight += weight
        row.weighted_response += weight * response


class SeasonFit:
    def __init__(self, solver, teams, league, recipe, venue, previous, capacity, origin):
        self.solver = solver
        self.teams = tuple(sorted(teams))
        self.index = {team: i for i, team in enumerate(self.teams)}
        self.league, self.recipe, self.venue, self.origin = league, recipe, venue, origin
        n = len(self.teams)
        pace, rates, self.carried = prior_values(self.teams, previous, recipe.retention)
        self.projections = {}
        if recipe.family == "A":
            pace_projected, pace_bounds = solver.project_prior(pace, n, True, venue)
            rate_projected, rate_bounds = solver.project_prior(rates, n, False, venue)
            self.projections = {
                "pace_binding": pace_bounds, "rate_binding": rate_bounds,
                "entrants_moved": sum(
                    team not in self.carried and
                    max(abs(pace_projected[i]), abs(rate_projected[i]), abs(rate_projected[i + n])) > 1e-10
                    for i, team in enumerate(self.teams)
                ),
            }
            pace, rates = pace_projected, rate_projected
        self.priors = pace, rates
        self.block = (ct.c_int * n)()
        self.pace_rows, self.rate_rows = SparseRows(capacity), SparseRows(2 * capacity)
        self.count = [0] * n
        self.mass = [0.0] * n
        self.mass_square = [0.0] * n
        self.state = None
        self.diagnostics = None
        self.last_fit = None

    def decay(self, seconds):
        half_life = self.recipe.half_life
        return 2 ** (-seconds / (86_400 * half_life)) if half_life is not None else 1.0

    def add(self, game):
        h, a = self.index[game.home], self.index[game.away]
        n = len(self.teams)
        weight = self.decay(self.origin - game.tip)
        p0, r0 = self.league
        self.pace_rows.add(min(h, a), max(h, a), 0, weight, game.pace / p0, True)
        self.rate_rows.add(h, n + a, int(game.known_home), weight / 2,
                           game.points_home / (game.pace * r0), False)
        self.rate_rows.add(a, n + h, -int(game.known_home), weight / 2,
                           game.points_away / (game.pace * r0), False)
        for team in (h, a):
            self.count[team] += 1
            self.mass[team] += weight
            self.mass_square[team] += weight * weight

    def fit(self, cutoff, cold=False):
        # Between history events the only likelihood change is a common decay multiplier.
        if not self.pace_rows.keys:
            return self.priors
        cache_key = cutoff if self.recipe.half_life is not None else sum(self.count)
        if not cold and cache_key == self.last_fit:
            return self.state
        active = [int(count > 0) for count in self.count]
        discount = self.decay(cutoff - self.origin)
        def solve(rows, mask, prior, block, is_pace):
            warm = None if cold or self.state is None else self.state[block]
            return self.solver.fit(rows.buffer, len(rows.keys), self.recipe, self.venue, self.block,
                                   (ct.c_int * len(mask))(*mask), prior, warm, is_pace, discount)

        pace, pace_evidence = solve(self.pace_rows, active, self.priors[0], 0, True)
        rates, rate_evidence = solve(self.rate_rows, active + active, self.priors[1], 1, False)
        self.state = pace, rates
        self.last_fit = cache_key
        self.diagnostics = pace_evidence, rate_evidence
        return self.state

    def team_diagnostics(self, team, cutoff):
        i = self.index[team]
        mass = self.mass[i]
        return (self.count[i], mass * self.decay(cutoff - self.origin),
                mass**2 / self.mass_square[i] if mass else 0, team in self.carried)


def graph_diagnostics(teams, games):
    """Exact structural rank via signed graph potentials and centered null spaces."""
    index = {team: i for i, team in enumerate(sorted(teams))}
    n = len(index)
    pace = [[] for _ in range(n)]
    rates = [[] for _ in range(2 * n)]
    known_home = 0
    for game in games:
        h, a, z = index[game.home], index[game.away], int(game.known_home)
        pace[h].append(a)
        pace[a].append(h)
        rates[h].append((a + n, -z))
        rates[a + n].append((h, z))
        rates[a].append((h + n, z))
        rates[h + n].append((a, -z))
        known_home += z

    pace_color = {}
    pace_components, pace_bipartite, pace_unbalanced = 0, 0, False
    for start in range(n):
        if start in pace_color:
            continue
        pace_components += 1
        pace_color[start] = 1
        pending = [start]
        bipartite, imbalance = True, 0
        while pending:
            node = pending.pop()
            color = pace_color[node]
            imbalance += color
            for other in pace[node]:
                if other not in pace_color:
                    pace_color[other] = -color
                    pending.append(other)
                elif pace_color[other] == color:
                    bipartite = False
        pace_bipartite += bipartite
        pace_unbalanced |= bipartite and imbalance != 0

    potential = {}
    counts = []
    sums = [0, 0]
    nonzero_cycle = False
    for start in range(2 * n):
        if start in potential:
            continue
        potential[start] = 0
        pending = [start]
        counts.append([0, 0])
        while pending:
            node = pending.pop()
            role = int(node >= n)
            counts[-1][role] += 1
            sums[role] += potential[node]
            for other, shift in rates[node]:
                required = potential[node] + shift
                if other not in potential:
                    potential[other] = required
                    pending.append(other)
                elif potential[other] != required:
                    nonzero_cycle = True
    if counts:
        offense, defense = counts[0]
        center_rank = 2 if any(offense * d != defense * o for o, d in counts) else 1
        impossible_center = center_rank == 1 and offense * sums[1] != defense * sums[0]
    else:
        center_rank, impossible_center = 0, False
    return {
        "pace_components": pace_components,
        "pace_centered_nullity": pace_bipartite - int(pace_unbalanced),
        "rate_components": len(counts),
        "rate_centered_nullity": len(counts) - center_rank,
        "known_home_games": known_home,
        "venue_identified": known_home > 0 and (nonzero_cycle or impossible_center),
    }


def fit_venue(solver, prefix, league, recipe):
    diagnostics = [graph_diagnostics(teams, games) for teams, games in prefix]
    if not any(state["venue_identified"] for state in diagnostics):
        reason = ("unidentified" if any(state["known_home_games"] for state in diagnostics)
                  else "no_known_home_games")
        return 0.0, {"rank": diagnostics, "fallback": reason}

    n = sum(len(teams) for teams, _ in prefix)
    rows = SparseRows(2 * sum(len(games) for _, games in prefix))
    groups = (ct.c_int * n)()
    active = (ct.c_int * (2 * n + 1))()
    active[-1] = 1
    offset = 0
    for group, (teams, games) in enumerate(prefix):
        order = {team: i for i, team in enumerate(sorted(teams), offset)}
        for i in order.values():
            groups[i] = group
        for game in games:
            h, a = order[game.home], order[game.away]
            active[h] = active[a] = active[n + h] = active[n + a] = 1
            rows.add(h, n + a, int(game.known_home), 0.5,
                     game.points_home / (game.pace * league[1]), False)
            rows.add(a, n + h, -int(game.known_home), 0.5,
                     game.points_away / (game.pace * league[1]), False)
        offset += len(teams)
    state, numerical = solver.fit(rows.buffer, len(rows.keys), recipe, None, groups,
                                  active, [0] * (2 * n + 1), None, False)
    return state[-1], {"rank": diagnostics, "solver": numerical}
