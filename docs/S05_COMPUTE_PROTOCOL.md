# S05 conditional-inference study protocol

Owner authorized bounded computational exploration and local commits on 2026-12-09. The study measures conditional inference given a representative fixed prefix draw. It does not establish fold-prefix convergence or the accuracy of the modular prefix mixture. The approved model, conditional target, HMC reference, frozen S04 controls, D-04 population and thresholds, and ending-year 2026 access boundary govern this study.

## Panel and acquisition

- Synthetic dense: 12 teams, 240 games, generator seed 80809. Chronological provider-proxy 2023: first 320 and 5,000 paired histories at 24 hours under the pinned S04 selection manifest and its verified earlier input. Include the doubled conditional team and league prior scale at 5,000 as the preflight failure case. This is a sensitivity target already used in preflight.
- Use six diagnostic fixtures per history, deterministic from team indices under the synthetic case and from the first six eligible post-history schedule entries with known venue under the earlier cases. Read fixture team and venue fields only for predictions. Monitor both league deviations, offense, defense and pace contrasts between the two teams in each fixture, and the conditional predictive quantities. Report the worst discrepancy across monitored quantities and fixtures per panel. Rows remain in the record when a fit fails.
- Keep the joint conditional target. Resolve poor mixing through an HMC kinetic metric and adaptation, with an unchanged density and Metropolis correction. Use four independent chains and record rank/folded split R-hat, bulk and tail ESS, acceptance, divergence count and trajectory length support. Escalate draws when precision requires it. Reference gate: R-hat < 1.01, bulk and tail ESS ≥400, zero retained divergences. A failed reference precludes conclusions on comparative fidelity.
- Evaluate two-dimensional Gauss–Hermite integration of the conditional rate shocks, a sparse joint posterior Laplace approximation using score and pace likelihood curvature, Gaussian mean-field VI, and tempered SMC with likelihood rejuvenation. Parameters that are nuisance gauges are excluded from agreement summaries. For SMC report independent seeds, weight ESS and resampling/degeneracy diagnostics separately from HMC ESS. Gaussian sampling ESS measures approximation sampling error only.
- For exact deterministic expressions use scaled error ≤1e-8 for log density and gradient and absolute error ≤1e-10 for probabilities where an independent reference exists. Separately probe reduced quadrature order against higher order at representative states. Report measured errors and arithmetic failures.

## Proposed approximation agreement screen

These are study thresholds proposed before results. Agreement requires the upper 95% Monte Carlo bound of each absolute discrepancy to fit inside its tolerance. Use independent candidate runs and chain blocking for the reference and report unresolved precision as inconclusive. A clear failure has its lower bound outside tolerance. For normalizing errors use the HMC parameter SD or predictive variance as specified.

| Quantity | Maximum discrepancy |
| --- | ---: |
| Parameter posterior means | 0.15 HMC SD |
| Parameter posterior SDs | 10% relative |
| Parameter 5th and 95th percentiles | 0.25 HMC SD |
| Parameter pair correlations | 0.10 absolute |
| Expected home, away, margin and total scores | 0.35 points |
| Home, away, margin and total predictive variance | 7.5% relative |
| Home win probability | 0.010 absolute |
| Central 80% and 95% predictive interval endpoints for all four score transforms | 2 points |
| Pr(home margin ≤ −20), Pr(home margin ≥ 20), Pr(total ≤ 120), Pr(total ≥ 180) | 0.005 absolute and 20% relative for reference probability ≥0.01. Below 0.01 require 0.002 absolute and report log probability stability. |

When these thresholds and the existing predictive precision checks both apply, use the tighter criterion. Time fit, prediction, serialization, and eligible hardware separately. Keep projection scenarios explicit about prefix draws, sampling accuracy and omitted stages. Even panel-wide fidelity would require separate owner approval before adoption or a full replay.
