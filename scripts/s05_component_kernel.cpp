// Float64 score integration and deterministic integer draws for S05.04.
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <limits>
#include <vector>

namespace {
constexpr double inf = std::numeric_limits<double>::infinity();
constexpr double log_half = -0.69314718055994530942;
constexpr double log_sqrt_two_pi = 0.91893853320467274178;
constexpr double inv_sqrt_two = 0.70710678118654752440;
constexpr int max_bin = 1000000;
constexpr int max_nodes = 4000000;
constexpr double absolute_budget = 2.5e-11;
constexpr double relative_budget = 2.5e-7;
constexpr double mean_budget = 2.5e-7;

double log_add(double a, double b) {
    if (a == -inf) return b;
    if (b == -inf) return a;
    return std::max(a, b) + std::log1p(std::exp(-std::abs(a - b)));
}

double log_sf(double z) {
    if (z < 0) return std::log1p(-0.5 * std::erfc(-z * inv_sqrt_two));
    if (z < 35) return log_half + std::log(std::erfc(z * inv_sqrt_two));
    if (z == inf) return -inf;
    // Mills ratio asymptotic expansion. At z >= 35 the first omitted term
    // is below float64 resolution.
    double inverse_square = 1 / (z*z);
    double term = 1;
    double series = 1;
    for (int i = 1; i <= 10; ++i) {
        term *= -(2*i - 1)*inverse_square;
        series += term;
    }
    return -0.5*z*z - std::log(z) - log_sqrt_two_pi + std::log(series);
}

double log_interval(double low, double high) {
    if (high <= low) return -inf;
    if (high <= 0) return log_interval(-high, -low);
    if (low < 0) {
        return log_half + std::log(std::erf(high*inv_sqrt_two) - std::erf(low*inv_sqrt_two));
    }
    const double upper = log_sf(low);
    const double lower = log_sf(high);
    if (lower >= upper) {
        // In this limit the interval is narrower than the precision of log SF.
        const double midpoint = low + (high - low)*0.5;
        return std::log(high - low) - 0.5*midpoint*midpoint - log_sqrt_two_pi;
    }
    return upper + std::log(-std::expm1(lower - upper));
}

double difference(double a, double b) {
    if (a < b) std::swap(a, b);
    return a == b ? -inf : a + std::log(-std::expm1(b - a));
}

struct Sum {
    double win = -inf;
    double tie = -inf;
    double win_error = -inf;
    double tie_error = -inf;

    void add(const Sum& other) {
        win = log_add(win, other.win);
        tie = log_add(tie, other.tie);
        win_error = log_add(win_error, other.win_error);
        tie_error = log_add(tie_error, other.tie_error);
    }
};

struct Integrand {
    double low;
    double high;
    double slope;
    double sd;
    bool deficit;

