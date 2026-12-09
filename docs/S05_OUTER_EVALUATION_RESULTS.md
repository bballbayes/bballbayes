# S05.05 outer development results

**2026-12-09 UTC · Archived provider-proxy development comparison.** The owner rejected promotion. S04 and the paired residual benchmark remain the frozen development controls. At the primary 24-hour delay the candidate's paired team-score MAE was 1.85% worse than S04, with a 14-day paired bootstrap interval of −2.16% to −1.54% for relative improvement. It also missed D-04's event-score and interval gates in all three retrospective modes. [Model card](S05_COMPONENT_MODEL_CARD.md) · [Frozen protocol](S05_OUTER_EVALUATION_PROTOCOL.md)

## Cohorts, freeze and acceptance

The pre-approved July 2023 coefficients, scalers and covariance were reused for both 2024 and 2025. The expanding S04 forecasts use their archived fold anchors and cutoff updates. The runner pinned the three cutoff manifests, native library, model and evaluator source, reference banks, original seed 20261209, 32,768 joint draws and D-04 settings. It hashed all issues and draw chunks before parsing scoring outcomes. No model choices changed during verification.

Each mode's pinned population contained 5,726 fixtures in 2024 and 5,764 in 2025. All 11,490 eligible fixtures were scored in each mode, including nine score-only fixtures. All required models were present, with zero missing candidate rows, so own and common denominators coincide. Strict prospective issue evidence was unavailable and was outside this retrospective comparison. The folds are development exposure. The protected 2025–26 holdout was not accessed.

| D-04 check | Result at 12 h, 24 h and 48 h |
| --- | --- |
| Candidate and applicable reference seasonal coverage at least 99.5% | Pass |
| At least 2% point MAE improvement, with no season deterioration | Fail both conditions |
| 14-day paired-bootstrap lower bound above zero | Fail |
| Brier and log loss no worse than paired residual | Fail both |
| Pooled ECE at most 0.03 | Pass |
| Each central 80% interval covers 77–83% and each central 95% interval covers 93–97% | Fail. Only the 80% margin interval is outside its band. |

## Point accuracy

Units are points. Bias is prediction minus outcome. S04 and the paired residual reference's point field tie exactly. The unchanged stable ID rule picks S04. Naive and rolling at 24 hours scored 9.370 and 8.482 paired MAE on the same selection population. The candidate's margin MAE improved slightly across all delays, while its home and away score underprediction increased and its total MAE and RMSE worsened.

| Delay | Model | Paired team MAE | Margin MAE | Margin RMSE | Margin bias | Total MAE | Total RMSE | Total bias |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 12 h | Calibration | 8.299 | 9.112 | 11.580 | -0.185 | 13.674 | 17.566 | -5.062 |
| 12 h | S04 | 8.146 | 9.137 | 11.611 | 0.105 | 13.299 | 17.051 | -2.540 |
| 24 h | Calibration | 8.299 | 9.115 | 11.584 | -0.181 | 13.671 | 17.563 | -5.017 |
| 24 h | S04 | 8.149 | 9.139 | 11.614 | 0.113 | 13.306 | 17.058 | -2.512 |
| 48 h | Calibration | 8.306 | 9.125 | 11.596 | -0.185 | 13.679 | 17.571 | -4.995 |
| 48 h | S04 | 8.157 | 9.149 | 11.626 | 0.118 | 13.320 | 17.070 | -2.499 |


| Delay | Model | Home bias | Away bias |
| --- | --- | --- | --- |
| 12 h | Calibration | -2.623 | -2.439 |
| 12 h | S04 | -1.218 | -1.323 |
| 24 h | Calibration | -2.599 | -2.418 |
| 24 h | S04 | -1.200 | -1.312 |
| 48 h | Calibration | -2.590 | -2.405 |
| 48 h | S04 | -1.191 | -1.308 |


