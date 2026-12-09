# BBallBayes system state

**Verified 2026-12-09 UTC.** Branch `model/s05-joint-probability` descends from `e974987`. S05 exploratory approval is recorded at `f90d71e`. The preflight commit has subject `S05.01: Verify conditional inference and record the replay blocker`.

| Area | Current state |
| --- | --- |
| Implementation | S04 champion and challenger remain frozen. S05 predictive primitives, conditional HMC and pilot diagnostics are implemented and tested. Full S05.01 acceptance and S05.02–S05.03 are pending. [Preflight](docs/S05_PREFLIGHT_RESULTS.md) |
| Deployment | No deployment is recorded. |
| Verification | Eight S05 tests, nine frozen evaluator tests, all 95 offline tests, numerical checks, native build and GPU kernel parity passed. Julia and compiled CPU paths were profiled. The frozen evaluator and reference code match the prior checkpoint. |
| Data and holdout | S05 pilots used synthetic and pinned earlier development inputs. The outer schedules were used to count workload. The 2025–26 holdout stayed protected. Independent qualification and fresh qualified evaluation are pending. |
| Known limitations | A late four-chain conditional fit took about 23 seconds for one prefix draw. The full retrospective workload projects to 9.64 host-hours per prefix draw before additional stages. Wider conditional priors missed R-hat and bulk ESS targets even on longer runs. Synthetic draw-count checks did not test the full nested posterior. |
| Decisions | The five design decisions are approved. D-04 remains frozen. A replacement for reference inference or separately resourced exact replay awaits owner authorization. [Decision register](decisions.md) |

**Next action.** Resolve the S05 compute gate with the owner before executing the full modular posterior replay. [Measured workload](docs/S05_PREFLIGHT_RESULTS.md#reference-compute-and-replay-cost)
