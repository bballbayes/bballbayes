# BBallBayes system state

**Verified 2026-12-09 UTC.** The active branch is `feat/s03-chronological-development`, based on the S03.01 checkpoint `e79983a`. The current work package is identified by the local commit subject `S03.02: Validate chronological baselines`.

| Area | Current state |
| --- | --- |
| Implementation | S03.01 provides cutoff-bound development features. S03.02 provides the naive and rolling baselines, per-fold chronological training and histories, venue-adjusted full-game predictions, and error and coverage reports. [Approved baseline method](docs/S03_DEVELOPMENT_FEATURES.md#methodological-decisions-for-s0302) |
| Deployment | No deployment is recorded. Production forecasts, live refresh orchestration, API and clients are pending. |
| Active work | S03.02 is complete. Work stopped at the approved S03.03 owner decision gate. S02.02–S02.03 still require independent qualification evidence, source rights and remediation approval for release. |
| Verification | Six targeted tests and all 67 offline tests passed. Two byte-identical private runs covered evaluation ending years 2024 and 2025. The independent checker recalculated 68,940 retrospective forecast pairs and metrics. At 24 hours both baselines covered the full 5,726- and 5,764-game cohorts. No API requests or real 2025–26 partition reads occurred. [Completed evidence](completed.md#s0302--backtest-runner-and-simple-baselines) |
| Data limitations | Provider-list inclusion is a cohort filter. Independent division and countability remain unknown. The historical cache lacks contemporaneous evidence for strict training or forecasts in either validation fold. Both strict forecasts and strict performance metrics are unavailable. S02 recorded incidental public search snippets separately from project evidence. |
| Known limitations | The rolling baseline uses only eligible paired possession estimates and applies training-only priors for cold starts. Full-game score targets include overtime. Explicit overtime modeling and win probabilities are deferred. |
| Decisions | The owner approved the S03.02 exploratory folds, cohort, priors, pace and efficiency rules, venue treatment and metrics. D-04 release comparison thresholds, calibration, correlated-game uncertainty and holdout evaluation procedures remain open. Independent qualification is mandatory for release. DATA-02 protects the 2025–26 holdout. [Decision register](decisions.md) |

**Next action.** Obtain the owner's S03.03 methodology decision on practical improvement margins, coverage and calibration criteria, correlated-game uncertainty, and the frozen holdout procedure. [S03.03 gate](plan.md#s0303--freeze-evaluation-protocol)