| Delay | 2024 MAE calibration / S04 | 2025 MAE calibration / S04 | Relative improvement | 7-day 95% CI | 14-day 95% CI | 28-day 95% CI |
| --- | --- | --- | --- | --- | --- | --- |
| 12 h | 8.324 / 8.180 | 8.274 / 8.111 | -1.88% | [-2.18%, -1.60%] | [-2.20%, -1.56%] | [-2.20%, -1.58%] |
| 24 h | 8.324 / 8.182 | 8.275 / 8.116 | -1.85% | [-2.14%, -1.57%] | [-2.16%, -1.54%] | [-2.16%, -1.55%] |
| 48 h | 8.330 / 8.191 | 8.281 / 8.124 | -1.82% | [-2.12%, -1.54%] | [-2.14%, -1.51%] | [-2.13%, -1.52%] |

All intervals used 10,000 valid paired chronological draws, stratified by season. Nonempty block counts per season were 23, 12 and 7 for block widths of 7, 14 and 28 days. Intervals condition on the frozen models and realized schedules.

## Probability accuracy and calibration

The tables compare the same scored fixtures. CRPS and widths are in points. Each vector is in home, away, margin and total order.

| Delay | Model | Brier | Log loss | ECE | CRPS |
| --- | --- | --- | --- | --- | --- |
| 12 h | Calibration | 0.181487 | 0.536493 | 0.01435 | 6.061 / 5.856 / 6.491 / 9.859 |
| 12 h | Paired residual | 0.181316 | 0.535675 | 0.01344 | 5.877 / 5.703 / 6.500 / 9.516 |
| 24 h | Calibration | 0.181547 | 0.536618 | 0.01387 | 6.061 / 5.856 / 6.495 / 9.857 |
| 24 h | Paired residual | 0.181363 | 0.535751 | 0.01273 | 5.878 / 5.706 / 6.502 / 9.520 |
| 48 h | Calibration | 0.181694 | 0.537037 | 0.01475 | 6.065 / 5.861 / 6.501 / 9.864 |
| 48 h | Paired residual | 0.181510 | 0.536161 | 0.01338 | 5.883 / 5.712 / 6.507 / 9.528 |


| Delay | Model | 80% coverage, % | 95% coverage, % | 80% width | 95% width |
| --- | --- | --- | --- | --- | --- |
| 12 h | Calibration | 82.02 / 82.60 / 84.05 / 81.71 | 95.99 / 95.86 / 96.26 / 95.49 | 27.11 / 26.44 / 30.93 / 43.96 | 41.79 / 40.77 / 48.18 / 67.60 |
| 12 h | Paired residual | 81.06 / 81.58 / 81.10 / 81.56 | 95.27 / 95.42 / 95.14 / 95.36 | 26.24 / 25.65 / 28.81 / 42.87 | 40.48 / 39.99 / 45.68 / 66.41 |
| 24 h | Calibration | 82.05 / 82.64 / 84.00 / 81.82 | 95.96 / 95.87 / 96.25 / 95.49 | 27.14 / 26.45 / 30.94 / 44.02 | 41.83 / 40.81 / 48.19 / 67.69 |
| 24 h | Paired residual | 81.09 / 81.53 / 81.04 / 81.47 | 95.31 / 95.48 / 95.19 / 95.30 | 26.25 / 25.66 / 28.81 / 42.91 | 40.47 / 40.00 / 45.65 / 66.51 |
| 48 h | Calibration | 82.07 / 82.72 / 83.99 / 81.77 | 95.94 / 95.82 / 96.24 / 95.51 | 27.17 / 26.49 / 30.98 / 44.07 | 41.88 / 40.87 / 48.25 / 67.76 |
| 48 h | Paired residual | 81.06 / 81.58 / 81.00 / 81.53 | 95.27 / 95.41 / 95.10 / 95.35 | 26.32 / 25.68 / 28.81 / 42.94 | 40.50 / 40.00 / 45.62 / 66.50 |


| Delay | Season | Eligible | Brier calibration / paired | Log loss calibration / paired | ECE calibration / paired |
| --- | --- | --- | --- | --- | --- |
| 12 h | 2024 | 5726 | 0.18387 / 0.18372 | 0.54315 / 0.54249 | 0.01100 / 0.01422 |
| 12 h | 2025 | 5764 | 0.17912 / 0.17892 | 0.52988 / 0.52891 | 0.02042 / 0.01531 |
| 24 h | 2024 | 5726 | 0.18398 / 0.18384 | 0.54339 / 0.54271 | 0.01021 / 0.01417 |
| 24 h | 2025 | 5764 | 0.17913 / 0.17891 | 0.52989 / 0.52884 | 0.01990 / 0.01384 |
| 48 h | 2024 | 5726 | 0.18420 / 0.18404 | 0.54395 / 0.54325 | 0.01054 / 0.01340 |
| 48 h | 2025 | 5764 | 0.17921 / 0.17900 | 0.53017 / 0.52912 | 0.02192 / 0.01513 |

