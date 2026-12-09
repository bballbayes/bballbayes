// Reference-target HMC for one cutoff conditional on a fixed prefix parameter draw.
#include "s05_count_kernel.h"

#include <algorithm>
#include <cmath>
#include <limits>
#include <random>
#include <vector>

namespace {

struct Game {
    int home, away;
    double log_pace, home_score, away_score, venue;
};

struct Context {
    int teams, games, drift;
    double log_pace_anchor, log_rate_anchor, venue, beta;
    double pace_noise, shared_noise, side_noise;
    double offense_scale, defense_scale, team_pace_scale;
    double league_pace_scale, league_rate_scale, league_pace_prior, league_rate_prior;
};

int latent_start(const Context& c) {
    return 3 * c.teams + 2 * c.drift;
}

class Conditional {
public:
    Conditional(Context context, const Game* games, const double* inherited)
        : c(context), rows(games), prior(inherited), centered(3 * c.teams) {}

    int size() const { return latent_start(c) + 2 * c.games; }

    double evaluate(const double* state, double* gradient) {
        const int n = c.teams;
        const int start = latent_start(c);
        const int size = this->size();
        const double scales[3] = {c.offense_scale, c.defense_scale, c.team_pace_scale};
        double log_density = 0;
        std::fill(gradient, gradient + size, 0.0);

        for (int component = 0; component < 3; ++component) {
            const int offset = n * component;
            double mean = 0;
            for (int i = offset; i < offset + n; ++i) {
                centered[i] = prior[i] + scales[component] * state[i];
                mean += centered[i];
            }
            for (int i = offset; i < offset + n; ++i) centered[i] -= mean / n;
        }

        // This orthogonal construction preserves variance and covariance of the
        // original shared shock and two independent side shocks.
        const double side = c.side_noise / std::sqrt(2.0);
        const double common = std::hypot(c.shared_noise, side);
        const double spread = c.beta * c.pace_noise;
        const double half_rate_variance = (spread * spread + common * common + side * side) / 2;
        const double pace_variance = c.pace_noise * c.pace_noise;
        const double pace_anchor = c.log_pace_anchor + (c.drift ?
            c.league_pace_prior + c.league_pace_scale * state[3 * n] : 0);
        const double rate_anchor = c.log_rate_anchor + (c.drift ?
            c.league_rate_prior + c.league_rate_scale * state[3 * n + 1] : 0);

        for (int g = 0; g < c.games; ++g) {
            const Game& row = rows[g];
            const int h = row.home;
            const int a = row.away;
            const int j = start + 2 * g;
            const double u = row.log_pace - pace_anchor
                - (centered[2 * n + h] + centered[2 * n + a]) / 2 + pace_variance / 2;
            const double base = row.log_pace + rate_anchor - half_rate_variance + c.beta * u
                + common * state[j];
            const double shift = c.venue * row.venue + side * state[j + 1];
            const double log_h = base + centered[h] - centered[n + a] + shift;
            const double log_a = base + centered[a] - centered[n + h] - shift;
            const double lambda_h = std::exp(log_h);
            const double lambda_a = std::exp(log_a);
            const s05::CountAdjustment count = s05::count_adjustment(lambda_h, lambda_a);
            log_density += row.home_score * log_h + row.away_score * log_a - lambda_h - lambda_a
                - count.log_normalizer - (u * u) / (2 * pace_variance);
            const double home = row.home_score - lambda_h + count.home_gradient;
            const double away = row.away_score - lambda_a + count.away_gradient;
            const double pace = u / pace_variance - c.beta * (home + away);
            gradient[h] += home;
            gradient[a] += away;
            gradient[n + h] -= away;
            gradient[n + a] -= home;
            gradient[2 * n + h] += pace / 2;
            gradient[2 * n + a] += pace / 2;
            gradient[j] = common * (home + away);
            gradient[j + 1] = side * (home - away);
            if (c.drift) {
                gradient[3 * n] += pace * c.league_pace_scale;
                gradient[3 * n + 1] += (home + away) * c.league_rate_scale;
            }
        }
        for (int component = 0; component < 3; ++component) {
            const int offset = n * component;
            double mean = 0;
            for (int i = offset; i < offset + n; ++i) mean += gradient[i];
            for (int i = offset; i < offset + n; ++i) {
                gradient[i] = scales[component] * (gradient[i] - mean / n);
            }
        }
        for (int k = 0; k < size; ++k) {
            log_density -= state[k] * state[k] / 2;
            gradient[k] -= state[k];
        }
        return log_density;
    }

private:
    Context c;
    const Game* rows;
    const double* prior;
    std::vector<double> centered;
};

std::vector<double> kinetic_metric(const Context& c, const Game* games, int size, bool adapt) {
    std::vector<double> precision(size, 1.0);
    if (!adapt) return precision;
    const double pace_variance = c.pace_noise * c.pace_noise;
    const double side = c.side_noise / std::sqrt(2.0);
    const double common = std::hypot(c.shared_noise, side);
    for (int g = 0; g < c.games; ++g) {
        const Game& row = games[g];
        const double home = std::max(1.0, row.home_score);
        const double away = std::max(1.0, row.away_score);
        const double both = home + away;
        precision[row.home] += home * c.offense_scale * c.offense_scale;
        precision[row.away] += away * c.offense_scale * c.offense_scale;
        precision[c.teams + row.away] += home * c.defense_scale * c.defense_scale;
        precision[c.teams + row.home] += away * c.defense_scale * c.defense_scale;
        const double pace = 1 / pace_variance + c.beta * c.beta * both;
        const double team = pace * c.team_pace_scale * c.team_pace_scale / 4;
        precision[2 * c.teams + row.home] += team;
        precision[2 * c.teams + row.away] += team;
        if (c.drift) {
            precision[3 * c.teams] += pace * c.league_pace_scale * c.league_pace_scale;
            precision[3 * c.teams + 1] += both * c.league_rate_scale * c.league_rate_scale;
        }
        precision[latent_start(c) + 2 * g] += both * common * common;
        precision[latent_start(c) + 2 * g + 1] += both * side * side;
    }
    for (double& value : precision) value = 1 / std::sqrt(value);
    return precision;
}

double kinetic(const std::vector<double>& momentum, const std::vector<double>& inverse_scale) {
    double out = 0;
    for (std::size_t k = 0; k < momentum.size(); ++k) {
        const double scaled = momentum[k] * inverse_scale[k];
        out += scaled * scaled;
    }
    return out / 2;
}

} // namespace

