"""Conjugate component calibration and native score law for S05.04."""

import ctypes as ct
from dataclasses import dataclass
from math import exp, fsum, hypot, isfinite, log, log1p, sqrt
from statistics import fmean, pstdev

MODEL = "bayes-component-calibration-v1"
PRIOR_PRECISION = (16, 64, 64, 64)
MIN_ROWS = 100
DRAWS = (2048, 4096, 8192, 16384, 32768)
LEVELS = ("0.80", "0.95")


class Unavailable(ArithmeticError):
    """A candidate forecast or fit cannot be resolved at the specified precision."""


def offsets(components):
    if len(components) != 3 or not all(isfinite(v) and v > 0 for v in components):
        raise Unavailable("invalid_s04_components")
    pace, home, away = map(log, components)
    return pace, home, away


def features(components):
    pace, home, away = offsets(components)
    return pace, pace + max(home, away) + log1p(exp(-abs(home - away))), home - away


def residual(components, pace, scores):
    lp, lh, la = offsets(components)
    if (pace is None or not isfinite(pace) or pace <= 0 or len(scores) != 2
            or any(type(score) is not int or score < 0 or score >= 2**52 for score in scores)
            or scores[0] == scores[1]):
        raise Unavailable("invalid_paired_response")
    observed = log(pace)
    return observed - lp, log(scores[0] + .5) - observed - lh, log(scores[1] + .5) - observed - la


def cholesky(matrix):
    n = len(matrix)
    lower = [[0.0] * n for _ in matrix]
    for i in range(n):
        for j in range(i + 1):
            entry = matrix[i][j] - fsum(lower[i][k] * lower[j][k] for k in range(j))
            if not isfinite(entry) or (i == j and entry <= 0):
                raise Unavailable("nonpositive_or_nonfinite_cholesky")
            lower[i][j] = sqrt(entry) if i == j else entry / lower[j][j]
    return lower


def forward(lower, rhs):
    result = []
    for i, value in enumerate(rhs):
        result.append((value - fsum(a * b for a, b in zip(lower[i], result))) / lower[i][i])
    if not all(map(isfinite, result)):
        raise Unavailable("nonfinite_triangular_solve")
    return result


def solve(lower, rhs):
    result = forward(lower, rhs)
    for i in reversed(range(len(result))):
        result[i] = (result[i] - fsum(lower[j][i] * result[j] for j in range(i + 1, len(result)))) / lower[i][i]
    return result


def singular_values(columns):
    """One-sided Jacobi SVD, retaining small singular values before squaring."""
    columns = [list(col) for col in columns]
    for _ in range(32):
        changed = False
        for i, left in enumerate(columns):
            for j in range(i + 1, len(columns)):
                right = columns[j]
                aa = fsum(v*v for v in left)
                bb = fsum(v*v for v in right)
                ab = fsum(a*b for a, b in zip(left, right))
                if abs(ab) <= 4e-16 * sqrt(aa * bb):
                    continue
                tau = (bb - aa) / (2 * ab)
                t = (1 if tau >= 0 else -1) / (abs(tau) + hypot(1, tau))
                c = 1 / hypot(1, t)
                s = t * c
                columns[i] = [c*a - s*b for a, b in zip(left, right)]
                columns[j] = [s*a + c*b for a, b in zip(left, right)]
                left = columns[i]
                changed = True
        if not changed:
            return sorted((sqrt(fsum(v*v for v in col)) for col in columns), reverse=True)
    raise Unavailable("svd_diagnostic_nonconvergence")


