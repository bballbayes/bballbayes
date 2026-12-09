// Float64 count likelihood shared by the CPU reference and optional CUDA benchmark.
#pragma once

#include <cmath>

#if defined(__CUDACC__)
#define S05_DEVICE __host__ __device__
#else
#define S05_DEVICE
#endif

namespace s05 {

struct CountAdjustment {
    double log_normalizer;
    double home_gradient;
    double away_gradient;
};

S05_DEVICE inline double scaled_bessel_expansion(double x, int order) {
    double sum = 1.0;
    double term = 1.0;
    for (int k = 1; k <= 14; ++k) {
        const double odd = 2 * k - 1;
        term *= (odd * odd - 4.0 * order * order) / (8.0 * x * k);
        sum += term;
    }
    return sum;
}

// Returns log Pr(H != A) and derivatives of its negative with respect to log rates.
S05_DEVICE inline CountAdjustment count_adjustment(double home, double away) {
    const double root_home = sqrt(home);
    const double root_away = sqrt(away);
    const double x = 2.0 * root_home * root_away;
    double log_tie, ratio;
    if (x >= 50.0) {
        const double bessel0 = scaled_bessel_expansion(x, 0);
        const double bessel1 = scaled_bessel_expansion(x, 1);
        const double distance = root_home - root_away;
        log_tie = -distance * distance - 0.5 * log(6.2831853071795864769 * x) + log(bessel0);
        ratio = bessel1 / bessel0;
    } else {
        const double x_square = 0.25 * x * x;
        double tail0 = x_square;
        double sum1 = 1.0;
        double term0 = x_square;
        double term1 = 1.0;
        for (int k = 1; k <= 100; ++k) {
            term0 *= x_square / ((k + 1.0) * (k + 1.0));
            term1 *= x_square / (k * (k + 1.0));
            tail0 += term0;
            sum1 += term1;
            if (term0 < 1e-17 * (1.0 + tail0) && term1 < 1e-17 * sum1) break;
        }
        log_tie = -home - away + log1p(tail0);
        ratio = 0.5 * x * sum1 / (1.0 + tail0);
    }
    const double mass = -expm1(log_tie);
    const double factor = exp(log_tie) / mass;
    const double expected_tied_points = 0.5 * x * ratio;
    return {log(mass), factor * (expected_tied_points - home),
            factor * (expected_tied_points - away)};
}

} // namespace s05

#undef S05_DEVICE