The 24-hour reliability bins below show count, mean home-win probability and observed home win rate. Frozen D-04 diagrams, descriptive Wilson intervals and equivalent tables at all delays are in the structured private reports.

| Home-win bin | Calibration n / mean / observed | Paired n / mean / observed |
| --- | --- | --- |
| 0.0–0.1 | 55 / 0.070 / 0.018 | 47 / 0.073 / 0.064 |
| 0.1–0.2 | 211 / 0.157 / 0.100 | 209 / 0.157 / 0.077 |
| 0.2–0.3 | 538 / 0.256 / 0.251 | 514 / 0.255 / 0.249 |
| 0.3–0.4 | 910 / 0.355 / 0.330 | 868 / 0.353 / 0.328 |
| 0.4–0.5 | 1312 / 0.454 / 0.470 | 1220 / 0.453 / 0.455 |
| 0.5–0.6 | 1791 / 0.552 / 0.553 | 1707 / 0.552 / 0.544 |
| 0.6–0.7 | 1938 / 0.650 / 0.655 | 1851 / 0.651 / 0.633 |
| 0.7–0.8 | 1893 / 0.748 / 0.763 | 1866 / 0.750 / 0.739 |
| 0.8–0.9 | 1644 / 0.848 / 0.873 | 1800 / 0.849 / 0.859 |
| 0.9–1.0 | 1198 / 0.946 / 0.960 | 1408 / 0.947 / 0.958 |

## Subgroups and dispersion

The 2023 preflight's 80% margin overcoverage persisted. At 24 hours, the margin interval averaged 30.94 points wide and covered 84.00%, versus 28.81 points and 81.04% for the paired residual benchmark. Regulation margin coverage was 83.25%; overtime margin coverage was 96.25%. Wider margins coincide with a worse total forecast. On the 666 overtime targets, the candidate's mean total bias was −23.58 points and its 80% total interval covered 52.25% versus 56.76% for the paired benchmark. Duration here is a realized outcome label. The comparisons describe conditional performance after the game and cannot identify a pregame cause.

The primary mode's common-set summaries are below. The reports retain all point errors, probabilities, interval widths, CRPS, counts and reliability by season and diagnostic slice for every mode.

| Dimension | Group | n | Point MAE calibration / S04 | Brier calibration / paired | 80% margin coverage calibration / paired |
| --- | --- | --- | --- | --- | --- |
| duration | overtime | 666 | 12.945 / 11.979 | 0.24767 / 0.24883 | 96.25% / 95.05% |
| duration | regulation | 10822 | 8.014 / 7.914 | 0.17747 / 0.17720 | 83.25% / 80.17% |
| duration | unknown | 2 | 4.309 / 2.834 | 0.24611 / 0.24768 | 100.00% / 100.00% |
| history | cold | 440 | 9.161 / 8.919 | 0.12374 / 0.12209 | 77.05% / 74.09% |
| history | established | 9430 | 8.214 / 8.062 | 0.18565 / 0.18560 | 84.68% / 81.76% |
| history | first-five | 1620 | 8.561 / 8.443 | 0.17335 / 0.17283 | 81.98% / 78.70% |
| phase | postseason | 243 | 8.275 / 7.929 | 0.19662 / 0.19684 | 85.19% / 82.72% |
| phase | regular | 11247 | 8.300 / 8.153 | 0.18122 / 0.18103 | 83.98% / 81.00% |
| score_source | paired-box | 11481 | 8.298 / 8.148 | 0.18162 / 0.18144 | 84.00% / 81.03% |
| score_source | score-only | 9 | 9.684 / 9.577 | 0.08761 / 0.08019 | 88.89% / 88.89% |
| venue | home | 10010 | 8.296 / 8.139 | 0.17733 / 0.17715 | 83.87% / 80.87% |
| venue | neutral | 1480 | 8.323 / 8.215 | 0.21010 / 0.20987 | 84.93% / 82.16% |

