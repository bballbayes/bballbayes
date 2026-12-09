# BBallBayes development plan

This queue contains remaining work. Read [AGENTS.md](AGENTS.md) for the execution and stopping rules, [completed.md](completed.md) for dependencies already satisfied, [decisions.md](decisions.md) for approvals, and [system_state.md](system_state.md) for the verified checkpoint. A listed task is pending until accepted and moved to the completion record.

The owner authorizes one session at a time. Within that session, run tasks sequentially from the last accepted local checkpoint. For example, the owner can request `/goal Execute S02 in plan.md under AGENTS.md. Stop at the S02 exit gate or an earlier mandatory stop.` This example conveys no current authorization.

S07 or S08 may be advanced before S06 only with separate owner approval. Early prospective captures and synthetic API contracts have distinct dependencies from production forecasts. Later clients may use separate worktrees only if authorized. Keep 2026 outside all development sessions. S06 is the separately authorized holdout procedure.

## S02 — Engineering foundation and independent data qualification

**Inputs:** S01 acceptance in `completed.md`, `AGENTS.md`, `docs/DATA_SOURCES.md`, existing reference builder and diagnostics, `docs/PRD.md` D-01/D-02.

### S02.01 — Reproducible engineering foundation (independent of external reference availability)

**Dependencies.** S01 exit gate in `completed.md` and owner authorization of S02. Independent of reference availability.

**Requirements.** Establish or reconcile package layout, pinned/locked dependencies, standard lint/test/type-check commands where relevant, reproducible synthetic fixture workflow, and local CI-equivalent script. Use a minimal Python stack compatible with existing implementation; record licenses and choices in an ADR. Add offline CI configuration if useful, without pushing or provisioning services.

**Acceptance checks.** Clean environment installs from documented manifest, tests run without secrets/network after dependencies are installed, deterministic synthetic smoke test passes, no restricted artifacts in Git. If dependency installation requires network approval, stop at that boundary.

### S02.02 — Qualify season membership and contest scope

**Dependencies.** S02.01; approved local snapshots with documented use rights and owner-approved coverage thresholds for acceptance.

**Requirements.** Use approved local NCAA research/results exports or another independently approved reference, build/review season-specific IDs and crosswalks, explicitly handle transitions, independents, inactive programs and contest countability. Audit unknowns and contradictions. Propose concrete D-01/D-02 coverage thresholds and obtain owner approval before evaluating acceptance. Compare independent completed-game denominators against CBBD and document gaps by season and division class. Use existing reference builder; do not scrape against terms or assume a third-party software license covers data rights.

**Acceptance checks.** Membership and results provenance, rights, mapping review, counts, unmatched records and scope documented; independent denominators not derived from CBBD; owner-approved coverage thresholds evaluated. No false verification. Historical 2026 reference qualification may be handled separately by the owner/data custodian; development model agent does not inspect 2026 labels or performance.

### S02.03 — Record qualification and freeze development dataset interface

**Dependencies.** S02.02 and owner decisions on thresholds, approved uses, and remediation.

**Requirements.** Record the coverage thresholds approved for qualification and propose remediation for missing games, fields, membership and completion proxies. Document approved data usage, schemas, private snapshot manifest, and how access is scoped.

**Acceptance checks.** Owner-approved thresholds and legal/coverage evidence before marking D-01/D-02 resolved. If reference data or rights remain unavailable, complete only S02.01 if it passes and record S02.02–S02.03 as blocked. Development on synthetic data and expressly labeled provider-proxy exploratory data may continue only with owner approval; no verified D-I performance or release claims.

**Exit gate:** reproducible foundation; independent reference accepted or explicitly documented as blocking the release. No paid data or external credentials without approval.

## S03 — Chronological experiment harness and baseline

**Inputs:** normalization and approved data eligibility, D-03/D-04, proposed `docs/VALIDATION_SPEC.md`.

**Owner gate:** approve experimental split, baseline definitions, metric formulas, evaluation populations, comparison thresholds, and holdout procedure before empirical experiments. Proposed: initial training 2017–2023, rolling/expanding chronological validation in 2024–2025; no tuning on 2026. If a validation season becomes training for a later fold, only after its eligible completion and under the frozen protocol.

