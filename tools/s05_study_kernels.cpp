// Bounded study kernels. The reference target remains in scripts/s05_conditional.cpp.
#include "../scripts/s05_count_kernel.h"

#include <algorithm>
#include <array>
#include <cmath>
#include <limits>
#include <random>
#include <vector>

namespace {

double centered_poisson(double log_rate, double rate, double score) {
    return score > 0 ? score * (log_rate - std::log(score)) + score - rate : -rate;
}

struct Node {
    double log_weight, gh, ga, hh, ha, aa;
};

} // namespace

extern "C" void s05_marginal(int games, const double* baseline, const double* scores,
                             int nodes, const double* quadrature, double* output) {
    // Per game offsets and log quadrature weights are precomputed in Julia.
    std::vector<Node> values(nodes);
    for (int g = 0; g < games; ++g) {
        const double yh = scores[2 * g];
        const double ya = scores[2 * g + 1];
        double highest = -std::numeric_limits<double>::infinity();
        for (int i = 0; i < nodes; ++i) {
            const double lh = baseline[2 * g] + quadrature[3 * i];
            const double la = baseline[2 * g + 1] + quadrature[3 * i + 1];
            const double h = std::exp(lh);
            const double a = std::exp(la);
            const auto count = s05::count_adjustment(h, a);
            const double lp = centered_poisson(lh, h, yh) + centered_poisson(la, a, ya)
                - count.log_normalizer + quadrature[3 * i + 2];
            const double factor = std::expm1(-count.log_normalizer);
            const double dh = count.home_gradient;
            const double da = count.away_gradient;
            // Under the tied-score law, E[K^2] = h*a. Its first moment is
            // recovered from the stable derivative of the no-tie normalizer.
            const double tied_mean = factor > 1e-14 ? h + dh / factor : 0;
            const double cross = factor > 1e-14
                ? factor * std::max(0.0, h * a - tied_mean * tied_mean)
                + (1 + 1 / factor) * dh * da : 0;
            const double hh = factor > 1e-14 ? cross - factor * h
                + (1 + 1 / factor) * dh * (dh - da) : 0;
            const double aa = factor > 1e-14 ? cross - factor * a
                + (1 + 1 / factor) * da * (da - dh) : 0;
            const double gh = yh - h + dh;
            const double ga = ya - a + da;
            values[i] = {lp, gh, ga, gh * gh - h + hh, gh * ga + cross, ga * ga - a + aa};
            highest = std::max(highest, lp);
        }
        double z = 0, gh = 0, ga = 0, hh = 0, ha = 0, aa = 0;
        for (const Node& node : values) {
            const double w = std::exp(node.log_weight - highest);
            z += w;
            gh += w * node.gh;
            ga += w * node.ga;
            hh += w * node.hh;
            ha += w * node.ha;
            aa += w * node.aa;
        }
        gh /= z;
        ga /= z;
        output[6 * g] = highest + std::log(z);
        output[6 * g + 1] = gh;
        output[6 * g + 2] = ga;
        output[6 * g + 3] = hh / z - gh * gh;
        output[6 * g + 4] = ha / z - gh * ga;
        output[6 * g + 5] = aa / z - ga * ga;
    }
}

namespace {

class Poisson {
public:
    explicit Poisson(double rate) {
        const int upper = static_cast<int>(std::ceil(rate + 15 * std::sqrt(rate + 1) + 30));
        mass.resize(upper + 1);
        cdf.resize(mass.size());
        survival.resize(mass.size());
        const int mode = static_cast<int>(rate);
        mass[mode] = std::exp(mode * std::log(rate) - rate - std::lgamma(mode + 1));
        for (int i = mode; i > 0; --i) mass[i - 1] = mass[i] * i / rate;
        for (int i = mode + 1; i <= upper; ++i) mass[i] = mass[i - 1] * rate / i;
        double cumulative = 0;
        for (int i = 0; i <= upper; ++i) {
            cumulative += mass[i];
            cdf[i] = cumulative;
        }
        cumulative = 0;
        for (int i = upper; i >= 0; --i) {
            survival[i] = cumulative;
            cumulative += mass[i];
        }
    }

    double below(int i) const {
        if (i < 0) return 0;
        return cdf[std::min(static_cast<std::size_t>(i), cdf.size() - 1)];
    }

    double above(int i) const {
        if (i < 0) return 1;
        return i < static_cast<int>(survival.size()) ? survival[i] : 0;
    }

    std::vector<double> mass, cdf, survival;
};

} // namespace

extern "C" int s05_predict(const double* values, const double* noise, int venue,
                           unsigned long long seed, int draws, double* output, int* scores) {
    constexpr int replicates = 4;
    std::mt19937_64 rng(seed);
    std::normal_distribution<double> normal;
    for (int d = 0; d < draws; ++d) {
        double* summary = output + 14 * d;
        std::fill(summary, summary + 14, 0);
        for (int r = 0; r < replicates; ++r) {
            const double p = noise[0] * normal(rng);
            const double g = noise[1] * normal(rng);
            const double eh = noise[2] * normal(rng);
            const double ea = noise[2] * normal(rng);
            const double shift = noise[4] * venue;
            const double center = values[3 * d] + (1 + noise[3]) * p + g - noise[5];
            const double rates[] = {std::exp(center + values[3 * d + 1] + shift + eh),
                                    std::exp(center + values[3 * d + 2] - shift + ea)};
            for (double rate : rates) if (!(rate > 0 && rate < 10000)) return 1;
            const Poisson home(rates[0]), away(rates[1]);
            double tie = 0, tie1 = 0, tie2 = 0, win = 0, loss = 0;
            double margin_low = 0, margin_high = 0, total_low = 0, total_high = 0;
            for (std::size_t i = 0; i < home.mass.size(); ++i) {
                const int k = static_cast<int>(i);
                const double mass = home.mass[i];
                if (i < away.mass.size()) {
                    const double diag = mass * away.mass[i];
                    tie += diag;
                    tie1 += diag * k;
                    tie2 += diag * k * k;
                    if (k * 2 <= 120) total_low -= diag;
                    if (k * 2 >= 180) total_high -= diag;
                }
                win += mass * away.below(k - 1);
                loss += mass * away.above(k);
                margin_low += mass * away.above(k + 19);
                margin_high += mass * away.below(k - 20);
                total_low += mass * away.below(120 - k);
                total_high += mass * away.above(179 - k);
            }
            const double n = (1 - tie) * replicates;
            const double h = rates[0], a = rates[1];
            const double means[] = {h - tie1, a - tie1, h - a, h + a - 2 * tie1};
            const double moments[] = {h + h*h - tie2, a + a*a - tie2,
                h + a + (h-a)*(h-a), h + a + (h+a)*(h+a) - 4*tie2};
            for (int k = 0; k < 4; ++k) {
                summary[k] += means[k] / n;
                summary[k + 4] += moments[k] / n;
            }
            summary[8] += win / n;
            summary[9] += margin_low / n;
            summary[10] += margin_high / n;
            summary[11] += total_low / n;
            summary[12] += total_high / n;
            summary[13] += loss / n;
            int hs, as;
            std::poisson_distribution<int> h_count(h), a_count(a);
            do {
                hs = h_count(rng);
                as = a_count(rng);
            } while (hs == as);
            scores[2 * (d * replicates + r)] = hs;
            scores[2 * (d * replicates + r) + 1] = as;
        }
    }
    return 0;
}
