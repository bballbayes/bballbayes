// Sparse convex fits for the S04 quasi-loss. Called by the offline Python runner.
#include <algorithm>
#include <cmath>
#include <limits>
#include <numeric>
#include <vector>

namespace {

using Vector = std::vector<double>;
constexpr double floor_mean = 0.1;
constexpr double feasibility_tolerance = 1e-8;
constexpr double stationarity_tolerance = 1e-6;

struct Row {
    int first, second;
    double first_coefficient, second_coefficient, venue;
    double weight, weighted_response;
};

struct Bound {
    int first, second;
    double a, b, venue, limit;
    bool operator==(const Bound& other) const {
        return first == other.first && second == other.second &&
               a == other.a && b == other.b && venue == other.venue && limit == other.limit;
    }
};

struct Range {
    int begin, end;
};

struct Problem {
    int teams, size, row_count;
    bool log_link, pace, fit_venue;
    double fixed_venue, penalty, weight_scale;
    const Row* rows;
    const double* prior;
    const int* block;
    const int* active;
    std::vector<Range> seasons;
    std::vector<Range> centers;

    Problem(int n, int m, bool logged, bool pace_fit, bool venue_fit,
            double venue, double ridge, double weight, const Row* observations, const double* priors,
            const int* season_block, const int* free_variables)
        : teams(n), size(pace_fit ? n : 2 * n + venue_fit), row_count(m),
          log_link(logged), pace(pace_fit), fit_venue(venue_fit), fixed_venue(venue),
          penalty(ridge), weight_scale(weight), rows(observations), prior(priors), block(season_block),
          active(free_variables) {
        for (int i = 0; i < n; ++i) {
            if (i == 0 || block[i] != block[i - 1]) seasons.push_back({i, i});
            seasons.back().end = i + 1;
        }
        for (int offset = 0; offset < (pace ? teams : 2 * teams); offset += teams) {
            for (const auto& range : seasons) {
                centers.push_back({offset + range.begin, offset + range.end});
            }
        }
    }

    void center(Vector& x, const Vector& inverse_metric, bool direction) const {
        for (std::size_t c = 0; c < centers.size(); ++c) {
            const auto& range = centers[c];
            double sum = 0, free_weight = 0;
            for (int i = range.begin; i < range.end; ++i) {
                if (!active[i]) x[i] = direction ? 0 : prior[i];
                else {
                    sum += x[i] - (direction ? 0 : prior[i]);
                    free_weight += inverse_metric[i];
                }
            }
            if (!free_weight) continue;
            double shift = sum / free_weight;
            for (int i = range.begin; i < range.end; ++i)
                if (active[i]) x[i] -= shift * inverse_metric[i];
        }
    }

    double venue(const Vector& x) const {
        return fit_venue ? x.back() : fixed_venue;
    }

    double evaluate(const Vector& x, Vector& gradient) const {
        std::fill(gradient.begin(), gradient.end(), 0);
        double loss = 0;
        const double gamma = venue(x);
        for (int i = 0; i < row_count; ++i) {
            const auto& r = rows[i];
            double predictor = r.first_coefficient * x[r.first] +
                               r.second_coefficient * x[r.second] + r.venue * gamma;
            double mean = log_link ? std::exp(predictor) : 1 + predictor;
            if (!(mean > 0) || !std::isfinite(mean)) return std::numeric_limits<double>::infinity();
            // Constants depending only on the response are omitted.
            loss += r.weight * mean - r.weighted_response * (log_link ? predictor : std::log(mean));
            double slope = log_link ? r.weight * mean - r.weighted_response
                                    : r.weight - r.weighted_response / mean;
            slope *= weight_scale;
            gradient[r.first] += slope * r.first_coefficient;
            gradient[r.second] += slope * r.second_coefficient;
            if (fit_venue) gradient.back() += slope * r.venue;
        }
        loss *= weight_scale;
        for (int i = 0; i < size; ++i) {
            const double ridge = fit_venue && i == size - 1 ? 10 : penalty;
            double delta = x[i] - prior[i];
            loss += 0.5 * ridge * delta * delta;
            gradient[i] += ridge * delta;
        }
        return loss;
    }