The oriented, whitened component residuals exclude nine score-only fixtures and include 11,481 complete paired outcomes per mode. The 24-hour summary applies the prespecified threshold of at least 50 complete cases and reports the three whitened correlations in P/H, P/A and H/A order.

| Group | Paired n | Second moments P / H / A | Correlations | Flag |
| --- | --- | --- | --- | --- |
| overall | 11481 | 0.945 / 0.992 / 0.937 | -0.005 / 0.002 / -0.013 | No |
| duration/regulation | 10813 | 0.758 / 1.005 / 0.949 | -0.008 / -0.041 / -0.029 | No |
| duration/overtime | 666 | 3.974 / 0.777 / 0.740 | 0.029 / 0.081 / 0.399 | Yes |
| history/cold | 438 | 1.274 / 0.934 / 1.202 | 0.026 / -0.000 / -0.150 | Yes |
| phase/postseason | 243 | 0.850 / 0.980 / 0.853 | -0.116 / 0.158 / -0.001 | Yes |

The overtime pace second moment rose from 3.118 in preflight to 3.974 in the outer comparison, with rate correlation near 0.40 in both. The cold-start pace flag persisted. The regulation pace moment rose from 0.745 to 0.758 and narrowly cleared the flag boundary. The postseason pace/away-rate correlation newly crossed the flag threshold. These patterns were consistent across delays. At 24 hours the pooled squared Mahalanobis median, 90th and 99th percentiles were 2.160, 5.935 and 12.733 against chi-square references 2.366, 6.251 and 11.345. The upper tail is still heavier than the working law. Pregame pace, total and absolute-margin quartile summaries and separate season-level subgroup results remain in the private diagnostics.

## Numerical and computational verification

All 34,470 candidate forecasts passed the numerical checks with zero unavailable outputs. The smallest direct win probability was about 0.000235. The largest D-04 complement log discrepancy was 8.26 × 10⁻¹³ and the largest fixture workload was 1,344 bins or 23,172 quadrature nodes. The candidate's seeded raw-versus-packed audit checked 180 fixtures per mode, one from every issue chunk. The paired residual archive audit checked four fixtures per mode. Event scores, CRPS, interval endpoints or widths and hit indicators agreed at the declared tolerances. Independent common-set point and event score calculations and the paired bootstrap reproduced the frozen results. The largest absolute bootstrap endpoint discrepancy was 1.56 × 10⁻¹⁵.

The first four-worker run finished in 135.6 seconds but exceeded the 2 GiB memory gate at 2.95 GiB. Forked workers inherited the parent-side outcome and benchmark objects. Fresh worker processes initialized from the small fitted parameter package resolved that overhead. The family of fitted parameters, inputs, model and evaluator code, scoring rules and seeds matched between freezes. All 540 packed draw hashes, all issued and paired records, and all statistical reports or diagrams reproduced exactly. The original failing run is retained separately.

The verification replay passed all resource limits. It took 125.4 seconds end to end with four workers, including 63.7 seconds for forecasting. Peak aggregate RSS was 804 MiB and private artifacts occupied 4.228 GiB. The final freeze SHA-256 is `726ff14f932091ea5cd3912013d2f1b9d88aa634323f7893c7e4735ff06d093c`. The complete 560-file private evidence manifest SHA-256 is `14ea55138e7323c1ed286f133509a1fdc60b51a4877a6f468ac52b0ec1df156b`.

**Archival disposition.** Preserve the final private freeze, fits, issue records, draw packs, paired scores, diagnostics and reports in place under the published 560-file evidence manifest. The roster feasibility study verified every listed file against its digest and retained the initial memory-limit run separately. The S04 and paired residual archives retain their original manifests and roles. Source and aggregate evidence remain in Git. Redesign, fresh independent evaluation, qualification, protected evaluation and release require separate decisions. [Owner decision](../decisions.md#d-03-through-d-06--open-design-and-release-decisions)
