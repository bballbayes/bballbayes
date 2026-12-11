# S05R historical player-box and roster research acquisition

**Preparation checkpoint, 2026-12-10 UTC.** See the [verified historical results](#verified-historical-capture-and-offline-audit) for the completed acquisition and current gate. The owner permits expanded research and qualification acquisition for ending years 2017–2025. This checkpoint prepares the work package from published a2ef000. Execution awaits a separate authorization of the exact frozen plan, resource ceilings and rights evidence. The research scope does not admit data to a model or revise any qualification threshold. The pilot's failed minutes and historical availability gates and insufficient independent evidence retain their original dispositions. [Pilot evidence](S05R_QUALIFICATION_RESULTS.md) · [D-03 record](../decisions.md#d-03--roster-aware-research-roadmap)

## Scope and proposed limits

- **Approach.** Freeze the original schedule, team-box and directory capture IDs/hashes from the read-only development cache. The current plan covers 52,756 frozen finals and 5,925 program-season IDs, counting directory programs and identified final-game participants. These are provider-proxy coverage denominators. Official Division I membership, contest countability and completeness still require independent evidence. Preserve all frozen final sides in coverage, even when a program name is unresolved, roster data is absent or no rows reconcile. Newly returned games and conflicting revisions stay separate from the frozen denominator.
- **Requests.** Use 216 half-month player-box windows and nine season-wide roster queries, covering the complete July-to-July window for every approved year. The inspected player-box query limits output to 1,000 team-side rows. Split saturated or oversize windows at the UTC millisecond midpoint with disjoint inclusive end boundaries. Stop an unsplittable window. For an oversize or incomplete season roster, use the already pinned usable pilot roster response or query a missing program by its exact, unambiguous frozen name. Empty roster data remain coverage evidence. If every roster needed individual retrieval, the label count would exceed 5,000 before other work. Enforce the proposed cap and stop with gaps in that case. [Player-box contract](https://api.collegebasketballdata.com/api/games) · [Player-box query](https://github.com/CFBD/cbb-api/blob/main/src/app/games/service.ts) · [Team roster controller](https://github.com/CFBD/cbb-api/blob/main/src/app/teams/controller.ts)
- **Pilot reuse.** Reference all 36 immutable player-box and 36 roster captures from their original private manifest. For aggregate windows the provider has no exclusion filter for already captured pilot teams. The audit collapses identical player-box records by full-record hash. Conflicting versions remain preserved and unresolved. For rosters, compare the projected player membership records separately from conference or display metadata. For exact team fallback use the existing pilot capture first. No recruiting, portal, sentinel or protected-season request is in the job.
- **Proposed limits.** The hard job cap is **5,000 attempts across all sessions**, including unmetered /info, failed and interrupted attempts, retries and subdivisions. A fresh run starts at 225 data requests plus /info. The earlier sizing sensitivity estimates roughly 1.6–3.2 GiB uncompressed for player boxes alone. Reserve **10 GiB for the historical private workspace** including raw and audit outputs, with a 16 MiB response limit and a raw subcap 512 MiB below the proposed workspace ceiling. Check free disk before running, keep the shared project ledger in its existing separate private directory, and apply the tighter approved cap if the owner sets one. The project-wide monthly attempt limit, shared-account availability and $0 incremental job cost apply independently. [Tier 6 controls](CBBD_TIER6_ACQUISITION_STRATEGY.md#account-rights-and-request-controls)

| Ending year | Frozen final games | Program IDs |
| ---: | ---: | ---: |
| 2017 | 5,964 | 644 |
| 2018 | 5,968 | 659 |
| 2019 | 6,049 | 653 |
| 2020 | 5,767 | 664 |
| 2021 | 4,285 | 502 |
| 2022 | 5,966 | 680 |
| 2023 | 6,222 | 706 |
| 2024 | 6,243 | 717 |
| 2025 | 6,292 | 700 |

## Execution and resume

The preparation command is offline. The runner requires a same-day private owner approval file tied to the exact plan digest before authenticating. It verifies pinned file versions, then checks the shared account under the same private lock and project ledger used by the pilot. Reserve each attempt before transport. Retain immutable accepted bodies and the recorded hashes, exact queries, timestamps, status, byte counts and outcome separately from the frozen reference cache. Send serially with at least one second of spacing between successive data attempts and a longer wait before the single bounded retry. Fresh UTC-day approval and shared-budget evidence are required on a resume after date rollover. The job can resume from validated accepted captures and counts prior attempts across sessions. It does not retry authentication, schema, season, quota or TLS errors. [Provider terms](https://collegebasketballdata.com/terms) · [Account usage](https://api.collegebasketballdata.com/usage-and-access)

A transport or process failure may leave a charged attempt and private partial body. An interrupted reservation requires explicit custodian review. The mark-interrupted operation records the decision by request ID, leaves evidence in place, and sends no requests. Accepted responses are never overwritten. On a data-scope error, stop and leave the body private for custodian review without examining excluded rows. The execution command in the README is for the later authorized session. [Owner commands](../README.md#s05r-historical-research-acquisition)

## Qualification and identity

The offline audit reproduces the original gate definitions for coverage, field validation, exactly five starters, points, foul counts, minutes and same-season roster linkage. It keeps season/program and game-side denominators, outside-frozen-final counts, conflicting revisions, field states, and signed scoring/minute/foul discrepancies. It reuses the audit's period checks and the independently dated four-quarter 2018 NIT rules. For that tournament three 40-minute and one 45-minute pilot sides had exposed durations ten minutes too long. Use the separately verified period structure in this research audit. Never repair raw payloads or apply this change to frozen benchmarks or archived forecasts. [Measured pilot exceptions](S05R_QUALIFICATION_RESULTS.md) · [NCAA rules memorandum](https://ncaaorg.s3.amazonaws.com/championships/sports/basketball/rules/men/Jan2019PRMBB_DirectionoftheGameMemo.pdf#page=2)

The expanded identity scan checks athlete IDs against source IDs across programs and seasons and flags name collisions as review candidates. It reports adjacent-season same-program, cross-program, ambiguous and unresolved paths and the minutes they represent. It does not merge names, resolve cross-program membership conflicts from repeated identifiers alone, or infer when a transfer occurred. Inspect independent dated rosters, transaction records and official player/box identifiers before accepting a cross-program match. Report the independently reviewed minutes and case counts against the original floors. Record an evidence gap for independently established matches, participant recall and exact roster availability where no approved source is supplied. [Original qualification gates](S05R_ACQUISITION_PILOT.md#qualification-and-reconciliation)

### Minutes precision

The public service selects the stored player-minute value, excludes source rows with no minutes and serializes minutes without a documented rounding step. The 12,159 pilot rows carried integers. Of the 1,194 frozen sides, 1,187 matched the resolved team clock exactly and 1,193 were within ±2 minutes. Agreement at team level provides no independent athlete-level seconds and cannot distinguish balanced rounding, upstream truncation and compensating source differences. A positive discrepancy is inconsistent with universal downward truncation only if participation and durations are complete and every player's underlying seconds sum exactly. Those premises were not independently established. [Provider serialization](https://github.com/CFBD/cbb-api/blob/main/src/app/games/service.ts) · [Pilot minutes audit](S05R_QUALIFICATION_RESULTS.md)

Seek a dated provider field contract stating unit, upstream source transforms, rounding or truncation policy, overtime semantics, treatment of sub-minute appearances, and changes by era. Separately seek rights-cleared exact seconds from official athlete boxes or reconstruct exact stints from verified substitution/clock sequences. Preselect comparisons spanning low-minute appearances, regulation, overtime and the 2018 format exception before comparing residual direction and error distributions. Use the existing gate's exact or nearest-unit criterion only when the convention is established. Keep other observations in the unqualified denominator. The ±2 diagnostic remains separate. This checkpoint made no additional inquiries or data requests to CBBD.

### Appearance-based roster proxies

For a historical matchup, use only the same team's positive-minute observations from eligible earlier games. Keep current-season and immediately preceding-season observations in separate buckets. The current-season list is past observed participants, while the preceding-season list measures earlier program experience. Neither establishes current membership or availability. Exclude the target game, any record known late, protected seasons, conflicting captures and unresolved or duplicate player keys. Detect athlete/source-key conflicts using only appearances eligible for the specific cutoff. A later conflict must not rewrite an earlier candidate set. Use documented completion when independently available, or the approved reliable tip-plus-six-hour proxy, then apply the 24-hour delay and separate 12/48-hour sensitivities. Captured historical versions without contemporaneous evidence remain retrospective. An exact version known by cutoff and independently verified game completion can establish an eligible prior appearance, which still cannot by itself establish a contemporaneous roster edition or player status. [D-02 timing](GAME_ELIGIBILITY.md#pregame-cutoff-and-historical-availability)

An offline replay of the 54 existing focal pilot slots illustrates the early-season evidence gap. Counts below sum distinct candidate identities within each team's slot at a 24-hour delay. No strict qualifying roster or contemporaneous player availability is inferred.

| Focal year | Same-season candidates at first final, first conference final, last final | Separate prior-season candidates at first final | Strict contemporaneous roster evidence |
| ---: | --- | ---: | ---: |
| 2018 | 0, 81, 83 | 81 | 0/18 slots |
| 2022 | 0, 82, 84 | 83 | 0/18 slots |
| 2025 | 0, 77, 79 | 75 | 0/18 slots |

The 12-hour sensitivity matched the 24-hour candidate counts in this replay. At 48 hours the 2018 first-conference count decreased from 81 to 80, and the 2025 last-final count from 79 to 78. All first-final current-season lists were empty. This supports evaluating an explicitly separate prior-experience signal. It supplies no result about predictive value, historical roster completeness or new arrivals. No models were fitted.

**Original execution gate.** Review the frozen work package and explicitly authorize the dated execution approval with final limits before running it. Subsequent modeling, publication of raw data, independent evidence use, sentinel repeats and any change to evaluation inputs or D-04 remain outside this work package.

## Verified historical capture and offline audit

**2026-12-11 UTC.** The historical job completed its frozen 2017–2025 acquisition. Verification used the existing ledger, plan and pinned read-only CBBD cache. The original v1 output replayed byte for byte from the acquisition checkpoint. The corrected v2 report and independent calculations are retained privately alongside the original.

### Request and storage reconciliation

The ledger contains **375 attempts** from this job. One unmetered account check verified Tier 6. The 374 metered data attempts comprise 290 accepted player-box leaf windows, 74 capped player-box parents, nine accepted season-wide roster responses, and one transient transport attempt retried successfully. The retry reached the cap and led to subdivision. The 216 original player-box windows expanded by two children for each of the 74 capped parents. All 373 distinct data queries reconcile to the resulting tree and nine roster requests, with zero unfinished queries. The account check retained validated metadata in the ledger. Each capped parent returned 1,000 team-side rows and is preserved as acquisition evidence. Its child windows supply the audit rows. Each season-wide roster response returned every frozen program ID, so the runner issued zero team-specific fallbacks.

The verification checked 373 retained response SHA-256 values and sizes, the exact plan binding and dated execution approval, 165 read-only cache pins (141 selected reference captures), and all 72 pilot reuse bodies against the pilot manifest and request ledger. The original report, plan, cache database and ledger matched their pre-verification SHA-256 values. No provider requests occurred during verification.

The raw response bodies occupy **1,325,541,794 logical bytes** and **1,326,571,520 allocated bytes**. The original historical workspace used **1,329,971,200 bytes** under the runner's storage accounting, or **12.39%** of its 10 GiB cap. This includes the original audit and the raw directory allocation. The separate shared ledger directory and the reference cache sit outside that cap. The largest retained response was **8,122,766 bytes** of the 16 MiB response limit. The job used **7.5%** of the approved 5,000 attempts.

### Frozen denominators and reconciliation

The independent calculation rebuilt **52,756 finals**, **105,512 team-sides** and **5,925 program-seasons**. These are provider-proxy denominators. Official Division I membership, contest countability and completeness require independent evidence.

| Ending year | Nonempty boxes / sides | Player points agree with final and team box, each | Player foul sums agree with team total | Nonempty rosters / program-seasons |
| ---: | ---: | ---: | ---: | ---: |
| 2017 | 11,833 / 11,928 | 11,807 / 11,928 | 11,645 / 11,928 | 643 / 644 |
| 2018 | 11,924 / 11,936 | 11,914 / 11,936 | 11,725 / 11,936 | 658 / 659 |
| 2019 | 12,079 / 12,098 | 12,073 / 12,098 | 11,892 / 12,098 | 652 / 653 |
| 2020 | 11,534 / 11,534 | 11,515 / 11,534 | 11,359 / 11,534 | 664 / 664 |
| 2021 | 8,570 / 8,570 | 8,559 / 8,570 | 8,483 / 8,570 | 502 / 502 |
| 2022 | 11,932 / 11,932 | 11,926 / 11,932 | 11,773 / 11,932 | 680 / 680 |
| 2023 | 12,442 / 12,444 | 12,431 / 12,444 | 12,279 / 12,444 | 706 / 706 |
| 2024 | 12,486 / 12,486 | 12,478 / 12,486 | 12,266 / 12,486 | 717 / 717 |
| 2025 | 12,571 / 12,584 | 12,550 / 12,584 | 12,249 / 12,584 | 700 / 700 |
| **Total** | **105,371 / 105,512** | **105,253 / 105,512** | **103,671 / 105,512** | **5,922 / 5,925** |

The 141 uncovered sides were 71 empty boxes and 70 missing boxes. Another 3,224 distinct box keys were outside the frozen finals. There were zero conflicting player-box revisions and zero duplicate player rows by athlete ID within boxes. Exactly five starters were recorded on 104,995 of 105,371 covered sides. The player scoring line matched 1,063,959 of 1,063,982 rows. Across the frozen finals, player points had 118 mismatches and 141 sides without a comparison against each of the two references. Box coverage, five-starter and points gates passed in every season.

The v1 report used the same threshold key for player foul validity and team-side foul reconciliation. The player-row result overwrote the team-side result, while the underlying team metric and signed differences stayed intact. V2 retains the 99% player gate under `player_field:fouls` and the 95% team gate under `fouls`. All **1,063,982** player foul values met the field rule. The team sums agreed exactly on **103,671 sides (98.26%)** of the frozen denominator, with 1,682 disagreements and 159 sides without a comparison. Player totals were below the team total on 1,642 sides and above on 40. The largest concentration was a one-foul deficit (1,511 sides). No team, bench or classification adjustment was supported by independent evidence. Exact agreement passed the 95% floor in each season.

Two related integrity fixes make v2 verify stored capped response bodies at audit time and withhold unique-record comparisons when distinct full-record versions project to identical audit fields. Synthetic tests cover both cases. Neither changed historical counts. The frozen plan, thresholds, raw payloads and v1 evidence were preserved.

### Empty rosters and minutes

The three unpopulated rosters were returned as empty player lists for one program in ending years 2017, 2018 and 2019. Its inclusion came from five, six and six frozen final sides, respectively. It was absent from the corresponding frozen directories, and all 17 sides lacked a nonempty player box. There was no populated roster for that program elsewhere in the approved years or among the pilot captures. These are unresolved coverage gaps. The 100% nonempty-roster gate failed in all three seasons. Among the available retrospective roster records, 108,016 of 108,016 passed ID and season-bound checks, and 80,497 of 80,733 observed athlete-program-season keys linked. The same-season join floor passed in every season. There were 27,519 roster member keys without an observed appearance for that program-season.

There were **103,918** exact minute sums and **105,166** within ±2 of the resolved team minutes, both out of 105,512 frozen sides. There were 151 sides without a comparable sum and 195 outside ±2. Among 1,443 nonzero signed residuals, 891 were negative and 552 positive. The range was −200 to +200 minutes. In the largest negative cases, the player boxes contained all-zero minute rows even though their points agreed with the final. In the largest positive cases, player-box athlete keys matched both programs' rosters and scoring was inflated. These cases show source discrepancies beyond minute precision. Use the audited period structure, including the 2018 NIT's four regulation quarters, for the diagnostic clock. The recorded fields are integers and the rounding or truncation convention remains unknown. **Zero of 105,512 sides** met the qualified minutes rule.

Of the 151 missing minute comparisons, 141 lacked a nonempty player box and 10 lacked a resolved clock. Errors exceeded ±2 on 190 regulation sides and five overtime sides. The independently documented period rule reconciled all 62 comparable 2018 NIT sides exactly. Aggregate agreement cannot establish player-level clock precision.

### Identity and historical availability

The two provider ID namespaces agreed one-to-one wherever both populated identifiers were observed. Normalized names flagged 7,915 distinct key pairs for quarantine review. Eight adjacent-season comparisons reproduced these counts and prior-season recorded minutes. A person can contribute to more than one transition.

| Provider-key candidate class | Identity-season transitions | Recorded prior-season minutes |
| --- | ---: | ---: |
| Same program | 23,683 | 8,171,295 |
| Cross program | 4,747 | 2,191,187 |
| Name collision or multiple programs | 8,834 | 2,172,552 |
| No focal-season appearance | 33,488 | 6,173,701 |
| **Total** | **70,752** | **18,708,735** |

Zero prior minutes were assigned to unresolved box identifiers in the transition denominators. Zero of 18,708,735 received independent identity review. No cases satisfied the independent review requirements for continuity, cross-program matches or collision/nonmatch. Provider-key recurrence and high same-season join rates leave transfer timing, match correctness and exact historical membership unresolved. Zero independent official box comparisons were available for participant recall.

The corrected audit reproduced all prior-appearance proxy outputs from v1. At 24 hours, all 5,916 first-final slots had empty current-season lists. The separate previous-season lists contributed 56,487 identity-slot observations. Exact as-of roster editions qualified in zero of 15,029 audit slots across first, first conference and last finals. The 12- and 48-hour sensitivity outputs are retained privately. Prior appearances remain retrospective research evidence.

### Acceptance and owner review gate

Replay v1 at the acquisition checkpoint and run v2 with a separate private output name. Verify the independently reconstructed counts and report delta against both versions. The private verifier uses Python's standard library and pinned SQLite payloads directly. In this run it completed in 63.25 seconds with approximately 4.18 GiB peak RSS. The [offline commands](../README.md#s05r-historical-research-acquisition), frozen validation pin, local references, Git object integrity and reviewed publication diff passed. No provider request, protected holdout access, fitting or model admission occurred during verification.

**Next action.** Owner reviews the result and decides whether to authorize gathering rights-cleared independent participation, identity and dated roster evidence or resolving the minutes convention in a separate session.
