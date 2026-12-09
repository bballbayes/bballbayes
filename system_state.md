# BBallBayes system state

**Verified 2026-12-09 UTC.** The dedicated local branch `model/s05-compute-study` descends from `54c4be1`. Study commit subject `S05.01: Benchmark bounded conditional inference alternatives`. The approved exploratory probability design is recorded at `f90d71e`.

| Area | Current state |
| --- | --- |
| Implementation | S04 references are frozen. S05 retains the approved design and C++ HMC, with an optional kinetic preconditioner. Numerical integration, sparse Laplace, mean-field VI and SMC are study paths. S05.01–S05.03 remain open. [Study](docs/S05_COMPUTE_RESULTS.md) |
| Deployment | No deployment is recorded. |
| Verification | Four bounded HMC panels passed convergence and predictive precision. Ten S05 tests, nine frozen evaluator tests, all 97 offline tests, native builds, independent count and derivative checks, and seeded serial/parallel and archived identity-path parity passed. |
| Data and holdout | The study used synthetic and pinned provider-proxy history through 2023, plus preflight aggregate replay counts. Ending year 2026 remained protected. Independent qualification and qualified evaluation are pending. |
| Known limitations | The full fold-prefix posterior and modular mixture remain unverified. Sparse Laplace had clear league-rate mean discrepancies on two panels. All study paths have unresolved fidelity. Candidate GPU runtime was unavailable in the sandbox. |
| Decisions | D-03 authorizes the completed bounded study. Keep D-04 frozen. Retain CPU HMC and consider further proof of sparse inference fidelity. Separate owner approval governs approximation adoption and the full empirical replay. [Decision register](decisions.md) |

**Next action.** Owner review of the bounded evidence and conditional compute options before either adoption or full empirical replay.