    // A linear separator examines extrema instead of materializing all admissible matchups.
    void bounds(const Vector& x, std::vector<Bound>& candidates) const {
        candidates.clear();
        const double limit = 1 - floor_mean;
        if (fit_venue) {
            candidates.push_back({-1, -1, 0, 0, 1, limit});
            candidates.push_back({-1, -1, 0, 0, -1, limit});
        }
        for (const auto& range : seasons) {
            int first = range.begin, second = -1, toughest = range.begin;
            for (int i = range.begin + 1; i < range.end; ++i) {
                if (x[i] < x[first]) {
                    second = first;
                    first = i;
                } else if (second < 0 || x[i] < x[second]) {
                    second = i;
                }
                if (!pace && x[teams + i] > x[teams + toughest]) toughest = i;
            }
            if (pace) {
                candidates.push_back({first, -1, -0.5, 0, 0, limit});
                if (second >= 0) {
                    candidates.push_back({std::min(first, second), std::max(first, second),
                                          -0.5, -0.5, 0, limit});
                }
                continue;
            }
            candidates.push_back({first, -1, -1, 0, 0, limit});
            candidates.push_back({teams + toughest, -1, 1, 0, 0, limit});
            if (second < 0) continue;
            int other = -1;
            for (int i = range.begin; i < range.end; ++i) {
                if (i != first && (other < 0 || x[teams + i] > x[teams + other])) other = i;
            }
            if (toughest == first) {
                if (x[teams + toughest] - x[second] > x[teams + other] - x[first])
                    first = second;
                else
                    toughest = other;
            }
            if (fit_venue) {
                candidates.push_back({first, teams + toughest, -1, 1, -1, limit});
                candidates.push_back({first, teams + toughest, -1, 1, 1, limit});
            } else {
                candidates.push_back({first, teams + toughest, -1, 1, 0, limit - std::abs(fixed_venue)});
            }
        }
    }

    double dot(const Bound& bound, const Vector& x) const {
        double value = 0;
        if (bound.first >= 0) value += bound.a * x[bound.first];
        if (bound.second >= 0) value += bound.b * x[bound.second];
        if (fit_venue) value += bound.venue * x.back();
        return value;
    }

    Vector normal(const Bound& bound, const Vector& inverse_metric) const {
        Vector vector(size, 0);
        if (bound.first >= 0) vector[bound.first] += bound.a * inverse_metric[bound.first];
        if (bound.second >= 0) vector[bound.second] += bound.b * inverse_metric[bound.second];
        if (fit_venue) vector.back() += bound.venue * inverse_metric.back();
        center(vector, inverse_metric, true);
        return vector;
    }

