# S05.04 Bayesian component calibration preflight

**2026-12-09 UTC · Provider-proxy development.** The owner approved implementation at `8fe7fa2`. The candidate conditions on S04's frozen component forecasts and the prescribed earlier covariance. All 2023 results are preflight diagnostics. The S04 recipe had selection exposure through 2023. The authorized run used synthetic and ending-year-2023-and-earlier inputs, with no outer replay or protected holdout access. [Approved specification](S05_COMPONENT_CALIBRATION_SPEC.md) · [Commands](../README.md#s0504-component-calibration-preflight)

## Chronology and coverage

| Retrospective delay | Covariance rows, 2019–2021 | Preflight coefficient rows, 2022 | Frozen coefficient rows, 2022–2023 | 2023 issues / eligible |
| --- | ---: | ---: | ---: | ---: |
| 12 h | 14,866 | 5,474 | 11,187 | 5,715 / 5,715 |
| 24 h | 14,866 | 5,474 | 11,187 | 5,715 / 5,715 |
| 48 h | 14,866 | 5,474 | 11,187 | 5,715 / 5,715 |

Two score-only rows per mode were excluded from each of the covariance and frozen coefficient blocks at their separate cutoffs. The 2022 preflight coefficient block had no incomplete response. Each 2023 scoring cohort contained 5,713 paired-box targets and two score-only targets, all issued. The strict prospective path lacks original issue and verified input evidence for this study. Its eligible denominator is 5,715 and the strict issued count is zero. Retrospective outputs carry the provider-proxy profile.

Input preparation took 41.0 seconds using pinned archived S04 component forecasts and read-only normalization. Verifying against the narrower archive pin reproduced all six private input and outcome files byte for byte. Regeneration of S04 forecasts was unnecessary. The three full deterministic forecast passes, including fit and input loading, took 13.9–14.1 seconds each. The largest preflight leverage was 0.00545 and the largest absolute standardized feature was 5.335. The largest integration workload was 1,252 score bins or 22,224 quadrature nodes across orientations in a fixture.

## Scoring and residual diagnostics

| Delay | Paired-box Brier | Paired-box log loss | Paired-box ECE | Paired-box 80% interval coverage H/A/margin/total | Paired-box 95% interval coverage H/A/margin/total |
| --- | ---: | ---: | ---: | --- | --- |
| 12 h | 0.18507 | 0.54663 | 0.02215 | 82.99 / 83.14 / 84.02 / 82.27% | 96.34 / 96.10 / 96.45 / 96.25% |
| 24 h | 0.18516 | 0.54686 | 0.02185 | 83.16 / 83.11 / 84.05 / 82.34% | 96.31 / 96.15 / 96.46 / 96.24% |
| 48 h | 0.18532 | 0.54728 | 0.02197 | 83.21 / 83.11 / 83.95 / 82.43% | 96.27 / 96.10 / 96.48 / 96.22% |

Independent aggregation on the full issued cohort gave candidate versus archived S04 paired team-score MAE of 8.0126 vs 8.0504 at 12 hours, 8.0149 vs 8.0529 at 24 hours, and 8.0215 vs 8.0611 at 48 hours. These are descriptive 2023 differences on the preflight population. The D-04 outer comparison remains pending.

The 80% score and margin intervals showed overcoverage in most paired-box slices relative to the nominal level. At 24 hours the paired-box home and away point MAE were 8.090 and 7.938. On the two score-only games these were 10.274 and 12.521. At 24 hours the score-only 80% intervals covered 2/2 home, 1/2 away, 2/2 margin and 1/2 total, and the 95% intervals covered 2/2, 1/2, 2/2 and 2/2 respectively. That sample supports a forecast-coverage check and is too small for calibration conclusions.

| Flagged group at 24 h | Paired rows | Whitened second moment P/H/A | Whitened rate correlation |
| --- | ---: | --- | ---: |
| Cold start | 216 | 1.346 / 0.885 / 1.291 | −0.038 |
| Realized overtime | 360 | 3.118 / 0.700 / 0.635 | 0.400 |
| Verified regulation | 5,353 | 0.745 / 0.995 / 0.971 | −0.006 |

The same groups flagged across delays. No venue or pregame-feature-quartile group met the flag criteria. The 24-hour pooled squared Mahalanobis median, 90th and 99th percentiles were 2.126, 5.788 and 12.544 against 2.366, 6.251 and 11.345 for a chi-square with three degrees of freedom. Missing venue and unknown duration had zero paired rows here. All cutoff-safe and realized diagnostic groups, QQ summaries, sample counts and fitted covariance and design diagnostics are retained in the private reports. Observed differences in dispersion, especially in overtime, require owner review. Realized overtime and box source stay outside the pregame model.

## Precision and draw count

The smallest directly integrated preflight win probability was 0.0002653. Maximum logarithmic discrepancy from the frozen home/complement export was 1.60 × 10⁻¹³ across all issued preflight forecasts. Each export was checked before joining its scoring outcome.

| Draw count | Maximum interval endpoint difference, points | Maximum CRPS difference, points |
| ---: | ---: | ---: |
| 2,048 | 4.000 | 1.548 |
| 4,096 | 3.375 | 0.938 |
| 8,192 | 3.000 | 0.500 |
| 16,384 | 2.000 | 0.337 |
| 32,768 | 1.000 | 0.299 |

