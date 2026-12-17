# BBallBayes development plan

This queue contains remaining work. Read [AGENTS.md](AGENTS.md) for the execution and stopping rules, [completed.md](completed.md) for dependencies already satisfied, [decisions.md](decisions.md) for approvals, and [system_state.md](system_state.md) for the verified checkpoint. A listed task is pending until accepted and moved to the completion record.

The owner authorizes one session at a time. Within that session, run tasks sequentially from the last accepted local checkpoint. For example, the owner can request `/goal Execute S02 in plan.md under AGENTS.md. Stop at the S02 exit gate or an earlier mandatory stop.` This example conveys no current authorization.

S07 or S08 may be advanced before S06 only with separate owner approval. Early prospective captures and synthetic API contracts have distinct dependencies from production forecasts. Later clients may use separate worktrees only if authorized. Keep 2026 outside all development sessions. S06 is the separately authorized holdout procedure.

## Technical roadmap and feasibility

- The pregame MVP requires qualified data, fresh evaluation, secure operations and separate release approval.
- In-game forecasting and postgame publication require separately approved feasibility work, independent verification, qualified data rights and publication review. Reuse the shared forecasting engine and versioned reports.
- Coaching decision support requires validated prototypes, data rights, institutional and NCAA compliance review, and explicit authorization for any engagement.
- Measure API, compute, storage, bandwidth, inference and publication costs before deployment decisions.

## S02 — Engineering foundation and independent data qualification

**Inputs:** S01 acceptance in `completed.md`, `AGENTS.md`, `docs/DATA_SOURCES.md`, existing reference builder and diagnostics, `docs/PRD.md` D-01/D-02.

### S02.02 — Qualify season membership and contest scope

**Status.** The owner approved the per-season qualification thresholds on 2026-12-09. Offline crosswalk and coverage diagnostics have synthetic verification. A supplemental Kaggle 2025 score audit is prepared, and acquisition awaits verification of the 2025 competition terms. Full qualification still requires approved independent membership and countability evidence and complete result coverage. [Source and approved thresholds](docs/S02_QUALIFICATION.md)

