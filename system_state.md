# BBallBayes system state

**Verified 2026-12-09 UTC.** The active branch is `feat/s03-chronological-development`, based on S03.02 checkpoint `a6ee46b`. The current work package is identified by the local commit subject `S03.03: Freeze evaluation protocol and record public technical roadmap`.

| Area | Current state |
| --- | --- |
| Implementation | S03 provides cutoff-bound features, chronological baselines and the approved development evaluator. The evaluator checks frozen cohorts, point and probability criteria, paired block uncertainty, reliability and reproducibility hashes. It exposes no holdout workflow. [Validation specification](docs/VALIDATION_SPEC.md) |
| Deployment | No deployment is recorded. Predict, Live, Postmortem and Courtside are documented strategy tracks with aspirational dates. No expanded product features were implemented in S03.03. Product strategy |
| Active work | S03 is complete and work stopped at its exit gate. S04 still needs a separately authorized session and an approved opponent-adjusted model design. |
| Verification | Nine targeted tests and the full 76-test offline suite passed. The S03.02 control replay preserved 11,490 development targets per mode, chose the frozen rolling reference retrospectively, and yielded no promotion. Its aggregate pooled MAE was independently reconciled. The metric and split config SHA-256 is recorded in the spec and completion record. [Evidence](completed.md#s0303--freeze-evaluation-protocol) |
| Data limitations | Provider-proxy evidence supplies neither verified Division I membership nor independent countability. Historical strict coverage remains zero for the S03.02 cohort. Independent data qualification and fresh qualified evaluation remain open. No 2025–26 partition was accessed in S03.03. |
| Known limitations | Bootstrap bounds account for within-block clustering while repeated-team dependence can extend across blocks. Calibration uncertainty and subgroup metrics require adequate sample sizes. No qualified candidate or frozen S06 evaluation bundle exists yet. |
| Decisions | D-04 protocol approved. D-07 public technical roadmap and D-08 intended use and publication safeguards approved. D-03 production model design and D-05/D-06 architecture, hosting and operating limits remain pending. Commercial terms, final pricing, and institutional engagement require separate decisions. [Decision register](decisions.md) |

**Next action.** Obtain explicit owner authorization and approval of the S04 opponent-adjusted model design before implementation. Preserve the S02 independent qualification dependency, fresh qualified evaluation, and the separate one-shot holdout authorization required by S06. [S04 owner gate](plan.md#s04--opponent-adjusted-ratings-and-pregame-point-predictions)