Freeze 32,768 draws. The 72 preflight and four ordinary synthetic fixtures passed the seeded replay, prefix and five-standard-error checks. The largest simulation deviations were 0.104 and 0.105 points for the home and away means and 0.00477 for home win probability. CRPS differences are descriptive. Prediction uses the deterministic summaries.

The independent reference passed all 15 comparisons, including the diagonal known answer, small scores and ties, both signs of 0.999 correlation, win probabilities down to 1.17 × 10⁻³⁰ in both orientations, and a 2023 fixture per delay. Maximum absolute probability, rare-log and mean score discrepancies were 1.55 × 10⁻¹⁵, 2.68 × 10⁻¹⁰ and 3.21 × 10⁻⁹ points respectively. The stress panel peaked at 222,264 quadrature nodes. The reference took 296.7 seconds with Julia 1.12.6.

The reference harness independently sums high-precision rectangles in the opposite conditioning direction from the native kernel. It uses two quadrature orders at 256 bits and a 16-sigma marginal truncation plus 18-sigma conditional pruning with an omitted probability bound below 1.3 × 10⁻⁵⁷. Float64 integration applies separate absolute and rare-log error budgets. Reported quadrature error is an estimated error plus an analytic omission bound. For rare synthetic away wins below the D-04 complement resolution, the native log tail remains available and the evaluator export reports unavailable.

The native kernel evaluates log-scale probabilities and score boundaries before conversion. It refuses nonfinite probabilities or score parameters and unresolved integration, marginal means or work limits. The model support remains unbounded. For integer artifacts the implementation rejects any sampled value above 65,535, including overflow on the tie adjustment, and verifies exact packed cardinality and digest on output. The normal sampler and numerical reductions remain conditional on the pinned compiler, standard library and runtime.

## Computational benchmark

The full proxy has 34,470 fixtures, split into 5,726 and 5,764 synthetic target slots for each delay. It cycles the earlier inputs in archived chronological order, uses the full frozen coefficient fit for each delay, and generates deterministic synthetic labels only after forecasting. Digests bind the packed draws and score reports over every 64-target chunk. The first target of each chunk is also evaluated with the frozen draw scorer. The compact histogram scoring path retains the same interpolated quantiles, CRPS and event probabilities.

Cold input validation and fitting alone took 4.0 wall seconds and 424 MiB peak RSS in a separate process check. The benchmark records process-tree RSS during forecasts at 50 ms intervals plus post-fit snapshots. Uncompressed draw packs are verified on disk and removed after each run. Per-chunk digests, errors, timings, fit and input evidence remain private.

| Trial | Workers | Wall seconds | Targets/s | Process-tree RSS MiB | Private artifacts GiB | p50/p95/p99 fixture latency ms |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Warmup | 1 | 275.2 | 125.2 | 222.5 | 4.235 | 6.20 / 8.91 / 81.84 |
| 1 | 1 | 253.0 | 136.3 | 238.1 | 4.235 | 5.65 / 8.04 / 78.10 |
| 2 | 1 | 252.9 | 136.3 | 253.2 | 4.235 | 5.66 / 8.06 / 78.32 |
| 3 | 1 | 253.4 | 136.0 | 264.4 | 4.235 | 5.66 / 8.11 / 78.67 |
| 1 | 4 | 88.6 | 388.9 | 666.4 | 4.235 | 7.76 / 10.96 / 99.32 |
| 2 | 4 | 91.4 | 377.1 | 733.2 | 4.235 | 7.87 / 11.20 / 101.43 |
| 3 | 4 | 91.5 | 376.6 | 767.6 | 4.236 | 7.89 / 11.36 / 101.73 |

At one worker, task wall times per full run were 74.6–74.7 seconds for integration, 113.5–113.6 for simulation, 51.7–52.2 for scoring, 5.6 for writing and 3.0–3.1 for verification. Manifest validation took 2.2–2.3 seconds and fitting 1.0–1.1 seconds. The corresponding four-worker task wall sums were 99.4–102.8, 153.4–158.7, 65.8–68.0, 7.3–7.5 and 3.1–3.3 seconds. These task wall sums include concurrent work. Per-stage CPU time and latency distributions are retained for each run. Fixture latency includes scoring, writing and the frozen scorer parity probes at chunk boundaries.

All measured runs met the 30-minute, 2 GiB process-tree RSS and 6 GiB artifact limits. The 253.0-second one-worker and 91.4-second four-worker medians give 2.77× throughput scaling. Every run issued all 34,470 forecasts. All seven trials produced identical packed draw and scoring digests across 540 chunks. An independent audit verified chunk counts, dimensions, byte totals, digests and resource gates. The four-core, eight-thread Core i7-1165G7 host used GCC 11.4.0, glibc 2.35, CPython 3.10.12 and float64. The rebuilt native binary and all 72 deterministic panel forecasts reproduced byte for byte. The 26-file private evidence manifest digest is `21ca998a462781c67da54d8d52c2a1fc8a202a855b066050509c6781873db58d`.

## Review gate

The numerical reference, simulation and resource gates passed. The 2023 diagnostics identify overcoverage and subgroup dispersion differences for owner review. The full D-04 outer comparison, fit transfer to qualified data, prospective evidence and protected evaluation remain pending. Preserve the S04 champion and its archived evidence, paired residual benchmark, frozen evaluator and compiled hierarchical HMC reference. [Evaluation protocol](VALIDATION_SPEC.md)
