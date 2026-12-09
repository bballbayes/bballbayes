# BBallBayes system state

**Verified 2026-12-09 UTC.** Branch `model/s04-point-forecasts` descends from the proposed S04 design at `5841673` and the accepted S03 checkpoint `4e2da75`. The approval checkpoint has the commit subject `S04: Record owner approval of the point-model design`.

| Area | Current state |
| --- | --- |
| Implementation | S03 features, chronological baselines and evaluation are available. S04.01–S04.03 are open, with the mathematical design approved. [S04 queue](plan.md#s04--opponent-adjusted-ratings-and-pregame-point-predictions) |
| Deployment | No deployment is recorded. Product strategy |
| Verification | The approved design revision and local branch ancestry were verified. The validation configuration SHA-256 and private S03 baseline report SHA-256 match their S03 completion records. [S03 evidence](completed.md#s0303--freeze-evaluation-protocol) |
| Data and holdout | Pinned 2017–2025 synthetic and provider-proxy inputs are authorized for S04 exploration. Independent data qualification, fresh qualified evaluation and protected 2025–26 access remain gated. |
| Known limitations | The full-game product of fitted pace and efficiency means omits conditional covariance. Both outer development seasons have prior S03 and possession-estimator exposure. Historical strict evidence yielded zero S03 forecasts. [Model specification](docs/MODEL_SPEC.md) |
| Decisions | The owner approved D-03's five S04 design items and local commits. Candidate adoption is still pending. D-04 remains frozen. [Decision register](decisions.md) |

**Next action.** Implement and verify the rating solver and cutoff replay, then benchmark them before starting the approved tuning grid.
