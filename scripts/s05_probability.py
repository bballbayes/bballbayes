"""Discrete prediction primitives for the S05 full-game score laws."""

from collections import defaultdict
from dataclasses import dataclass
from math import exp, floor, fsum, isfinite, lgamma, log
from statistics import mean


POISSON_TAIL_BOUND = 1e-15
TAIL_MIXTURE = 0.01


def poisson_support(rate, tolerance=POISSON_TAIL_BOUND):
    """Mode-centered Poisson recurrence with a geometric omitted-tail bound."""
    if not isfinite(rate) or rate <= 0:
        raise ValueError("A Poisson intensity must be positive and finite")
    mode = floor(rate)
    at_mode = exp(-rate + mode * log(rate) - lgamma(mode + 1))
    before = []
    mass = at_mode
    count = mode
    while count > 0:
        next_mass = mass * count / rate
        ratio_bound = (count - 1) / rate
        if ratio_bound < 1 and next_mass / (1 - ratio_bound) <= tolerance / 2:
            break
        before.append(next_mass)
        count -= 1
        mass = next_mass
    after = []
    mass = at_mode
    count = mode
    while True:
        count += 1
        next_mass = mass * rate / count
        ratio_bound = rate / (count + 1)
        if next_mass / (1 - ratio_bound) <= tolerance / 2:
            break
        after.append(next_mass)
        mass = next_mass
    values = before[::-1] + [at_mode] + after
    total = fsum(values)
    return mode - len(before), tuple(value / total for value in values)


def prefix(values):
    total = [0.0]
    for v in values:
        total.append(total[-1] + v)
    return total


@dataclass(frozen=True)
class PoissonPair:
    """The no-tie law at a fixed latent pair of intensities."""

    home_rate: float
    away_rate: float

    def summarize(self):
        tolerance = min(POISSON_TAIL_BOUND, (self.home_rate + self.away_rate) * 1e-16)
        for _ in range(15):
            wins, means = self._summarize(tolerance)
            if tolerance <= min(wins) * 1e-8:
                return wins, means
            tolerance = min(tolerance * 1e-6, max(min(wins), 1e-100) * 1e-10)
        raise ArithmeticError("Could not resolve both rare-event tails at the declared precision")

    def _summarize(self, tolerance):
        start_h, home = poisson_support(self.home_rate, tolerance)
        start_a, away = poisson_support(self.away_rate, tolerance)
        left_h = prefix(home)
        left_a = prefix(away)
        win_h = fsum(mass * left_a[max(0, min(len(away), score - start_a))]
                    for score, mass in enumerate(home, start_h))
        win_a = fsum(mass * left_h[max(0, min(len(home), score - start_h))]
                    for score, mass in enumerate(away, start_a))
        normalizer = win_h + win_a
        if normalizer <= 0:
            raise ArithmeticError("Unequal-score probability has no usable mass")

        def mean_without_tie(start, points, lower, higher, start_other):
            end = start_other + len(lower) - 1
            return fsum(
                score * mass * (lower[max(0, min(end, score) - start_other)]
                                + higher[max(0, end - max(start_other, score + 1))])
                for score, mass in enumerate(points, start)
            ) / normalizer

        return ((win_h / normalizer, win_a / normalizer),
                (mean_without_tie(start_h, home, left_a, prefix(away[::-1]), start_a),
                 mean_without_tie(start_a, away, left_h, prefix(home[::-1]), start_h)))

    def draw(self, rng):
        if self.home_rate + self.away_rate < 0.1:
            tolerance = (self.home_rate + self.away_rate) * 1e-16
            start_h, home = poisson_support(self.home_rate, tolerance)
            start_a, away = poisson_support(self.away_rate, tolerance)
            pairs, weights = zip(*(
                ((h, a), ph * pa) for h, ph in enumerate(home, start_h)
                for a, pa in enumerate(away, start_a) if h != a
            ))
            return rng.choices(pairs, weights=weights)[0]
        start_h, h = poisson_support(self.home_rate)
        start_a, a = poisson_support(self.away_rate)
        for _ in range(10000):
            home = rng.choices(range(start_h, start_h + len(h)), weights=h)[0]
            away = rng.choices(range(start_a, start_a + len(a)), weights=a)[0]
            if home != away:
                return home, away
        raise ArithmeticError("No-tie sampler did not accept a pair at the fixed latent intensities")


def rounded(score):
    score = max(score, 0.0)
    lower = floor(score)
    fraction = score - lower
    return ((lower, 1 - fraction), (lower + 1, fraction))


