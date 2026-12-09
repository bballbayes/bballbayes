# BBallBayes system state

**Verified 2026-12-09 UTC.** Branch `model/s04-point-forecasts` descends from the S03 baseline and protocol and the design at `5841673`. Owner approval is recorded at `838a32e`. Rating and score acceptance are in `2578c68` and `85f3c71`. The final S04 evidence checkpoint has subject `S04.03: Record point-model evidence for the owner exit gate`.

| Area | Current state |
| --- | --- |
| Implementation | Both opponent-adjusted point links and their replay are verified. S04.01 and S04.02 passed. S04.03 evidence is ready for the owner's candidate decision. [Results](docs/S04_POINT_MODEL_RESULTS.md) |
| Deployment | No deployment is recorded. Product strategy |
| Verification | All 54 recipes ran on five inner folds. The additive winner scored every retrospective outer target. At 24 hours its pooled MAE improved 3.93% with a 14-day interval of [2.79%, 5.40%]. Independent calculations, full cold replay, 87 offline tests and all private archive digests passed. |
| Data and holdout | The 2017–2025 inputs are synthetic or provider-proxy. Independent qualification and the qualified mixed-division comparison remain pending. The 2025–26 partition was outside S04 access. |
| Known limitations | Historical strict coverage was zero. The product of pace and efficiency means omits conditional covariance. The additive model underpredicted totals by 2.51 points at 24 hours. The 2024 and 2025 development folds had prior exposure. |
| Decisions | Both S04 designs were approved. The additive recipe is recommended based on the locked selection. Multiplicative remains the diagnostic challenger. Candidate adoption is pending. [Decision register](decisions.md) |

**Next action.** The owner reviews the additive point candidate at the S04 exit gate. Later sessions and protected evaluation require separate authorization.