def covariance(rows):
    if len(rows) < MIN_ROWS:
        raise Unavailable("insufficient_covariance_rows")
    means = list(map(fmean, zip(*rows)))
    centered = list(zip(*([v - m for v, m in zip(row, means)] for row in rows)))
    raw = [[fsum(a*b for a, b in zip(left, right)) / (len(rows) - 1)
            for right in centered] for left in centered]
    d = fmean(raw[i][i] for i in range(3))
    if not isfinite(d) or d <= 0:
        raise Unavailable("nonpositive_covariance_trace")
    ridge = 1e-6 * d
    shrunk = [[v + ridge if i == j else .9 * v for j, v in enumerate(row)]
              for i, row in enumerate(raw)]
    cholesky(shrunk)

    def describe(matrix, eigen):
        sd = [sqrt(matrix[i][i]) for i in range(3)]
        return {"sd": sd, "eigenvalues": eigen, "condition_number": eigen[0] / eigen[-1] if eigen[-1] else None,
                "correlations": [[v / (sd[i]*sd[j]) if sd[i]*sd[j] else None
                                  for j, v in enumerate(row)] for i, row in enumerate(matrix)]}

    return shrunk, {"count": len(rows), "mean": means, "ridge": ridge, "diagonal_target": [raw[i][i] for i in range(3)],
                    "raw": describe(raw, [v*v/(len(rows)-1) for v in singular_values(centered)]),
                    "shrunk": describe(shrunk, singular_values(zip(*shrunk)))}


def design(raw, means, scales):
    return [1.0, *((x-m)/s if s > 1e-8 else 0.0 for x, m, s in zip(raw, means, scales))]


@dataclass(frozen=True)
class Fit:
    means: list
    scales: list
    precision_cholesky: list
    coefficients: list
    covariance_cholesky: list

    def predict(self, components):
        x = design(features(components), self.means, self.scales)
        leverage = fsum(v*v for v in forward(self.precision_cholesky, x))
        mu = [fsum(a*b for a, b in zip(x, coefficient)) for coefficient in self.coefficients]
        scale = sqrt(1 + leverage)
        lower = [[v*scale for v in row] for row in self.covariance_cholesky]
        pace, home, away = offsets(components)
        return Oriented([pace + home, pace + away], mu, lower, leverage, max(map(abs, x[1:])))


def fit_model(sigma, rows):
    if len(rows) < MIN_ROWS:
        raise Unavailable("insufficient_coefficient_rows")
    columns = list(zip(*(row[0] for row in rows)))
    means = list(map(fmean, columns))
    scales = list(map(pstdev, columns))
    x = list(zip(*(design(raw, means, scales) for raw, _ in rows)))
    z = list(zip(*(response for _, response in rows)))
    a = [[fsum(v*w for v, w in zip(left, right)) + (PRIOR_PRECISION[i] if i == j else 0)
          for j, right in enumerate(x)] for i, left in enumerate(x)]
    lower = cholesky(a)
    coefficients = [solve(lower, [fsum(v*w for v, w in zip(col, response)) for col in x]) for response in z]
    singular = singular_values(x)
    return Fit(means, scales, lower, coefficients, cholesky(sigma)), {
        "count": len(rows), "singular_values": singular, "effective_rank": sum(v > 1e-10*singular[0] for v in singular)}


@dataclass(frozen=True)
class Oriented:
    log_offsets: list
    mean: list
    lower: list
    leverage: float = 0
    largest_feature: float = 0

    def score_normal(self):
        h = [p + q for p, q in zip(self.lower[0], self.lower[1])]
        a = [p + q for p, q in zip(self.lower[0], self.lower[2])]
        return [self.log_offsets[i] + self.mean[0] + self.mean[i+1] for i in range(2)], h, a

    def packed(self):
        return [*self.log_offsets, *self.mean, *(v for row in self.lower for v in row)]


def orientations(fit, components, venue):
    if venue not in {"home", "neutral", "unknown"}:
        raise Unavailable("missing_target_venue_evidence")
    base = fit.predict(components)
    if venue == "home":
        return [base]
    pace, home, away = components
    return [base, fit.predict((pace, away, home))]


def log_average(a, b):
    return max(a, b) + log1p(exp(-abs(a-b))) - log(2.0)