def lattice(home, away):
    """Enumerate stochastic rounding plus exchange-symmetric tie resolution."""
    for h, weight_h in rounded(home):
        for a, weight_a in rounded(away):
            mass = weight_h * weight_a
            if not mass:
                continue
            if h == a:
                yield (h + 1, a), mass / 2
                yield (h, a + 1), mass / 2
            else:
                yield (h, a), mass


def lattice_draw(home, away, rng):
    low_h, low_a = floor(max(0, home)), floor(max(0, away))
    h = low_h + (rng.random() < home - low_h)
    a = low_a + (rng.random() < away - low_a)
    if h == a:
        add_home = rng.random() < 0.5
        h, a = h + add_home, a + (not add_home)
    return h, a


@dataclass(frozen=True)
class ResidualBank:
    home: tuple
    symmetric: tuple

    @classmethod
    def center(cls, pairs):
        pairs = tuple(pairs)
        if not pairs:
            raise ValueError("A residual bank needs cutoff-valid chronological forecast errors")
        home = tuple((h, a) for h, a, venue in pairs if venue == "home")
        center_h = mean(h for h, _ in home) if home else 0
        center_a = mean(a for _, a in home) if home else 0
        center = fsum(h + a for h, a, _ in pairs) / (2 * len(pairs))
        return cls(
            tuple((h - center_h, a - center_a) for h, a in home),
            tuple(pair for h, a, _ in pairs for pair in ((h - center, a - center), (a - center, h - center))),
        )

    def for_game(self, champion_scores, venue):
        errors = self.home if venue == "home" and self.home else self.symmetric
        return ResidualForecast(tuple(champion_scores), errors)


@dataclass(frozen=True)
class ResidualForecast:
    champion_scores: tuple
    errors: tuple

    def summarize(self, rng, draws, independent=False):
        h, a = self.champion_scores
        (emp_home, emp_away), emp_means = self._empirical(independent)
        tail = PoissonPair(max(h, 0.5), max(a, 0.5))
        (tail_home, tail_away), tail_means = tail.summarize()
        home_win = (1 - TAIL_MIXTURE) * emp_home + TAIL_MIXTURE * tail_home
        away_win = (1 - TAIL_MIXTURE) * emp_away + TAIL_MIXTURE * tail_away
        if not 0 < home_win < 1 or not 0 < away_win < 1:
            raise ArithmeticError("Reference win probabilities exceed float64 tail resolution")
        prediction_mean = [(1 - TAIL_MIXTURE) * m + TAIL_MIXTURE * t
                           for m, t in zip(emp_means, tail_means)]
        score_draws = [self.draw(rng, tail, independent) for _ in range(draws)]
        return {
            "scores": self.champion_scores,
            "reference_distribution_mean": prediction_mean,
            "home_win_probability": home_win,
            "away_win_probability": away_win,
            "score_draws": score_draws,
        }

    def _empirical(self, independent):
        h, a = self.champion_scores
        n = len(self.errors)
        if independent:
            home, away = defaultdict(float), defaultdict(float)
            for dh, da in self.errors:
                for score, mass in rounded(h + dh):
                    home[score] += mass / n
                for score, mass in rounded(a + da):
                    away[score] += mass / n
            scores = sorted(home.keys() | away.keys())
            tie = fsum(home[score] * away[score] for score in scores)
            home_win = fsum(home[score] * cumulative for score, cumulative in
                            zip(scores, prefix([away[s] for s in scores])))
            away_win = fsum(away[score] * cumulative for score, cumulative in
                            zip(scores, prefix([home[s] for s in scores])))
            return (home_win + tie / 2, away_win + tie / 2), (
                fsum(score * mass for score, mass in home.items()) + tie / 2,
                fsum(score * mass for score, mass in away.items()) + tie / 2,
            )
        empirical = defaultdict(float)
        for dh, da in self.errors:
            for pair, weight in lattice(h + dh, a + da):
                empirical[pair] += weight
        return (
            fsum(m for (home, away), m in empirical.items() if home > away) / n,
            fsum(m for (home, away), m in empirical.items() if away > home) / n,
        ), tuple(fsum(pair[side] * mass for pair, mass in empirical.items()) / n
                 for side in (0, 1))

    def draw(self, rng, tail, independent=False):
        if rng.random() < TAIL_MIXTURE:
            return tail.draw(rng)
        dh, da = rng.choice(self.errors)
        if independent:
            da = rng.choice(self.errors)[1]
        return lattice_draw(self.champion_scores[0] + dh, self.champion_scores[1] + da, rng)
