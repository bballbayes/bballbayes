# S04 point models

**Provider-proxy development evidence · 2026-12-09 UTC.** The cohort requires both participants on the relevant provider season list. Division and countability remain unverified. Independent data qualification and fresh evaluation on qualified inputs govern release eligibility. [Approved model design](MODEL_SPEC.md) · [Frozen evaluation protocol](VALIDATION_SPEC.md)

## Selection and replay

All 54 recipes ran at the 24-hour delay in the five expanding-origin inner folds. Each recipe covered all 26,057 targets, so the common selection cohort retained every target. The additive recipe selected by pooled paired team-score MAE and the best multiplicative challenger both used expanding weights, 0.8 offseason retention and ridge 4. The challenger's role was fixed before scoring the outer seasons.

| Ending year | Targets | Additive MAE | Multiplicative MAE |
| --- | ---: | ---: | ---: |
| 2019 | 5,597 | 8.263 | 8.290 |
| 2020 | 5,327 | 8.363 | 8.413 |
| 2021 | 3,944 | 8.334 | 8.360 |
| 2022 | 5,474 | 8.180 | 8.217 |
| 2023 | 5,715 | 8.053 | 8.078 |
| Pooled | 26,057 | 8.231 | 8.264 |

The table below profiles each individual setting by taking the best inner MAE over the other approved settings. It describes grid sensitivity on the same inner population used to select the recipe.

| Setting | Best additive MAE | Best multiplicative MAE |
| --- | ---: | ---: |
| 30-day half-life | 8.291 | 8.328 |
| 60-day half-life | 8.267 | 8.297 |
| Expanding weights | 8.231 | 8.264 |
| Zero offseason retention | 8.419 | 8.448 |
| 0.5 offseason retention | 8.282 | 8.310 |
| 0.8 offseason retention | 8.231 | 8.264 |
| Ridge 1 | 8.280 | 8.320 |
| Ridge 4 | 8.231 | 8.264 |
| Ridge 16 | 8.451 | 8.474 |