def d04_probability(log_home, log_away):
    if not all(isfinite(v) and v < 0 for v in (log_home, log_away)):
        raise Unavailable("d04_complement_precision")
    p = exp(log_home)
    if not 0 < p < 1 or max(abs(log(p) - log_home), abs(log1p(-p) - log_away)) > 1e-6:
        raise Unavailable("d04_complement_precision")
    return p


class Kernel:
    def __init__(self, library):
        self.library = ct.CDLL(str(library.resolve(strict=True)))
        double_p = ct.POINTER(ct.c_double)
        u16_p = ct.POINTER(ct.c_uint16)
        self.library.component_summary.argtypes = [double_p, double_p, double_p, double_p]
        self.library.component_summary.restype = ct.c_int
        self.library.component_draw.argtypes = [double_p, ct.c_int, ct.c_uint64, ct.c_int, u16_p]
        self.library.component_draw.restype = ct.c_int
        self.library.component_rank.argtypes = [u16_p, ct.c_int, ct.POINTER(ct.c_int32), ct.POINTER(ct.c_uint32)]
        self.library.component_rank.restype = ct.c_int

    def normal_summary(self, means, home, away):
        if (len(means), len(home), len(away)) != (2, 3, 3):
            raise ValueError("Invalid projected score normal dimensions")
        result = (ct.c_double * 9)()
        status = self.library.component_summary((ct.c_double * 2)(*means), (ct.c_double * 3)(*home),
                                                (ct.c_double * 3)(*away), result)
        if status:
            reason = {
                1: "invalid_score_covariance",
                2: "score_mean_work_or_range_limit",
                3: "score_integration_work_or_range_limit",
                4: "score_probability_mass_inconsistent",
                5: "score_integration_precision_not_resolved",
            }
            raise Unavailable(reason.get(status, f"score_integration_{status}"))
        return list(result)

    def summarize(self, laws):
        if len(laws) not in (1, 2):
            raise ValueError("Expected one oriented law or an equally weighted pair")
        rows = [self.normal_summary(*law.score_normal()) for law in laws]
        away_log, home_log, home, away, tie = rows[0][:5]
        if len(rows) == 2:
            lh, la, h, a, t = rows[1][:5]
            home_log, away_log = log_average(home_log, lh), log_average(away_log, la)
            home, away, tie = (home+a)/2, (away+h)/2, log_average(tie, t)
        return {"scores": [home, away], "total": home+away, "margin": home-away,
                "log_win": [home_log, away_log], "log_tie": tie,
                "bins": int(fsum(row[5] for row in rows)), "nodes": int(fsum(row[6] for row in rows)),
                "win_error_bound_estimate": max(row[7] for row in rows),
                "mean_error_bound_estimate": max(row[8] for row in rows)}

    def draw(self, laws, seed, count):
        if not 1 <= count <= 2 * DRAWS[-1] or not 0 <= seed < 2**64 or len(laws) not in (1, 2):
            raise ValueError("Invalid simulation dimensions or seed")
        data = (ct.c_double * (14*len(laws)))(*(v for law in laws for v in law.packed()))
        result = (ct.c_uint16 * (2*count))()
        if self.library.component_draw(data, len(laws), seed, count, result):
            raise Unavailable("simulation_exceeds_integer_artifact_precision")
        return result

    def ranks(self, draws, count, offset=0):
        if count < 1 or offset < 0 or 2*(offset+count) > len(draws):
            raise ValueError("Invalid draw range")
        # Each draw adds at most one unique value per transform.
        values = (ct.c_int32 * (4*count))()
        counts = (ct.c_uint32 * (4*count))()
        pointer = ct.cast(ct.byref(draws, 4*offset), ct.POINTER(ct.c_uint16))
        if self.library.component_rank(pointer, count, values, counts):
            raise Unavailable("invalid_integer_draw")
        from .s05_residual_distribution import RankedDraws
        result = []
        for side in range(4):
            start = side*count
            # No value can occur zero times within the populated, sorted prefix.
            stop = start
            while stop < start+count and counts[stop]:
                stop += 1
            result.append(RankedDraws(dict(zip(values[start:stop], counts[start:stop]))))
        return result
