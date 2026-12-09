# BBallBayes development handoff

## Historical normalization implementation

On local branch `feat/data-normalization`, `scripts/normalize_cbbd.py` creates private, versioned game and team-game JSONL files, an issue log, and a manifest from the read-only CBBD cache. It keeps provider-reported possessions alongside the shared 0.44 estimate, verifies game duration before computing per-40 rates, and supports verified and reconstructed cutoff runs. Development runs are restricted to ending years 2017–2025. [Run and verification commands](../README.md#historical-data-normalization) · [Bundle schema and quality rules](DATA_PROCESSING.md#normalized-bundles)

All 48 tests passed with `python3 -m unittest discover -s tests -v`. The development snapshot reused the same bundle on rerun. It contains 54,369 games, 108,666 matched team-game rows, 52,684 shared possession estimates, and 52,685 verified durations. The default private output is under `~/.local/share/bballbayes/normalized`. The development cache lacks contemporaneous capture evidence at the tested historical cutoff and actual completion timestamps, so retrospective eligibility uses the approved proxy. No membership or contest crosswalk was available. All matchup classifications remain unknown and forecast and training scope remain withheld.

On 2026-12-09 UTC, S01 re-ran all 48 tests and two development-only normalizations. Both replays resolved to bundle `99366f61fb5b4cc44efc6c3e50678712fa3e013ae63a4d338c8bbe6c2bff5891`. An independent check reconciled all nine seasons to the uncapped cache keys, checked provenance against 156 development captures, recalculated every shared estimate, and checked the duration gates and output hashes. The raw cache was read-only and its file metadata matched before and after. No provider calls or holdout reads occurred.

| Ending year | Games | Team-games | Shared estimates | Verified durations |
| --- | ---: | ---: | ---: | ---: |
| 2017 | 5,982 | 11,896 | 5,920 | 5,930 |
| 2018 | 5,987 | 11,974 | 5,961 | 5,937 |
| 2019 | 6,066 | 12,132 | 6,040 | 6,047 |
| 2020 | 5,856 | 11,712 | 5,767 | 5,766 |
| 2021 | 5,282 | 10,564 | 4,285 | 4,285 |
| 2022 | 6,387 | 12,774 | 5,966 | 5,966 |
| 2023 | 6,261 | 12,520 | 6,220 | 6,221 |
| 2024 | 6,249 | 12,498 | 6,241 | 6,242 |
| 2025 | 6,299 | 12,596 | 6,284 | 6,291 |

## D-02 game eligibility policy

The owner approved verified Division I vs. Division I publication, forecast timing, the retrospective completion proxy, the 500-attempt monthly project ceiling, and the schedule and correction policies. Verify season-specific membership and countability before comparing Division I-only training with a variant using countable mixed-division games and separate opponent-strength adjustments. The prior read-only audit replayed 165 development captures with zero API calls. The comparison and the 2025–26 holdout evaluation remain pending. [Policy and cached evidence](GAME_ELIGIBILITY.md)

## Historical data normalization policy

The methodology specifies the averaged 0.44 estimator and separate provider values, quality and membership rules, and version-specific cutoff eligibility. The normalization implementation covers the approved development seasons. Independent validation and 2025–26 evaluation remain pending. [Normalization methodology](DATA_PROCESSING.md)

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
