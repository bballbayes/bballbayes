// Exact finite-bank summaries and iid joint score draws for the frozen S05 reference.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <random>
#include <vector>

namespace {

struct Lattice {
    unsigned low;
    double fraction;
};

Lattice lattice(double x) {
    const double nonnegative = std::max(0.0, x);
    const auto low = static_cast<unsigned>(nonnegative);
    return {low, nonnegative - low};
}

void accumulate_pair(Lattice h, Lattice a, double* out) {
    for (unsigned i = 0; i < 2; ++i) {
        const double wh = i ? h.fraction : 1 - h.fraction;
        for (unsigned j = 0; j < 2; ++j) {
            const double mass = wh * (j ? a.fraction : 1 - a.fraction);
            const unsigned home = h.low + i;
            const unsigned away = a.low + j;
            out[0] += mass * (home > away);
            out[1] += mass * (home < away);
            out[2] += mass * home;
            out[3] += mass * away;
            out[4] += mass * (home == away);
        }
    }
}

void finish(double* out, double n) {
    const double tie = out[4]/2;
    for (int i = 0; i < 4; ++i) out[i] += tie;
    for (int i = 0; i < 7; ++i) out[i] /= n;
}

} // namespace

extern "C" int s05_residual_summary(double home, double away, const double* errors,
                                     int count, int limit, double* out) {
    // Order: home/away win, home/away mean, pre-break tie, home/away clipping.
    std::fill(out, out + 14, 0.0);
    std::vector<double> home_mass(limit + 1), away_mass(limit + 1);
    for (int i = 0; i < count; ++i) {
        const double x = home + errors[2*i];
        const double y = away + errors[2*i+1];
        if (!(std::isfinite(x) && std::isfinite(y) && x < limit && y < limit)) return 1;
        const auto h = lattice(x);
        const auto a = lattice(y);
        accumulate_pair(h, a, out);
        home_mass[h.low] += 1 - h.fraction;
        home_mass[h.low+1] += h.fraction;
        away_mass[a.low] += 1 - a.fraction;
        away_mass[a.low+1] += a.fraction;
        out[5] += x < 0;
        out[6] += y < 0;
    }
    double left_home = 0, left_away = 0;
    double* ind = out + 7;
    for (int k = 0; k <= limit; ++k) {
        const double ph = home_mass[k] / count;
        const double pa = away_mass[k] / count;
        ind[0] += ph * left_away;
        ind[1] += pa * left_home;
        ind[2] += ph * k;
        ind[3] += pa * k;
        ind[4] += ph * pa;
        left_home += ph;
        left_away += pa;
    }
    finish(out, count);
    ind[5] = out[5];
    ind[6] = out[6];
    finish(ind, 1);
    return 0;
}

extern "C" int s05_residual_draw(double home, double away, const double* errors, int count,
                                  double tail, bool independent, std::uint64_t seed, int draws,
                                  std::uint16_t* out) {
    std::mt19937_64 rng(seed);
    std::uniform_real_distribution<double> uniform(0, 1);
    std::uniform_int_distribution<int> index(0, count - 1);
    std::poisson_distribution<int> home_tail(std::max(.5, home)), away_tail(std::max(.5, away));
    for (int i = 0; i < draws; ++i) {
        int h, a;
        if (uniform(rng) < tail) {
            do {
                h = home_tail(rng);
                a = away_tail(rng);
            } while (h == a);
        } else {
            const int j = index(rng);
            const int k = independent ? index(rng) : j;
            const auto hl = lattice(home + errors[2*j]);
            const auto al = lattice(away + errors[2*k+1]);
            h = hl.low + (uniform(rng) < hl.fraction);
            a = al.low + (uniform(rng) < al.fraction);
            if (h == a) {
                if (uniform(rng) < 0.5) ++h;
                else ++a;
            }
        }
        if (std::max(h, a) > UINT16_MAX) return 1;
        out[2*i] = static_cast<std::uint16_t>(h);
        out[2*i+1] = static_cast<std::uint16_t>(a);
    }
    return 0;
}
