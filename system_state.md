# BBallBayes system state

**Verified 2026-12-09 UTC.** Branch `docs/s05-probabilistic-design` descends from the S04 evidence checkpoint `bbd0a1e`. The S04 owner acceptance is recorded at `c9bacd7`. The current proposal checkpoint has subject `S05: Propose the joint probabilistic forecast design`.

| Area | Current state |
| --- | --- |
| Implementation | S04 ratings and point replay are verified. The locked additive model is the development champion and the locked multiplicative model remains a challenger. S05 has a mathematical proposal awaiting approval. [S04 evidence](completed.md#s0403--document-point-model-candidates) · [S05 proposal](docs/S05_PROBABILISTIC_DESIGN.md) |
| Deployment | No deployment is recorded. Production release requires its own authorization and qualified evaluation. |
| Verification | Design arithmetic, local links, the frozen D-04 digest and unchanged comparison code checked out. Nine targeted evaluator tests and all 87 offline regression tests passed. [Verification record](completed.md#s05--mathematical-design-proposal-checkpoint) |
| Data and holdout | Independent data qualification and fresh qualified evaluation remain pending. The proposal used S04 aggregate records and synthetic arithmetic. The private historical cache and the 2025–26 partition stayed unopened. |
| Known limitations | S04 strict coverage was zero. The additive mean-product forecast omits conditional covariance and underpredicted totals by 2.51 points at the primary delay. 2024 and 2025 remain exposed development folds. Full-replay Bayesian compute and calibration remain unevaluated. |
| Decisions | D-03 records S04 adoption and the pending S05 proposal. GOV-02 and ENG-04 govern independent resources, profiling and numerical compatibility. D-04 remains frozen. [Decision register](decisions.md) |

**Next action.** Obtain owner approval of the S05 mathematical design and execution scope before implementation or empirical fitting. [Owner review choices](docs/S05_PROBABILISTIC_DESIGN.md#8-owner-decisions-and-implementation-gates)
