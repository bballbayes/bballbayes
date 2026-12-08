# BBallBayes development handoff

## D-02 game eligibility policy

The owner approved verified Division I vs. Division I publication, forecast timing, the retrospective completion proxy, the 500-attempt monthly project ceiling, and the schedule and correction policies. Verify season-specific membership and countability before comparing Division I-only training with a variant using countable mixed-division games and separate opponent-strength adjustments. The prior read-only audit replayed 165 development captures with zero API calls. The comparison and the 2025–26 holdout evaluation remain pending. [Policy and cached evidence](GAME_ELIGIBILITY.md)

## Historical data normalization policy

The review draft specifies the averaged 0.44 possession estimator, separate provider-reported values, quality and membership rules, and version-specific cutoff eligibility. This update is documentation only. Implementation and 2025–26 evaluation remain pending. [Normalization methodology](DATA_PROCESSING.md)

## Offline possession estimation

The study on local branch `research/possession-estimation` fits on 2016–17 through 2022–23 and validates on 2023–24 and 2024–25. The fixed 0.44 coefficient beat the fitted 0.417979 and the other conventional coefficients. Averaging both teams' estimates at 0.44 reduced validation MAE from 1.057 to 0.907 and RMSE from 1.663 to 1.495 against the same team targets. The fitted coefficient is sensitive to clustered discrepancies in CBBD's stored references, especially in 2017–18. [Study, cohort rules, and reproduction details](POSSESSION_ESTIMATION.md)

The read-only study made zero API calls and verified that the private cache was unchanged. Verify the source of the reference discrepancies before adopting a missing-value policy. Keep 2025–26 reserved until development is complete and the evaluation protocol is frozen.

## CBBD coverage diagnostic

The diagnostic and synthetic fixtures are on `research/possession-estimation`. The report pools counts across seasons and includes season summaries, matchup categories, unmatched box reasons, possession gaps, and request usage. CBBD's schedule and team list supply the internal denominators. A reviewed independent schedule and crosswalk supply an external denominator for the seasons they cover. [Diagnostic](../scripts/check_cbbd_coverage.py) · [Local execution and reference format](../README.md#cbbd-coverage-diagnostic)

The default report is labeled `internal_completeness` and requires no independent reference. The cache-first diagnostic stores raw responses in a private SQLite database outside Git, with request provenance, UTC receipt times, and payload and record hashes. Successful captures survive incomplete runs. `--offline` reads the cache without network access, and `--refresh` adds versions while preserving history. The report identifies input captures per season. [Commands and cache layout](../README.md#cbbd-coverage-diagnostic)

All 25 synthetic tests passed with `python3 -m unittest discover -s tests -v`. They cover split requests, the 250-attempt diagnostic limit, offline replay, refresh history, partial-run resume, privacy checks, tamper detection, reference building, and completeness metrics. The separate offline development run (`--offline --start-season 2017 --end-season 2025`) used 165 cached captures and made zero API attempts. It found 52,756 CBBD final games, all with both scores, and positive provider possessions for 100,719 of 105,512 expected team-game slots (95.46%). The report recorded `no_independent_schedule`. [Verification command and report](../README.md#cbbd-coverage-diagnostic)

## Independent reference for D-01

1. Obtain independent NCAA membership and completed-game snapshots with documented use rights. Verify Division I membership by program and season and confirm non-Division I opponent classifications. Reconcile reclassifications, independents, countability, and unresolved IDs before evaluating mixed-division training. [Membership requirements](GAME_ELIGIBILITY.md#remaining-membership-and-contest-verification)
2. Validate the independent schedule's denominator by season, build the private reference with `scripts/build_cbb_reference.py`, and rerun the checker with `--reference` and `--offline` for ending years 2017–2025. Distinguish unmapped reference games from mapped games absent from CBBD and review score discrepancies separately. Agree on required fields and coverage thresholds before closing D-01. [Independent coverage checks](DATA_SOURCES.md#remaining-d-01-validation) · [Builder command and CSV formats](DATA_SOURCES.md#build-a-private-reference-file)
