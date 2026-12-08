# Offline CBBD possession estimation

The conventional coefficient **0.44** gave the lowest MAE and RMSE, the smallest absolute bias, and the highest R² on the 2023–24 and 2024–25 validation seasons, both pooled and individually. The coefficient fitted on 2016–17 through 2022–23 was **0.417979**. At 0.44, averaging the two teams' box-score estimates reduced validation MAE from **1.057 to 0.907** and RMSE from **1.663 to 1.495** against the same team-level targets. The 2025–26 season is reserved for future held-out evaluation.

## Data and chronological split

The study read CBBD's cached men's basketball schedule (`/games`) and team boxes (`/games/teams`) from the private SQLite database in read-only mode. It replayed the existing coverage diagnostic's season windows and cap-splitting logic for ending years 2017–2025. Eligibility was based on the CBBD schedule, with no additional Division I membership filter. Season labels below use the academic year. [Cache layout and local setup](../README.md#cbbd-coverage-diagnostic) · [Cache reader](../scripts/cbbd_cache.py) · [Season replay](../scripts/check_cbbd_coverage.py)

| Partition | Seasons | UTC dates of eligible games, inclusive | Cached final games | Eligible team-games | Games with two eligible teams |
| --- | --- | --- | ---: | ---: | ---: |
| Training | 2016–17 through 2022–23 | 2016-11-11 through 2023-04-04 | 40,221 | 76,143 | 38,055 |
| Validation | 2023–24 and 2024–25 | 2023-11-06 through 2025-04-08 | 12,535 | 24,558 | 12,279 |
| Future holdout | 2025–26 | Reserved | — | — | — |

1. Group schedule rows by game ID and retain games with a unique schedule row, status `final`, and two distinct positive integer participant IDs. Match each scheduled team to a unique team box by season, game ID, and team ID. The box's opponent ID must match the other scheduled team. Observed eligible game date ranges were disjoint and in season order.
2. Read FGA, FTA, ORB, and TO from `teamStats.fieldGoals.attempted`, `teamStats.freeThrows.attempted`, `teamStats.rebounds.offensive`, and `teamStats.turnovers.total`. Require finite nonnegative inputs and a finite positive own `teamStats.possessions` as the reference. The 4,811 excluded team slots comprised 70 absent boxes and 4,741 boxes with missing or nonnumeric fields. Of those 4,741, 4,685 had all four inputs and lacked only the reference. Keep an eligible side for the individual analysis when its opponent is ineligible. This occurred 33 times in training and zero times in validation.
3. Compare estimates on the eligible records as captured, including overtime games and large residuals. No values were filled. The analysis used completed-game box scores and measures retrospective estimation against CBBD's stored values. The reliability and provenance of those values as independently counted possessions remain unverified. Accuracy on complete cases may differ from accuracy on games with missing references.

## Estimators and scoring

For each team-game, set `B = FGA − ORB + TO` and predict `P̂ = B + c × FTA`. Compare 0.40, 0.44, and 0.475 with the least-squares coefficient `c = Σ[FTA × (P − B)] / Σ[FTA²]`, where `P` is the stored reference. Fit on all eligible training team-games with FGA, ORB, and TO weights fixed at +1, −1, and +1 and a zero intercept. Score all coefficients at full precision with one vote per team-game in each partition. The fit is deterministic and uses no random seed.

Define error as `P̂ − P`. MAE is mean absolute error, RMSE is the square root of mean squared error, and bias is mean signed error (positive indicates overestimation). These three metrics are in possessions. R² is `1 − Σ(error²) / Σ((P − mean(P))²)`, with the target mean computed on the sample being scored.

### Own-team estimates against own-team references

| Coefficient | Training MAE | Training RMSE | Training bias | Training R² | Validation MAE | Validation RMSE | Validation bias | Validation R² |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.40 | 1.805 | 4.640 | −0.169 | 0.6272 | 1.328 | 1.883 | −0.745 | 0.8991 |
| 0.44 | 1.596 | 4.647 | +0.575 | 0.6260 | **1.057** | **1.663** | **+0.013** | **0.9213** |
| 0.475 | 1.688 | 4.766 | +1.226 | 0.6067 | 1.128 | 1.782 | +0.676 | 0.9097 |
| 0.417979 (fitted) | 1.677 | 4.626 | +0.165 | 0.6294 | 1.168 | 1.741 | −0.404 | 0.9138 |

Compared with the fitted coefficient, 0.44 reduced validation MAE and RMSE in 2023–24 (0.998 and 1.311 versus 1.110 and 1.420) and 2024–25 (1.116 and 1.953 versus 1.225 and 2.012).

