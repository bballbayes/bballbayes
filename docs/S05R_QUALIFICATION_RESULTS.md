# S05R.02 initial data qualification

**Recommendation for owner review. Defer comprehensive player-box and roster acquisition.** The six-program provider-proxy panel passed every season-level gate for basic coverage, player-row fields, starter counts, scoring, exact foul totals and retrospective roster joins. Qualified minutes reconciliation and historical as-of roster coverage failed. Participation recall, independently reviewed cross-season identity and optional recruiting/portal linkage have insufficient evidence. Address those limits on the frozen panel before authorizing a comprehensive job. The results apply to this purposive panel. [Approved protocol](S05R_ACQUISITION_PILOT.md)

## Acquisition integrity and evidence boundary

The owner ran the acquisition from published commit **01edb5c**. The audit matched the private request ledger, acquisition manifest, raw response hashes and verified Tier 6 account check. There were **95 attempts** including one unmetered status check and 94 accepted data responses, with no failures or retries recorded. Those data responses were 36 player boxes, 36 rosters, 18 recruiting and four portal requests. All four empty responses were recruiting queries. Accepted decoded bodies total **10,153,485 bytes**. The acquisition workspace peaked at **10,584,064 bytes** before the final manifest. Incremental spending was **$0**. The audit verified the preserved CBBD rights and budget records. It used 95 selected reference captures out of 112 pinned versions, all from authorized development seasons. No raw data, identifiers, quota evidence or private manifests were added to Git. The three sentinel repeats remain pending. [Collection rules](S05R_ACQUISITION_PILOT.md#exact-requests-and-stop-rules) · [Provider terms](https://collegebasketballdata.com/terms)

No rights-cleared official participant box, dated roster edition, availability record or identity corroboration was available for admission. Published vendor and NCAA terms reviewed for this audit did not establish permission to retain those source copies for project use. Public rules documentation was sufficient to interpret the 2018 NIT game format. It supplies neither participant comparisons nor roster evidence. [SIDEARM terms](https://sidearmsports.com/sports/2022/12/7/terms-of-service) · [NCAA terms](https://www.ncaa.org/terms-of-service/) · [NCAA rules memorandum](https://ncaaorg.s3.amazonaws.com/championships/sports/basketball/rules/men/Jan2019PRMBB_DirectionoftheGameMemo.pdf#page=2)

## Player boxes and retrospective rosters

Every fraction gives the passed numerator over the approved denominator. Except for the minutes column, **all season-level gates in the table passed**. Basic player-field percentages measure the returned rows, conditional on the service including a row. It excludes players without recorded minutes at source. [Player-box service](https://github.com/CFBD/cbb-api/blob/main/src/app/games/service.ts)

| Ending year | Nonempty final boxes ≥98% | Exactly five starters ≥98% of covered | Final points ≥98% | Team-box points ≥95% | Qualified minutes ≥95% | Exact fouls ≥95% | Valid roster ID and bounds ≥99% | Same-season roster join ≥98% |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2017 | 210/211 | 210/210 | 210/211 | 210/211 | **0/211** | 206/211 | 95/95 | 81/81 |
| 2018 | 208/208 | 207/208 | 208/208 | 208/208 | **0/208** | 206/208 | 93/93 | 83/83 |
| 2021 | 139/139 | 139/139 | 139/139 | 139/139 | **0/139** | 139/139 | 91/91 | 83/83 |
| 2022 | 211/211 | 211/211 | 211/211 | 211/211 | **0/211** | 206/211 | 97/97 | 84/84 |
| 2024 | 214/214 | 213/214 | 214/214 | 214/214 | **0/214** | 212/214 | 91/91 | 75/75 |
| 2025 | 211/211 | 211/211 | 211/211 | 211/211 | **0/211** | 205/211 | 92/92 | 79/79 |

Each of the six player-row field gates passed at **100%** in each season. The approved floors are 99.5% for nonconflicting positive athlete ID, 98% for nonempty athlete source ID, and 99% each for finite nonnegative minutes, Boolean starter, nonnegative integer points and nonnegative integer fouls. All six numerators equaled their respective row denominators of **2,128, 2,120, 1,468, 2,215, 2,088 and 2,140**. No duplicate player-ID rows within a team-game, duplicate team-game boxes or conflicting player-box revisions were found. One pinned final had an empty player list. Another 56 returned team-game rows were present in the schedule without a pinned final for that side and were excluded from final-game gates. No returned team-game key was absent from the schedule. The private report preserves absent, null, zero, invalid, out-of-scope, conflicting and uncomparable states. No explicit suppression marker was observed.

All **36/36** retrospected rosters were nonempty and satisfied that gate. All **485/485** observed player–team–season identities linked unambiguously using athlete ID and source ID. There were **74** roster members without an observed appearance for their rostered team and season. **Participation recall is insufficient evidence.** There were **0/36** approved first-final comparisons. The 98% independent participant recall gate has an empty denominator.

| Era pair | Nonempty final boxes and both points checks | Five starters | Qualified minutes | Exact fouls | Valid roster rows | Same-season joins |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2017–2018 | 418/419 | 417/418 | 0/419 | 412/419 | 188/188 | 164/164 |
| 2021–2022 | 350/350 | 350/350 | 0/350 | 345/350 | 188/188 | 167/167 |
| 2024–2025 | 425/425 | 424/425 | 0/425 | 417/425 | 183/183 | 154/154 |

- **Points.** The pinned schedule and team box agreed on all **1,194/1,194** finals. All comparable player-to-final and player-to-team-box signed differences were zero. The empty player list supplied the sole missing comparison. The scoring-line check agreed on **12,157/12,159** player rows. Both exceptions were in 2018, with computed-minus-reported differences of −2 and +2 points. This check has no separate numerical floor.
- **Minutes.** All 12,159 player rows reported integers, and source code exposes stored values without documenting whether whole minutes were rounded or truncated. The **95% qualified reconciliation gate failed in every season**. Raw player-minute sums matched a separately resolved team clock exactly for **1,187/1,194** sides and fell within ±2 minutes for **1,193/1,194**. Among comparable sides, six signed errors were within −2 to +1 minutes. One side had no player total. In ending-year order, exact diagnostic counts were 210/211, 208/208, 137/139, 208/211, 214/214 and 210/211. The ±2 counts matched box coverage in every season. The documented four-quarter rule explains four exposed game-duration errors in 2018 NIT boxes. The pinned periods give three 40-minute games and one 45-minute game. Both box endpoints reported durations ten minutes too long in all four. No verified overtime was reported as a 40-minute default. [NCAA rules memorandum](https://ncaaorg.s3.amazonaws.com/championships/sports/basketball/rules/men/Jan2019PRMBB_DirectionoftheGameMemo.pdf#page=2)
- **Fouls.** Raw comparable totals matched for **1,174/1,194** sides. All 19 mismatches were player sum minus team total of −1. One comparison was missing. No independently documented team/bench adjustment was available, so adjusted agreement has the same numerator and denominator. This passed the 95% season-level gate in every year. The source exposes stored team and player foul counts and separately identifies team technical and flagrant categories. [Provider field serialization](https://github.com/CFBD/cbb-api/blob/main/src/app/games/service.ts)
- **Program and phase flags.** In 2017 Saint Mary's missed the coverage and final-points floors at **33/34**. Gonzaga had **36/37** five-starter sides in 2018 and Vermont **34/35** in 2024, both below 98%. Exact fouls fell below 95% for Gonzaga **37/39** and VCU **33/35** in 2017, Duke **37/39** in 2022, and VCU **33/35** and Vermont **31/33** in 2025. The sole empty box was a regular-season regulation game. Foul mismatches occurred in regulation on 17 regular-season sides and two postseason sides. The private output keeps each of the 36 program-seasons and phase, venue, opponent-listing and overtime strata. CBBD listing is a provider proxy and does not establish Division I membership or countability.

## Cross-season identity and source attribution

The transition table shows **provider-key candidates only**, corroborated internally by athlete/source IDs. Absence from the focal panel is unresolved for departure, transfer and eligibility. No identity was merged on a name, recruit record ID or portal record ID. No conflicting athlete/source-ID keys or same-name collisions were detected by the panel screening rule. Independent collision completeness and false-merge accuracy cannot be measured from this provider-only material. The 100% known-collision review or quarantine claim has **0/0** detected cases, and zero confirmed false merges carries no accuracy claim with zero independent reviews.

| Transition | Prior / focal distinct observed athletes | Same-team candidates | Cross-team candidates | No focal panel appearance | Recorded prior minutes by same / cross / absent candidate | Independently reviewed minutes ≥95% |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| 2017–2018 | 81 / 83 | 42 | 0 | 39 | 20,935 / 0 / 21,165 | **0/42,100 failed** |
| 2021–2022 | 83 / 84 | 49 | 1 | 33 | 16,583 / 95 / 11,270 | **0/27,948 failed** |
| 2024–2025 | 75 / 79 | 41 | 0 | 34 | 26,037 / 0 / 16,938 | **0/42,975 failed** |

The independent case minimums of **20 continuity, 10 cross-team and 10 collision/nonmatch reviews** were unavailable. Independent counts were **0, 0, 0**. Only one within-panel cross-team candidate was observed, in the early portal pair. No pair supplied two independently evidenced cross-team cases. Correct resolution against the **95%** gate is **insufficient evidence** with zero independently evidenced matching cases. The recorded minute amounts are observational lower bounds within the panel. The uncovered 2017 final is also missing prior minutes.

Recruiting source records met the **99% ID and matching class** floor in all three queried classes. All returned recruits also had a candidate athlete ID, committed team, ranking and rating. The commitment date was absent across the endpoint. A candidate link in the table is a same-program focal appearance using a candidate athlete key. Independent linkage remains insufficient for the **95% correct linkage and zero false merges** requirement with no independent comparison. Empty responses and missing focal candidates are retained.

| Recruiting class | Valid record ID and class | Empty program queries | Same-program focal candidates | No same-program focal candidate | Event date |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 2017 | 18/18 | 1/6 | 16 | 2 | 0/18 |
| 2021 | 14/14 | 1/6 | 13 | 1 | 0/14 |
| 2024 | 14/14 | 2/6 | 10 | 4 | 0/14 |

Portal source records met the **99% valid record ID and matching year** floor in every queried year among program-linked records. Source IDs, origins and nonempty eligibility labels were present on every in-scope row. Eligibility labels and reported programs do not show playing-season availability. The other 4,046 response records were outside the panel scope. No transfer records were independently linked to panel athletes, so optional linkage accuracy is **insufficient evidence** and the 123 in-scope records remain audit-only. The one early-era observed panel change had no same-direction candidate across the two queried years. The recent pair had zero observed within-panel changes, so there is no coverage rate. The pre-portal pair is unavailable. Event dates, cycle alignment, enrollment, eligibility dates and first appearances cannot be inferred from the portal-year label. [Provider recruiting and portal schema](https://github.com/CFBD/cbb-api/blob/main/src/app/recruiting/types.ts)

| Portal year | In-scope / full response | Valid record ID and year | Both in panel / inbound / outbound | Known destination | Years remaining | Event date |
| ---: | ---: | ---: | --- | ---: | ---: | ---: |
| 2021 | 26/619 | 26/26 | 1 / 10 / 15 | 23/26 | 1/26 | 0/26 |
| 2022 | 22/728 | 22/22 | 0 / 14 / 8 | 22/22 | 2/22 | 0/22 |
| 2024 | 34/1,211 | 34/34 | 0 / 17 / 17 | 30/34 | 3/34 | 0/34 |
| 2025 | 41/1,611 | 41/41 | 0 / 22 / 19 | 35/41 | 8/41 | 0/41 |

## Historical as-of availability

The **90% cutoff-slot gate failed** with **0/18** eligible slots in each focal season at the required **90% of eligible prior minutes**. All 54 slots selected distinct games and had a usable cached cutoff proxy. Original tip versions, exact dated roster editions and player status by cutoff were unverified. Availability evidence was **absent in all 54 slots**. No player was inferred to be unavailable. The **100% timing gate** for admitted roster/status versions is **insufficient evidence** with **0/0** versions used. Exact version receipt during backfill establishes availability by receipt only. Actual historical release or revision lags could not be measured.

The table sums opportunities over the 18 slots per focal season. Prior-game minutes therefore recur at multiple cutoffs. Pinned-clock totals include the eligible game with missing player minutes. The reconstructed player-box audit uses the eligible tip-plus-six-hour proxy and applies 12-, 24- and 48-hour reporting delays separately, excluding the target and later games. It qualifies neither roster presence nor the availability of any exact revised box.

| Focal season | Qualified slots / distinct targets | Prior pinned clock minutes / recorded minutes at 24h | Strict prior minutes evidenced | Earlier focal games at 12h / 24h / 48h |
| ---: | ---: | ---: | ---: | --- |
| 2018 | 0/18 | 126,900 / 126,300 | 0 | 273 / 272 / 269 |
| 2022 | 0/18 | 83,850 / 83,844 | 0 | 280 / 280 / 278 |
| 2025 | 0/18 | 128,925 / 128,925 | 0 | 280 / 280 / 276 |

## Owner decision

Defer comprehensive acquisition for participation, longitudinal player identity, roster availability or playing-time applications. Seek rights-cleared participant lists, dated roster/status versions, independent player identity evidence, and the provider's minute-precision semantics. Retest the flagged program and period cases against the same population and gates. The measurable same-season roster and scoring results support continued private audit of the current pilot. They do not establish temporal or independent qualification for modeling. D-04, the frozen model controls and the protected 2025–26 partition remain in force. [Reproduction commands](../README.md#s05r02-offline-qualification) · [Protected evaluation](../decisions.md#data-02--protected-evaluation-partition)
