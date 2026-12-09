# BBallBayes evaluation protocol

**D-04 approved on 2026-12-09.** This protocol governs promotion from development validation. Release additionally requires independently qualified data, fresh training and evaluation on those data, prospective evidence, and explicit release authorization. [Decision register](../decisions.md) · [Release requirements](PRD.md#mvp-release-gate)

## Populations and availability

Use the expanding folds below. Freeze each fold's fitted parameters and training priors before its validation season. Any chronological in-season updates use only observations eligible at the prediction cutoff. Pin eligible fixture IDs, outcomes, exclusions, and version evidence separately from the forecasts. Both candidates and references use the same eligible population and outcome definition.

| Training ending years | Validation ending year |
| --- | --- |
| 2017–2023 | 2024 |
| 2017–2024 | 2025 |

Report retrospective 12-, 24-, and 48-hour reporting delays separately. The primary retrospective result uses 24 hours. Reconstructed eligibility and source versions remain explicitly labeled. Strict prospective evidence requires contemporaneous exact-version captures by cutoff and the original forecast frozen before publication. For the current pregame policy, lock inputs 60 minutes before tip and issue the forecast by 30 minutes before tip. A backfill can help diagnose development behavior, while release evidence must satisfy the designated prospective requirements. [Timing policy](GAME_ELIGIBILITY.md#pregame-cutoff-and-historical-availability)

Compare full-game points including overtime. Evaluate signed home-minus-away margin and total from the same forecast. Keep the frozen symmetric home venue adjustment for known non-neutral courts, zero for neutral and unknown venues, and an unknown-venue quality flag. For rolling baselines use the frozen training-only cold-start prior. Report per-season results and subgroup counts when data allow, including venue, postseason, overtime and early season or cold start. Postgame subgroup labels support diagnosis and stay out of prediction inputs. [S03.02 baselines](S03_DEVELOPMENT_FEATURES.md#methodological-decisions-for-s0302)

The 11,490 targets previously evaluated for S03.02 are provider-proxy development evidence. The cache produced zero strict forecasts for them. Neither the two historical validation seasons nor their exploratory results qualify independent Division I data. [Recorded development experiment](../completed.md#s0302--backtest-runner-and-simple-baselines)

## Point forecast promotion

Per-game paired team-score loss is the mean of the absolute home and away score errors. The primary MAE is the average of these losses across games. Report margin and total MAE, RMSE and bias in points. Bias is prediction minus outcome.

For each timing mode, predeclare applicable frozen reference IDs and apply the same scoring rules. Among those covering at least 99.5% in each season, choose the lowest pooled paired team-score MAE on their common scored targets, independently of the candidate's predictions. Resolve exact ties by stable reference ID order. Report the reference selection population and each method's own and common-subset metrics. Compare the candidate against the strongest applicable reference on their common scored games. Missing forecast rows and explicit missing forecasts count against coverage using the independently pinned eligible cohort as the denominator.

For promotion, require all of the following.

- At least **99.5% candidate coverage in each validation season**.
- At least **2% pooled relative primary MAE reduction**, computed as `(reference MAE - candidate MAE) / reference MAE`, with no primary MAE deterioration in either validation season. Pool by game count and evaluate the per-season comparison on season-specific common scored games.
- A **95% paired bootstrap confidence interval with a positive lower bound** for relative primary improvement at the primary block size. Zero reference loss or unavailable intervals cannot pass.

Calculate **10,000 replicates** of a stratified paired chronological block bootstrap. Within each season, split UTC calendar dates into non-overlapping 14-day blocks anchored at July 1 of the preceding calendar year. Resample the nonempty blocks of each season independently with replacement, drawing as many as observed. Keep every pair of losses in each selected block and recompute the pooled loss ratio using the selected games. Percentile bounds use linear interpolation at 2.5% and 97.5%. Repeat at 7 and 28 days as sensitivity analyses. The 14-day result governs the gate. Require at least two nonempty paired blocks per season and all 10,000 usable draws for an interval.

This bootstrap preserves within-block clustering and separates seasons. Repeated teams, opponents, tournaments, and overlapping training histories still create dependencies across calendar blocks. Short samples, changing schedules and uneven block sizes can make intervals unstable. Compare sensitivity, show blocks and games per season, and interpret the intervals as conditional on the frozen models and realized cohort. They do not include uncertainty from repeatedly searching model families or fitting to the same validation set.

## Probabilities and calibration

Apply probabilistic criteria when the candidate produces a predictive distribution. Deterministic references are eligible for point comparison. Probability benchmarks use a separately named frozen probabilistic reference on common scored games.

- Compute Brier score and natural-log loss for the home-win indicator. A zero probability for the realized event produces infinite log loss and fails the candidate's log-loss criterion. Require Brier score and log loss each to match or improve on the probabilistic reference.
- Compute CRPS from equally weighted predictive draws for home score, away score, margin and total. For draws X and observed value y, CRPS is the mean absolute difference between draws and y, minus half the mean absolute difference between every ordered pair of draws. Derive margin and total from the same joint score draws.
- Use ten predefined equal-width probability bins on [0, 1]. Bins are left-closed and right-open except the final bin, which includes 1. Report count, mean predicted probability, observed win rate, and a reliability diagram. ECE is the count-weighted average absolute gap across nonempty bins. Require pooled candidate ECE **≤0.03**.
- Use central equal-tailed 80% and 95% intervals from linear-interpolated draw quantiles, with inclusive empirical coverage. Require pooled candidate coverage **77–83%** for 80% intervals and **93–97%** for 95% intervals for home score, away score, margin and total.
- Report probability coverage for each season and missing distributions against the eligible cohort. Require the 99.5% seasonal floor for the probabilistic candidate and applicable reference. Evaluate calibration on every available candidate forecast and show reference comparison on the common scored sample.

Reliability bins and interval coverage include descriptive Wilson 95% intervals. These intervals assume independent Bernoulli observations and can be too narrow for clustered basketball games. Report seasonal and available subgroup sample sizes and calibration summaries, identify sparse bins, and avoid independent-sample certainty claims. The pooled thresholds are initial targets. Subgroup comparisons are diagnostic unless separately predeclared as release gates.

## Freeze and one-shot holdout

S06 must pin the model specification, fitted parameters, feature and training-data manifests and partition assignments, reference versions, evaluation code and runtime, metrics and thresholds, model and evaluation random seeds, and approved interpretation of each evaluation mode. Hash the freeze record and its dependencies. Record the designated holdout scope and custodian-approved access procedure separately. The S03 evaluator scores development inputs only. Its freeze command records hashes for future review and grants no access to protected data.

The 2025–26 holdout stays inaccessible without explicit owner authorization after S06 preflight and freeze verification. If an authorized evaluation fails, archive the immutable result and investigate on development data. The same holdout cannot become a tuning set. A changed candidate requires owner review and a fresh independent test set for release evidence. Fresh evaluation on qualified data and independent membership, countability, coverage and rights checks remain mandatory.

## Executable specification and private inputs

The [frozen metric and split configuration](validation_config.json) has SHA-256 `2ae0ab81ee56e7a18c10888864a947e50b4443feb85f1b48c212887e4763356c`. Bootstrap seed `20261209` is a fixed reproducibility constant. Each block size starts from this seed. Record any later approved protocol change as a versioned decision.

Use two private JSON artifacts with the same development `profile`. Permitted profiles are `synthetic`, `provider-proxy` and `qualified-development`. A profile label alone supplies no qualification evidence.

| Artifact | Fields |
| --- | --- |
| Frozen cohort | `schema` is `bballbayes-development-cohort-v1`. Set `profile` and `rows` with `season`, `game_id`, UTC-offset `tip_utc`, `label` as [home, away], and optional `subgroups` as a mapping of names to string labels. |
| Forecast input | `schema` is `bballbayes-development-evaluation-v1`. Set `profile`, `cohort_sha256`, `mode`, `reporting_delay_hours` (null in verified mode), `candidate`, `baselines`, and the Boolean `probabilistic`. For a probabilistic candidate, set `probability_reference` to the frozen reference ID. |
| Forecast rows | `season`, `game_id`, and `forecasts` keyed by the declared model IDs. A present forecast contains `scores` as [home, away]. Probabilistic forecasts also carry `home_win_probability` and `score_draws` as a nonempty array of [home, away] pairs. Omitted rows or methods are missing. |
| Verified evidence | Each available forecast carries `inputs_verified_by_utc`, `forecast_frozen_at_utc`, and `input_manifest_sha256`. The evaluator checks declared times and hash shape. S06 must verify the underlying immutable capture and issue evidence. |

The private freeze manifest expects the model spec and parameters, a training manifest with `ending_seasons` and `fold_manifests`, a reference map of model IDs to frozen manifest SHA-256 hashes, and a nonempty model seed map. Key `fold_manifests` by ending year of validation and include exact fold training `ending_seasons` and the corresponding `sha256`. Keep the actual manifests and model artifacts with the resulting digests. [Run and verification commands](../README.md#s03-evaluation-protocol)
