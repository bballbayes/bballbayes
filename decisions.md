# BBallBayes decision register

IDs are permanent. Keep previous dispositions when a decision changes, and link superseding entries. Approval applies to the recorded scope. Technical recommendations and working assumptions require the approval stated in the relevant specification.

## D-01 — Data source and independent qualification

- **Status.** CBBD is provisionally approved as the primary provider. Final source qualification and the rights and completeness of the independent reference remain open.
- **Rationale and alternatives.** Start with the cached CBBD schedule and team boxes. Evaluate approved NCAA sources for independent membership and results. The source review considered NCAA-derived SportsDataverse and the narrower Kaggle data. Their availability and software licensing alone cannot establish underlying commercial data rights or complete coverage.
- **Evidence.** Source strategy in `f6e7db3`, diagnostics and reference builder in `9e73b91`, and the development audit of 165 cache hits with internal coverage only. [Source review and remaining checks](docs/DATA_SOURCES.md#remaining-d-01-validation)
- **History.** The diagnostic added an independent denominator interface while CBBD remained provisional. Qualified seasons and fields, numerical coverage thresholds, permitted export and display, revision evidence, and supplemental-source decisions are pending.
- **2026-12-09 proposal.** Prefer written permission and coordinated 2017–2025 exports from NCAA Research and NCAA Statistics. SportsDataverse offers a reproducible archive route if upstream rights cover it. Kaggle's 2025 edition is a possible supplementary comparison after rights and postseason scope are verified. Propose per-season Division I floors of 99.5% for schedule presence and exact score agreement and 99% for paired possession input coverage. Scope, thresholds, approved uses and remediation remain pending owner decision. [Rationale and evidence](docs/S02_QUALIFICATION.md)
- **2026-12-09 source evidence.** Kaggle labels the 2025 competition dataset CC BY 4.0. Competition-specific conditions and 2025 postseason coverage still need verification. All 18 SportsDataverse candidate assets for ending years 2017–2025 have publisher-listed SHA-256 values. Neither source is approved for the independent audit. [Kaggle data metadata](https://www.kaggle.com/competitions/march-machine-learning-mania-2025/data) · [Archive checksum list](docs/sportsdataverse-ncaa-mbb-2017-2025.sha256)
- **2026-12-09 Kaggle follow-up.** The owner authorized acquisition conditional on verification of commercial-use and private-retention rights. The exact 2025 competition conditions remain unavailable for review. The offline reconciliation treats Kaggle as supplementary score evidence. Its scope cannot establish verified season membership, contest countability or full postseason coverage. The proposed synthetic and provider-proxy S03 pathways require an owner decision before use. [Kaggle workflow and development proposal](docs/S02_QUALIFICATION.md#kaggle-2025-supplementary-audit)
- **2026-12-09 threshold approval.** The owner approved the S02 per-season D-01 floors. Schedule presence and exact score agreement each require 99.5% for Division I games and 98% for the optional mixed-division comparison. Confirmed scores with usable paired possession estimates require 99% and 95%, respectively. Use independent denominators, retain unmapped games, and admit zero unresolved score contradictions. This supersedes the threshold proposal above. Source rights, empirical qualification, and remediation remain open. [Approved qualification thresholds](docs/S02_QUALIFICATION.md#proposed-qualification-thresholds)

## D-02 — Forecast eligibility, timing, and corrections

- **Status.** The owner approved publishing MVP forecasts only for verified Division I vs. Division I countable games. Countable games against a verified non-Division I opponent are candidates for a development training comparison with program- and season-specific opponent adjustments. Production inclusion remains open.
- **Approved operations.** Freeze inputs 60 minutes before confirmed tip, publish at least 30 minutes before tip, and withhold publication when schedule refresh is over four hours old. Retrospective work uses the reliable recorded tip plus six hours when the completion proxy is eligible, then a 24-hour reporting delay with 12- and 48-hour sensitivity runs. Verified mode needs exact-version capture evidence. The planned refresh budget is 342 routine calls per 31-day month, within a 500-attempt project ceiling and 1,000-call shared account quota. Preserve prior forecasts and source versions through reschedules, cancellations, and corrections.
- **Rationale and alternatives.** Separate publication and scored targets from potential training inputs. Keep independent membership evidence mandatory and evaluate mixed-division signal with distinct opponent strengths. The cached audit quantified the timing trade-off and request-window sizes.
- **History and evidence.** The earlier draft proposed excluding mixed-division games from both publication and training. The owner replaced that proposal with the current distinction and approved timing, refresh, and correction policies. Membership, countability, and the mixed-division comparison remain pending. [Policy and cached evidence](docs/GAME_ELIGIBILITY.md) · Commit `f5f972a`.
- **2026-12-09 proposal.** Account for the complete independent Division I roster with documented inactive exceptions, review every discovered played-contest candidate, cap unresolved classification or countability at 0.5% per season, and require 99% reconstructed timing availability on verified Division I matchups. This is pending owner approval. The existing completion proxy and cutoff policies remain the basis for measuring the timing proposal. [Denominators and thresholds](docs/S02_QUALIFICATION.md#proposed-qualification-thresholds)
- **2026-12-09 threshold approval.** The owner approved 100% Division I roster accounting, with independently documented inactive exceptions and zero unresolved Division I reclassification or identity conflicts. Review every discovered played-contest candidate, cap unresolved classification or countability at 0.5% per season, and admit zero unresolved cases into the qualified model population. Reconstructed timing availability requires 99% for Division I games and 95% for the optional mixed-division comparison. This supersedes the threshold proposal above. [Approved denominators and thresholds](docs/S02_QUALIFICATION.md#proposed-qualification-thresholds)

## D-03 through D-06 — Open design and release decisions

| ID and status | Required decision, alternatives, and evidence |
| --- | --- |
| D-03 — Open | Choose required model inputs, point and probability formulations, cold-start and overtime semantics, interval levels, and tolerances. Candidate directions include regularized separate pace/efficiency models and calibrated empirical or hierarchical predictive distributions. The possession study validates a normalization coefficient against CBBD. It supplies no release-model approval. |
| D-04 — Open | Approve baselines, chronological folds, common target population, metrics, uncertainty, coverage and calibration thresholds, and frozen holdout procedure. Keep retrospective and strictly verified prospective evidence separate. The documented estimator-study split is development evidence. |
| D-05 — Open | Approve roles and domains for the website and app surfaces, identity and entitlement policy, platform/browser coverage, and accessibility targets. Shared client contracts and framework candidates remain proposals. |
| D-06 — Open | Approve load, response-time and availability targets, hosting and distribution, and operating cost limits. Local rehearsal and hosted operation have separate approvals. The D-02 provider quota is already approved within its own scope. |

No supersession or final owner approval is recorded for D-03 through D-06. [PRD decisions](docs/PRD.md#open-decisions)

## DATA-01 — Provisional historical possession standard

- **Status.** Owner-directed provisional standard. Use the mean of both valid team estimates from `FGA − ORB + TO + 0.44 × FTA`. Store provider-reported possessions separately and preserve nulls. Derive per-40 rates only from verified duration.
- **Rationale and alternatives.** Fixed 0.40 and 0.475 and the fitted 0.417979 were compared with 0.44. Against CBBD references, 0.44 had the best validation performance among the tested coefficients. Averaging reduced validation MAE from 1.057 to 0.907. Reference anomalies remain a limitation.
- **History and evidence.** The offline comparison in `e9bfea6` preceded the owner's provisional normalization choice recorded in `f5f972a`. Independent possession accuracy and any future imputation policy remain open. [Study](docs/POSSESSION_ESTIMATION.md) · [Normalization policy](docs/DATA_PROCESSING.md)

## DATA-02 — Protected evaluation partition

- **Status.** Approved access boundary. Development uses ending years 2017–2025; 2017–2023 and 2024–2025 were the estimator study's training and validation partitions. Ending year 2026 is reserved for separately authorized evaluation after the model and protocol freeze.
- **Rationale and alternatives.** Preserve a future model-evaluation partition and disclose prior exposure. The supplied roadmap reports an earlier aggregate coverage inspection for 2026. S01 did not reopen that season or verify the reported inspection. Aggregate coverage exposure, if confirmed, belongs in the preflight disclosure. A failed or contaminated final evaluation would require a newly approved evaluation plan and a fresh test set.
- **History and evidence.** Prior study and policy commits reserved the season, and the S01 request explicitly prohibited access. No supersession. [Holdout policy](docs/DATA_PROCESSING.md#chronological-eligibility-and-holdout) · [Future preflight](plan.md#s06--controlled-holdout-and-release-evaluation)

## DATA-03 — Exploratory model development profiles

- **Approval.** On 2026-12-09 the owner approved synthetic development and exploratory use of pinned 2017–2025 CBBD provider-proxy data under the S02 pathway. This supersedes the earlier proposed status under D-01 and removes the qualified S02 interface dependency for exploratory S03 engineering. Empirical split, cohort, baselines and metrics still require S03 approval.
- **Rationale.** The alternatives were waiting for independent qualification before all S03 work or allowing development with explicit synthetic and provider-proxy profiles. The approved profiles let chronological plumbing be tested while keeping division and countability unknown in provider-proxy runs.
- **Release boundary.** Exploratory outputs have no release eligibility. Production requires independent qualification, an approved and frozen evaluation protocol, fresh qualified training and evaluation, and separate holdout authorization. Kaggle stays separate from model fitting. [Approved pathway](docs/S02_QUALIFICATION.md#proposed-development-only-s03-pathway) · [Feature interface](docs/S03_DEVELOPMENT_FEATURES.md)

## ENG-01 — Private normalized bundles

- **Status.** Implemented and verified engineering decision within the authorized normalization task. No distinct owner approval of the file format is claimed.
- **Rationale and alternatives.** Retain the source SQLite cache and publish content-addressed JSONL bundles with file hashes and capture lineage. Separate game and team-game files meet the current offline interface and are inspectable with the Python standard library. Parquet, DuckDB, or a relational normalized store can be reconsidered when interface or workload evidence warrants a change.
- **History and evidence.** Policy `cbbd-normalization-v1` is the initial implementation. No supersession. [Bundle contract](docs/DATA_PROCESSING.md#normalized-bundles) · [S01 evidence](completed.md#s0101--historical-data-normalization)

## GOV-01 — Bounded autonomous development

- **Status.** Owner approved adoption and the local S01 commits on 2026-12-09 UTC. Subsequent sessions remain separately authorized.
- **Rationale and alternatives.** Use a bounded task queue, durable acceptance and decision records, and a verified current-state snapshot. This replaces ad hoc per-step coordination and the evolving handoff file. Sequential execution preserves dependencies and leaves owner decisions and higher-risk actions gated.
- **History and evidence.** Supersedes the `docs/HANDOFF.md` convention in `2c0ebb4` and the proposed governance sections from the supplied roadmap. Current authority and mandatory stops are in [AGENTS.md](AGENTS.md). Workflow adoption is recorded by the S01.02 commit in [completed.md](completed.md#s0102--review-checkpoint-and-workflow-adoption).

## ENG-02 — Standard-library local verification

- **Status.** Implemented and verified in the authorized S02.01 scope. No separate approval of external tooling, hosting, or repository license changes is recorded.
- **Rationale and alternatives.** Keep the existing CLI layout and the empty third-party lock. Use CPython and its standard library for local source checks and synthetic tests. Deferring a packaging migration, separate lint or type tools, and hosted CI keeps setup offline and avoids introducing dependencies unrelated to the current scripts.
- **History and evidence.** Establishes the first local CI command. No supersession. [ADR and licenses](docs/adr/ENG-02-local-python-foundation.md) · [S02.01 evidence](completed.md#s0201--reproducible-engineering-foundation)
