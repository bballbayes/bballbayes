"""Native evaluation of the approved paired bank and independent diagnostic."""

from bisect import bisect_right
import ctypes as ct
from hashlib import sha256
from math import floor, isclose, isfinite, log
from struct import iter_unpack
from sys import byteorder

from . import evaluate_development as d04
from .s05_probability import PoissonPair, TAIL_MIXTURE


MODELS = ("residual-paired-v1", "residual-independent-v1")
MODEL_SEED = 20261209


def seed_for(mode, season, occurrence, model, stream):
    key = "\0".join(map(str, (MODEL_SEED, mode, season, occurrence, model, stream)))
    return int.from_bytes(sha256(key.encode()).digest()[:8], "big")


class NativeBank:
    def __init__(self, library, bank):
        kernel = ct.CDLL(str(library.resolve(strict=True)))
        p = ct.POINTER(ct.c_double)
        kernel.s05_residual_summary.argtypes = [ct.c_double, ct.c_double, p, ct.c_int, ct.c_int, p]
        kernel.s05_residual_summary.restype = ct.c_int
        kernel.s05_residual_draw.argtypes = [ct.c_double, ct.c_double, p, ct.c_int, ct.c_double,
                                             ct.c_bool, ct.c_uint64, ct.c_int,
                                             ct.POINTER(ct.c_uint16)]
        kernel.s05_residual_draw.restype = ct.c_int
        self.kernel = kernel
        self.banks = {}
        for name, pairs in (("home", bank.home or bank.symmetric), ("symmetric", bank.symmetric)):
            data = (ct.c_double * (len(pairs)*2))(*(value for pair in pairs for value in pair))
            self.banks[name] = data, len(pairs), max(max(pair) for pair in pairs)

    def setup(self, champion, venue):
        if len(champion) != 2 or any(not isfinite(x) or x <= 0 for x in champion):
            raise ValueError("Invalid frozen champion points")
        h, a = champion
        group = self.banks["home" if venue == "home" else "symmetric"]
        data, count, maximum = group
        limit = floor(max(h, a) + maximum) + 2
        if limit > 65534 or limit < 1:
            raise ValueError("Finite empirical score support out of range")
        summary = (ct.c_double * 14)()
        if self.kernel.s05_residual_summary(h, a, data, count, limit, summary):
            raise ArithmeticError("Could not enumerate the finite residual bank")
        tail_win, tail_means = PoissonPair(max(.5, h), max(.5, a)).summarize()
        reports = []
        for row in (summary[:7], summary[7:]):
            probabilities = [((1-TAIL_MIXTURE)*p + TAIL_MIXTURE*q) for p, q in zip(row, tail_win)]
            if not all(0 < p < 1 for p in probabilities) or not isclose(
                    sum(probabilities), 1, abs_tol=1e-11, rel_tol=0):
                raise ArithmeticError("Required outcome tails exceed validated probability precision")
            reports.append({
                "scores": champion,
                "reference_distribution_mean": [(1-TAIL_MIXTURE)*p + TAIL_MIXTURE*q
                                                for p, q in zip(row[2:4], tail_means)],
                "home_win_probability": probabilities[0], "away_win_probability": probabilities[1],
                "empirical_prebreak_tie_mass": row[4],
                "empirical_boundary_mass_by_side": row[5:7],
            })
        return group, reports

    def draw(self, champion, group, independent, seed, count):
        data, size, _ = group
        out = (ct.c_uint16 * (2*count))()
        if self.kernel.s05_residual_draw(*champion, data, size, TAIL_MIXTURE,
                                         independent, seed, count, out):
            raise ArithmeticError("Predictive integer score exceeds supported artifact range")
        return out


class RankedDraws:
    """Virtual sorted draw array backed by observed frequencies."""

    def __init__(self, frequencies):
        self.values, self.offsets = [], []
        count = 0
        for value, frequency in sorted(frequencies.items()):
            count += frequency
            self.values.append(value)
            self.offsets.append(count)
        self.count = count

    def __len__(self):
        return self.count

    def __getitem__(self, index):
        return self.values[bisect_right(self.offsets, index)]

    def crps(self, observed):
        left = subtotal = pair = deviation = 0
        for value, end in zip(self.values, self.offsets):
            weight = end - left
            deviation += weight*abs(value-observed)
            pair += weight*(left*value-subtotal)
            subtotal += weight*value
            left = end
        return deviation/self.count - pair/self.count**2


def draw_counts(draws):
    from collections import Counter
    counts = [Counter() for _ in d04.COMPONENTS]
    for h, a in zip(draws[::2], draws[1::2]):
        if min(h, a) < 0 or h == a:
            raise ValueError("Invalid no-tie full-game draw")
        for counter, value in zip(counts, (h, a, h-a, h+a)):
            counter[value] += 1
    return [RankedDraws(c) for c in counts]


def interval(ordered, level):
    tail = (1-float(level))/2
    return [d04.percentile(ordered, tail), d04.percentile(ordered, 1-tail)]


def score_draws(actual, probability, draws, levels):
    observed = d04.outcomes(actual)
    win = int(observed[0] > observed[1])
    realized = probability if win else 1-probability
    components = {}
    for name, y, ordered in zip(d04.COMPONENTS, observed, draw_counts(draws)):
        intervals = {level: interval(ordered, level) for level in levels}
        components[name] = {"crps": ordered.crps(y),
                            "hits": {level: lo <= y <= hi for level, (lo, hi) in intervals.items()},
                            "width": {level: hi-lo for level, (lo, hi) in intervals.items()}}
    return {"p": probability, "win": win, "brier": (probability-win)**2,
            "log_loss": -log(realized), "components": components}


def packed_for_scores(draws):
    """Stable little-endian uint16 pairs for private reproducibility artifacts."""
    if byteorder != "little":
        raise ValueError("Benchmark serialization requires the recorded little-endian runtime")
    return bytes(draws)


def decode_pairs(packed):
    return [list(scores) for scores in iter_unpack("<HH", packed)]
