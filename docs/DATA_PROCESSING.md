# Historical data normalization and quality control

This methodology covers historical men's college basketball schedules and team box scores. The normalization rules are proposed for review. The provisional possession standard is the average of both teams' box-score estimates at a free-throw coefficient of **0.44**. It had the lowest validation error in the offline CBBD study, which measured agreement with provider-reported possessions. [Possession study](POSSESSION_ESTIMATION.md)

## Raw records and provenance

Keep original responses, record observations, and later captures in private, append-only storage. Normalize into a separate, versioned dataset with one game record and up to two matched team-game records per game. Join the schedule and boxes using provider, season, game ID, and team ID. Require each matched box to identify the other scheduled participant as its opponent. Retain unmatched boxes for review.

Record the source endpoint and request parameters, capture ID, row index, payload and record hashes, ingestion time, and normalization policy version. Record lineage to both input boxes for the shared possession estimate. Distinguish event time, verified source availability or evidence of availability by a known time, and reconstructed eligibility time. Keep corrections as separate versions. Resolve revisions using the applicable cutoff and source evidence. Keep identical duplicates traceable to every capture and flag unresolved conflicts for review. [Private cache and source rules](DATA_SOURCES.md)

## Possessions and overtime

For each team, calculate `P_team = FGA − ORB + TO + 0.44 × FTA` from its own field-goal attempts, offensive rebounds, total turnovers, and free-throw attempts. Use CBBD's own `teamStats` fields `fieldGoals.attempted`, `rebounds.offensive`, `turnovers.total`, and `freeThrows.attempted`. For a completed game with valid inputs and positive estimates for both sides, use `P_game = (P_home + P_away) / 2` as the possession estimate for both teams. Keep full precision in storage and downstream calculations.

Keep each team's provider-reported `teamStats.possessions` in a separate field, with its own provenance and quality status. A missing or suspect provider value does not block a shared estimate based on valid boxes. For finite positive reported values, record `P_game − P_reported` when the shared estimate is available. When only one team's calculation is possible, it may be recorded as a diagnostic. The shared estimate stays unavailable.

Use full-game totals for completed overtime games and record overtime status and game duration when verified. Derive per-40 rates only when full-game duration is verified, using `observed total × 40 / game minutes`. If duration is missing or inconsistent, flag it and leave duration-dependent rates unavailable. A valid full-game possession estimate remains usable.

## Quality and eligibility rules

| Condition | Handling |
| --- | --- |
| Missing input or box | Keep missing fields null and record the affected fields or absent team box. A reported zero is valid when it passes the field checks. Leave the shared estimate null when any of its eight required inputs is unavailable. |
| Invalid value or inconsistent records | Flag nonnumeric, nonfinite, negative, or fractional box-score counts and contradictions such as made shots exceeding attempts. Withhold affected derived values and preserve the raw values. Flag nonpositive estimates and withhold the shared estimate if either side is affected. |
| Unusual but plausible value | Keep it with a review flag. Flag large team-to-team or estimate-to-reference differences using documented, versioned checks. For example, an absolute difference of at least 10 possessions against the reported value can trigger review. A discrepancy alone does not establish which value is wrong. Keep invalid provider values traceable and out of numeric comparisons. |
| Incomplete game or unresolved matchup | Keep scheduled, postponed, canceled, suspended, and otherwise nonfinal records with their statuses. Withhold final-game statistics and training labels while final status, participants, or final scores are unresolved. Reassess a later final version under its own cutoff eligibility. |
| Unverified Division I membership | Classify each team by season using a reviewed NCAA men's basketball membership crosswalk as verified Division I, verified non-Division I, or unknown. Keep unknown and conflicting matches visible and exclude them from samples that require verified Division I membership. Identify verified mixed-division games separately. Their model eligibility remains subject to D-02. |