### S03.01 — Dataset and feature interfaces

**Dependencies.** S02 dataset interface, S01 normalization, and S03 owner gate. Verified membership is required for empirical Division I claims.

**Requirements.** Implement point-in-time feature generation and model-ready snapshots with explicit prediction cutoff, retrospective 12/24/48-hour rules, strictly verified mode, version selection, priors and season boundaries. Use only earlier eligible games; preserve missingness and exclusions. No future schedule changes, ending Elo, final scores of the target game, or season-end aggregates in predictors. Distinguish label access for fitting/evaluation from feature eligibility.

**Acceptance checks.** Adversarial synthetic leakage tests (future game, delayed ingestion, correction, reschedule, same-day games and unknown completion) pass; holdout guard rejects 2026 before query; reproducible input manifests; expected and excluded populations reconcile.

### S03.02 — Backtest runner and simple baselines

**Dependencies.** S03.01 and approved baseline and metric definitions.

**Requirements.** Implement naive league/home-advantage and rolling team-stat baselines, scoring paired home/away predictions and derived margin/total. Provide standardized fold outputs, metrics, sample sizes and error distributions. Add a simple win-probability baseline if required by approved spec.

**Acceptance checks.** Known-answer metrics and cutoff tests; all methods evaluated on identical eligible targets or explicitly documented coverage differences; missing forecasts count in coverage; repeated run with same inputs yields same results. No verified claims for proxy data.

### S03.03 — Freeze evaluation protocol

**Dependencies.** S03.02 and owner approval of D-04.

**Requirements.** Produce `docs/VALIDATION_SPEC.md` with predeclared metric priorities, baselines, practical improvement margins, coverage minima, calibration criteria, uncertainty method and release procedure. Document treatment of correlated games (e.g., approved block resampling), season variation, neutral venues, overtime and early-season cold starts. Avoid selecting thresholds after seeing final evaluation results.

**Acceptance checks.** Owner approves D-04 before opening any final holdout. Validation experiments already performed must be disclosed as development evidence. Save executable metric and split config and hash it.

**Exit gate:** reproducible baseline and evaluation framework; empirical work requires data scope approval. Model methods not yet optimized.

## S04 — Opponent-adjusted ratings and pregame point predictions

**Inputs:** S03, FR-02/03, NFR-02, `docs/MODEL_SPEC.md` (new, owner-reviewed).

**Owner gate:** approve mathematical formulation and candidate model family. Proposed: regularized offense/defense ratings and pace component, separate scoring efficiency from possessions, season-transition shrinkage, home/neutral venue effects; no imported third-party ratings in the model. Define expected full-game vs regulation estimand and overtime handling before fitting.

### S04.01 — Independent team ratings

**Dependencies.** S03 and owner approval of D-03 point-model design. Mixed-division comparison requires verified crosswalks.

**Requirements.** Implement opponent-adjusted offensive and defensive strength and pace, with regularization, identifiability constraints, recency/prior policy, explicit cold-start behavior and as-of updates. Include an optional distinct non-D-I program/season strength variant only when membership and countability are verified. Avoid unidentifiable mixed-division effects; use documented shrinkage or flag unavailable.

**Acceptance checks.** Synthetic schedule demonstrates directionally correct opponent-strength adjustment, ratings are identifiable and deterministic, no future data, team changes and sparse opponents handled, convergence and constraints verified. Compare D-I-only vs mixed-training variants on identical D-I validation targets.

### S04.02 — Pregame score model

**Dependencies.** S04.01 and approved score and overtime estimands.

**Requirements.** Fit candidate simple linear/regularized models with a separate possession forecast and offensive/defensive points-per-possession components; combine them into coherent home and away expected scores. Define feature transformations and fit parameters on eligible training data only. Include score, signed margin and total output.

**Acceptance checks.** Scores finite/nonnegative, margin = home − away, total = home + away, home/away/neutral symmetry checked where applicable; test known-answer fixtures, overtime policy and cold starts; report MAE/RMSE/bias by fold vs baseline, coverage and season slices. No holdout access.

### S04.03 — Document point-model candidates

**Dependencies.** S04.02 and the approved validation protocol.