**Dependencies.** [S02.01](completed.md#s0201--reproducible-engineering-foundation), approved local snapshots with documented use rights, and owner-approved coverage thresholds for acceptance.

**Requirements.** Use approved local NCAA research/results exports or another independently approved reference, build/review season-specific IDs and crosswalks, explicitly handle transitions, independents, inactive programs and contest countability. Audit unknowns and contradictions. Propose concrete D-01/D-02 coverage thresholds and obtain owner approval before evaluating acceptance. Compare independent completed-game denominators against CBBD and document gaps by season and division class. Use existing reference builder; do not scrape against terms or assume a third-party software license covers data rights.

**Acceptance checks.** Membership and results provenance, rights, mapping review, counts, unmatched records and scope documented; independent denominators not derived from CBBD; owner-approved coverage thresholds evaluated. No false verification. Historical 2026 reference qualification may be handled separately by the owner/data custodian; development model agent does not inspect 2026 labels or performance.

### S02.03 — Record qualification and freeze development dataset interface

**Status.** Thresholds and exploratory data use are approved. The qualified interface freeze still depends on the independent audit and remediation decisions. Exploratory S03 development can use the separately approved profiles. [Qualified interface proposal](docs/S02_QUALIFICATION.md#remediation-and-proposed-dataset-interface) · [DATA-03](decisions.md#data-03--exploratory-model-development-profiles)

**Dependencies.** S02.02 and owner decisions on thresholds, approved uses, and remediation.

**Requirements.** Record the coverage thresholds approved for qualification and propose remediation for missing games, fields, membership and completion proxies. Document approved data usage, schemas, private snapshot manifest, and how access is scoped.

**Acceptance checks.** Evaluate the approved thresholds against legal and coverage evidence before marking D-01/D-02 resolved. If reference data or rights remain unavailable, leave S02.02–S02.03 open. DATA-03 authorizes synthetic and expressly labeled provider-proxy exploration within S03 boundaries. Verified Division I claims and production release require independent qualification.

**Exit gate:** reproducible foundation; independent reference accepted or explicitly documented as blocking the release. No paid data or external credentials without approval.

## S03 — Chronological experiment harness and baseline

**Exit gate reached.** [S03.01 features](completed.md#s0301--dataset-and-feature-interfaces), [S03.02 baselines](completed.md#s0302--backtest-runner-and-simple-baselines) and [S03.03 evaluation protocol](completed.md#s0303--freeze-evaluation-protocol) are verified locally. Production release requires independent qualification, fresh evaluation on qualified data, and the unchanged holdout gate. S04 requires separate authorization and the model design decision below.

## S04 — Opponent-adjusted ratings and pregame point predictions

**Inputs:** S03, FR-02/03, NFR-02, [approved S04 mathematical design](docs/MODEL_SPEC.md).

**Exit gate passed.** The owner adopted the locked additive development champion and retained the multiplicative challenger. [Ratings](completed.md#s0401--independent-team-ratings) · [Point forecasts](completed.md#s0402--pregame-score-model) · [Owner acceptance](completed.md#s0403--document-point-model-candidates)

## S05 — Bayesian/probabilistic model and calibration

**Inputs:** S04, FR-04, NFR-02, approved D-03/D-04.

**Entry gate passed.** The owner approved the [S05 design and execution choices](docs/S05_PROBABILISTIC_DESIGN.md#8-owner-decisions-and-implementation-gates) at `e974987` and recorded additional mathematical and computational acceptance requirements under D-03. A replacement for reference inference and the final candidate decision require separate approval. [Decision register](decisions.md#d-03-through-d-06--open-design-and-release-decisions)

### S05.01 — Predictive distribution

**Status.** Conditional HMC and predictive-law preflight are verified. The required full modular posterior replay is gated by measured computational cost. The bounded computational study reached the owner gate. Preconditioned HMC passed the conditional panel diagnostics. No approximation met the full proposed agreement screen. The hierarchical candidate comparison depends on full posterior verification. The separately authorized component calibration track concluded with the archived S05.05 comparison. [Bounded study](docs/S05_COMPUTE_RESULTS.md) · [Preflight](docs/S05_PREFLIGHT_RESULTS.md)

**Dependencies.** S04 and approved D-03/D-04 probability design.

**Requirements.** Generate reproducible joint draws or an analytically equivalent distribution. Handle impossible score/tie outcomes and overtime under approved target semantics; quantify parameter and outcome uncertainty. Derive win probability, margin/total distributions and intervals from the same joint model.

**Acceptance checks.** Reproducible seeded output, normalized probabilities, finite/nonnegative valid score outcomes, coherent derived margin/total/win probabilities; synthetic parameter recovery or appropriate inference diagnostic checks, convergence and simulation error documented. Never claim calibrated probabilities based on fit alone.

### S05.02 — Calibration and model comparison

**Status.** The frozen paired residual probability benchmark has an independent chronological evaluation with its dependence diagnostic. The owner rejected promotion of the frozen S05.05 component calibration candidate and retained its evidence. The hierarchical candidate remains gated by full posterior verification. [Outer evidence](docs/S05_OUTER_EVALUATION_RESULTS.md) [Reference results](docs/S05_RESIDUAL_RESULTS.md) · [Architecture review](docs/S05_REVISED_PATHWAY.md)

**Dependencies.** The candidate comparison requires an approved predictive distribution and chronological calibration protocol. The owner separately authorized the paired residual benchmark track under the existing D-03 design and frozen D-04 protocol.

**Requirements.** Implement Brier/log loss, reliability curves with counts, interval coverage/width, and approved distributional score (e.g., CRPS) where appropriate. Fit any calibration only on permitted development partitions with chronological cross-fitting or separate calibration data. Compare to simpler probability baseline.

**Acceptance checks.** Known-answer scoring tests; chronological calibration; empirical coverage and calibration by sample size, season and relevant slices; report tradeoffs and uncertainty without using 2026.

### S05.05 candidate disposition

The owner rejected promotion of `bayes-component-calibration-v1`. The frozen S05.05 evidence is archived and the S04 point control and paired residual probability control are retained. Any successor, independent evaluation, qualification or release requires a separate decision. [Completion record](completed.md#s0505--frozen-outer-development-evaluation) · [Model card](docs/S05_COMPONENT_MODEL_CARD.md)

## S05R — Roster-aware forecasting research

The owner approved the phased roadmap on 2026-12-09. [Roadmap decision](decisions.md#d-03--roster-aware-research-roadmap) · [Feasibility study](docs/ROSTER_AWARE_FEASIBILITY.md) · [Completed S05R.02 planning](completed.md#s05r02--prepare-the-player-box-roster-and-identity-acquisition-pilot)

### S05R.02 owner review and sentinel gate

The initial acquisition and offline qualification audit are complete. Review the failed minutes and strict as-of gates, the insufficient independent participation and identity evidence, and the pilot's original deferral recommendation. The later approval and completed historical capture are recorded below. The original 1,194 team-games, 36 team-seasons and 54 cutoff slots still govern remediation. The three sentinel repeats remain pending for a separately initiated session and must follow the original interval and quota-month rules. S05R.03 requires an explicit owner decision after reviewing qualification evidence. [Qualification results](docs/S05R_QUALIFICATION_RESULTS.md) · [Approved protocol](docs/S05R_ACQUISITION_PILOT.md)

### Historical acquisition work packages

**Owner review gate.** Historical capture and offline verification for ending years 2017–2025 are complete. Review the corrected foul gate, empty rosters, minutes discrepancies and independent participation, identity and as-of gaps. Retain the frozen coverage denominators and the original audit. Any further collection, independent evidence work, modeling or feature admission requires a separate decision. [Verified historical results](docs/S05R_HISTORICAL_ACQUISITION.md#verified-historical-capture-and-offline-audit) · [Completion record](completed.md#s05r02--independently-verify-the-historical-capture-and-offline-audit)

### S05R.03 — Specify roster-adjusted team ratings

**Dependencies.** Accepted S05R.02 evidence and a separate D-03 specification and execution decision.

**Requirements.** Compare frozen S04, learned constant retention and returning-minutes retention before adding other roster effects. Predeclare data fallbacks, inner training folds and same-cohort comparisons. Measure full denominator coverage, fallback use, early-season and high-turnover performance, and end-to-end runtime. Apply frozen D-04 to any promotion decision and record 2024–2025 development exposure.

### S05R.04 — Evaluate probabilistic playing time and player-first ratings

**Dependencies.** Evidence that roster-aware inputs justify the added complexity and sufficient cutoff-eligible player-box, eligibility and identity coverage.

**Requirements.** Validate starts, availability and constrained minutes forecasts before coupling them to partially pooled player production. Compare minutes-only and player-rating ablations with S05R.03 and the frozen controls. Carry uncertainty through separate pace and efficiency components. Report coverage, probability calibration and role- or transfer-related failure modes.

### S05R.05 — Investigate hybrid player, coach and team effects

**Dependencies.** S05R.04 evidence, qualified inputs for the proposed use, credible lineup and coach histories where effects require them, and separate computational and modeling approval.

**Requirements.** Show player, team and coach overlap and identify which effects data can separate from pooled priors. Measure forecast sensitivity and compute costs on bounded panels against a numerical reference before scaling. Investigate tactical, competitive-state and foul effects only when event completeness and pre-event chronology are demonstrated.

**Exit gate.** Owner reviews acquisition and staged specification choices. Fresh independent evaluation and a frozen candidate remain necessary for any advancement to release evaluation.

## S06 — Controlled holdout and release evaluation

**Inputs:** S02–S05, approved D-01 through D-04, frozen code/config/data manifests, explicit owner authorization for 2026 access.

### S06.01 — Preflight and freeze (no holdout reads)

**Dependencies.** S02–S05 and approved D-01 through D-04.

**Requirements.** Review leakage, reproduce training and development metrics, and verify the [D-04 freeze](docs/VALIDATION_SPEC.md#freeze-and-one-shot-holdout), including model specification, fitted parameters, data and reference manifests, evaluation code, metrics, thresholds and seeds. Define whether chronological online updates/refits within the holdout are permitted. If approved, use earlier eligible observations and frozen rules. Prefer a separate holdout runner/access scope controlled by the owner.

**Acceptance checks.** Owner signs off on exact version, protocol and one-shot execution authority; test holdout guard and evaluation runner on synthetic data. Freeze thresholds before unblinding.

### S06.02 — Evaluate once under approved protocol

**Dependencies.** S06.01 and separate explicit authorization to open the protected holdout.

**Requirements.** Evaluate 2025–26 with locked methods and 12/24/48-hour retrospective sensitivity; compare on common target population. Produce point and probability metrics, coverage, uncertainty, calibration, subgroup/cold-start analysis and limitations. Do not characterize retrospective performance as verified point-in-time performance.

**Acceptance checks.** All predeclared checks and thresholds explicitly pass/fail, no post-hoc tuning. If failed, report failure; any subsequent changes require a new evaluation plan with a fresh untouched test set (e.g., future prospectively collected seasons), not repeated tuning against 2026.

### S06.03 — Release decision and reproducibility

**Dependencies.** S06.02, independent qualification, and owner release decision.

**Requirements.** Produce release evaluation report, candidate model registry/version and approved aggregate evidence. Preserve independent reference qualification and data rights; if external validation unavailable, release gate remains blocked. No deployment.

**Acceptance checks.** Owner accepts model and known limitations; performance claims trace to evidence; report strictly verified prospective results separately and only when sufficient genuine observations exist under the approved protocol. Do not invent a prospective sample.

**Exit gate:** owner-approved candidate for release, or documented rejection/blocker.

## S07 — Current-season capture and forecast operations

**Inputs:** S01–S03 data contracts, approved refresh and cutoff rules; approved candidate for real production forecasts. May be advanced to collect prospective data earlier.

### S07.01 — Refresh pipeline

**Dependencies.** S01–S03 data interfaces and approved D-02 budget. Actual retrieval requires separate permission.

**Requirements.** Implement bounded server-side retrieval with quota accounting (342 planned routine calls/31 days; 400,000 project attempts/month ceiling subject to shared availability), `/info` checks, retry/backoff, checkpoint recovery, immutable capture versions and private storage. Dry-run by default, synthetic/recorded approved fixtures for tests. No hardcoded key. Account for shared basketball/football allowance and existing usage.

**Acceptance checks.** Simulated HTTP 429s, partial failure, duplicate refreshes and quota exhaustion; retry attempts count; no cap exceedance; credentials redacted, no network in tests. Explicit owner approval required for actual network execution.

A separately authorized prospective shadow collector can expand exact-version roster, availability, ratings and event capture. Validate latency, lineage and partition isolation before funding any live work. The scoreboard and live game-state research are post-MVP and require fresh approval. [Prospective and live strategy](docs/CBBD_TIER6_ACQUISITION_STRATEGY.md#prospective-and-live-collection)

### S07.P03 — System76 rehearsal and bounded 2027 canary

**Dependencies.** Owner acceptance of the [S07.P02 offline checkpoint](completed.md#s07p02--offline-prospective-acquisition-foundations), owner-approved workstation configuration and separate authenticated canary authorization.

**Requirements and acceptance.** Rehearse user timer and service recovery on synthetic inputs under provisioned distinct POSIX identities. Verify kernel peer credentials, denial of protected paths and inherited descriptors, owner activation, credential delivery, storage unlock and unattended boot and logout. Measure approved 2027 endpoint contracts, quota reconciliation, coverage and workstation requirements only under separate canary authorization and owner-frozen caps. [Rehearsal and canary](docs/PROSPECTIVE_ACQUISITION_SPEC.md#implementation-phases-and-acceptance)

**Owner gate.** The owner accepted the transient System76 rehearsal and completed production provisioning, including operational ledger cutover and credential installation. The first manual canary stopped on a response-contract incident after quota reconciliation succeeded. The owner accepted the corrected validator after an offline replay. The owner accepted the recovery architecture and confirmed independent review of the published implementation. The owner confirmed verified recovery installation at Gate 1. The owner confirmed Gate 2 manifest succession and incident resolution. The expired Gate 3 execution window now has a controlled renewal path. The owner confirmed the reviewed renewal runtime installation. The owner reported successful Gate 3 recovery with 17 cumulative attempts. Complete the read-only acceptance audit and retain the private reconciliation before persistent collection review. Endpoint, coverage and resource evidence remains incomplete. Real boot, logout and storage-unlock checks remain required before persistent activation. [Recovery procedure](docs/PROSPECTIVE_CANARY_RECOVERY.md) · [Provisioning and rollback](docs/PROSPECTIVE_CANARY_PROVISIONING.md) · [15-leg policy](docs/PROSPECTIVE_CANARY_MANIFEST.json)

### S07.P04 — Persistent 2027 shadow capture

**Dependencies.** Accepted S07.P03, reviewed terms and cycle mapping, a signed-off operating manifest, and separate owner activation. Qualifications and any model use remain separately gated.

**Requirements and acceptance.** Review seven days of monitored operation, at least 95% on-time priority dispatch with outages counted, complete slot and attempt accounting, valid hashes and zero partition or credential leaks. [Shadow capture](docs/PROSPECTIVE_ACQUISITION_SPEC.md#implementation-phases-and-acceptance)

### S07.02 — Freeze forecasts and handle corrections

**Dependencies.** S07.01 and the approved timing and correction rules. Real forecasts also require an approved model.

**Requirements.** Schedule cutoff/publish jobs, use verified inputs only for prospective forecasts, persist forecasts and exact input manifests before tip; status unavailable when required information is missing. Track postponed/canceled games and reschedules without rewriting old predictions. Capture contemporary data evidence as soon as authorized even if model not yet approved.

**Acceptance checks.** Fake-clock tests for timing, rescheduling, missing data, DST/UTC, crash recovery and immutable prediction versions; actual live verification only under separate authorization. Never backdate a forecast or present retrospective output as live.

### S07.03 — Local operations

**Dependencies.** S07.02; enabling jobs requires separate authorization.

**Requirements.** Document local scheduled execution, backups, recovery, health, logs, data permissions and quota alerts. Keep jobs off until owner authorizes enabling them. Do not create externally hosted services.

**Acceptance checks.** Local dry-run, restart/restore rehearsal on test data, clear operator instructions, monitoring includes stale input and forecast availability. Actual prospective coverage is measured over time, not presumed.

**Exit gate:** operationally tested pipeline; separately record live-capture enablement and prospective evidence status.

## S08 — Architecture and shared forecast API

**Inputs:** `docs/PRD.md`, S03/S05 model interfaces, FR-06/07, NFR-03–06. Can use synthetic model adapter before S06.

**Owner gate:** D-05/D-06: approve public website vs authenticated web app roles, domain assignments, identity/entitlement design, browser/OS support, accessibility targets, performance/availability/load targets, hosting/distribution and budget. Proposed technology choices: Python/FastAPI backend, PostgreSQL where operational persistence needs it, Parquet/DuckDB or existing private cache for analytics, shared typed API contract; choose based on actual repo needs, not a forced rewrite.

### S08.01 — Architecture and API contract

**Dependencies.** S03 and S05 interfaces, or an owner-approved synthetic adapter contract, and D-05/D-06.

**Requirements.** Document components, data flow, trust boundaries and threat model, model versioning, publication controls, API routes, error/status schemas and compatibility. Define what data may be displayed under provider terms. Design a shared access-rights interface for pregame and prospective live forecasts. Instrument API, compute, storage, bandwidth, inference and content-generation costs. Keep billing outside this work package.

**Acceptance checks.** Owner approves architecture and public/private boundary; example contracts include unavailable forecasts and uncertainty, timezone semantics, data/model version and generation/cutoff times. No raw-feed endpoint.

### S08.02 — Implement shared API

**Dependencies.** S08.01 and the approved data display boundary.

**Requirements.** Implement versioned endpoints for approved forecasts, permitted ratings and metadata, status and health. Serve from published forecast store, not on-demand CBBD queries. Mock adapters for tests; use model artifacts only under approved conditions. Add pagination, validation, error handling, rate limits and safe logging as specified.

**Acceptance checks.** OpenAPI/schema contract tests, deterministic fixture responses, unauthorized and malformed request tests, no private raw data or secret exposure; forecast values coherent and same across consumers; agreed latency/load targets tested locally.

### S08.03 — Local integration and CI

**Dependencies.** S08.02 and the agreed local service contract.

**Requirements.** Package services with reproducible configuration and migration/rollback strategy. Provide one local launch command or equivalent documented setup, synthetic end-to-end test, dependency inventory and security checks.

**Acceptance checks.** Clean local setup, API smoke checks and safe config defaults; no paid services, push or deployment.

**Exit gate:** shared API contract frozen for clients; release-model integration awaits S06 if not complete.

## S09 — Public website and web application

**Inputs:** S08 contract, D-05/D-06, owner-approved branding, accessibility and screen requirements.

**Owner gate:** approve wireframes, domains/roles, access controls and what ratings/forecast evidence can be publicly displayed. Proposed shared web components; choose framework after repo review. Official logo not assumed available.

### S09.01 — Public website

**Dependencies.** S08 and owner-approved public web and accessibility requirements.

**Requirements.** Build project overview, methodology and explainable forecast presentation using shared API contract, with clear distinction between historical validation and actual predictions. Use permitted data display only.

**Acceptance checks.** Responsive layouts, keyboard navigation, accessible labels/contrast per approved target, loading/error/unavailable/stale states, no misleading forecast claims, build and automated browser smoke checks.

### S09.02 — Web application

**Dependencies.** S09.01 and D-05/D-06 app and identity decisions.

**Requirements.** Build game selection, team views and point/probability/interval displays using API; future entitlement hooks only. If authentication approved, implement minimal identity and authorization with no billing. Do not replicate inference in client.

**Acceptance checks.** Known fixture game values equal API output exactly subject to display rounding; timezones and negative margin signs correct; access control tests; responsive and accessibility checks; no credentials in client bundles. Capture review screenshots locally using synthetic fixtures.

**Exit gate:** owner accepts UI and claims; production deployment remains separately gated.

## S10 — Native iOS and Android clients

**Inputs:** S08 contract, S09 shared design, D-05/D-06. Proposed cross-platform native framework such as Expo/React Native, not merely a website wrapper unless the owner changes scope.

### S10.01 — Shared mobile implementation

**Dependencies.** S08 API contract, S09 shared design, and approved platform decisions.

**Requirements.** Build mobile navigation, API client, predictions, uncertainty and stale/unavailable states. Use approved platform storage for any necessary tokens; no raw data feeds or client-side model divergence.

**Acceptance checks.** Same fixture outputs as API/web, safe token handling, offline and network-failure behavior, accessible labels, unit/component tests, no secrets or real user data in test fixtures.

### S10.02 — Platform builds and device smoke tests

**Dependencies.** S10.01 and authorized Android and iOS build environments.

**Requirements.** Build/run Android locally where toolchain available. Verify iOS with authorized macOS/Xcode or appropriate approved build environment; do not claim native iOS verification from Linux alone. Keep signing credentials out of Git.

**Acceptance checks.** Platform-specific build and emulator/device evidence for both supported platforms; explicit blocker for unavailable iOS infrastructure or account. No paid cloud builds or app-store submission without approval.

**Exit gate:** verified clients on both platforms, or documented platform blocker that prevents full MVP completion.

## S11 — Integration, security, and release readiness

**Inputs:** S06–S10, all PRD requirement IDs, owner-approved operating targets and hosting decisions.

### S11.01 — End-to-end release rehearsal

**Dependencies.** S06–S10 and owner-approved operating targets.

**Requirements.** Run pipeline through model, forecast store, API, web and mobile using approved fixtures and approved model integration. Test consistent data, failures, missing inputs, publication timing, rollback and restart. Review statistical reproducibility and independent qualification evidence.

**Acceptance checks.** Every MVP FR/NFR mapped to concrete evidence or explicit failure; common forecast IDs, values and versions across all four surfaces; no raw third-party data exposed; all required platform checks pass.

### S11.02 — Security and operations review

**Dependencies.** S11.01 and the approved release severity policy.

**Requirements.** Audit dependency vulnerabilities/licenses, secrets, permissions, ingestion and API trust boundaries, rate limits, backup/restore, logs, privacy, accessibility and agreed performance targets. Perform independent review of high-risk diffs; fix defects and repeat tests.

**Acceptance checks.** No unresolved release-blocking issues under owner-approved severity policy; restore/rollback demonstrated; budget and runbook documented; review evidence public-safe.

### S11.03 — Release package and owner decision

**Dependencies.** S11.02 and the owner release decision.

**Requirements.** Produce release notes, requirements traceability matrix, deployment and rollback plan, forecast methodology/disclosures, and operational responsibilities. Request explicit authorization for branch integration/push, paid services, production deployment, DNS and app-store submissions as applicable. Do not perform them within this goal.

**Acceptance checks.** All PRD release gates satisfied or marked blocked; explicit owner release decision required. No claim of MVP completion while native platform, membership, validation, security, or other mandatory gates remain unresolved.

**Exit gate:** release-ready package for owner approval, not automatic public launch.

## S12 — Post-MVP live Bayesian forecasting (future, not authorized)

**Inputs:** validated pregame distributions, prospective evidence, live data source rights, latency and cost analysis; new PRD/owner authorization. Billing and broader competition scope require separate decisions.

### S12.01 — Feasibility and design

**Dependencies.** Accepted MVP checkpoint, prospective evidence, and new scope and source approval.

**Requirements.** Investigate play-by-play coverage, live availability, rate limits, event-time vs feed-time, ordering/corrections and rights. Specify a sequential Bayesian update of pace and scoring efficiencies with time remaining, score state and uncertainty. Consider foul/endgame/overtime effects and bench/garbage-time behavior; test hypotheses rather than hardcode unsupported effects.

**Acceptance checks.** Approved source and cost assumptions, replay protocol that respects observed arrival order, explicit target definitions, approved priors and update equations; separate live evaluation population.

### S12.02 — Offline live replay prototype

**Dependencies.** S12.01 and approved event streams and replay protocol.

**Requirements.** Implement stateful update engine against synthetic and approved historical event streams. Preserve pregame prior, update only with arrived events, handle duplicates/out-of-order/corrections, quantify uncertainty and compare simple live baselines.

**Acceptance checks.** Known-answer posterior/update tests, no future events, plausible final-state behavior, reproducible calibration and accuracy metrics by game time, score state and event coverage. No production use until independent prospective live validation and separate release approval.

**Exit gate:** research prototype and recommendation for a separately approved Live beta on the shared pregame website, apps, backend and access-rights interface. Public gambling facilitation is prohibited across the roadmap.

## S13 — Postmortem publication (future, separate authorization)

Plan one validated structured report per eligible game and preserve it in a versioned archive. Link pregame and live forecasts as issued to outcomes, calibration, pace, efficiency, player and lineup performance, expected shot value, substitution effectiveness and appropriately qualified counterfactuals. Review data rights and publication QA before any automated publication. Track generation and media delivery costs.

## S14 — Courtside research (future, separate authorization)

Assess rights, secure data access and feasibility for player and lineup inference, possession simulation, coaching counterfactuals and stochastic optimization. Define scientific success and failure criteria before evaluating decision support. Institutional engagement requires validated outputs, independent development safeguards, institutional and NCAA compliance review, and explicit approval.
