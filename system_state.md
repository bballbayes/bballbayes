# BBallBayes system state

**Verified 2026-12-09 UTC.** S05.04 checkpoint on `model/s05.04-component-calibration`, based on published `8fe7fa2`. Checkpoint subject `S05.04: Implement and verify Bayesian component calibration`. [Completion record](completed.md#s0504--bayesian-component-calibration-implementation-and-preflight)

| Area | Current state |
| --- | --- |
| Implementation | `bayes-component-calibration-v1` implements the approved fit, direct score and win summaries, checked joint integer simulation and earlier-only verification. The frozen S04 champion, paired benchmark, compiled float64 HMC research reference and D-04 evaluator are retained. |
| Verification | Fifteen independent numerical cases and 108 offline tests passed. Each 2023 retrospective mode issued 5,715 of 5,715 forecasts. The draw count is 32,768. All six full workload measurements passed, with a four-worker median of 91.4 seconds. [Measured evidence](docs/S05_COMPONENT_CALIBRATION_RESULTS.md) |
| Known limitations | Cold start, realized overtime and verified regulation groups show dispersion discrepancies. The 2023 paired-box 80% margin intervals covered about 84%. Strict prospective issue evidence is unavailable. Data qualification and fresh independent evaluation remain pending. |
| Publication and deployment | The approved base is published. The S05.04 checkpoint is local and Git transport in this environment cannot resolve `github.com`. No deployment. |
| Scope and gates | No outer 2024–2025 replay. The ending-year-2026 holdout remains protected. |

**Next action.** Owner review of S05.04 evidence before authorizing any outer development comparison.
