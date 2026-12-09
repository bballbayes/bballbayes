# BBallBayes system state

**Verified 2026-12-09 UTC.** Branch `model/s04-point-forecasts` descends from `5841673`. Owner approval was recorded at `838a32e`. The point-model checkpoint has subject `S04.02: Validate locked point models on frozen development cohorts`.

| Area | Current state |
| --- | --- |
| Implementation | S04.01 ratings and S04.02 score forecasts passed exploratory acceptance. S04.03 records the resulting candidate and review evidence. [S04.02 evidence](completed.md#s0402--pregame-score-model) |
| Deployment | No deployment is recorded. Product strategy |
| Verification | All 54 grid recipes ran across the five inner folds. The selected additive model covered the entire retrospective outer cohort and passed D-04 at the 24-hour delay. Independent metrics and cold replay matched. All 87 offline tests passed. |
| Data and holdout | Exploratory evidence draws on pinned ending years 2017–2025. Independent qualification and the qualified mixed-training sensitivity remain pending. Ending year 2026 stays protected. |
| Known limitations | Mean-product scores omit conditional covariance. The additive model underpredicts totals and the 2024 and 2025 development cohorts had prior exposure. Strict evidence supplies zero forecasts on the pinned snapshot. |
| Decisions | D-03's S04 design is approved. The additive recipe is the locked selection and the multiplicative recipe is the diagnostic challenger. The candidate adoption decision remains open. [Decision register](decisions.md) |

**Next action.** Record the private archive and aggregate diagnostics with the additive candidate recommendation for the S04 exit review.
