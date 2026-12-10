# S05R.02 acquisition preflight

**Verified 2026-12-10 UTC.** The owner authorized the bounded pilot from published `7a95258`. Preflight froze the revised development panel and stopped at the provider entitlement and headroom gate. Acquisition and qualification remain pending. [Approved protocol](S05R_ACQUISITION_PILOT.md)

## Frozen population

Texas A&M increased the largest team-season from 39 to 40 games. The revised panel covers 1,194 cached final team-games across 36 team-seasons. The exact school-name matches, query parameters, capture hashes, team-game keys and cutoff slots are in the private manifest. It pins 112 cached responses, with 95 used as references and 17 superseded by split windows at the result cap. A second read-only extraction using SQLite JSON joins reproduced all team-game keys, box counts and selected cutoff game IDs.

Each of the 1,194 provider-proxy final sides had one cached team box with points agreeing with the cached schedule. This comparison is internal to CBBD. The 54 slots select 54 distinct games with usable cached tip timestamps. The historical original tip version and availability by cutoff remain unverified. [Panel counts and selection rules](S05R_ACQUISITION_PILOT.md#pilot-panel-and-frozen-denominators)

## Acquisition gate

| Check | Preflight finding |
| --- | --- |
| Active published terms | Reviewed Rad Sports Analytics LLC API terms effective August 12, 2026. The terms allow private caching, internal analysis and publication of derived outputs under active authorized access. Raw responses and substantially equivalent records must remain private. [Provider terms](https://collegebasketballdata.com/terms) |
| Endpoint entitlement | The public tier table includes core API access in the free tier, and the API reference lists the four pilot operations. The authenticated account's active tier and deployed access remain unverified. [Access tiers](https://collegebasketballdata.com/api-tiers) · [Games](https://api.collegebasketballdata.com/api/games) · [Teams](https://api.collegebasketballdata.com/api/teams) · [Recruiting](https://api.collegebasketballdata.com/api/recruiting) |
| Account quota and reset | The session had no securely available CBBD credential. The authorized unmetered `/info` request was unissued. Balance, reset and outstanding shared basketball and football commitments remain unverified. Require at least 110 available calls plus outstanding shared commitments. [Provider usage guidance](https://api.collegebasketballdata.com/usage-and-access) |
| Project attempt budget | The cache records 165 successful season-scoped development captures in the quota month. It omits failed attempts and outstanding commitments. A dated ledger or equivalent accounting must establish that used project attempts plus outstanding project commitments are at most 390 before reserving 110 pilot attempts under the 500-attempt project ceiling. [Project budget](GAME_ELIGIBILITY.md#current-season-refresh-budget) |
| Resources and rights | Zero provider attempts, zero supplemental retrieval, zero new raw bytes and $0 spent. Free private disk exceeded 512 MiB at preflight. Rights for individual university documents remain to be verified before retrieval within the approved limits. |

Player-box and roster coverage, player-row missingness, participant recall, point/minute/foul reconciliation, cross-season identity conflicts, recruiting and portal linkage, and historical as-of roster coverage are **unevaluated**. The cached team-box comparison supplies a reference for later reconciliation. Retrospective capture dates establish availability by receipt and leave original publication and revision times unknown. No qualification result was assigned.

## Seven-day sentinel repeats

All three repeats are pending for a separately initiated session, seven days after their respective initial captures and in the same UTC quota month. The initial captures are pending and the seven-day clock has yet to start.

| Pending request |
| --- |
| `/games/players?season=2018&team=Duke` |
| `/teams/roster?season=2022&team=Gonzaga` |
| `/recruiting/portal?year=2024` |

Owner review resumes at authenticated entitlement and account quota verification and dated project attempt accounting. The panel and field thresholds are frozen for that review. [Verification command](../README.md#s05r02-offline-panel-freeze)

## Resumed preflight from `e36d470`

**Verified 2026-12-10 UTC.** The owner confirmed a free-tier balance. The execution shell had no usable `CBBD_API_KEY`, and the request command exited before transport. The authenticated balance, entitlement and reset remain unverified. The public tier, active terms and `/info` contract were checked. [Provider terms](https://collegebasketballdata.com/terms) · [Access tiers](https://collegebasketballdata.com/api-tiers) · [Info reference](https://api.collegebasketballdata.com/api/info)

A read-only metadata recount found 56 schedule, 100 team-box and nine team-directory captures for the December development partition. These 165 captures establish a lower bound on project attempts. The private baseline preserves the owner-reported account balance and marks historical failed and unmetered attempts and outstanding commitments as unresolved. The shared account usage can include basketball and football charges and supplies no bound on unmetered project activity. [Project budget](GAME_ELIGIBILITY.md#current-season-refresh-budget)

Under the superseded budget, the 110-attempt reservation left 390 attempts for all prior project attempts and outstanding project commitments. The 165 recorded captures leave at most 225 for everything else outside the pilot. Reserving the full 342-call routine plan on top of these captures would exceed the project ceiling by at least 117. The outstanding portion of the routine plan requires dated evidence. The account gate separately requires a fresh balance that covers the 110-attempt reservation and outstanding shared commitments. [Approved quota gate](S05R_ACQUISITION_PILOT.md#quota-cost-and-private-storage)

The private SQLite request ledger reserves attempts before transport and saves the status, byte count, duration and validated quota metadata from `/info`. The dated baseline and the new ledger share a private directory outside Git. The ledger starts with zero issued requests in this session. There are zero supplemental requests, zero new provider captures and $0 in spending. Qualification and the three sentinel repeats remain pending. [Ledger and commands](../README.md#s05r02-private-request-ledger-and-account-check)

## Owner dashboard reconciliation and acquisition runner

The owner supplied an authenticated December dashboard snapshot. The private ledger evidence conservatively attributes every dashboard entry to the project, including the prior unmetered status check. The 165 successful captures serve as corroboration and are already within the dashboard tally. The residual project headroom after the pilot reservation covers unrecorded transport failures, any other attempts outside both the dashboard and pilot ledger, and all outstanding project commitments. A separate shared-account test protects commitments across basketball and football using a fresh authenticated balance. No verified bounds were supplied for those outstanding items, so the acquisition gate remains closed.

The owner-operated runner verifies the offline evidence, rechecks the live quota through the authorized status request, and uses the original frozen panel and request grid. Supplemental source review, qualification and the three seven-day repeats remain pending. No provider calls were issued while preparing the runner. [Owner command](../README.md#s05r02-owner-operated-initial-acquisition)

## Tier 6 account revision

The owner upgraded the account and approved the revised monthly ceiling. The private reconciliation carries forward historical project attempts independently from the upgraded account balance. The pilot still reserves 110 attempts, uses the original frozen panel and requires dated evidence of unrecorded attempts and outstanding commitments. Authenticated status and pilot acquisitions remain pending after strategy review. [Current Tier 6 strategy and gates](CBBD_TIER6_ACQUISITION_STRATEGY.md)