### Averaging the two teams' estimates

For each of the 12,279 validation games, compute `(P̂_home + P̂_away) / 2` using the same coefficient on each side. First, assign that estimate to both teams and score it against each team's own stored reference on the same 24,558 observations as above. Then score once per game against the mean of the two stored references. The references were exactly equal in 5,052 games (41.1%). Their mean absolute difference was 0.692 possessions and the maximum was 4.

| Coefficient | Shared estimate vs. own reference MAE | RMSE | Bias | R² | Shared estimate vs. mean game reference MAE | RMSE | Bias | R² |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.40 | 1.184 | 1.709 | −0.745 | 0.9169 | 1.125 | 1.641 | −0.745 | 0.9228 |
| 0.44 | **0.907** | **1.495** | **+0.013** | **0.9364** | **0.817** | **1.418** | **+0.013** | **0.9424** |
| 0.475 | 1.019 | 1.635 | +0.676 | 0.9239 | 0.934 | 1.564 | +0.676 | 0.9299 |
| 0.417979 (fitted) | 1.014 | 1.567 | −0.404 | 0.9301 | 0.940 | 1.493 | −0.404 | 0.9361 |

Averaging improved MAE and RMSE for all four coefficients on the matched team targets. At 0.44 the reductions were 14.2% and 10.1%, respectively. Pooled bias is identical within each coefficient because averaging preserves the sum of the two predictions. Against the common game target at 0.44, scoring the two own-team predictions separately gave MAE 1.098 and RMSE 1.694, compared with 0.817 and 1.418 for the shared estimate.

## Coefficient stability and reference anomalies

The season-only coefficient uses the same least-squares expression with that season's eligible team-games. The two validation-season fits describe stability after scoring. All validation predictions above use either a conventional coefficient or the frozen training fit. The final column scores the fixed 0.44 estimate against each team's own reference.

| Season | Partition | Eligible team-games | Season-only coefficient | RMSE at 0.44 |
| --- | --- | ---: | ---: | ---: |
| 2016–17 | Training | 11,073 | 0.45716 | 1.826 |
| 2017–18 | Training | 11,262 | 0.35197 | 10.205 |
| 2018–19 | Training | 11,038 | 0.43298 | 2.017 |
| 2019–20 | Training | 10,798 | 0.41677 | 4.775 |
| 2020–21 | Training | 8,082 | 0.42504 | 2.068 |
| 2021–22 | Training | 11,662 | 0.42158 | 2.043 |
| 2022–23 | Training | 12,228 | 0.42146 | 2.219 |
| 2023–24 | Validation | 12,298 | 0.44516 | 1.311 |
| 2024–25 | Validation | 12,260 | 0.44175 | 1.953 |

Season fits ranged from 0.35197 to 0.45716. In 2017–18, the 0.44 estimator overestimated CBBD's reference by at least 10 possessions in 740 of 11,262 team-games. These observations contributed 98.4% of that season's squared error, and 732 occurred in February 2018. Of those 740, 157 had stored possession counts of 10 or less. The same threshold identified 67 positive discrepancies in 2019–20, accounting for 85.9% of that season's squared error.

In a sensitivity analysis, omitting only 2017–18 from the training fit raised the coefficient to 0.43043 and reduced validation RMSE to 1.682. Omitting only 2019–20 yielded 0.41818 (validation RMSE 1.740). Omitting both yielded 0.43317 (1.675). All three use the original validation sample. The large, clustered discrepancies make the pooled least-squares fit sensitive to the reference values. The cause of the discrepancies still requires source verification.

Carry forward 0.44 as the candidate for the untouched 2025–26 holdout. Evaluate both the own-team and shared estimates there, using the same eligibility rules and recording target anomalies before making any decision about filling missing values.

## Local reproduction

The study used Python 3.10 and the standard library. Open `CbbdCache(cache_dir, offline=True)`, instantiate `CbbdClient(None, cache, offline=True)`, and call `fetch_season` for `/games` followed by `/games/teams` for each ascending ending year from 2017 through 2025. This selects the most recent stored capture per exact request, verifies the payload SHA-256, and uses only the below-cap leaf responses for rows. Use the eligibility and metric definitions above to reproduce the tables. Keep the future holdout outside the replay loop.

The replay used 156 captures, including capped parent requests, in ascending season order. The private study record preserves the exact capture selection, replay-order digest and verification that the database bytes were unchanged. Replay recorded zero attempted API calls.

An independent SQLite aggregation of the uncapped captures reproduced the fitted coefficient, validation sample sizes, and all pooled validation metrics in the tables to their displayed precision.