The lock was written before the outer comparator runs. Each outer July 1 fit recomputed training-only anchors and venue effects. Its terminal priors used only versions eligible at that boundary. In-season states used the same-season paired history at each 60-minute cutoff. Both families used the same source versions, roster and target evidence within each mode. The two 2024 and 2025 ending years had prior exposure in the 0.44 possession estimator comparison, S03 baseline results and the evaluator control replay. S04 recipe selection used only outer-prefix seasons. The protected evaluation partition is 2025–26. [Development exposure](MODEL_SPEC.md#6-chronological-model-selection)

## Score estimand and component diagnostics

The target is conditional expected full-game points, including overtime. The fit separately estimates conditional mean possessions and mean points per possession on games with usable paired boxes. Their product is the point estimate. The identity `E[P R | X] = E[P | X] E[R | X] + Cov(P, R | X)` shows what that approximation omits. Extending a fit from paired games to all eligible scored targets also relies on transfer from the paired-input population. The rate targets use DATA-01 possessions, so the measured relationship depends on that estimator.

With observed-minus-forecast residuals `eP = P - p` and `eR = R - q`, predicted-minus-observed points equal `-q eP - p eR - eP eR`. The report records both component terms and splits the interaction into the negative centered residual covariance and the negative product of mean residuals. Using the sum of the side rates gives the same decomposition for total points. Observed residual covariance pools out-of-sample games, so it can reflect misspecification of either conditional mean as well as within-game dependence. These diagnostics describe the locked forecasts. Rates and the anchors were fitted without an extra correction from these residuals.

Offensive efficiency is a side's predicted scoring rate against its opponent. Defensive efficiency is its predicted points allowed rate. Both use the same two realized side rates per paired game, with the side labels reversed for defense. These metrics evaluate matchup rates. The latent standalone offensive and defensive effects have no directly observed game-level labels. [Run commands](../README.md#s04-point-models)

## Outer development results

Each retrospective run scored all 5,726 targets in 2024 and 5,764 in 2025. Rolling was the strongest applicable reference at every delay. The strict snapshot supplied zero forecasts in either season for either candidate or reference.

| Delay | Rolling MAE | Additive MAE | Additive gain and 14-day 95% interval | Multiplicative MAE | Multiplicative gain and 14-day 95% interval |
| --- | ---: | ---: | --- | ---: | --- |
| 12 h | 8.472 | 8.146 | 3.85% [2.72%, 5.32%] | 8.124 | 4.11% [2.95%, 5.59%] |
| 24 h | 8.482 | 8.149 | 3.93% [2.79%, 5.40%] | 8.128 | 4.18% [3.02%, 5.68%] |
| 48 h | 8.494 | 8.157 | 3.96% [2.80%, 5.44%] | 8.137 | 4.21% [3.04%, 5.71%] |

At the primary 24-hour delay, the selected additive model passed all frozen point criteria on these exploratory inputs. It improved in each season, exceeded the 2% pooled improvement floor and had a positive lower bootstrap bound. The 7- and 28-day sensitivity intervals were [2.93%, 5.16%] and [2.80%, 5.67%]. Repeated teams can still induce dependence across blocks. The multiplicative challenger also cleared the numerical criteria in this replay. The inner selection lock gives the additive model priority for the next approved evaluation.

Primary 24-hour score errors in points. Bias is forecast minus outcome.

| Ending year | Model | Paired score MAE | Margin MAE / RMSE / bias | Total MAE / RMSE / bias |
| --- | --- | ---: | --- | --- |
| 2024 | Additive | 8.182 | 9.14 / 11.54 / 0.27 | 13.40 / 17.14 / -2.48 |
| 2024 | Multiplicative | 8.164 | 9.15 / 11.55 / 0.24 | 13.35 / 17.06 / -1.97 |
| 2024 | Rolling | 8.482 | 9.95 / 12.65 / 0.62 | 13.60 / 17.24 / 0.07 |
| 2024 | Naive | 9.343 | 11.26 / 14.36 / -0.42 | 14.72 / 18.73 / -2.55 |
| 2025 | Additive | 8.116 | 9.14 / 11.69 / -0.04 | 13.21 / 16.98 / -2.55 |
| 2025 | Multiplicative | 8.092 | 9.13 / 11.68 / -0.04 | 13.15 / 16.91 / -2.03 |
| 2025 | Rolling | 8.482 | 10.04 / 12.90 / 0.39 | 13.47 / 17.11 / 0.42 |
| 2025 | Naive | 9.396 | 11.40 / 14.66 / -0.77 | 14.57 / 18.64 / -2.61 |

## Paired-box accuracy and aggregate drift

Pace errors are in possessions per game. Offensive and defensive matchup efficiency errors are in points per 100 possessions. The pooled offense and defense columns are identical because they score the same two rates with swapped team roles. Every table entry is MAE / RMSE / bias.

| Ending year | Model | Paired games | Pace | Offensive efficiency | Defensive efficiency |
| --- | --- | ---: | --- | --- | --- |
| 2024 | Additive | 5,724 | 3.73 / 4.81 / 0.42 | 10.93 / 13.69 / -2.49 | 10.93 / 13.69 / -2.49 |
| 2024 | Multiplicative | 5,724 | 3.74 / 4.81 / 0.47 | 10.90 / 13.65 / -2.19 | 10.90 / 13.65 / -2.19 |
| 2025 | Additive | 5,757 | 3.80 / 4.88 / 0.89 | 11.12 / 13.96 / -3.28 | 11.12 / 13.96 / -3.28 |
| 2025 | Multiplicative | 5,757 | 3.81 / 4.89 / 0.93 | 11.07 / 13.90 / -2.98 | 11.07 / 13.90 / -2.98 |

The nine score-only targets stayed in the scoring denominator. The two in 2024 averaged 127.5 total points versus 145.26 on paired games. The seven in 2025 averaged 153.71 versus 145.64. Those small missing-pair samples support coverage accounting and have limited value for inference.

| Ending year | Pace anchor | Observed pace minus anchor | Efficiency anchor per 100 | Observed efficiency minus anchor | Additive forecast pace / rate minus anchor |
| --- | ---: | ---: | ---: | ---: | --- |
| 2024 | 68.822 | -0.416 | 103.674 | +2.518 | -0.001 / +0.032 |
| 2025 | 68.766 | -0.881 | 104.011 | +3.288 | +0.007 / +0.008 |

Observed scoring rates rose above the fixed anchors in both validation seasons, while pace fell. The additive model forecast nearly its fold anchors on average. In 2024 its pace and rate terms contributed +0.85 and −3.43 points of paired total bias. In 2025 they contributed +1.83 and −4.51. The resulting underprediction is consistent with rates failing to track the aggregate increase. The multiplicative forecast rates averaged 0.32 and 0.31 points per 100 above their corresponding anchors, against observed increases of 2.52 and 3.29.

The covariance columns give empirical residual covariance in points. Their negatives are the covariance contributions to forecast bias. The total interaction also includes the product of mean residuals.

| Ending year | Model | Home covariance | Away covariance | Total covariance | Total interaction contribution | Paired total bias |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 2024 | Additive | -0.020 | -0.051 | -0.071 | +0.091 | -2.484 |
| 2024 | Multiplicative | -0.021 | -0.051 | -0.072 | +0.093 | -1.978 |
| 2025 | Additive | -0.034 | -0.055 | -0.088 | +0.146 | -2.541 |
| 2025 | Multiplicative | -0.035 | -0.056 | -0.090 | +0.146 | -2.027 |

The negative pace–efficiency residual covariance partially offset the total underprediction. The additive model's home and away score biases were −1.11 and −1.37 points in 2024, and −1.29 and −1.25 in 2025 on paired labels. Its aggregate score bias therefore arose chiefly from the component mean errors in these seasons. The archived report retains monthly drift and the full decomposition for both links.

Under the additive model, verified overtime games had total biases of −20.13 points on 342 games in 2024 and −21.93 on 324 games in 2025, versus −1.35 and −1.39 on verified regulation games. Overtime status is known after the game and describes the residual mix. There was one game of unknown duration per season. Cold-start games had paired MAE 8.73 on 219 games and 9.10 on 221 games. Neutral-site MAE was 8.54 on 741 games and 7.89 on 739 games. Postseason MAE was 8.39 on 120 games and 7.48 on 123 games. The private slices also retain regular-season, known-home, early-history and established counts and errors. The 24-hour cohort had zero unknown-venue targets.

## Candidate recommendation

Carry the locked additive model forward for owner review as the S04 point candidate. Its retained improvement is supported in both outer development seasons and all approved timing sensitivities. Keep the multiplicative forecasts as the prespecified challenger archive. Its lower observed score MAE and smaller total bias are useful evidence for a subsequent predeclared comparison. The additive model's underprediction of totals, especially on games that went to overtime, remains an input to future probability design and qualified evaluation. The existing baseline remains a frozen comparator. Independent qualification is required before a mixed-division comparison or release evaluation. [Decision register](../decisions.md)

## Reproduction and archive

The final benchmark estimated 738 core-seconds for the full grid using the slowest observed recipe-and-fold rate. The six-worker run took about 192 seconds across the five fold jobs, including their replay setup and archive writes, plus the initial cache load. Sparse aggregation, reuse of unchanged expanding fits and warm starts preserved the full grid and the numerical tolerances.

The independent audit recomputed the inner ranking, the outer seasonal and pooled losses, all three block-bootstrap intervals and the paired-box covariance and bias from archived rows. An outer warm replay under a second Python hash seed reproduced the archived forecasts exactly. Full cold-start replay preserved forecast availability and differed by at most 0.000023 points per side. At the opening cutoffs the centered, unpenalized designs had no game evidence. At the remaining five audited cutoffs in each primary outer season, the structural pace and rate nullities were zero and the venue column was identified. Connectedness and rank describe available design support. The ridge penalty still matters for sparse evidence within an identified graph.

The durable private archive contains 1,407,078 inner chronological forecast rows and 91,920 outer rows across both recipes and all four timing runs. The outer rows include 68,940 retrospective forecasts and 22,980 strict-mode unavailability records. It also contains the input and label lineage, S03 comparator report, selection lock, solver build and diagnostics. All 341 files listed in the archive manifest passed the digest verification after the move to private local storage. The manifest SHA-256 is `77da302ca1659f87a69e038344cf505c5cd4c60a0290bbac4d080022d98e9109`. [Commands](../README.md#s04-point-models) · [Acceptance record](../completed.md#s0402--pregame-score-model)