extern "C" void s05_count(double home, double away, double* output) {
    const s05::CountAdjustment result = s05::count_adjustment(home, away);
    output[0] = result.log_normalizer;
    output[1] = result.home_gradient;
    output[2] = result.away_gradient;
}

extern "C" double s05_gradient(const Context* context, const Game* games, const double* prior,
                              const double* state, double* gradient) {
    return Conditional(*context, games, prior).evaluate(state, gradient);
}

namespace {

void sample_chain(const Context* context, const Game* games, const double* prior,
                  unsigned long long seed, int warmup, int samples, const int* indices,
                  int monitors, double* output, double* stats, bool precondition) {
    Conditional model(*context, games, prior);
    const int size = model.size();
    const auto metric = kinetic_metric(*context, games, size, precondition);
    std::vector<double> state(size), gradient(size), proposed(size), proposed_gradient(size),
        momentum(size);
    std::mt19937_64 engine(seed);
    std::normal_distribution<double> normal;
    std::uniform_real_distribution<double> uniform(0, 1);
    std::uniform_int_distribution<int> path(8, 23);
    for (double& x : state) x = (precondition ? 0.5 : 0.1) * normal(engine);
    double log_density = model.evaluate(state.data(), gradient.data());
    double log_step = std::log(0.05);
    double log_step_sum = 0;
    double accept_rate = 0, evaluations = 1, divergences = 0;
    for (int i = 0; i < warmup + samples; ++i) {
        proposed = state;
        proposed_gradient = gradient;
        for (int k = 0; k < size; ++k) momentum[k] = normal(engine) / metric[k];
        double current_energy = -log_density + kinetic(momentum, metric);
        double new_density = log_density;
        double step = std::exp(log_step) * (0.85 + 0.30 * uniform(engine));
        int steps = path(engine);
        for (int j = 0; j < steps; ++j) {
            for (int k = 0; k < size; ++k) {
                momentum[k] += step * proposed_gradient[k] / 2;
                proposed[k] += step * (momentum[k] * metric[k]) * metric[k];
            }
            new_density = model.evaluate(proposed.data(), proposed_gradient.data());
            ++evaluations;
            if (!std::isfinite(new_density)) break;
            for (int k = 0; k < size; ++k) momentum[k] += step * proposed_gradient[k] / 2;
        }
        const double error = -new_density + kinetic(momentum, metric) - current_energy;
        const bool finite = std::isfinite(error);
        const double probability = finite ? std::exp(std::min(0.0, -error)) : 0;
        if (uniform(engine) < probability) {
            state.swap(proposed);
            gradient.swap(proposed_gradient);
            log_density = new_density;
        }
        if (i < warmup) {
            log_step += 0.18 / std::sqrt(1 + i / 30.0) * (probability - 0.8);
            log_step = std::clamp(log_step, -12.0, 0.0);
            if (i >= warmup / 2) log_step_sum += log_step;
            if (i == warmup - 1) log_step = log_step_sum / (warmup - warmup / 2);
        } else {
            accept_rate += probability;
            divergences += !finite || std::abs(error) > 1000;
            for (int k = 0; k < monitors; ++k) {
                const int index = indices[k];
                double value = log_density;
                if (index >= 0) {
                    value = state[index];
                } else if (index < -1) {
                    const int begin = (-index - 2) * context->teams;
                    value = 0;
                    for (int j = 0; j < context->teams; ++j) value += state[begin + j];
                    value /= context->teams;
                }
                output[(i - warmup) * monitors + k] = value;
            }
        }
    }
    stats[0] = accept_rate / samples;
    stats[1] = divergences;
    stats[2] = evaluations;
    stats[3] = std::exp(log_step);
}

} // namespace

extern "C" void s05_chain(const Context* context, const Game* games, const double* prior,
                          unsigned long long seed, int warmup, int samples, const int* indices,
                          int monitors, double* output, double* stats) {
    sample_chain(context, games, prior, seed, warmup, samples, indices, monitors, output, stats,
                 false);
}

extern "C" void s05_metric_chain(const Context* context, const Game* games, const double* prior,
                                 unsigned long long seed, int warmup, int samples,
                                 const int* indices, int monitors, double* output, double* stats) {
    sample_chain(context, games, prior, seed, warmup, samples, indices, monitors, output, stats,
                 true);
}
