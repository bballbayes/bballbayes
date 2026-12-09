"""Matched fixed-prefix posterior predictive diagnostics on one earlier cutoff."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from math import exp, log
from pathlib import Path
from random import Random
from statistics import correlation, fmean, variance

from . import run_development_point_models as archive
from . import s05_pilot
from .evaluate_development import percentile
from .s05_evidence import inner_forecasts, CHAMPION
from .s05_probability import PoissonPair


def fixture_panel(root, count):
    year = s05_pilot.EARLIER_SEASON
    data = s05_pilot.inner_input(root, year)
    labels, _ = inner_forecasts(root, year, CHAMPION)
    labels = {row["game_id"]: row for row in labels}
    regime, = data["regimes"]
    available = regime["history"][count - 1]["available"]
    index = {team: i for i, team in enumerate(regime["roster"])}
    panel = []
    for target in regime["targets"]:
        tip = archive.s03.policy.utc_time(target["cutoff_utc"]).timestamp()
        label = labels[target["game_id"]]
        if tip < available or not label["possessions"] or target["venue"] is None:
            continue
        panel.append((index[target["home_team_id"]], index[target["away_team_id"]],
                      int(target["venue"] == "home"), label["possessions"], label["score"]))
    # Use deterministic coverage over the remaining chronological panel.
    maximum = min(24, len(panel))
    return tuple(panel[len(panel) * i // maximum] for i in range(maximum))


def columns(teams, targets):
    probe = {f"center_{block}": -2 - block for block in range(3)}
    for team in sorted({team for row in targets for team in row[:2]}):
        for block in range(3):
            probe[f"team_{block}_{team}"] = block * teams + team
    return probe


def structural(context, row, h, a):
    scales = (context.offense_scale, context.defense_scale, context.team_pace_scale)

    def effect(block, team):
        return scales[block] * (row[f"team_{block}_{team}"] - row[f"center_{block}"])

    lp = context.log_pace_anchor + (effect(2, h) + effect(2, a)) / 2
    lr = context.log_rate_anchor
    if context.drift:
        lp += context.league_pace_scale * row["league_pace_raw"]
        lr += context.league_rate_scale * row["league_rate_raw"]
    return lp, lr + effect(0, h) - effect(1, a), lr + effect(0, a) - effect(1, h)


def draw_pair(context, row, fixture, rng, observed_volume=False):
    h, a, venue, observed_p, _ = fixture
    pstar, qh, qa = structural(context, row, h, a)
    hp = context.pace_noise**2 / 2
    if observed_volume:
        volume = log(observed_p)
        u = volume - pstar + hp
    else:
        u = context.pace_noise * rng.gauss(0, 1)
        volume = pstar - hp + u
    variance_adjustment = ((context.beta * context.pace_noise)**2 + context.shared_noise**2
                           + context.side_noise**2) / 2
    common = volume + context.beta * u + context.shared_noise * rng.gauss(0, 1) - variance_adjustment
    shift = context.venue * venue
    rates = [exp(common + q + sign * shift + context.side_noise * rng.gauss(0, 1))
             for q, sign in ((qh, 1), (qa, -1))]
    return PoissonPair(*rates).draw(rng)


def diagnostics(draws, actual):
    scores = {
        "home": ([p[0] for p in draws], actual[0]), "away": ([p[1] for p in draws], actual[1]),
        "margin": ([h - a for h, a in draws], actual[0] - actual[1]),
        "total": ([h + a for h, a in draws], sum(actual)),
    }
    result = {}
    for name, (samples, outcome) in scores.items():
        ordered = sorted(samples)
        expected = fmean(samples)
        result[name] = {
            "bias": expected - outcome, "absolute_error": abs(expected - outcome),
            "dispersion_ratio": (expected - outcome)**2 / variance(samples),
            "in_80": percentile(ordered, .10) <= outcome <= percentile(ordered, .90),
            "in_95": percentile(ordered, .025) <= outcome <= percentile(ordered, .975),
        }
    return result


def predict(context, targets, posterior):
    rng = Random(398931)
    matrices, conditional_draws = [], []
    for target in targets:
        draws = [draw_pair(context, draw, target, rng) for draw in posterior]
        matrices.append(diagnostics(draws, target[-1]))
        # The observed pace enters this retrospective discrepancy only.
        conditional_draws.append([draw_pair(context, draw, target, rng, observed_volume=True) for draw in posterior])
    offsets = [tuple(map(fmean, zip(*rows))) for rows in conditional_draws]

    def residual_corr(scores):
        deltas = [[(y - expected) / target[3] for y, expected in zip(pair, means)]
                  for pair, means, target in zip(scores, offsets, targets)]
        return correlation(*zip(*deltas))

    conditional_rate_check = sorted(residual_corr(scores) for scores in zip(*conditional_draws))
    return {
        "diagnostic_targets": len(targets),
        "posterior_prediction_draws_per_target": len(posterior),
        "observed_conditional_rate_residual_correlation": residual_corr([row[-1] for row in targets]),
        "replicated_conditional_rate_residual_correlation_90": [
            percentile(conditional_rate_check, .05), percentile(conditional_rate_check, .95)
        ],
        "score_diagnostics": {
            effect: {name: fmean(row[effect][name] for row in matrices)
                     for name in matrices[0][effect]} for effect in matrices[0]
        },
    }


def compare(binary, root, count):
    panel = s05_pilot.empirical_panel(root, count)
    targets = fixture_panel(root, count)
    if len(targets) < 4:
        raise ValueError("Insufficient post-cutoff fixtures for the probe")
    monitor = columns(panel.teams, targets)
    summaries = {}
    for name, drift, multiplier in (("drift", True, 1.0), ("fixed", False, 1.0),
                                    ("drift_prior_wider", True, 2.0)):
        tasks = [(binary, panel, drift, multiplier, 600, 1200, seed, monitor) for seed in s05_pilot.SEEDS]
        with ProcessPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(s05_pilot.chain, tasks))
        monitored_names = list(results[0]["monitors"])
        posterior = [dict(zip(monitored_names, row)) for chain in results
                     for row in list(zip(*chain["monitors"].values()))[::4]]
        summaries[name] = {
            "pilot": predict(panel.conditional(drift, multiplier), targets, posterior),
            "monitors": {key: s05_pilot.chain_quality([r["monitors"][key] for r in results])
                         for key in ("log_density", "offense_0_raw", "defense_0_raw", "pace_0_raw",
                                     "league_pace_raw", "league_rate_raw") if key in monitored_names},
            "conditional_cpu_seconds": sum(r["cpu_seconds"] for r in results),
            "post_warmup_divergences": sum(r["divergences"] for r in results),
        }
    return summaries


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--archive", type=Path, required=True)
    cli.add_argument("--solver", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    opts = cli.parse_args()
    output = archive.private_directory(opts.output.parent) / opts.output.name
    archive.private_json(output, compare(opts.solver, opts.archive, 5000))


if __name__ == "__main__":
    main()
