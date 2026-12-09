# BBallBayes system state

**Verified 2026-12-09 UTC.** The active branch is `docs/s04-mathematical-design`, based on accepted S03 checkpoint `4e2da75`. The design work package is identified by the local commit subject `S04: Propose mathematical design for opponent-adjusted forecasts`.

| Area | Current state |
| --- | --- |
| Implementation | S03 provides cutoff-bound features, chronological baselines, the frozen development evaluator and reproducibility hashes. S04 has a mathematical design proposal awaiting owner approval. S04 implementation and empirical fitting have yet to begin. [Model proposal](docs/MODEL_SPEC.md) · [Validation specification](docs/VALIDATION_SPEC.md) |
| Deployment | No deployment is recorded. Predict, Live, Postmortem and Courtside remain strategy tracks with aspirational dates. Product strategy |
| Active work | The owner authorized opening S04 and preparing the design. S04.01–S04.03 remain in the queue. The design proposes additive and multiplicative rating models, global venue effects, season-transition priors and an inner chronological selection grid. [S04 queue](plan.md#s04--opponent-adjusted-ratings-and-pregame-point-predictions) |
| Verification | The frozen configuration hash, design arithmetic and documentation links checked out. Nine targeted evaluator tests and all 76 offline regression tests passed. [Design checkpoint](completed.md#s04--mathematical-design-proposal-checkpoint) · [S03 evidence](completed.md#s0303--freeze-evaluation-protocol) |
| Data and holdout | Proxy division and countability remain unknown. The historical strict cache had zero forecasts. Independent qualification, rights, and fresh qualified evaluation remain open. S04 design work used repository records and synthetic arithmetic checks. The private cache and 2025–26 holdout were left unopened. |
| Known limitations | The proposal relies on a full-game pace/efficiency mean-product approximation. Sparse schedules can leave strengths prior-dependent. Repeated-team dependence can extend across bootstrap blocks. No qualified candidate or S06 freeze bundle exists. |
| Decisions | D-03 S04 design is pending, including the candidate venue scale and exploratory input scope. D-04 remains approved. D-01/D-02 qualification and D-05/D-06 architecture and hosting decisions remain open. D-07 strategy and D-08 intended use and publication safeguards remain approved. [Decision register](decisions.md) |

**Next action.** Obtain the owner's approval or revisions to the S04 mathematical design and its permitted exploratory data scope before starting S04.01. The qualification and separate one-shot holdout gates still apply. [Approval items](docs/MODEL_SPEC.md#9-owner-approval)
