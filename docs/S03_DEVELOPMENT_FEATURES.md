# S03 development feature interface

The owner approved the synthetic and CBBD provider-proxy profiles on 2026-12-09. Both artifacts carry a profile and `release_eligible: false`. The provider-proxy profile preserves unknown division and countability. Its data cannot satisfy independent qualification or release gates. [DATA-03](../decisions.md#data-03--exploratory-model-development-profiles)

## Occurrence, features and outcome

A forecast occurrence identifies the ending year, game ID, ordered participants and explicitly requested tip. The cutoff is 60 minutes before that tip. The reader validates the development season before opening files, checks the normalized manifest against the content-addressed directory name, verifies the games file hash, and requires the expected mode, cutoff and delay. It consumes a cutoff-specific normalization bundle produced by S01. The bundle manifest ties the features to exact capture versions.

Verified mode requires target schedule evidence captured by cutoff. Retrospective mode allows a reconstructed fixture when the selected schedule agrees with the requested occurrence and labels that evidence as reconstructed. A missing, changed or ineligible target produces no history. A rescheduled fixture needs a matching occurrence and fresh cutoff. The predictor history uses earlier eligible results involving either participant, with eligibility applied separately to the score and paired possession estimate. A late box can leave the score available while possessions remain null. The target's score, provider Elo, aggregate standings and future schedules never enter predictor history.

Histories are chronological and supplied separately for same-season and prior-season games. An empty history is explicit. No carryover weights, imputed values, or fitted priors are assigned. The downstream runner must fit any prior only to the approved earlier training partition. Source timings, review flags and input/exclusion counts are in the audit section, outside predictor history. Counts describe the normalized game rows seen at the chosen cutoff; upstream normalization issues are in the pinned source manifest.

`read_outcome_label` is a separate interface. It reads a played final from a pinned outcome bundle in snapshot mode and checks the exact occurrence. Evaluation code can use the separately obtained labels for scoring or eligible fitting. The feature builder only accepts cutoff-bound bundles. [Normalization policy](DATA_PROCESSING.md#chronological-eligibility-and-holdout) · [Run commands](../README.md#s03-development-features)

## Methodological decisions for S03.02

**Approved by the owner on 2026-12-09 for provider-proxy development.** [D-03 and D-04 decision record](../decisions.md#d-03-through-d-06--open-design-and-release-decisions)

| Decision | Approved method |
| --- | --- |
| Cohort and folds | Require both teams on the CBBD team list for that ending year. Keep division and countability unknown. Use resolved provider-reported regular or postseason games with a known tip and valid played score, excluding known exhibitions, administrative outcomes and unresolved timing. Train on 2017–2023 and validate on 2024, then train on 2017–2024 and validate on 2025. Freeze fitted priors at the July 1 UTC start of each validation season. |
| Naive baseline | Predict the training league's mean points per side. Estimate training home-court margin as mean home minus away score on the documented non-neutral subset. Add half that value to the home prediction and subtract half from the away prediction at known non-neutral venues. Use zero at neutral and unknown venues and flag the latter. |
| Rolling baseline | Use expanding same-season history with both a valid full-game score and cutoff-eligible paired possessions. A team's pace is its cumulative possessions divided by contributing games. Average the two team paces. For historical known non-neutral games subtract half the fitted margin from home points and add half to away points before forming efficiency rates. This keeps the historical total unchanged and removes the fitted venue term once. Divide cumulative offensive and defensive points by cumulative possessions. For each prediction, multiply the shared pace by the arithmetic mean of that team's offense and its opponent's defense, then apply the symmetric target venue adjustment. |
| Cold starts and scoring | Use each fold's training league pace and pooled points per team possession when no eligible paired history exists. Without an estimated adjustment, withhold forecasts for known non-neutral targets and skip known non-neutral rolling inputs. Full-game scores include overtime. Explicit overtime probability and win probabilities are deferred. |
| Metrics | Primary paired team-score MAE averages the two absolute team errors within each game. Report per-side scores, signed margin and total MAE, RMSE, bias and absolute-error distribution summaries. Bias uses predicted minus observed. Use the same cohort denominator for both methods, count missing forecasts in coverage, and report the common scored subset. Report verified mode separately from 12-, 24- and 48-hour retrospective modes. |

### Offline execution and time boundaries

The runner reads and checksums only the 2017–2025 CBBD cache captures. A pinned latest snapshot identifies the common played-outcome cohort and its labels. The per-season team list is a provider coverage filter. For predictions and history, the runner uses the roster and schedule versions available in the requested timing mode. Strict mode requires a season-list capture by the cutoff. Retrospective mode may reconstruct the season list from its first later capture, in line with the existing first-capture reconstruction policy.

For each distinct set of captures visible by a cutoff, the runner reuses S01's version selection, absence handling, reciprocal box checks and possession estimator. Between capture changes it processes games in eligibility order. It rebuilds rolling state when capture availability changes so corrected or removed rows cannot carry forward under their superseded versions. The predicted occurrence must agree with the selected pregame schedule. Only earlier games with eligible result and possession evidence enter rolling rates. Later labels are joined for scoring and have no path into target predictor history.

The report contains the source capture IDs and hashes, fit cutoffs and priors, per-target label and schedule lineage, forecast and error summaries, and cohort exclusions. Exact capture versions establish strict availability. Historical first-capture versions and delayed eligibility estimates are retrospective reconstructions. Both report types carry the provider-proxy profile and are ineligible for release.

The [owner-approved S03.03 protocol](VALIDATION_SPEC.md) governs the practical improvement margins, calibration, correlated-game uncertainty and holdout freeze. The 2025–26 partition remains reserved.