    Sum operator()(double x) const {
        double cond_low = (low - slope*x)/sd;
        double cond_high = (high - slope*x)/sd;
        double tie = log_interval(cond_low, cond_high);
        double log_density = -0.5*x*x - log_sqrt_two_pi;
        return {log_density + log_add(log_sf(deficit ? -cond_low : cond_high), log_half + tie), log_density + tie};
    }
};

constexpr std::array<double, 4> x8{.183434642495649805, .525532409916328986, .796666477413626740, .960289856497536232};
constexpr std::array<double, 4> w8{.362683783378361983, .313706645877887287, .222381034453374471, .101228536290376259};
constexpr std::array<double, 2> x4{.339981043584856265, .861136311594052575};
constexpr std::array<double, 2> w4{.652145154862546143, .347854845137453857};

template<std::size_t N>
Sum gauss(const Integrand& f, double mid, double half, const std::array<double, N>& x,
          const std::array<double, N>& w, int& nodes) {
    Sum result;
    for (std::size_t i = 0; i < N; ++i) {
        auto left = f(mid - half*x[i]);
        auto right = f(mid + half*x[i]);
        double weight = std::log(half*w[i]);
        result.win = log_add(result.win, weight + log_add(left.win, right.win));
        result.tie = log_add(result.tie, weight + log_add(left.tie, right.tie));
    }
    nodes += 2*N;
    return result;
}

Sum integrate(const Integrand& f, double lo, double hi, int& nodes, int depth = 0) {
    double half = (hi - lo)*0.5;
    auto fine = gauss(f, lo + half, half, x8, w8, nodes);
    auto coarse = gauss(f, lo + half, half, x4, w4, nodes);
    fine.win_error = difference(fine.win, coarse.win);
    fine.tie_error = difference(fine.tie, coarse.tie);
    // Tiny local contributions may be accepted provisionally. The aggregate
    // error and omitted mass still must pass the final absolute/relative gate.
    if (depth == 16 || nodes >= max_nodes
        || (fine.win_error <= std::max(-125.0, fine.win - 27)
            && fine.tie_error <= std::max(-125.0, fine.tie - 27))) return fine;
    auto left = integrate(f, lo, lo + half, nodes, depth + 1);
    left.add(integrate(f, lo + half, hi, nodes, depth + 1));
    return left;
}

double edge(int k) {
    return k ? std::log(k) : -inf;
}

struct Marginal {
    double mean;
    double sd;
};

bool accumulate(Marginal opponent, double given_mean, double slope, double given_sd,
                double radius, int& nodes, int& bins, Sum& sum, bool deficit = false) {
    const double lower_edge = opponent.mean - radius*opponent.sd;
    const double upper_edge = opponent.mean + radius*opponent.sd;
    if (upper_edge >= std::log(max_bin)) return false;
    const int first = lower_edge < 0 ? 0 : static_cast<int>(std::exp(lower_edge));
    const int last = upper_edge < 0 ? 0 : static_cast<int>(std::exp(upper_edge));
    double low_score = edge(first);
    for (int k = first; k <= last; ++k) {
        double high_score = edge(k+1);
        double start = std::max(-radius, (low_score-opponent.mean)/opponent.sd);
        double end = std::min(radius, (high_score-opponent.mean)/opponent.sd);
        Integrand f{low_score-given_mean, high_score-given_mean, slope, given_sd, deficit};
        low_score = high_score;
        if (end <= start) continue;
        std::array<double, 8> cuts{};
        int used = 1;
        cuts[0] = start;
        if (slope != 0) {
            for (double boundary : {f.low, f.high}) {
                for (int distance : {-8, 0, 8}) {
                    double point = (boundary + distance*given_sd)/slope;
                    if (start < point && point < end) cuts[used++] = point;
                }
            }
        }
        cuts[used++] = end;
        std::sort(cuts.begin(), cuts.begin() + used);
        for (int j = 1; j < used; ++j) {
            if (cuts[j] > cuts[j-1]) sum.add(integrate(f, cuts[j-1], cuts[j], nodes));
            if (nodes >= max_nodes) return false;
        }
        ++bins;
    }
    return true;
}

bool mean_floor(Marginal normal, double& result, double& omitted) {
    double variance = normal.sd*normal.sd;
    double log_mean = normal.mean + variance/2;
    if (!std::isfinite(log_mean) || log_mean > std::log(max_bin)) return false;
    result = 0;
    double correction = 0;
    for (int k = 1; k <= max_bin; ++k) {
        // Kahan addition for the nonnegative marginal survival sum.
        double next = std::exp(log_sf((edge(k)-normal.mean)/normal.sd)) - correction;
        double total = result + next;
        correction = (total - result) - next;
        result = total;
        if (k % 16 == 0) {
            omitted = std::exp(log_mean + log_sf((edge(k+1)-normal.mean-variance)/normal.sd));
            if (omitted <= mean_budget/2) return true;
        }
    }
    return false;
}

double magnitude(const double* v) {
    return std::hypot(v[0], v[1], v[2]);
}

std::uint64_t next(std::uint64_t& s) {
    std::uint64_t z = (s += UINT64_C(0x9e3779b97f4a7c15));
    z = (z ^ (z >> 30)) * UINT64_C(0xbf58476d1ce4e5b9);
    z = (z ^ (z >> 27)) * UINT64_C(0x94d049bb133111eb);
    return z ^ (z >> 31);
}

double uniform(std::uint64_t& s) {
    // Exactly representable open-interval midpoints of 52-bit cells.
    return (static_cast<double>(next(s) >> 12) + 0.5) * 0x1p-52;
}
}  // namespace

