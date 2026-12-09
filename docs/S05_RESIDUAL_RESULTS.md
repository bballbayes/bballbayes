# S05 paired residual reference evaluation

**2026-12-09 · Provider-proxy exploratory development.** This evaluation characterizes the approved paired residual probability benchmark independently of the hierarchical candidate. The S04 champion supplies the unchanged point forecasts, including the point field in each probability forecast. The paired distribution supplies exact mean and win summaries separately. The independent-marginal method is a dependence diagnostic. [Approved reference](S05_PROBABILISTIC_DESIGN.md#2-frozen-probabilistic-residual-reference) · [Predeclared replay protocol](S05_RESIDUAL_PROTOCOL.md)

## Lineage and numerical freeze

Freeze paired score errors from ending years 2019–2023. Use the same retrospective availability mode in each bank and its outer folds. Replayed 12- and 48-hour banks use the locked S04 recipe on the archived 24-hour inner outcome cohort, with cutoff histories reconstructed separately for each delay. The 24-hour bank uses the original archived forecasts. Every forecast-error pair matched the pinned occurrence and outcome version and its reconstructed outcome eligibility preceded the first outer fold boundary. The grouped bank retains roles and venue. Outcomes from 2024 and 2025 supplied no residuals. Reconstructed timing may reflect later source revisions. Independent qualification and strict contemporaneous issue evidence are separate requirements.

| Mode | Ending 2019 | Ending 2020 | Ending 2021 | Ending 2022 | Ending 2023 | Total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 12 h | 5,597 | 5,327 | 3,944 | 5,474 | 5,715 | 26,057 |
| 24 h | 5,597 | 5,327 | 3,944 | 5,474 | 5,715 | 26,057 |
| 48 h | 5,597 | 5,327 | 3,944 | 5,474 | 5,715 | 26,057 |

The sizing panel used 24 earlier targets per mode, both methods and an earlier-only bank ending in 2022. Maximum interval endpoint changes across independent streams and doubling at 2,048, 4,096, 8,192, 16,384 and 32,768 were 4.825, 3.375, 3, 2 and 1 points respectively. The frozen count is 32,768. Means and both outcome probabilities are summed directly. The fixed 1% count tail and empirical no-tie lattice are part of the declared distribution. Each artifact preserves the S04 point pair, distribution mean, bank support diagnostic and model-specific seeded draws. The forecast report also preserves season, venue, phase, duration, recent-history and paired-box or score-only slices. Realized duration and score-source type are used only for evaluation.

## Full-cohort results

| Mode | Method | Scored / eligible | Brier | Log loss | ECE | CRPS home / away / margin / total |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 12 h | Paired | 11,490 / 11,490 | 0.18132 | 0.53568 | 0.01344 | 5.877/5.703/6.500/9.516 |
| 12 h | Independent | 11,490 / 11,490 | 0.18350 | 0.54356 | 0.03903 | 5.877/5.704/6.597/9.537 |
| 24 h | Paired | 11,490 / 11,490 | 0.18136 | 0.53575 | 0.01273 | 5.878/5.706/6.502/9.520 |
| 24 h | Independent | 11,490 / 11,490 | 0.18353 | 0.54361 | 0.03805 | 5.879/5.706/6.599/9.540 |
| 48 h | Paired | 11,490 / 11,490 | 0.18151 | 0.53616 | 0.01338 | 5.883/5.712/6.507/9.528 |
| 48 h | Independent | 11,490 / 11,490 | 0.18367 | 0.54397 | 0.03820 | 5.883/5.712/6.605/9.549 |
| Strict | Paired | 0 / 11,490 | — | — | — | — |
| Strict | Independent | 0 / 11,490 | — | — | — | — |

Coverage is reported separately for each timing mode. Each retrospective mode includes all 5,726 fixtures in ending year 2024 and all 5,764 in ending year 2025. Score-only fixtures were eligible for the same forecast law. The strict run retained both denominators and had no strictly verified frozen probability forecasts.

| Mode | Paired 80% coverage home / away / margin / total | Paired 95% coverage home / away / margin / total | Coverage / ECE / intervals |
| --- | ---: | ---: | --- |
| 12 h | 81.06% / 81.58% / 81.10% / 81.56% | 95.27% / 95.42% / 95.14% / 95.36% | pass / pass / pass |
| 24 h | 81.09% / 81.53% / 81.04% / 81.47% | 95.31% / 95.48% / 95.19% / 95.30% | pass / pass / pass |
| 48 h | 81.06% / 81.58% / 81.00% / 81.53% | 95.27% / 95.41% / 95.10% / 95.35% | pass / pass / pass |
| Strict | — | — | fail / unavailable / unavailable |

Primary 24-hour intervals, in points. Widths are mean upper-minus-lower endpoints.

| Component | Paired 80% / 95% width | Independent 80% / 95% width |
| --- | ---: | ---: |
| Home | 26.25 / 40.47 | 26.26 / 40.48 |
| Away | 25.66 / 40.00 | 25.66 / 40.00 |
| Margin | 28.81 / 45.65 | 36.87 / 56.89 |
| Total | 42.91 / 66.51 | 36.88 / 56.85 |

Primary 24-hour seasonal results for the paired benchmark.

| Ending year | Brier | Log loss | ECE | Margin 80% / 95% | Total 80% / 95% |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2024 | 0.18384 | 0.54271 | 0.01417 | 80.68% / 95.39% | 81.42% / 95.11% |
| 2025 | 0.17891 | 0.52884 | 0.01384 | 81.38% / 94.99% | 81.52% / 95.49% |

The paired law's pooled mean shifted by +0.0143 home and +0.0134 away points relative to the locked score pair. The finite-bank pre-break tie mass averaged 2.78%. Mean clipping mass was 0.00% home and 0.00% away. All reported score pairs are nonnegative integers with a winner.

Retaining paired dependence improved pooled Brier, log loss and ECE relative to the independent diagnostic in the primary mode. At 80%, the independent diagnostic covered 90.02% of margins and 75.06% of totals, compared with 81.04% and 81.47% for the paired law.

The pooled checks conceal subgroup limits. For the 666 primary-mode games that went to overtime, 95% total coverage was 77.78%, compared with 96.38% across 10,822 verified regulation games. No duration information entered the forecasts. Cold-start ECE was 0.05586 over 440 fixtures. These are diagnostic subgroups under D-04. The nine score-only fixtures remained in the cohort.

The point comparison reproduced the frozen S04 D-04 report in each mode. Its original primary 24-hour score MAE is 8.149 points per side, 3.93% below the rolling reference, with 14-day block-bootstrap interval [2.79%, 5.40%]. This is existing point-model evidence. It does not establish improved point forecasts from the residual distribution. Brier and log-loss noninferiority against the paired law will apply to a later proposed probabilistic candidate. Comparing the paired reference against itself would supply no comparative evidence. [Point results](S04_POINT_MODEL_RESULTS.md#outer-development-results)

## Verification and compute

Bank preparation took 96.0 seconds and the sizing panel took 33.8 seconds. Four CPU workers processed the 12-, 24-, 48-hour and strict modes in 259.1 / 257.3 / 258.3 / 0.3 seconds respectively. The entire bounded experiment and audit ended in 18 minutes 21 seconds from the first empirical command, including setup gaps. There was no paid compute. The kernel used g++ 11.4.0, C++17 and float64 probability summaries. The replay used 50.8 CPU-minutes, reached 273 MiB maximum single-process RSS, and stored about 4.0 GiB of compressed private artifacts outside Git. All 567 archive entries passed checksum verification. The manifest SHA-256 is `8da2a7f89db6480d112455f91540f7a6740aaa92e58cd226944f929a860920ce`.

The audit independently recomputed pooled Brier and log loss from every scored occurrence and compared 786,432 replayed score pairs from stratified chunks to the frozen scorer. Maximum probability difference against the independent Python law was 2e-14 and maximum CRPS difference against the frozen draw evaluator was 0. All 100 offline tests, including 13 S05 and nine frozen evaluator tests, passed. [Reproduction commands](../README.md#s05-paired-residual-evaluation)

The holdout stayed protected. A reference behavior finding from either outer season is development exposure for any future revision it informs. D-04 remains frozen, and a release requires fresh qualified evaluation. The revised Bayesian candidate is at the owner architecture gate. [Proposed pathway](S05_REVISED_PATHWAY.md)
