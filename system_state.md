# BBallBayes system state

**Verified 2026-12-09 UTC.** Local S05.05 checkpoint on `model/s05.05-outer-evaluation`, based on published `b941760`. Checkpoint subject `S05.05: Evaluate frozen Bayesian component calibration`. [Completion record](completed.md#s0505--frozen-outer-development-evaluation)

| Area | Current state |
| --- | --- |
| Candidate | `bayes-component-calibration-v1` completed a frozen 2024–2025 outer development comparison. The S04 champion, paired probability benchmark, compiled HMC research reference and D-04 evaluator are retained. |
| Verification | All 11,490 fixtures per delay issued and scored. Final replay passed numerical, memory, runtime and storage gates. The adapter audit and all 111 offline tests passed. [Evidence](docs/S05_OUTER_EVALUATION_RESULTS.md) |
| Findings | The candidate failed D-04 promotion at all delays. At 24 hours, point MAE was 1.85% worse than S04. Brier, log loss and 80% margin coverage missed their gates. Redesign is recommended and awaits an owner decision. |
| Publication and deployment | The approved S05.04 base is published. This checkpoint is local. Git transport in this environment cannot resolve `github.com`. No deployment. |
| Data and release | Provider-proxy development evidence only. Qualification, strict prospective evidence, and fresh independent evaluation remain pending. Ending-year-2026 holdout protected. |

**Next action.** Owner review of the [S05.05 model card and recommendation](docs/S05_COMPONENT_MODEL_CARD.md).