Never fill a missing statistic with zero, a substitute, or a fabricated value. Keep quality flags and eligibility reasons at the affected field, team, or game level. Report input counts, eligible counts, missingness, conflicts, and exclusions by season and applicable matchup category. Retain affected records for audit even when excluded from a specific analysis. [Membership reference](DATA_SOURCES.md#independent-ncaa-mens-basketball-reference) · [D-02](PRD.md#open-decisions)

## Chronological eligibility and holdout

Only completed prior games may supply postgame features at a pregame cutoff. In strictly verified evaluation, require evidence that every exact input version was available by the cutoff. For a derived value, all source records must qualify. Later corrections create new versions and preserve previously frozen forecasts and their input manifests.

For retrospective backtesting with unknown historical availability, use a separately labeled reconstructed eligibility time based on documented game completion or the approved D-02 completion proxy plus the 24-hour delay. Require that time to be at or before the cutoff. Repeat at 12 and 48 hours and report sample sizes and metrics for each delay. Withhold records that lack documented completion and fail the proxy eligibility rules. Exclude versions known to have become available after the cutoff. Current backfills may include historical revisions whose original availability cannot be established. [Completion and cutoff rules](GAME_ELIGIBILITY.md#pregame-cutoff-and-historical-availability)

Keep the study's chronological split of 2016–17 through 2022–23 for training and 2023–24 through 2024–25 for validation. Reserve **2025–26** for future held-out evaluation. Keep that season outside development normalization runs, quality profiling, threshold selection, and tuning. Freeze the estimator, quality rules, and evaluation protocol before opening the holdout.

## Normalized bundles

The normalizer reads `/games` and `/games/teams` captures from the private SQLite cache. It verifies payload and row hashes and uses the most recent uncapped observations to build the default snapshot. Capped observations remain traceable. A row that only appears in a capped capture or disappears from a complete replay is flagged. If distinct authoritative versions have the same receipt time, the affected record stays unresolved. Later captures can produce a new bundle while earlier bundles remain available.

| File | Contents |
| --- | --- |
| `games.jsonl` | Schedule identity, membership and countability status, outcomes, forecast deadlines, full-game and per-40 possessions, duration, and availability of outcomes and derived values |
| `team_games.jsonl` | Matched team and opponent IDs, points, possession inputs, own and shared estimates, provider-reported possessions and residuals, per-40 possessions and points, and box availability |
| `issues.jsonl` | Unmatched and unresolved source records, with reasons and source references. Field and game-level quality flags also appear in the two datasets. |
| `manifest.json` | Policy version, run options, capture metadata, per-season counts, and file hashes |

Records reference source capture IDs, zero-based row indexes, and record SHA-256 hashes. Capture metadata supplies the request, payload hash, and receipt UTC time recorded by the cache at ingestion. The shared estimate links both contributing boxes. The directory name hashes the manifest. Completed bundles are published together and identical runs verify the existing files before reusing them.

Duration verification uses period scores that reconcile to the final totals and show a tie before each overtime period. Both team boxes must agree with the expected 40 regulation minutes plus five minutes per overtime period for per-40 rates to be available. The versioned review threshold is an absolute difference of at least 10 possessions, applied to differences between the two own estimates, between valid reported values, and between the shared estimate and each valid reported value.

The cutoff modes withhold postgame values when timing evidence fails. The verified mode sees only captures received by the supplied cutoff. A reconstructed view uses the latest exact version captured by cutoff when available. If all observations are postdated, it can use the first observed version under the completion proxy and reporting delay, with subsequent observed revisions left out. Neither the capture receipt nor the proxy supplies an exact provider publication timestamp. The current cache lacks documented completion times. Some historical cutoff windows have no contemporaneous captures, which the manifest reports.

The cache-only pipeline keeps membership unknown and leaves contest countability unverified or flagged as an exhibition or scrimmage. Forecast and training scope remain withheld until verified evidence is available. [Run and verification commands](../README.md#historical-data-normalization)
