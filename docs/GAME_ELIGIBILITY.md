# Game eligibility and refresh policy

**D-02 policy.** The owner approved the MVP publication scope, forecast timing, retrospective completion proxy, refresh budget, and schedule and correction policies. Countable mixed-division games remain candidates for training evaluation. Season-specific membership verification and that evaluation are pending. The evidence below comes from the prior offline audit of 2016–17 through 2024–25. The 2025–26 holdout remains reserved. [PRD](PRD.md#open-decisions)

## Matchup and competition scope

| Matchup or competition | MVP forecast publication and scored targets | Training and ratings |
| --- | --- | --- |
| Verified Division I vs. Division I | Eligible for countable games that meet the forecast requirements below. Score only played games with valid final results. | Eligible after completion, quality checks, and chronological eligibility. Use as the baseline training cohort. |
| Verified Division I vs. verified non-Division I | Retain for schedule and coverage reporting. Withhold from publication and the scored target cohort. | Retain countable games as candidate observations. Include quality-checked, cutoff-eligible games in the development evaluation with separate opponent-strength adjustments. Production use depends on that evaluation. |
| Two verified non-Division I teams | Retain for schedule and coverage reporting. | Outside the current training comparison. |
| Unknown or conflicting membership | Withhold pending season-specific verification and record the reason. | Retain for audit and withhold pending verification. |
| Countable regular-season and postseason games | Apply the matchup rules above. | Apply the matchup rules above. This includes countable regular-season tournaments, conference tournaments, the NCAA tournament, and other verified countable postseason contests. |
| Exhibitions, scrimmages, and unverified contest types | Retain for audit and withhold from publication and scoring. | Withhold from training and ratings. |

Forecasts also require a resolved matchup, a confirmed scheduled tip time, and sufficient eligible inputs under the model's documented missing-data rules. Keep an explicit reason when a forecast is unavailable. Postgame labels and historical possession inputs require a valid final result and the applicable field and box checks. [Historical data processing](DATA_PROCESSING.md) · [Membership and contest evidence](DATA_SOURCES.md#independent-ncaa-mens-basketball-reference)

### Remaining membership and contest verification

Build and review a season-specific crosswalk between CBBD participant IDs and approved NCAA men's basketball program records. Verify each participant's sport and division for the contest season, including independents and programs that reclassify, enter, or leave Division I. Use affirmative evidence to classify a program as non-Division I. Preserve unknown status where the only evidence is absence from a provider list or an unresolved identity match.

Record the source and snapshot version, program and provider IDs, classification evidence, and review disposition. Review ambiguous countability and competition phase against approved results or schedules. Resolve or report remaining conflicts and show counts by season for verified Division I matchups, verified mixed-division matchups, verified non-Division I matchups, and unresolved cases. Count the mixed-division candidates that also pass final-result, box-score, and cutoff checks. [Reference sources and crosswalk](DATA_SOURCES.md#independent-ncaa-mens-basketball-reference)

### Observed scope impact

The audit replayed 165 development-season captures for `/teams`, `/games`, and `/games/teams` with the existing read-only cache reader and cap-splitting logic. It counted unique schedule game IDs within each season and joined participant IDs to that season's CBBD `/teams` response. A reviewed NCAA crosswalk was unavailable in the local inputs. **CBBD list presence is a coverage proxy.** The true Division I, mixed-division, and unknown counts remain undetermined.

| Season | Final games | Both participants listed | One participant listed | CBBD postseason finals |
| --- | ---: | ---: | ---: | ---: |
| 2016–17 | 5,964 | 5,520 | 444 | 126 |
| 2017–18 | 5,968 | 5,501 | 467 | 134 |
| 2018–19 | 6,049 | 5,597 | 452 | 140 |
| 2019–20 | 5,767 | 5,328 | 439 | 0 |
| 2020–21 | 4,285 | 3,944 | 341 | 89 |
| 2021–22 | 5,966 | 5,475 | 491 | 130 |
| 2022–23 | 6,222 | 5,715 | 507 | 113 |
| 2023–24 | 6,243 | 5,726 | 517 | 120 |
| 2024–25 | 6,292 | 5,764 | 528 | 123 |
| **Total** | **52,756** | **48,570** | **4,186** | **975** |

A both-listed screen would retain 92.1% of cached finals before other checks. Every final had at least one listed team. The 4,186 one-listed finals quantify a provider coverage category. The number eligible for the mixed-division training comparison requires verification. A regular-season-only rule would remove 974 of the 48,570 both-listed finals (2.0%). CBBD marked 5,479 regular-season finals as tournament games, so the tournament flag alone would misclassify them as postseason. The cached phase, game type, tournament label, and notes produced zero exhibition or scrimmage text matches. The cache cannot quantify exhibition coverage or exclusions from the countability check.

## Development evaluation of mixed-division training

Once the crosswalk is verified, compare a Division I-only baseline with a variant that admits countable mixed-division games into fitting and prior-game rating updates. Score both on the same verified Division I vs. Division I targets. Use 2016–17 through 2022–23 for training and forward-only tuning within training, then evaluate on 2023–24 and 2024–25. Keep the model specification, cutoff logic, target outcomes, and scoring rules fixed across variants apart from admitting mixed-division games and their opponent adjustments.

Estimate separate opponent strength by program and season from eligible prior evidence. A candidate approach is partial pooling for sparse opponents, with uncertainty that reflects the available evidence and prior groups supported by verified competition data. Preserve opponent-level differences. Where the available history cannot support a defensible adjustment, record the coverage gap and withhold that observation from the variant. Use only cutoff-eligible information for ratings and fit shared parameters inside the training windows. A single common strength value for all non-Division I opponents is outside the comparison.

Report verified mixed-division sample sizes, usable opponent histories, and reasons for withheld observations by season. Compare paired out-of-sample error on team scores, margin, and total using MAE and RMSE, and report calibration for probabilistic outputs if available. Report forecast coverage for each variant so a change in which games are scored is visible. Apply the agreed D-04 criteria before admitting mixed-division observations to production training. The earlier cache audit measured coverage and timing. The accuracy comparison remains pending. [Evaluation criteria decision](PRD.md#open-decisions)

## Pregame cutoff and historical availability

- **Forecast timing.** Freeze inputs **60 minutes before the confirmed scheduled tip** and publish **at least 30 minutes before that tip**. Record the schedule version and both deadlines in UTC. Before publication, check the stored schedule and status again. Withhold publication if the latest successful schedule refresh is over four hours old, the matchup or tip is unresolved, an earlier start is known, or the deadline has passed. A status check between cutoff and publication controls whether to publish, while the forecast uses the frozen inputs.
- **Strictly verified evaluation.** Require evidence that the game being used as an input was complete and that every exact input version was available by the cutoff. A timestamped capture of a valid final result can establish completion by the capture time when the exact completion time is unknown. A finalized schedule alone cannot establish the availability of its corresponding box scores. Keep each capture time and the corresponding record version in the forecast manifest.
- **Retrospective evaluation.** When historical source availability is unknown, start with documented completion. When actual completion is missing, use **the reliable recorded tip plus six elapsed hours** as the approved completion proxy. This applies only to final games with usable results and no evidence of unresolved timing, suspension, resumption, or administrative outcome. Require verified timing for exceptions. A TBD or unreliable tip, a missing result, or evidence of a later completion disqualifies the proxy. Regulation or overtime playing minutes cannot establish wall-clock completion.
- **Reporting delay.** Add **24 hours** to documented or proxy completion before admitting retrospective postgame inputs. Include a record only when the resulting eligibility time is at or before the target's 60-minute cutoff. Repeat with **12 and 48 hours**. Exclude versions known to have first become available after the cutoff. Label proxy completion and reconstructed eligibility separately. Historical backfills may include revisions whose original content and availability are unknown. These retrospective estimates remain separate from verified prospective results. [PRD backtesting protocols](PRD.md#backtesting-protocols)

### Observed timing impact

The cached schedule and box schemas had recorded starts and no actual completion timestamp. The replay captures were collected on December 8, 2026, after all nine development seasons. They provide no contemporaneous proof of availability at those historical cutoffs.

The timing audit used 48,568 both-listed final games as targets after withholding two games flagged by timing or administrative keywords in the notes. It used 48,518 games from that cohort as possession-history candidates. A history candidate required two uniquely matched, reciprocal boxes with all four nonnegative integer inputs and a positive 0.44 estimate on each side. Provider-reported possessions were irrelevant to this input check. For each target side, the audit compared its earlier recorded starts within the same season against the target tip minus one hour. Of 97,136 target sides, 93,899 had an earlier history candidate before applying the time rule. The counts below describe timing and box coverage within the provider-list proxy cohort.

| Reporting delay | Prior tip to target tip required with six-hour proxy | Retained latest prior candidate | Retained any prior candidate |
| --- | ---: | ---: | ---: |
| 12 hours | 19 hours | 93,702 | 93,894 |
| **24 hours** | **31 hours** | **88,112** | **93,782** |
| 48 hours | 55 hours | 71,975 | 93,326 |

At 24 hours, 5,787 of 93,899 previously covered target sides lose their latest candidate (6.2%). Of these, 117 lose all same-season history in this audit (0.12% of 93,899). Using four or eight hours for proxy completion with the same reporting delay changes the retained-latest count to 88,282 or 88,064, respectively. These counts do not establish actual completion, point-in-time availability, or forecast accuracy.

## Current-season refresh budget

Use a single server-side worker and date-window requests during active competition. Use UTC windows with adjacent boundaries and de-duplicate overlapping records by provider IDs and version. User traffic reads from the private store. The approved budget below assumes a 31-day month, up to five weekly audits, and one call per listed endpoint and window before splitting or retrying.

| Job | Cadence and window | Planned calls |
| --- | --- | ---: |
| Schedule and statuses (`/games`) | Every four hours, preceding 7 days and next 14 days | 186 |
| Recent results and team boxes (`/games/teams`) | Every six hours, preceding 7 days | 124 |
| Correction sweep (both game endpoints) | Weekly, days 28 through 7 before the sweep, in three 7-day windows per endpoint | 30 |
| Season team list (`/teams`) | At season setup and at most one additional monthly refresh | 2 |
| **Routine subtotal** | | **342** |
| Targeted checks, cap splits, and bounded retries | Set a reserve within each authorized job allowance | Job-specific |
| **Project ceiling** | Count attempts and outstanding reservations across jobs and verify shared availability | **400,000** |

The busiest cached 21-day schedule window had 1,352 rows. The busiest 7-day schedule and team-box windows had 532 and 1,064 rows, respectively. These are maxima over sliding UTC windows by recorded start, counting both boundaries. They were below the existing 3,000-row split trigger. Actual response behavior and correction latency need prospective measurement.

The 342-call routine plan remains the operating baseline while prospective changes are reviewed. Reserve each job's cap and use the shared-account balance whenever it is more restrictive than the project ceiling. Count failed, unmetered and split requests. At the effective limit, pause and serve stored data subject to the freshness rule. Prioritize upcoming status and recent final boxes over older audits. [Tier 6 acquisition strategy](CBBD_TIER6_ACQUISITION_STRATEGY.md#account-rights-and-request-controls) · [Quota and split policy](DATA_SOURCES.md#account-quota-and-rate-limits)

## Schedule changes and statistical corrections

- **Postponements and suspensions.** Mark the published forecast superseded for the affected occurrence and keep the record. A confirmed reschedule gets a new cutoff and forecast version if the full deadlines can be met. Use the provider's game ID when it persists. When it changes, link the occurrences only after verifying the match. Score at most one eligible forecast for the occurrence that was played. An in-progress suspension does not create a new pregame forecast for the resumed game.
- **Cancellations and unresolved fixtures.** Retain their status history and any previously issued forecast. Exclude fixtures without a played, valid final result from scoring and training. Keep cancellations out of accuracy denominators and report them in operational coverage. A disappeared fixture stays unresolved until supported by status or reconciliation evidence.
- **Corrections.** Preserve original response and forecast versions. Append changed records with capture time and provenance. Use an eligible correction in future forecasts only when it satisfies their cutoffs. If an outcome is corrected, reproduce the original evaluation and record any revised scoring against a separately versioned outcome manifest. Review older corrections with targeted requests inside the quota reserve. Record administrative forfeits and vacaturs separately from any verified on-court score. A result created by administration alone supplies no on-court training or evaluation label.

The retrospective schedule snapshot had 1,031 canceled, 16 postponed, and 566 scheduled records out of 54,369 (3.0% combined). Those snapshot states cannot measure all postponement events, forecast supersessions, or correction frequency.

## Approved policies and remaining work

The owner approved the 60-minute input cutoff, 30-minute publication deadline, and four-hour schedule freshness limit. Approval also covers the six-hour retrospective-only completion proxy and its exceptions, the 24-hour default reporting delay with 12- and 48-hour sensitivity runs, the refresh cadence and the schedule change and correction policies above. The later D-02 budget revision approves the 400,000-attempt ceiling and preserves the routine cadence. [Decision](../decisions.md#d-02--forecast-eligibility-timing-and-corrections)

Complete the membership and countability review, the mixed-division comparison, and the model's required-input policy under D-03. Freeze the selected training policy and evaluation protocol before opening the 2025–26 holdout.
