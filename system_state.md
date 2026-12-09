# BBallBayes system state

**Verified 2026-12-09 UTC.** S05.03 specification and governance checkpoint on `model/s05-bayesian-calibration`, based on `development/public-sanitized` at `74404b7`. Checkpoint subject `S05.03: Specify Bayesian component calibration for owner review`. [Completion record](completed.md#s0503--revised-bayesian-component-calibration-specification)

| Area | Current state |
| --- | --- |
| Model implementation | The S04 champion, its archived forecasts, the frozen paired residual benchmark and compiled float64 hierarchical HMC research reference are retained. The component calibration is a specification awaiting approval. |
| Verification | Synthetic mathematical checks, 13 S05 tests, nine frozen evaluator tests and all 100 offline regressions passed. Candidate precision, resource use and comparative performance await implementation and measurement. [Proposed checks](docs/S05_COMPONENT_CALIBRATION_SPEC.md#5-numerical-acceptance-before-outer-replay) |
| Publication | GitHub confirms the published sanitized base at `74404b7`. The dedicated branch checkpoint is in an isolated local checkout because the source checkout Git index is read-only. Git transport is blocked by DNS resolution for `github.com` in this environment. [Synchronization rules](docs/PUBLIC_SYNC_PLAN.md#standing-synchronization-rules) |
| Deployment and data | No deployment. Prior provider-proxy evidence remains developmental. Independent qualification and fresh qualified evaluation are pending. Ending year 2026 remains protected. |
| Approval gates | D-03 owner mathematical review is pending. Full hierarchical replay and later approved calibration implementation and evaluation each retain their authorization gates. The frozen D-04 protocol governs any comparison. |

**Next action.** Owner review of the [component calibration mathematics and acceptance criteria](docs/S05_COMPONENT_CALIBRATION_SPEC.md#7-owner-review-and-progression).