extern "C" int component_summary(const double* means, const double* home, const double* away, double* out) {
    Marginal marg[2]{{means[0], magnitude(home)}, {means[1], magnitude(away)}};
    const double* direction[2]{home, away};
    for (const auto& m : marg) {
        if (!std::isfinite(m.mean) || !std::isfinite(m.sd) || m.sd <= 0) return 1;
    }
    double unit[3]{home[0]/marg[0].sd, home[1]/marg[0].sd, home[2]/marg[0].sd};
    // Orthogonal distance from the given vector to the conditioning vector.
    // The cross product avoids subtracting almost identical variances at |rho| near 1.
    double cross[3]{unit[1]*away[2] - unit[2]*away[1],
                    unit[2]*away[0] - unit[0]*away[2],
                    unit[0]*away[1] - unit[1]*away[0]};
    double sd[2]{magnitude(cross)*marg[0].sd/marg[1].sd, magnitude(cross)};
    double slope[2]{};
    for (int i = 0; i < 2; ++i) {
        for (int j = 0; j < 3; ++j) slope[i] += (direction[i][j]/marg[i].sd)*direction[1-i][j];
        if (!std::isfinite(sd[i]) || sd[i] <= 0 || !std::isfinite(slope[i])) return 1;
    }
    double score_mean[2], mean_error[2];
    for (int i = 0; i < 2; ++i) {
        if (!mean_floor(marg[i], score_mean[i], mean_error[i])) return 2;
    }
    int bins = 0, nodes = 0;
    for (double radius = 9.5; radius <= 39.5; radius += 2) {
        Sum sums[2];
        for (int i = 0; i < 2; ++i) {
            if (!accumulate(marg[i], means[1-i], slope[i], sd[1-i], radius, nodes, bins, sums[i])) return 3;
        }
        double omission = std::log(2.0) + log_sf(radius);
        double absolute_error = 0;
        bool accurate = true;
        for (const Sum& sum : sums) {
            for (auto pair : {std::array<double, 2>{sum.win, sum.win_error}, {sum.tie, sum.tie_error}}) {
                double error = log_add(omission, pair[1]);
                absolute_error = std::max(absolute_error, std::exp(error));
                accurate &= std::isfinite(pair[0]) && error <= std::log(absolute_budget)
                    && (pair[0] >= std::log(1e-4) || error <= pair[0] + std::log(relative_budget));
            }
        }
        if (!accurate) continue;
        if (std::abs(std::expm1(log_add(sums[0].win, sums[1].win))) > 1e-10) return 4;
        if (std::abs(sums[0].tie - sums[1].tie) > 5e-7
            && std::abs(std::exp(sums[0].tie) - std::exp(sums[1].tie)) > absolute_budget) return 4;
        // Evaluate log(1-deficit) in the SAME conditioning orientation when
        // integration of a near-unit event would lose the sign or precision.
        // Both small event tails have already been integrated independently.
        for (int i = 0; i < 2; ++i) {
            if (sums[i].win <= -1e-6) continue;
            Sum complement;
            if (!accumulate(marg[i], means[1-i], slope[i], sd[1-i], radius,
                            nodes, bins, complement, true)) return 3;
            if (!std::isfinite(complement.win) ||
                log_add(omission, complement.win_error) > complement.win + std::log(relative_budget)
                || std::abs(complement.win - sums[1-i].win) > 5e-7) {
                accurate = false;
                break;
            }
            double p = std::exp(complement.win);
            // A zero deficit in linear precision has a finite log deficit.
            sums[i].win = std::log1p(-p);
        }
        if (!accurate) continue;
        double log_tie = log_add(sums[0].tie, sums[1].tie) + log_half;
        double half_tie = std::exp(log_tie + log_half);
        out[0] = sums[0].win;
        out[1] = sums[1].win;
        out[2] = score_mean[0] + half_tie;
        out[3] = score_mean[1] + half_tie;
        out[4] = log_tie;
        out[5] = bins;
        out[6] = nodes;
        out[7] = absolute_error;
        out[8] = std::max(mean_error[0], mean_error[1]) + absolute_error/2;
        return 0;
    }
    return 5;
}