**Requirements.** Capture formulas, assumptions, hyperparameters, sensitivity analysis, training manifests and limitations; recommend candidates based on approved validation rules, not on a single attractive metric. Keep model training artifacts private.

**Acceptance checks.** Independent reproduction of key aggregates and no leakage; owner approves point model or explicitly requests another bounded development experiment. A worse model is a valid result, not a reason to invent improvements.

**Exit gate:** reproducible point model and independent ratings, FR-02/03 evidence on approved development data.

## S05 — Bayesian/probabilistic model and calibration

**Inputs:** S04, FR-04, NFR-02, approved D-03/D-04.

**Owner gate:** approve predictive distribution, parameter priors, likelihoods, correlation treatment, fitting approach and interval levels. Proposed: joint predictive distribution of both scores from uncertain pace and efficiency, with a coherent shared game component. Compare an empirical residual model against a regularized Bayesian/hierarchical alternative rather than require complexity for its own sake. LLMs do not produce production predictions.

### S05.01 — Predictive distribution

**Dependencies.** S04 and approved D-03/D-04 probability design.

**Requirements.** Generate reproducible joint draws or an analytically equivalent distribution. Handle impossible score/tie outcomes and overtime under approved target semantics; quantify parameter and outcome uncertainty. Derive win probability, margin/total distributions and intervals from the same joint model.

**Acceptance checks.** Reproducible seeded output, normalized probabilities, finite/nonnegative valid score outcomes, coherent derived margin/total/win probabilities; synthetic parameter recovery or appropriate inference diagnostic checks, convergence and simulation error documented. Never claim calibrated probabilities based on fit alone.

### S05.02 — Calibration and model comparison

**Dependencies.** S05.01 and approved chronological calibration protocol.

**Requirements.** Implement Brier/log loss, reliability curves with counts, interval coverage/width, and approved distributional score (e.g., CRPS) where appropriate. Fit any calibration only on permitted development partitions with chronological cross-fitting or separate calibration data. Compare to simpler probability baseline.

**Acceptance checks.** Known-answer scoring tests; chronological calibration; empirical coverage and calibration by sample size, season and relevant slices; report tradeoffs and uncertainty without using 2026.

### S05.03 — Candidate recommendation

**Dependencies.** S05.02 and owner candidate decision.

**Requirements.** Produce model card and reproducible development evidence; propose final model and locked thresholds, preserving failure cases. Decide whether a more complex Bayesian method materially helps versus simpler calibrated forecasts.

**Acceptance checks.** Owner approves candidate and release criteria; unresolved failed diagnostics remain visible.

**Exit gate:** frozen candidate methodology ready for independent release evaluation, not yet production-approved.

## S06 — Controlled holdout and release evaluation

**Inputs:** S02–S05, approved D-01 through D-04, frozen code/config/data manifests, explicit owner authorization for 2026 access.

### S06.01 — Preflight and freeze (no holdout reads)

**Dependencies.** S02–S05 and approved D-01 through D-04.

**Requirements.** Review leakage, reproduce training and development metrics, record immutable candidate version, data partition, prediction policies, baseline and release thresholds. Define whether chronological online updates/refits within the holdout are permitted; if so, automate them using only earlier eligible observations and frozen rules. Prefer a separate holdout runner/access scope controlled by the owner.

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

**Requirements.** Implement bounded server-side retrieval with quota accounting (342 planned routine calls/31 days; 500 attempts/month ceiling), `/info` checks, retry/backoff, checkpoint recovery, immutable capture versions and private storage. Dry-run by default, synthetic/recorded approved fixtures for tests. No hardcoded key. Account for shared basketball/football allowance and existing usage.

**Acceptance checks.** Simulated HTTP 429s, partial failure, duplicate refreshes and quota exhaustion; retry attempts count; no cap exceedance; credentials redacted, no network in tests. Explicit owner approval required for actual network execution.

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

**Requirements.** Document components, data flow, trust boundaries and threat model, model versioning, publication controls, API routes, error/status schemas and compatibility. Define what data may be displayed under provider terms. Future entitlements interface only; no billing or unnecessary user data collection.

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

**Exit gate:** research prototype and recommendation for a separately approved live-product plan. No live wagering execution or automated betting is included in this roadmap.
