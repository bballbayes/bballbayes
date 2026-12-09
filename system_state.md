# BBallBayes system state

**Verified 2026-12-09 UTC.** Branch `model/s04-point-forecasts` descends from `5841673`. Owner approval was recorded at `838a32e`. The completed rating checkpoint has subject `S04.01: Implement and benchmark opponent-adjusted ratings`.

| Area | Current state |
| --- | --- |
| Implementation | The sparse additive and multiplicative rating solver, cutoff replay, and benchmark have passed S04.01 exploratory acceptance. S04.02–S04.03 are open. [S04.01 evidence](completed.md#s0401--independent-team-ratings) |
| Deployment | No deployment is recorded. Product strategy |
| Verification | The S04 synthetic checks, native build, pinned cache and warm/cold benchmark, frozen evaluator tests, and all 85 offline tests passed. |
| Data and holdout | The benchmark used pinned inputs from ending years 2017–2023. Provider-proxy evidence is exploratory. Independent qualification, the mixed-training sensitivity and fresh evaluation remain pending. Ending year 2026 stays protected. |
| Known limitations | The full-game product approximation omits conditional pace–efficiency covariance. The two outer development seasons have prior exposure. No empirical recipe has been selected. |
| Decisions | D-03 design approved. ENG-03 records the native solver choice. D-04 remains frozen. [Decision register](decisions.md) |

**Next action.** Execute the full 54-recipe grid on all five inner folds and lock both recipes before outer scoring.