extern "C" int component_draw(const double* models, int orientations, std::uint64_t state,
                              int count, std::uint16_t* result) {
    if (count <= 0 || (orientations != 1 && orientations != 2)) return 1;
    for (int i = 0; i < count; ++i) {
        bool swap = orientations == 2 && (next(state) >> 63);
        const double* law = models + (swap ? 14 : 0);
        double r1 = std::sqrt(-2*std::log(uniform(state)));
        double a1 = 6.2831853071795864769 * uniform(state);
        double r2 = std::sqrt(-2*std::log(uniform(state)));
        double a2 = 6.2831853071795864769 * uniform(state);
        double normal[3]{r1*std::cos(a1), r1*std::sin(a1), r2*std::cos(a2)};
        double z[3]{law[2], law[3], law[4]};
        for (int j = 0; j < 3; ++j) {
            for (int k = 0; k <= j; ++k) z[j] += law[5+3*j+k] * normal[k];
        }
        unsigned scores[2]{};
        for (int j = 0; j < 2; ++j) {
            double w = law[j] + z[0] + z[j+1];
            if (!std::isfinite(w) || w >= std::log(65536.0)) return 2;
            if (w >= 0) {
                double score = std::exp(w);
                if (score >= 65536) return 2;
                scores[j] = static_cast<unsigned>(score);
                // libm exp can round across an integer boundary.
                if (scores[j] && w < std::log(scores[j])) --scores[j];
                else if (scores[j] < 65535 && w >= std::log(scores[j]+1)) ++scores[j];
            }
        }
        if (scores[0] == scores[1]) ++scores[next(state) >> 63];
        if (std::max(scores[0], scores[1]) > UINT16_MAX) return 3;
        result[2*i] = static_cast<std::uint16_t>(scores[swap ? 1 : 0]);
        result[2*i+1] = static_cast<std::uint16_t>(scores[swap ? 0 : 1]);
    }
    return 0;
}

extern "C" int component_rank(const std::uint16_t* draws, int count, std::int32_t* values,
                              std::uint32_t* counts) {
    if (count <= 0 || count > 65536) return 1;
    int maximum = 0;
    for (int i = 0; i < count; ++i) {
        if (draws[2*i] == draws[2*i+1]) return 2;
        maximum = std::max<int>({maximum, draws[2*i], draws[2*i+1]});
    }
    std::array<std::vector<unsigned>, 4> frequencies{
        std::vector<unsigned>(maximum+1), std::vector<unsigned>(maximum+1),
        std::vector<unsigned>(2*maximum+1), std::vector<unsigned>(2*maximum+1)};
    for (int i = 0; i < count; ++i) {
        int h = draws[2*i], a = draws[2*i+1];
        ++frequencies[0][h];
        ++frequencies[1][a];
        ++frequencies[2][h-a+maximum];
        ++frequencies[3][h+a];
    }
    for (int j = 0; j < 4; ++j) {
        int offset = j*count;
        for (unsigned i = 0; i < frequencies[j].size(); ++i) {
            if (frequencies[j][i]) {
                values[offset] = static_cast<int>(i) - (j == 2 ? maximum : 0);
                counts[offset++] = frequencies[j][i];
            }
        }
    }
    return 0;
}