    Vector inverse_metric() const {
        Vector diagonal(size, penalty);
        if (fit_venue) diagonal.back() = 10;
        for (int i = 0; i < row_count; ++i) {
            const auto& r = rows[i];
            double weight = weight_scale * r.weight;
            diagonal[r.first] += weight * r.first_coefficient * r.first_coefficient;
            diagonal[r.second] += weight * r.second_coefficient * r.second_coefficient;
            if (fit_venue) diagonal.back() += weight * r.venue * r.venue;
        }
        for (auto& entry : diagonal) entry = 1.0 / entry;
        return diagonal;
    }
};

double dot(const Vector& a, const Vector& b) {
    return std::inner_product(a.begin(), a.end(), b.begin(), 0.0);
}

struct Constraint {
    Bound row;
    Vector normal;
    double norm_squared;
    double multiplier = 0;
};

// Euclidean projection using coordinate minimization of the nonnegative dual.
// New rows are separated only if they are violated by the current iterate.
bool project(const Problem& fit, Vector& x, const Vector& inverse_metric,
             std::vector<Constraint>& constraints, int limit = 3000) {
    fit.center(x, inverse_metric, false);
    constraints.clear();
    if (fit.log_link) return true;
    std::vector<Bound> candidates;
    for (int sweep = 0; sweep < limit; ++sweep) {
        double movement = 0;
        for (auto& constraint : constraints) {
            double change = std::max(-constraint.multiplier,
                (fit.dot(constraint.row, x) - constraint.row.limit) / constraint.norm_squared);
            constraint.multiplier += change;
            movement = std::max(movement, std::abs(change));
            for (int i = 0; i < fit.size; ++i) x[i] -= change * constraint.normal[i];
        }
        bool violated = false;
        fit.bounds(x, candidates);
        for (const auto& bound : candidates) {
            if (fit.dot(bound, x) <= bound.limit + 1e-11) continue;
            violated = true;
            auto found = std::find_if(constraints.begin(), constraints.end(),
                                      [&](const Constraint& c) { return c.row == bound; });
            if (found != constraints.end()) continue;
            Vector normal = fit.normal(bound, inverse_metric);
            const double squared = fit.dot(bound, normal);
            if (squared < 1e-25) return false;
            constraints.push_back({bound, std::move(normal), squared});
        }
        if (!violated && movement < 1e-11) return true;
    }
    return false;
}

double constraint_violation(const Problem& fit, const Vector& x) {
    double result = 0;
    for (const auto& group : fit.centers) {
        double sum = 0;
        for (int i = group.begin; i < group.end; ++i) {
            sum += x[i];
            if (!fit.active[i]) result = std::max(result, std::abs(x[i] - fit.prior[i]));
        }
        result = std::max(result, std::abs(sum));
    }
    if (!fit.log_link) {
        std::vector<Bound> candidates;
        fit.bounds(x, candidates);
        for (const auto& bound : candidates)
            result = std::max(result, fit.dot(bound, x) - bound.limit);
    }
    return result;
}

int solve(const Problem& fit, Vector& x, double* diagnostics) {
    std::vector<Constraint> constraints;
    if (!project(fit, x, Vector(fit.size, 1), constraints)) return 1;
    const Vector inverse_metric = fit.inverse_metric();
    Vector g(fit.size), next_g(fit.size), endpoint(fit.size), step(fit.size), next(fit.size);
    double value = fit.evaluate(x, g);
    double scale = 0.5;
    for (int iteration = 0; iteration < 800; ++iteration) {
        if (!std::isfinite(value)) return 2;
        while (true) {
            for (int i = 0; i < fit.size; ++i) endpoint[i] = x[i] - scale * inverse_metric[i] * g[i];
            if (project(fit, endpoint, inverse_metric, constraints, 120)) break;
            scale *= 0.25;
            if (scale < 1e-7) return 1;
        }
        double residual = 0;
        for (int i = 0; i < fit.size; ++i) {
            step[i] = endpoint[i] - x[i];
            residual = std::max(residual, std::abs(step[i]) / (scale * inverse_metric[i]));
        }
        double complementarity = 0;
        for (const auto& constraint : constraints)
            complementarity = std::max(complementarity, constraint.multiplier / scale *
                std::abs(fit.dot(constraint.row, x) - constraint.row.limit));
        double violation = constraint_violation(fit, x);
        diagnostics[0] = iteration;
        diagnostics[1] = violation;
        diagnostics[2] = residual;
        diagnostics[3] = complementarity;
        diagnostics[4] = std::count_if(constraints.begin(), constraints.end(),
                                       [](const Constraint& c) { return c.multiplier > 1e-11; });
        if (diagnostics[1] <= feasibility_tolerance &&
            diagnostics[2] <= stationarity_tolerance && diagnostics[3] <= stationarity_tolerance)
            return 0;

        const double derivative = dot(g, step);
        double length = 1, next_value;
        do {
            for (int i = 0; i < fit.size; ++i) next[i] = x[i] + length * step[i];
            next_value = fit.evaluate(next, next_g);
            if (next_value <= value + 1e-4 * length * derivative + 1e-13 * std::abs(value))
                break;
            length *= 0.5;
            if (length < 1e-12) return 3;
        } while (true);
        double curvature = 0, norm = 0;
        for (int i = 0; i < fit.size; ++i) {
            curvature += step[i] * (next_g[i] - g[i]);
            norm += step[i] * step[i] / inverse_metric[i];
        }
        if (curvature > 0) scale = std::clamp(length * norm / curvature, 1e-4, 8.0);
        x.swap(next);
        g.swap(next_g);
        value = next_value;
    }
    return 4;
}

} // namespace

extern "C" int s04_fit(int teams, int count, int logged, int pace, int fit_venue, double venue,
                       double penalty, double weight, const Row* rows, const double* prior, const int* block,
                       const int* active, double* values, double* diagnostics) {
    const Problem fit(teams, count, logged, pace, fit_venue, venue, penalty, weight, rows, prior,
                      block, active);
    Vector state(values, values + fit.size);
    const int status = solve(fit, state, diagnostics);
    if (status == 0) std::copy(state.begin(), state.end(), values);
    return status;
}

extern "C" int s04_project(int teams, int pace, double venue, const double* zero,
                           const int* block, const int* active, double* values) {
    const Problem fit(teams, 0, false, pace, false, venue, 1.0, 1.0, nullptr, zero, block, active);
    Vector state(values, values + fit.size);
    std::vector<Constraint> constraints;
    if (!project(fit, state, Vector(fit.size, 1), constraints)) return -1;
    std::copy(state.begin(), state.end(), values);
    return constraints.size();
}
