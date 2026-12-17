# CBBD historical backfill and daily incremental acquisition

**Planning checkpoint · 2026-12-17 UTC.** S07.P03 is owner-accepted. This plan inventories the archived CBBD OpenAPI v1.32.1 contract and reconciles accessible local evidence for ending years 2017–2025. The 2027 entries use the accepted canary's bounded scope. The private production observation store was unavailable to this inventory, so later 2027 coverage is unverified. The catalog includes all 42 GET operations in that archived contract and distinguishes route availability from project permission. Historical expansion and prospective activation require the applicable bounded approvals. [Canary acceptance](../completed.md#s07p03--accepted-production-canary-and-recovery) · [Tier 6 strategy](CBBD_TIER6_ACQUISITION_STRATEGY.md) · [Protected partition](../decisions.md#data-02--protected-evaluation-partition)

## Local inventory and gaps

The season-filtered reference SQLite catalog contains 165 historical capture records across 56 schedule, 100 team-box and nine team-list captures. They reference 30, 74 and nine distinct payload hashes respectively. The nine-season player-box and roster run retained 373 raw responses totaling 1,325,541,794 bytes, including capped parents kept for audit. Its 254 distinct bodies total 1,325,541,556 bytes. Empty responses account for the measured duplicate-byte savings in that run. The older audit also verifies 72 reusable pilot captures. This inventory used only explicit 2017–2025 season keys and the private frozen reference pins. No holdout bodies were opened. [Historical capture evidence](S05R_HISTORICAL_ACQUISITION.md#verified-historical-capture-and-offline-audit)

The denominators below are unique provider-proxy finals. Independent evidence is still required for games absent from that proxy, official Division I membership and countability. A repair targets a missing or empty record in the frozen scope. Qualification gaps, including minutes semantics and athlete identity, have separate denominators and may require independent evidence.

| Ending year | Cached finals | UTC dates with finals | Missing team-box sides | Empty player-box sides | Missing player-box sides | Games with a player-box gap | Games with neither player box nonempty | Empty or missing roster programs |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2017 | 5,964 | 143 | 68 | 27 | 68 | 50 | 45 | 1 |
| 2018 | 5,968 | 142 | 0 | 12 | 0 | 9 | 3 | 1 |
| 2019 | 6,049 | 152 | 0 | 19 | 0 | 13 | 6 | 1 |
| 2020 | 5,767 | 125 | 0 | 0 | 0 | 0 | 0 | 0 |
| 2021 | 4,285 | 128 | 0 | 0 | 0 | 0 | 0 | 0 |
| 2022 | 5,966 | 144 | 0 | 0 | 0 | 0 | 0 | 0 |
| 2023 | 6,222 | 142 | 2 | 0 | 2 | 1 | 1 | 0 |
| 2024 | 6,243 | 151 | 0 | 0 | 0 | 0 | 0 | 0 |
| 2025 | 6,292 | 153 | 0 | 13 | 0 | 7 | 6 | 0 |
| **Total** | **52,756** | **1,280** | **70** | **71** | **70** | **80** | **61** | **3** |

The gap list resolves to 68 player-box dates, 35 team-box dates and three roster programs. A private planning manifest records the exact game/side and roster keys, verified-reference finals and UTC dates. Keep that manifest outside Git. Start with one positive season/date request per missing endpoint-date, combine adjacent dates only when the result and byte caps have ample margin, and keep a separate targeted team retry for proven omissions. Record the provider's continued absence if a reviewed repair returns empty or missing again. Do not re-download the full season solely because of an unresolved qualified-minutes or identity issue.

The 2027 canary accounted for all 15 planned legs on one pinned December game day, including two account probes, five reused captures, one offline-revalidated play response and seven newly captured data legs. This provides bounded route evidence. Build the rest of the 2027 gap manifest from its positive schedule IDs, expected home/away sides, active roster programs, and team-date rating keys. Use host-side receipt indexes under the dispatcher identity to resolve the existing rows. Slices beyond the canary remain unverified here. [Accepted canary](../completed.md#s07p03--accepted-production-canary-and-recovery)

## Endpoint catalog and acquisition disposition

A missing entry means no capture was verified in the scoped historical sources above. The canary column records its approved 2027 route scope, including empty-response dispositions where applicable. Identical filters count once. A league-wide acquisition can cover team, player or conference views when sample checks establish equivalent rows under the same contract. Source-specific projections that differ receive their own coverage and provenance.

| CBBD GET route | Verified local evidence | Remaining acquisition or gate |
| --- | --- | --- |
| `/info` | Historical account check and old and renewed 2027 probes | Authenticated opening and closing or fresh account lease. Private metering only |
| `/games` | 2017–2025 pinned schedule; 2027 canary day | Reuse historical references. Schedule gaps require independent denominator evidence; 2027 rolling schedule |
| `/games/teams` | 2017–2025 pinned team boxes; 2027 canary day | Repair 70 known sides. Batch current finals and corrections by UTC day |
| `/games/players` | 2017–2025 frozen bulk capture and pilot; 2027 canary day | Repair 141 sides. Continue capped season/date splits for 2027 |
| `/games/media` | Missing | Sample historical 2017–2025 season/date coverage and useful fields. Bulk finite windows, current changes only |
| `/teams` | Nine historical season directory captures | Reuse. Refresh the 2027 directory when authorized |
| `/teams/directory` | Missing | One season call for 2017–2025 and 2027 after contract review. Compare to existing team list and aliases |
| `/teams/roster` | Nine bulk seasons and pilot; 2027 canary season | Three historical gaps. Current bulk plus exception-only team requests |
| `/teams/{teamId}/season/{season}/overview` | Missing | Composite with per-team fan-out. Compare with bulk catalog and fetch only unique fields for reviewed teams |
| `/venues` | Missing | Unfiltered catalog. Collect one version only after static payload scope and rights are reviewed |
| `/conferences` | Missing | Same static-catalog review. Maintain season-specific maps from bounded endpoints |
| `/conferences/history` | Missing | Unscoped history. Defer pending a provider projection or a reviewed partition-safe acquisition shape |
| `/ratings/history` | 2027 canary team-date slice | All 1,316 UTC days across the nine first-to-last-final calendar spans, with a separately pinned preseason requirement if needed. Daily 2027 snapshots |
| `/ratings/adjusted` | Missing | One league-wide season snapshot when verified. Archive as an external comparator |
| `/ratings/elo` | Missing | Same season-wide snapshot approach. Keep version/cutoff evidence separate |
| `/ratings/srs` | Missing | Same season-wide snapshot approach |
| `/rankings` | Missing | Start with one all-poll season request, then week splitting if required. Refresh on poll updates |
| `/plays/date` | Missing | Calibrate date-bulk retrieval against pinned game IDs and UTC boundaries. Use per-game if positive scope or completeness cannot be established |
| `/plays/game/{gameId}` | Two 2027 games across live capture and the original offline-revalidated payload | Historical fallback or canonical per-game mode if date bulk fails. Current approved finals |
| `/plays/team` | Missing | Optional checked bulk fallback by season and team when it reduces calls and covers reviewed IDs |
| `/plays/player/{playerId}` | Missing | Project from qualified game plays where equivalent. Only approved game-bound identity gaps justify a sample |
| `/plays/tournament` | Missing | Project from canonical games where equivalent. Reserve a bounded cross-check for a unique tournament scope |
| `/plays/types` | Missing | Static enumeration subject to scope review. Snapshot at contract changes |
| `/substitutions/team` | Missing | 2024–2025 bulk by reviewed teams, normalize overlapping sides and reconcile with per-game sample |
| `/substitutions/game/{gameId}` | Two 2027 canary games | 2024–2025 gap fallback or canonical mode where team bulk is insufficient. Current approved finals |
| `/substitutions/player/{playerId}` | Missing | Derive the player view from game substitutions where equivalent. Sample genuinely unmatched cases only |
| `/lineups/game/{gameId}` | Two 2027 canary games | Historical game-level aggregates for 12,535 provider-proxy finals in 2024–2025. Current approved finals |
| `/lineups/team` | Missing | Team aggregates with explicit season/date scope. Use as a cross-check where needed. Game source remains required for game-level facts |
| `/stats/team/leaderboard` | Missing | Derive from game data, then sample provider leaderboard fields before budgeting unique snapshots |
| `/stats/team/season` | Missing | Season-wide comparator if bounded. Split by approved conference/window only when needed |
| `/stats/team/shooting/season` | Missing | Validate inclusive dates and eligible shot denominator. Retain useful provider projections beyond canonical play fields |
| `/stats/player/season` | Missing | Prefer season-wide sample, then finite splits. Distinguish provider rates from derived box aggregates |
| `/stats/player/shooting/season` | Missing | Same sampled scope and splits. Avoid duplicate bodies when canonical plays suffice |
| `/recruiting/players` | 2027 canary class | One whole-class query per 2017–2025 class. Retain uncommitted players and dated class versions |
| `/recruiting/teams` | 2027 canary class | One query per 2017–2025 class. Weekly current class snapshot or triggered change capture |
| `/recruiting/portal` | Missing | 2021–2025 cycles and 2027 require approved cycle-to-season mapping and field scope before dispatch |
| `/draft/picks` | Missing | One per permitted 2017–2025 year after checking cohort mapping, fields, rights and purpose. Defer 2027 until that draft occurs |
| `/draft/teams` | Missing | Static reference gate, then snapshot when needed for draft picks |
| `/draft/positions` | Missing | Same static reference gate |
| `/scoreboard` | Outside current scope | Current-only live research, separate authorization and approved game scope |
| `/lines` | Outside current scope | Account access supplies no project authority for market data. Apply D-08 separate benchmark review |
| `/lines/providers` | Outside current scope | Same benchmark gate |

Coordinates are fields of the play payload. Store the original nulls and compute shot-coordinate coverage using eligible shooting events, with supported historical cohorts starting in 2019 subject to verification. For substitutions and lineups, the verified archive strategy covers broad availability from 2024. Historical 2017–2023 gaps for those families are provider-era limits under the reviewed evidence, pending fresh source confirmation rather than queued as automatic failures. Rankings, media, draft and season-stat coverage needs a bounded sample before claiming a complete season. [Reviewed source coverage](CBBD_TIER6_ACQUISITION_STRATEGY.md#historical-endpoint-plan)

## Authorized batches and acquisition order

1. Freeze a private manifest from the measured gaps and cache pins. Reserve a separate 2027 daily capacity floor and make historical work yield to time-sensitive live-season capture. Route both through the original account reservation ledger, fence and lock. Extend or adapt the fenced historical sender before enabling it. The operational fence denies legacy inserts and remains active during shared use.
2. Use one owner authorization per independently reviewable historical batch, each with an allowlist of seasons, route/filter and IDs or dates, contract and rights snapshot, attempt/byte/expiry caps, zero incremental spend, and documented continuation and anomaly stops. A bounded sentinel tranche can sit inside the batch, with automatic advance after shape, coverage and quota gates pass. The first tranche samples early development, the disrupted 2020–2021 period and modern 2024–2025 data. Keep the original separately approved sentinel obligations distinct. Authorize no per-request approvals for normal splits, retries and resumes already inside the batch.
3. Finish core repairs and cheap bulk families first. Cache hits satisfy exact approved checks without transport. Then phase through event data by season using the proven route. Capture lineups per game only where the distinct game-level version is needed. Keep unfiltered/static reference, portal cycles, market data, pre-2017 research and protected data at their applicable decisions. A later batch can cover all remaining positively scoped, rights-cleared endpoint families and records. Record deliberate equivalent-view reuse separately from missing and out-of-scope records.
4. Use canonical request keys with normalized filters and positive scope. Reuse verified content and exact query evidence, choose the broadest proven positive scope, and isolate dense periods with disjoint logical UTC windows. Keep inclusive provider boundaries and tested precision explicit in request translation, then deduplicate overlaps. Split a capped or oversized response before crediting child coverage. Record empty, missing, conflict, saturation, source-unavailable and rights/scope blocks distinctly. Stop on exhausted caps, invalid schema/IDs, unexplained metering changes, wrong tier/reset, or unresolved charged sends. Expiry after a partial batch preserves its completed slots and issued attempts for the next approved continuation.

### Historical sizing

The table counts distinct planned requests before retries and represents the safe workload after confirmed scope and batch selection. Current provider counts, data volume and completion are measured per tranche. Sample and recurring account probes, split and retry overhead are covered by the planning reserve. The project limit stays 400,000 attempts per UTC quota month, subject to the lesser verified shared-account allowance and commitments. That ceiling does not grant execution authority.

| Component | Nominal planning calls | Driver |
| --- | ---: | --- |
| Known core gaps | 106 | 68 player-box dates + 35 team-box dates + 3 roster programs. Merging dates can reduce this |
| Daily ratings | 1,316 | Sum of nine first-to-last-final calendar spans |
| Recruiting and eligible portal cycles | 18–23 | Two snapshots per year. Up to five separately approved portal cycles |
| Bulk plays | 1,280 | Dates with known finals, conditional on positive scope and validated bulk representation |
| Team substitutions | 726–1,417 | Two modern seasons, team directory to all frozen programs bounds |
| Game lineups | 12,535 | 2024–2025 provider-proxy finals |
| Other eligible metadata, polls, media, season stats and draft | 250–450 | Proposal for season/window-bulk captures and small checks. Overview fan-out excluded |
| **Base** | **16,231–17,127** | Before game-ID fallback |
| Planning fallback in ordinary case | 2,638–5,276 | Sensitivity of 5–10% of historical finals needing a per-game event fallback |
| **Ordinary with 20% reserve** | **22,643–26,884** | About **12.6–29.9 serial hours** at 2–4 seconds per start |

If bulk cannot meet scope, the stress case adds up to 52,756 play and 12,535 substitution game queries on top of paid bulk attempts. The outer planning envelope is approximately **99,000 attempts with reserve**, or approximately **55–110 serial hours** before idle time, host outages, review or dependent retries. Stop at the approved ordinary tranche cap and size the next tranche from measured coverage. An optional overview for every one of 5,925 frozen program-seasons would add up to 5,925 calls before reserve. It needs a distinct value and scope decision. Sample response byte and decode distributions before promising throughput on high-density play days.

Plan **8–24 GiB** additional logical raw space and **30–80 GiB** private workspace for raw, derivations, temporary outputs and revision history. These sizing ranges come from the reviewed season data assumptions. Purchases and disk ceilings require owner approval. Maintain a separate verified backup allocation, with capacity to retain durable evidence through compaction. Measure compressed size and peak workspace during the sentinel tranche. Current raw deduplication provides insufficient evidence to lower the measured uncapped storage reserve. [Sizing assumptions](CBBD_TIER6_ACQUISITION_STRATEGY.md#season-level-sizing)

## Automated daily incremental design

Retain the approved 342-call/31-day schedule and team-box cadence, including four-hour status and six-hour box windows plus weekly corrections. A once-daily owner-approved reconciliation builds the rest of the due queue: first-observed finals, missing sides, updated roster programs, ratings dates, and due recruiting-class or later movement-cycle revisions. Daily work adds to those separately approved priority freshness policies. Schedule catch-up and recent finals first, then corrections, then background history. Advance a durable per-family cursor only after successful validation, receipt persistence and index publication. Persist started, missed, retried and blocked slots. A restart replays uncommitted ingest and skips completed requests.

For prospective finals, use schedule-attested season and game IDs in the 2027 partition. Keep a UTC daily finalization and corrections pass, bounded grace windows for late finals, and explicit +1-day/+7-day repair when evidence calls for it. Prioritize current final schedule and boxes, then event data and the low-frequency class snapshots. Stop broad polling for an empty day with verified coverage. Do not replay missed snapshot slots as if observed on their old dates. Capture late versions at actual observation time and leave prior as-issued forecasts immutable.

| 31-day active month | Nominal calls | Planning reserve and time |
| --- | ---: | --- |
| Existing routine plus base daily add-ons | 620 | 342 routine + up to 62 account probes + 51 roster + 62 ratings + 93 player-box + 10 recruiting; 744 with 20% reserve, about 25–50 minutes serial |
| Base plus one play, substitution and lineup request per peak-month final | 6,020 | 1,800 finals × 3 adds 5,400; 7,224 with reserve, about 4–8 hours serial spread over the month |
| Base plus three event revisions for every peak-month final | 16,820 | Upper sensitivity; 20,184 with reserve, about 11–22 hours serial |

Calls count even when response bytes repeat. The project and verified shared-account limits still govern every reservation, with a separate daily allocation and space reserve. Carry a planning **0.7–1.9 GiB raw/active month** in the single-event-pass scenario or approximately **1.1–3.3 GiB** if every event gets three snapshots, before measured deduplication, derived data and backups. Before any persistent timer, require a reviewed S07.P04 scope and cadence, systemd boot/logout and storage-unlock rehearsal, then the separate seven-day operating gate. Keep at least 95% of priority slots dispatched by due time +15 minutes including missed outage slots, 100% dispositions and attempts accounted for, hash-valid accepted objects and zero partition or credential leaks. [Priority cadence](GAME_ELIGIBILITY.md#current-season-refresh-budget) · [Operational gates](PROSPECTIVE_ACQUISITION_SPEC.md#implementation-phases-and-acceptance)

## Unified analytical warehouse

Use logically unified DuckDB schemas over partitioned Parquet, with physically separate roots and identities for development history and 2027 prospective capture. The protected ending-year-2026 volume remains inaccessible to collectors, inventory jobs, automated repair, Parquet registration and development DuckDB catalogs. Team or game IDs never confer scope by themselves. Validate positive season and game membership on requests, ingestion and materialization. Use explicit partition allowlists rather than recursive globbing across a shared parent.

- Retain exact response bytes or a reversibly compressed equivalent in a content-addressed raw store. Key by SHA-256 of the exact retained uncompressed bytes and record compressed-object checksum and encoding if used. Publish receipts separately so identical bodies at different times share an object but retain each query, attempt, source observation, timestamp, software and contract fingerprint, and observed disposition. Preserve a new receipt for A→B→A. Compute row-version hashes from a versioned canonical representation and retain the original body for replay. Deduplicate physically only within the authorized isolation scope.
- Use an immutable receipt/index layer with `request_key`, `receipt_id`, `payload_hash`, `source`, `route`, `scope`, `attempt_id`, `observed_at`, `available_by`, `validation_status` and row provenance. Treat provider event time, observation time, effective membership dates and reconstructed historical cutoff as separate fields. Quarantine invalid or unscoped envelopes before analytical materialization.
- Publish typed Parquet families for games, team box sides, player lines, roster editions, ratings, plays, shots, substitutions, lineups, recruiting and permitted reference facts. Partition by approved data scope, ending season and endpoint family, with month/day subpartitions for events where file sizes justify them. Keep decimals, nullable fields and UTC types explicit. Model revisions as append-only with an index by natural key and receipt. Use a private coverage and disposition table keyed by season, route and reviewed game/side or other denominator key.
- Build a DuckDB catalog with per-scope views for latest observations, strict as-of observations and retrospective research. Expose only immutable published manifest generations. Stage Parquet and checksums in private storage, validate row counts and keys, then atomically publish one manifest. Recover orphan staged files without double-ingesting, and compact using a new verified generation. Keep receipts and rollback manifests immutable. Leave the existing SQLite shared ledger, locks, incident history and archived canary evidence as the authority for dispatch and quota.
- Verify a synthetic end-to-end replay, backup restore byte hashes, selector completeness, duplicate response handling, cutoff replay and representative joins before consuming production facts. Separate read-only researcher identity from the writer. Keep source data, private IDs, keys, and provider-equivalent derived rows out of Git and customer-facing interfaces. Independent qualification and model admission follow unchanged controls. [Data governance](DATA_SOURCES.md#account-quota-and-rate-limits) · [Validation protocol](VALIDATION_SPEC.md)

**Shortest implementation sequence.** Review the local private gap manifest, the first historical batch and the 2027 freshness and budget floor in one owner decision. Prepare guarded bulk execution and a synthetic warehouse replay offline while the canary is closed. A subsequent bounded historical approval can cover the repair and cheap league-wide families with built-in sample gates. A separate decision covers event expansion or fallback. Review a distinct S07.P04 operating manifest before any timer is enabled.
