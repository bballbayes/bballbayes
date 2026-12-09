# S03 development feature interface

The owner approved the synthetic and CBBD provider-proxy profiles on 2026-12-09. Both artifacts carry a profile and `release_eligible: false`. The provider-proxy profile preserves unknown division and countability. Its data cannot satisfy independent qualification or release gates. [DATA-03](../decisions.md#data-03--exploratory-model-development-profiles)

## Occurrence, features and outcome

A forecast occurrence identifies the ending year, game ID, ordered participants and explicitly requested tip. The cutoff is 60 minutes before that tip. The reader validates the development season before opening files, checks the normalized manifest against the content-addressed directory name, verifies the games file hash, and requires the expected mode, cutoff and delay. It consumes a cutoff-specific normalization bundle produced by S01. The bundle manifest ties the features to exact capture versions.

Verified mode requires target schedule evidence captured by cutoff. Retrospective mode allows a reconstructed fixture when the selected schedule agrees with the requested occurrence and labels that evidence as reconstructed. A missing, changed or ineligible target produces no history. A rescheduled fixture needs a matching occurrence and fresh cutoff. The predictor history uses earlier eligible results involving either participant, with eligibility applied separately to the score and paired possession estimate. A late box can leave the score available while possessions remain null. The target's score, provider Elo, aggregate standings and future schedules never enter predictor history.

Histories are chronological and supplied separately for same-season and prior-season games. An empty history is explicit. No carryover weights, imputed values, or fitted priors are assigned. The downstream runner must fit any prior only to the approved earlier training partition. Source timings, review flags and input/exclusion counts are in the audit section, outside predictor history. Counts describe the normalized game rows seen at the chosen cutoff; upstream normalization issues are in the pinned source manifest.

`read_outcome_label` is a separate interface. It reads a played final from a pinned outcome bundle in snapshot mode and checks the exact occurrence. Evaluation code can use the separately obtained labels for scoring or eligible fitting. The feature builder only accepts cutoff-bound bundles. [Normalization policy](DATA_PROCESSING.md#chronological-eligibility-and-holdout) · [Run commands](../README.md#s03-development-features)

## Methodological decisions for S03.02

Choose the following before an empirical provider-proxy run. These are proposals for approval. No model was fitted to select them.

| Decision | Candidate for approval |
| --- | --- |
| Cohort and folds | Use provider-reported regular or postseason games with resolved fixtures, known tips and valid played scores, excluding identified exhibitions, administrative outcomes and unresolved timing. Keep verified division and countability unknown. Train initially on ending years 2017–2023 and validate on 2024. Expand through completed 2024 for the 2025 fold. Score the same versioned target population for every baseline. |
| Naive baseline | Fit a league scoring mean and a symmetric home-court adjustment from the chronological training data. Estimate the adjustment from documented non-neutral contests. Use an explicit neutral-site rule and report games with unknown venue status. |
| Rolling baseline and cold starts | Compare expanding within-season averages with the naive baseline. Estimate possessions separately from points per possession. Use the fold's training-only league prior when a team lacks usable history. Approve how to combine each team's scoring and defensive rates and the neutral-site treatment before implementation. |
| Metrics and availability | Use per-game paired team-score MAE as the primary metric, with signed margin and total MAE, RMSE and bias as secondary metrics. Count missing predictions against forecast coverage, reporting scored counts for each method and the common scored subset. Report 12-, 24- and 48-hour retrospective results separately from strict verified evidence. Decide whether the first baseline includes win probabilities. |

S03.03 still requires an approved evaluation protocol with practical improvement margins, coverage and calibration criteria, the correlated-game uncertainty method, and the frozen holdout procedure. No 2025–26 evaluation is authorized in this session.
