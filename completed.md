# BBallBayes completed work

Dates are UTC. The historical entries describe bounded deliverables verified in the local history. Their implementation does not close broader PRD requirements.

## Pre-S01 checkpoints

| ID | Completed | Original requirement | Acceptance evidence and implementation |
| --- | --- | --- | --- |
| PRE.01 | 2026-12-08 | Establish repository conventions, project mission, scope, and source-code ownership. | Repository instructions and project overview recorded in `2c0ebb4` and `43c005c`. |
| PRE.02 | 2026-12-08 | Define the MVP product requirements, acceptance criteria, and release gates. | PRD with requirement IDs, acceptance checks, and open decisions in `75698e6`. |
| PRE.03 | 2026-12-08 | Establish CBBD source strategy, provenance and chronological evaluation rules. | Source review and distinct retrospective and strictly verified evaluation protocols in `f6e7db3`. Independent qualification remains open under D-01. |
| PRE.04 | 2026-12-08 | Build private offline coverage diagnostics and the independent reference builder. | Implementation and 25 original synthetic tests in `9e73b91`. The development replay reported 165 cache hits, zero API attempts, and `no_independent_schedule`. All 52,756 provider finals had both scores. Provider possessions were positive for 100,719 of 105,512 expected team-game slots. |
| PRE.05 | 2026-12-08 | Compare conventional and fitted possession coefficients on chronological development partitions and test averaging both teams. | [Study](docs/POSSESSION_ESTIMATION.md) in `e9bfea6`. Independent SQLite calculation reproduced the validation results. At 0.44, averaging reduced validation MAE from 1.057 to 0.907 and RMSE from 1.663 to 1.495 against CBBD references. |
| PRE.06 | 2026-12-08 | Document data normalization, eligibility, timing, refresh, and correction policies under the PRD. | Policy documents and PRD linkage in `f5f972a`. See [DATA-01 and D-02](decisions.md) for provisional and approved scope and remaining gates. |

## S01.01 — Historical data normalization

**Completed 2026-12-09.** Implementation commit `f5e4768`.

**Original requirements.** Normalize only 2017–2025 from read-only cache. Produce separate versioned game and team-game data outside Git. Join reciprocal teams, preserve full lineage, quality flags, and unknown membership. Compute shared possessions at 0.44, preserve provider possessions separately, and compute per-40 metrics only with verified duration. Implement distinct verified and retrospective eligibility modes, with deterministic results, no holdout reads, and zero provider calls. [Normalization contract](docs/DATA_PROCESSING.md) · [Eligibility policy](docs/GAME_ELIGIBILITY.md)

**Acceptance evidence.**

- `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v` passed all **48 tests**, including 23 normalization tests. Fixtures cover missing and invalid counts, duplicates, corrections, mismatched opponents, overtime, nonfinal games, cache tampering, private output, the holdout guard, and verified eligibility independent of reconstructed timing.
- Two runs of `python3 scripts/normalize_cbbd.py --start-season 2017 --end-season 2025 --output-dir <private-dir>` reproduced bundle `99366f61fb5b4cc44efc6c3e50678712fa3e013ae63a4d338c8bbe6c2bff5891`. The second run reported reuse and verified the existing outputs. The raw cache was opened read-only, with identical size, modification time, and inode before and after. No API calls or ending-year 2026 reads occurred.
- An independent check matched output keys to the complete uncapped capture keys by season, checked source references against 156 development captures, recalculated every shared possession estimate, and verified file hashes, directory and dataset permissions, and duration gates. No unmatched or unresolved records were emitted to the issue log on this snapshot. A total of 72 valid finals lacked a shared estimate and retained the reason flags.
- For ending year 2025 at cutoff `2025-02-01T00:00:00Z`, verified mode admitted zero rows from contemporaneous captures. The 24-hour retrospective mode produced 4,055 shared estimates on the same cutoff. Membership remained unknown and model scope withheld in both modes.

| Ending year | Game rows | Team-game rows | Valid finals | Shared estimates | Verified durations |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2017 | 5,982 | 11,896 | 5,964 | 5,920 | 5,930 |
| 2018 | 5,987 | 11,974 | 5,968 | 5,961 | 5,937 |
| 2019 | 6,066 | 12,132 | 6,049 | 6,040 | 6,047 |
| 2020 | 5,856 | 11,712 | 5,767 | 5,767 | 5,766 |
| 2021 | 5,282 | 10,564 | 4,285 | 4,285 | 4,285 |
| 2022 | 6,387 | 12,774 | 5,966 | 5,966 | 5,966 |
| 2023 | 6,261 | 12,520 | 6,222 | 6,220 | 6,221 |
| 2024 | 6,249 | 12,498 | 6,243 | 6,241 | 6,242 |
| 2025 | 6,299 | 12,596 | 6,292 | 6,284 | 6,291 |
| **Total** | **54,369** | **108,666** | **52,756** | **52,684** | **52,685** |

## S01.02 — Review, checkpoint, and workflow adoption

**Completed 2026-12-09.** Implementation and evidence are in the unique commit with subject `S01.02: Adopt the autonomous development workflow`. Resolve its SHA with `git log -1 --format=%H --fixed-strings --grep='S01.02: Adopt the autonomous development workflow'`.

**Original requirements.** Review and checkpoint S01 normalization, verify acceptance, document runnable commands, maintain a handoff, and commit locally with explicit owner approval. Adopt the supplied roadmap and the root operating instructions, task queue, completion record, decision register, and current state. Consolidate the handoff into the current state.

**Acceptance evidence.** Reviewed the supplied plan against local branch ancestry, committed prior work, approved specifications, and the S01.01 code and evidence. The tests and private aggregate audit above passed. The remaining queue preserves S02–S12 exit gates and checks. Tasks and decisions have stable IDs, the handoff is consolidated, and documentation references resolve. Staged and final-tree audits checked for credential patterns and private dataset paths. The local checkpoint is verified with `git status --short --branch`, `git log -2 --oneline`, and `git diff --check HEAD~2 HEAD`. [Run commands](README.md#historical-data-normalization) · [Operating rules](AGENTS.md)

**S01 exit gate.** Accepted normalization and verified local checkpoint. Membership, contest countability, and independent schedule validation remain explicit prerequisites. S01 included no model tuning, holdout access, API calls, push, merge, deployment, or paid provisioning. S02.01 can start after separate authorization. S02.02 and S02.03 depend on approved reference evidence and thresholds.

## S02.01 — Reproducible engineering foundation

**Completed 2026-12-09 UTC.** Implementation and evidence are in the local commit with subject `S02.01: Establish offline engineering verification`. Resolve its SHA with `git log -1 --format=%H --fixed-strings --grep='S02.01: Establish offline engineering verification'`.

**Original requirements.** Reconcile the existing Python layout, lock dependencies, document applicable lint, test and type-check choices, establish a reproducible synthetic workflow and local CI equivalent, and record the tooling decisions and licenses. Acceptance required a clean environment installed from the manifest, tests without secrets or network access, a passing deterministic smoke test, and a Git tree free of restricted artifacts. An offline hosted-CI configuration was optional.

**Acceptance evidence.**

- A new CPython 3.10.12 virtual environment installed the locked, empty dependency set with `--no-index --no-deps --require-hashes -r requirements.txt`. `python -m pip check` found no broken requirements.
- `python tools/check.py` passed syntax, indentation and whitespace checks, confirmed the socket audit guard, and ran **49 tests** in the isolated environment. Tests use temporary synthetic data and subprocesses inherit the guard. No provider data or credentials are required.
- The new CLI smoke test verified a known 65.94-possession result and identical bundle reuse across two synthetic normalization runs. The existing reference-builder CLI test also verified byte-identical output. Source review and the staged-file audit checked for secrets and restricted data paths.
- The existing `scripts/` layout remains the executable interface. The local check requires only stdlib tools, and no static analyzer or hosted CI was added. [Exact setup and verification](README.md#local-verification) · [Engineering decision and licenses](docs/adr/ENG-02-local-python-foundation.md)

**S02 exit gate.** The engineering foundation passed. S02.02 and S02.03 remain in the queue. The documented local locations contained no approved independent membership and results snapshots, and owner-approved coverage thresholds were unavailable. Independent qualification continues to block release. The holdout, provider API, and deployment were outside this work.

## S03.01 — Dataset and feature interfaces

**Completed 2026-12-09 UTC.** The implementation and evidence are in the local commit with subject `S03.01: Build cutoff-bound development features`.

**Original requirements.** Implement point-in-time features and model-ready snapshots with explicit cutoff, strict verified mode, retrospective 12/24/48-hour rules, version selection, priors and season boundaries. Use only earlier eligible games and preserve missingness and exclusions. Keep future schedules, ending Elo, target outcomes and season-end aggregates out of predictors, and distinguish label access from features. The original dependency on the qualified S02 dataset interface was superseded for exploratory work by the owner's DATA-03 approval. Verified Division I claims still require independent qualification.

**Acceptance evidence.** The feature adapter checks the normalized bundle's manifest and game-row hash, takes a caller-specified occurrence, and carries input lineage in a separate audit section. It exposes prior-season observations separately from same-season observations and assigns no fitted prior before the S03 methodology gate. `python3 -m unittest discover -s tests -p test_build_development_features.py -v` passed all six tests covering future games, delayed boxes, corrections, changed and later-rescheduled fixtures, same-day games, unknown timing, all three retrospective delays, season boundaries, label separation, and matching input/exclusion counts. The CLI rejected a synthetic 2026 request before opening its input and generated byte-identical outputs for identical permitted inputs. `python3 tools/check.py` passed the full 61-test offline suite. No empirical fit, real 2026 read, or CBBD API call was made. [Commands](README.md#s03-development-features) · [Interface and evidence boundaries](docs/S03_DEVELOPMENT_FEATURES.md)

## S03.02 — Backtest runner and simple baselines

**Completed 2026-12-09 UTC.** The implementation and evidence are in the local commit with subject `S03.02: Validate chronological baselines`.

**Original requirements.** Implement the naive league and home-advantage baseline and the rolling team-stat baseline. Score home and away points, signed margin and total. Report standardized fold outputs, metrics, sample sizes, error distributions and coverage on the same eligible targets, with documented differences where needed. A win-probability baseline was conditional and the owner deferred it.

**Acceptance evidence.**

- `python3 -m unittest discover -s tests -p test_development_baselines.py -v` passed six tests for known-answer cumulative efficiency, venue adjustment, missing prediction accounting, timing, corrections, removals and the pre-query holdout guard. `python3 tools/check.py` passed syntax and style checks and all 67 offline tests.
- The [documented runner commands](README.md#s03-provider-proxy-baselines) produced byte-identical private reports under two distinct Python hash seeds. Report SHA-256 was `8b88abb32bf214640effe899efff000e5d5c8d2a73f586308083d1e70f5c40ce`. The reports pinned 165 cache capture records from ending years 2017–2025. The cache was read-only and no provider requests or 2025–26 partition reads occurred.
- An independent recalculation used the pinned S01 normalization bundle, verified uncapped raw schedule and team-list captures, and recomputed 68,940 retrospective forecast pairs, eligible cohorts, fold training priors, component error distributions, and zero strict coverage. At 24 hours both baselines scored all 5,726 eligible 2024 targets and all 5,764 eligible 2025 targets. The fixed cohort excluded 523 and 535 provider schedule rows respectively, including 517 and 528 outside the season-list cohort.
- The strict run yielded zero training games and zero scored targets in both folds because the snapshot's captures postdate the historical cutoffs. Strict error metrics were unavailable. The independently unqualified provider-proxy runs supply development evidence. [Approved S03.02 methodology](docs/S03_DEVELOPMENT_FEATURES.md#methodological-decisions-for-s0302)

Paired team-score MAE in points per team for the fixed retrospective provider-proxy cohorts. Coverage was 100% for both methods at all three delays.

| Ending year | Targets | Naive MAE | Rolling MAE, 12 h | Rolling MAE, 24 h | Rolling MAE, 48 h |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2024 | 5,726 | 9.343 | 8.471 | 8.482 | 8.493 |
| 2025 | 5,764 | 9.396 | 8.473 | 8.482 | 8.494 |

## S03.03 — Freeze evaluation protocol

**Completed 2026-12-09 UTC.** The evaluation implementation and owner-approved protocol are recorded in the S03.03 acceptance checkpoint.

**Original requirements.** Record owner-approved metric priorities, baselines, practical improvement margins, coverage minima, calibration criteria, correlated-game uncertainty and release procedure. Address season variation, neutral venues, overtime and early-season cold starts. Disclose prior development experiments, preserve the independent data gate, and hash an executable metric and split configuration before protected evaluation.

**Acceptance evidence.**

- The owner explicitly approved D-04. [Validation specification](docs/VALIDATION_SPEC.md) records the same-target comparison, coverage and promotion criteria, paired seasonal blocks and sensitivity, calibration, reproducibility, and one-shot holdout procedure. `sha256sum docs/validation_config.json` returned `2ae0ab81ee56e7a18c10888864a947e50b4443feb85f1b48c212887e4763356c`.
- The evaluator scores private development artifacts against a separately hashed cohort, counts omitted forecasts, compares applicable frozen references, calculates the point and probabilistic gates, and exports a reliability diagram. The freeze command hashes the model specification, parameters, fold-training manifest, references, seeds, evaluator, timing code and metric configuration. Neither command can authorize holdout access. No candidate or holdout freeze for S06 was executed.
- `python3 -m unittest discover -s tests -p test_evaluate_development.py -v` passed nine tests. Cases cover deterministic 10,000-draw bootstrap results, pooled improvement with an interval spanning zero, a deteriorating season, omitted forecasts, strongest-reference selection, known Brier/log loss/CRPS and interval calibration, protected partition rejection, strict evidence, freeze hashes and deterministic private reports. `python3 tools/check.py` passed all 76 offline tests.
- The pinned S03.02 provider-proxy report was replayed with a copy of the rolling forecast as a control. The evaluator retained all 11,490 cohort targets in each timing mode, selected rolling as the strongest applicable reference at all three retrospective delays, and returned zero relative improvement and a [0, 0] interval for each bootstrap sensitivity. An independent fold-weighted recalculation matched pooled rolling MAE. Strict mode still had zero forecasts and no applicable reference. No control passed promotion and no new model was fitted.
- D-07 and D-08 record the shared technical architecture and intended-use safeguards. Data qualification, licensing, scientific verification and separate deployment approval govern the technical roadmap. [Operating instructions](AGENTS.md) · [Technical roadmap](plan.md#technical-roadmap-and-feasibility)

**S03 exit gate.** Confirmed reproducible baselines and approved executable development validation. No 2025–26 holdout access, provider requests, product launch, or post-MVP implementation occurred. S04 design and execution require separate owner authorization. S02 independent qualification, fresh qualified evaluation and explicit release authorization remain mandatory.

## S04 — Mathematical design proposal checkpoint

**Prepared and verified 2026-12-09 UTC.** The proposal and evidence are in the local commit with subject `S04: Propose mathematical design for opponent-adjusted forecasts`. S04.01–S04.03 remain pending in the plan.

**Scope.** Prepare the owner-reviewable D-03 design for simultaneous opponent-adjusted offense, defense and pace. Compare links, venue effects, recency, transition and pooling policies. Specify leakage-safe tuning, frozen baseline comparisons and compatibility with Bayesian, simulation, player-level and ensemble extensions. Preserve qualification and stop before empirical fitting.

**Verification evidence.** Checked the proposal against the frozen S03 protocol and its implementation records. `sha256sum docs/validation_config.json` matched the approved digest `2ae0ab81ee56e7a18c10888864a947e50b4443feb85f1b48c212887e4763356c`. An independent synthetic arithmetic check verified opponent-defense direction, neutral swap, additive venue margin and total, reciprocal multiplicative venue effects, a bipartite non-identification example, the quasi-loss minimum at the arithmetic mean, and the grid size. Checked local documentation links and `git diff --check`. `python3 -m unittest discover -s tests -p test_evaluate_development.py -v` passed 9 tests. `python3 tools/check.py` passed the full 76-test offline suite.

**Approval gate.** The design awaits owner approval, including venue scale and exploratory profile scope. This checkpoint involved no model implementation, empirical fit, private cache reads, provider API calls or holdout access. [Proposal and approval items](docs/MODEL_SPEC.md#9-owner-approval)

## S04.01 — Independent team ratings

**Completed 2026-12-09 UTC for the approved exploratory profiles.** The implementation and evidence are in the local commit with subject `S04.01: Implement and benchmark opponent-adjusted ratings`.

**Original requirements.** Implement opponent-adjusted offensive and defensive strength and pace, with regularization, identifiability constraints, recency/prior policy, explicit cold-start behavior and as-of updates. Include an optional distinct non-D-I program/season strength variant only when membership and countability are verified. Avoid unidentifiable mixed-division effects; use documented shrinkage or flag unavailable.

**Original acceptance checks.** Synthetic schedule demonstrates directionally correct opponent-strength adjustment, ratings are identifiable and deterministic, no future data, team changes and sparse opponents handled, convergence and constraints verified. Compare D-I-only vs mixed-training variants on identical D-I validation targets.

**Acceptance evidence.**

- `python3 -m unittest discover -s tests -p 'test_s04*.py' -v` passed nine tests. Fixtures checked offense adjustment against a tougher opponent at the same raw scoring rate, defense and pace direction, disconnected rank and venue fallback, cold carryover and entrants, positivity over unplayed pairs and rating displays, independent finite-difference stationarity, cutoff eligibility, corrections and removals, reschedules, the full grid and coverage floor, and rejection before protected cache access. Positive ridge gives uniqueness where the game graph alone leaves effects unidentified.
- The native solver build passed with warnings treated as errors. `python3 tools/check.py` passed all 85 offline tests. The nine frozen evaluator tests and the unchanged configuration digest `2ae0ab81ee56e7a18c10888864a947e50b4443feb85f1b48c212887e4763356c` checked out.
- The [benchmark command](README.md#s04-point-models) verified the S03 capture pin for the earlier prefix and inner seasons. Four recipes per season covered all 5,597 ending-year 2019 targets and all 5,715 ending-year 2023 targets. Full replay took 0.47–2.43 seconds per recipe and fold, with prefix fitting taking 0.06–0.49 seconds. Across 41 spread-out cutoffs per recipe and fold, the largest warm/cold score difference was 0.000027 points. The benchmark estimated 787 core-seconds for all 270 recipe-fold fits at the slowest observed fit and replay rate, excluding cache load, archive serialization and multiworker contention. The full grid and the approved `1e-8` primal and `1e-6` first-order tolerances were retained.
- The qualified Division I-only versus mixed-training comparison is deferred per the owner's Section 9 approval until independent membership and countability are available. All empirical benchmarks used provider-proxy inputs. [Design and qualification boundary](docs/MODEL_SPEC.md#9-owner-approval)

## S04.02 — Pregame score model

**Completed 2026-12-09 UTC for the approved exploratory profiles.** The implementation and evidence are in the local commit with subject `S04.02: Validate locked point models on frozen development cohorts`.

**Original requirements.** Fit candidate simple linear/regularized models with a separate possession forecast and offensive/defensive points-per-possession components; combine them into coherent home and away expected scores. Define feature transformations and fit parameters on eligible training data only. Include score, signed margin and total output.

**Original acceptance checks.** Scores finite/nonnegative, margin = home − away, total = home + away, home/away/neutral symmetry checked where applicable; test known-answer fixtures, overtime policy and cold starts; report MAE/RMSE/bias by fold vs baseline, coverage and season slices. No holdout access.

**Acceptance evidence.**

- Rebenchmarked the final runner before tuning. The full 54-recipe grid emitted and hashed 1,407,078 chronological forecast rows across all five inner folds. Coverage was 100% for each recipe and the common set in each season. The `selection.json` SHA-256 `deb7156337f558e625d2ef6986619ba79c67e517f4ca546121fa0b090519b6a2` locked the additive winner and multiplicative challenger before outer access. Both used expanding weights, 0.8 carryover and ridge 4.
- Retrospective results used the exact S03 cohort of 5,726 and 5,764 games by season, with zero forecast omissions across both links and all three delays. At 24 hours, additive pooled paired-score MAE was 8.14870 versus rolling's 8.48230. Relative improvement was 3.93299% with the 14-day 95% interval [2.79192%, 5.40122%]. The model improved in both seasons and passed the frozen exploratory point criteria. The multiplicative diagnostic improved 4.17948%. It retained its challenger status. Strict coverage was zero because the pinned cache supplied no contemporaneous historical input evidence. The 2025–26 partition stayed protected.
- The private evaluator and diagnostic artifacts contain own and common scored sets, forecast margin and total, component MAE/RMSE/bias, missingness, venue, overtime, phase and cold-start slices, anchor drift, and pace–efficiency residual covariance and bias terms. The independent audit recalculated per-season and pooled scores, all 7/14/28-day bootstrap intervals, and paired-label score bias and covariance, and reproduced the locked outer predictions from the archived inputs. The frozen evaluator CLI independently matched the primary and strict reports.
- The [documented benchmark, tune, outer and independent audit commands](README.md#s04-point-models) passed. The 11 targeted S04 tests, nine frozen evaluator tests, all 87 offline tests, empty-lock offline install, and dependency check passed. The native build treated warnings as errors. The frozen evaluator and validation configuration match S03.

## S04.03 — Point-model evidence checkpoint

**Prepared and verified 2026-12-09 UTC.** The evidence is in the local commit with subject `S04.03: Record point-model evidence for the owner exit gate`. The owner's candidate decision remains open in the plan.

**Evidence.** Recorded the formulas, assumptions, full-grid sensitivity, training manifests, advance selection lock, component errors, overtime and cold-start slices, anchor drift, and residual covariance diagnostics. The independent audit recalculated selection from all 1,407,078 inner forecast rows, reproduced 91,920 outer rows under a second hash seed and checked the full cold replay, seasonal and pooled scores, block intervals and score-bias decomposition. The 341-file private archive passed checksum verification after transfer to its durable local directory. Its manifest digest is `77da302ca1659f87a69e038344cf505c5cd4c60a0290bbac4d080022d98e9109`. The additive recipe is recommended for owner review under D-03. The D-04 result is exploratory. Independent data qualification, fresh qualified evaluation and explicit holdout authorization still govern progression. [Report](docs/S04_POINT_MODEL_RESULTS.md) · [Decision register](decisions.md)

## S04.03 — Document point-model candidates

**Completed 2026-12-09 UTC.** Owner approval and its evidence are recorded in the local commit with subject `S04.03: Record owner adoption of the development champion`.

**Original requirements.** Capture formulas, assumptions, hyperparameters, sensitivity analysis, training manifests and limitations. Recommend candidates based on approved validation rules and keep model training artifacts private.

**Acceptance evidence.** The earlier evidence checkpoint independently reproduced the key aggregates, checked chronological access, and preserved a verified private archive. The owner accepted the inner-selected additive recipe with expanding weights, 0.8 retention and ridge 4 as the development champion, and retained the multiplicative recipe as challenger. Both outer seasons remain exposed development evidence. The S04 exit gate is satisfied within development scope. Independent qualification, fresh qualified evaluation, and separate release and holdout approvals remain mandatory. [Audit checkpoint](#s0403--point-model-evidence-checkpoint) · [Owner decision](decisions.md#d-03-through-d-06--open-design-and-release-decisions)

**Checkpoint verification.** `git diff --check`, the frozen configuration hash, the nine targeted evaluator tests and all 87 tests in `python3 tools/check.py` passed. The evaluator, validation protocol, configuration and S03 reference runner matched `bbd0a1e`. This acceptance used the existing recorded evidence.

## S05 — Mathematical design proposal checkpoint

**Prepared and verified 2026-12-09 UTC.** The design and verification record are in the local commit with subject `S05: Propose the joint probabilistic forecast design`. S05.01–S05.03 remain pending at the owner design gate.

**Scope.** Prepared a probabilistic residual reference and ablation, a joint hierarchical full-game likelihood and priors, modular chronological fitting, aleatoric and epistemic uncertainty, posterior predictive simulation and calibration, an overtime alternative, league-drift diagnostics, and a staged CPU and accelerator benchmark plan. Preserved the adopted S04 development champion, prior exposure disclosures, qualification and the protected holdout. [Proposal and approval choices](docs/S05_PROBABILISTIC_DESIGN.md#8-owner-decisions-and-implementation-gates)

**Verification evidence.** Independent synthetic arithmetic checked residual lattice mass and side symmetry, Poisson no-tie normalization and win complements, score covariance and margin and total variances, the lognormal pace–rate covariance identity, and the predictive draw storage estimate. Local document links and `git diff --check` passed. The S03 evaluation protocol, config, evaluator and baseline runner and the approved S04 mathematics were byte-identical to `bbd0a1e`. The frozen config digest was `2ae0ab81ee56e7a18c10888864a947e50b4443feb85f1b48c212887e4763356c`. Nine targeted evaluator tests and all 87 offline regression tests passed.

**Approval gate.** The proposal is awaiting owner approval before implementation or empirical fitting. This checkpoint used documented S04 aggregates and synthetic arithmetic. The private cache, archived forecast rows and 2025–26 holdout stayed unopened.

## S05.01 — Predictive distribution preflight checkpoint

**Prepared and verified 2026-12-09 UTC.** The implementation and evidence are in the local commit with subject `S05.01: Verify conditional inference and record the replay blocker`. S05.01 remains open in the plan. Its full posterior and chronological acceptance checks, and the dependent S05.02–S05.03 work, remain pending.

**Verified scope.** Implemented the no-tie predictive score law, paired and independent residual primitives, explicit separation of the S04 point pair and residual distribution mean, a compiled conditional HMC kernel, and preflight diagnostics for precision, rank, prior sensitivity, count behavior and replay sizing. Eight S05 tests, nine frozen evaluator tests, all 95 offline tests, native build, and CUDA kernel parity passed. The Julia SVD and count comparison ran with the installed Julia runtime. Single- and four-worker CPU results reproduced the chain diagnostics exactly. The private archive preserves the pilot outputs and benchmark manifest. [Commands](README.md#s05-probabilistic-preflight) · [Results and limitations](docs/S05_PREFLIGHT_RESULTS.md)

**Stop condition.** On the measured host the full retrospective schedule projects to 9.64 wall-hours per prefix draw, before fitting the fold prefixes, forecasting, scoring and archiving. The wider-prior conditional probe remained outside the convergence requirement on extended runs. No full replay or inference substitution was made. Owner authorization of the reference compute path or a separately benchmarked approximation study is required. The frozen evaluator, S04 champion and independent qualification requirements stand. Ending year 2026 stayed protected.


## S05 bounded computational study

**Verified 2026-12-09.** Commit subject `S05.01: Benchmark bounded conditional inference alternatives`. The owner requested a bounded study preserving the approved probability model and HMC, the frozen D-04 cohort and thresholds, and the 2025–26 holdout. The package resolved bounded HMC mixing, proposed and applied approximation thresholds, compared numerical marginalization, Laplace, VI and SMC, and measured throughput, memory, ESS, numerical error and projected full-cohort resources. The evidence includes CPU worker, compiled kernel, Julia and available archival GPU comparisons and a recommendation for Live and Courtside architecture. Targeted S05 and evaluator tests, all 97 offline tests, strict native builds, and numerical and seeded parity checks passed. S05.01 remains queued because the full modular replay is outside this session. [Evidence](docs/S05_COMPUTE_RESULTS.md) · [Verification commands](README.md#s05-bounded-compute-study)

## S05.02 — Independent paired residual benchmark track

**Verified 2026-12-09.** Commit subject `S05.02: Evaluate the paired residual reference and propose a tractable Bayesian pathway`. The owner authorized evaluation of the paired residual probability reference independently of the hierarchical candidate. Three mode-matched earlier banks were fixed before scoring the unchanged 2024 and 2025 cohorts. The locked S04 point pair, strict-mode missing denominator, independent diagnostic, D-04 evaluation, independent qualification and protected holdout were preserved. Verification includes seeded exact-draw replay, parity with the frozen score evaluator, an independent aggregate score audit, 13 S05 tests, nine frozen evaluator tests and all 100 offline regressions. S05.02 still requires a later candidate comparison. The revised Bayesian working model is proposed for owner approval. [Evaluation evidence](docs/S05_RESIDUAL_RESULTS.md) · [Commands](README.md#s05-paired-residual-evaluation) · [Architecture proposal and local study lineage](docs/S05_REVISED_PATHWAY.md)

## GOV-03 — Public synchronization preparation

**Verified 2026-12-09 UTC.** Commit subject `GOV-03: Prepare public source tree and document the history approval gate`. The owner authorized local preparation and private backups. The strategy and owner log are outside version control. The public tree retains technical scope, scientific and institutional independence safeguards, access-rights requirements, and intended-use policy.

**Acceptance evidence.** Two independently restored bundles matched their original refs and reachable commit sets. The private snapshot and document checksums verified, and the existing local Codex permission rules retained the same content digest. Both publishing workspaces use the verified GitHub noreply identity. Checked the reviewed index for known sensitive values, database and artifact staging paths, and internal links. All 100 offline tests passed in a checkout without private documents. The frozen evaluator, metric configuration and model code did not change. Removing an internal link changes the byte-pinned S04 specification for archive verification, so historical replay continues to use the exact archived source tree.

**Exit gate.** The owner reviews the scoped redaction and synchronization proposal. Original history and local refs are preserved. The history rewrite, first synchronization, standing push authority and branch protection changes await approval. [Publication plan](docs/PUBLIC_SYNC_PLAN.md) · [Local verification](README.md#local-verification)

## GOV-03 — Verified sanitized publication history

**Verified 2026-12-09 UTC.** Commit subject `GOV-03: Verify sanitized history and record synchronization rules`. The owner approved public name attribution, noreply email, the isolated redaction scope and standing development-branch synchronization. The one sanitized development branch is the initial publication candidate. Remote `main` remains unchanged and the first push remains at a separate owner gate.

**Acceptance evidence.** Independently verified GitHub branch and tag refs, pull requests and releases. The isolated rewrite preserved 29 source commits in order, author and committer names and dates, and unchanged non-document content. Four owner email headers were normalized in two commits. The initial commit and its signature bytes were unchanged. Review of the mapped snapshots found no remaining tracked disclosure or unresolved licensing issue. The frozen evaluator and scientific data pins were preserved. All 100 offline tests passed with private owner files absent. Original history, exact source trees, owner documents and the commit map were verified in private local recovery. [Publication checks and standing rules](docs/PUBLIC_SYNC_PLAN.md)

## S05.03 — Revised Bayesian component calibration specification

**Verified 2026-12-09 UTC.** Commit subject `S05.03: Specify Bayesian component calibration for owner review`, based on `74404b7`. The authorized specification covers the joint component posterior, full-game integer score law, fair tie allocation, neutral symmetry, earlier covariance and coefficient partitions, priors and diagnostics, direct win-tail integration and export checks, score-only coverage, and measured compute gates. The original candidate recommendation requirements remain in the plan. [Specification](docs/S05_COMPONENT_CALIBRATION_SPEC.md) · [Remaining work](plan.md#s0505-candidate-disposition)

**Verification.** Independent synthetic arithmetic checked prior-penalized posterior normal equations and predictive leverage (variance multiplier $221/198$ for the toy design), signed covariance and the bivariate projection, integer cell mapping, total mass and side exchange, the tie contribution to means, lognormal remainder bounds and float64 win-complement loss. The four-by-four finite lattice check had tie mass $7/24$ and home-win probability $31/48$. The 13 S05 tests and nine frozen evaluator tests passed using `python3 -m unittest discover -s tests -p 'test_s05*.py' -v` and `python3 -m unittest discover -s tests -p test_evaluate_development.py -v`. All 100 offline regressions passed using `python3 tools/check.py`. Checked changed links, `git diff --check`, `git fsck --full --no-dangling`, and the frozen validation config digest `2ae0ab81ee56e7a18c10888864a947e50b4443feb85f1b48c212887e4763356c`.

**Exit gate.** Owner mathematical approval is pending before implementation, fitting, precision benchmarks or replay. The session used repository specifications, existing public-safe evidence and synthetic checks. The S04 champion and its archived evidence, paired residual benchmark, D-04 and compiled hierarchical HMC reference are retained. Ending year 2026 remained protected.

## S05.04 — Bayesian component calibration implementation and preflight

**Verified 2026-12-09 UTC.** Commit subject `S05.04: Implement and verify Bayesian component calibration`. Started from published `8fe7fa2` under explicit owner approval. Implemented the conjugate joint law, direct score means and both win tails, no-tie seeded integer draws and checked numerical and representation limits. Verified in the three 2023 retrospective modes, preserving the frozen S04 point model, paired benchmark, compiled HMC reference and D-04 evaluator.

**Acceptance evidence.** All 15 independent 256-bit reference comparisons, the 76-fixture draw pilot, all 17,145 deterministic preflight exports, and six measured full CPU workload runs passed their numerical or computational checks. The draw pilot pinned 32,768 draws and every benchmark run produced the same packed draw and score digests. All eight new component tests and all 108 offline regression tests passed in the staged snapshot. The native stress suite also passed with undefined-behavior sanitization. The core commands were `python3 -m unittest discover -s tests -p test_s05_component.py -v`, `python3 tools/check.py`, the strict C++17 build and the six `python3 -m scripts.run_s05_component` stages in the README. Checked `git diff --check`, Git object integrity, artifact digests and unchanged frozen sources. [Measured results](docs/S05_COMPONENT_CALIBRATION_RESULTS.md) · [Commands](README.md#s0504-component-calibration-preflight)

**Exit gate.** Diagnostics flagged the cold-start and realized duration groups and overcoverage of the 80% margin interval. Stop for owner review before the outer development comparison. The 2024 and 2025 outer replay and protected holdout stayed outside this session.

## S05.05 — Frozen outer development evaluation

**Verified 2026-12-09 UTC.** Commit subject `S05.05: Evaluate frozen Bayesian component calibration`, based on published `b941760`. Owner authorized only the 2024–2025 retrospective comparison. Frozen parameters, source and evaluation settings preceded candidate issues and outcome scoring. All 11,490 fixtures per delay were scored and retained, with no missing forecasts. Compared the unchanged S04 champion and paired residual benchmark using D-04. Recorded point, probability, interval and subgroup evidence, bootstrap uncertainty, and a model card and redesign recommendation. [Results](docs/S05_OUTER_EVALUATION_RESULTS.md) · [Model card](docs/S05_COMPONENT_MODEL_CARD.md)

**Acceptance evidence.** The initial four-worker run exceeded 2 GiB aggregate RSS. A fresh-worker adapter replay passed in 125.4 seconds and 804 MiB, with all 540 draw hashes, issued records and statistical results reproduced. The 540 candidate and 12 benchmark raw-draw parity probes, calibrated export and numerical guards, independent aggregate and bootstrap audit, manifest checks, three targeted adapter tests and all 111 offline regressions passed. The candidate missed statistical promotion in all three modes. Ran the strict native build, `python3 -m scripts.s05_outer_evaluation freeze` and `run` with the pinned archives, `python3 -m unittest discover -s tests -p test_s05_outer_evaluation.py -v`, `python3 tools/check.py`, and Git integrity and publication checks. [Commands](README.md#s0505-frozen-outer-development-evaluation)

**Exit gate.** Owner reviews the redesign recommendation. The S04 champion, paired benchmark, compiled HMC research reference and D-04 criteria are preserved. The 2025–26 holdout stayed protected.

## S05R.01 — Roster-aware architecture and data feasibility

**Verified 2026-12-09 UTC.** Commit subject `S05R.01: Assess roster-aware forecasting feasibility`, based on `ddfb852`. Record the owner's rejection of `bayes-component-calibration-v1`, archive the frozen comparison, and retain the S04 and paired residual controls. Inventory player, roster, playing time, game-state, foul, experience, coach and development data using existing development cache evidence and authorized documentation. Compare four mathematical phases and propose corresponding roadmap gates. The study records rights, temporal and identity limits, conditional cost and storage estimates, leakage and statistical controls, and staged compute checks. [Feasibility study](docs/ROSTER_AWARE_FEASIBILITY.md) · [Roadmap](plan.md#s05r--roster-aware-forecasting-research)

**Acceptance evidence.** Read-only SQLite inventory covers 165 development captures and confirms the absence of player-side endpoint captures. Verified the freeze and all 560 members of the private S05.05 archive against the pinned SHA-256 evidence manifest. A private disposition index locates the original archives and the initial memory-limit run without duplicating them. Checked retained comparative results against the archived reports, validated the study's inventory and planning arithmetic, and ran `env -u CBBD_API_KEY python3 tools/check.py` with all 111 offline regressions passing. Verified local links, `git diff --check`, `git fsck --full --no-dangling` and the unchanged `sha256sum docs/validation_config.json`. No new provider requests, model fits or holdout reads.

**Exit gate.** Stop for owner review of S05R.02. The proposed data audit and all modeling experiments require separate authorization.

## S05R.02 — Prepare the player-box, roster and identity acquisition pilot

**Verified 2026-12-09 UTC.** Commit subject `S05R.02: Prepare player-box and roster acquisition pilot`, based on published `cbbf4c5`. Record owner approval of the phased S05R roadmap. Specify the pre-portal, early-portal and recent development panel, exact endpoint parameters, expected attempts and hard caps, field and coverage gates, player-to-team reconciliation, longitudinal identity checks, historical cutoff evidence, experience and transfer limits, source rights and revision accounting. Identify additional evidence needed for foul attribution, competitive-state estimates, coach histories and system familiarity. [Pilot plan](docs/S05R_ACQUISITION_PILOT.md) · [Roadmap approval](decisions.md#d-03--roster-aware-research-roadmap)

**Acceptance evidence.** Two independently computed read-only cache counts, using Python deduplication and SQLite windowed deduplication, agreed on 1,197 team-games across the 36 team-seasons. Recomputed the 54 cutoff slots, 98 planned and 110 capped attempts, 48 attempts of conditional project slack and 512 MiB storage ceiling. The cache schema lacks remaining-quota headers and the local replay reported a null balance. The live shared balance and project headroom require verification after authorization. Reviewed request shapes against public API source on GitHub and checked local links. The offline environment install and dependency check, `env -u CBBD_API_KEY python3 tools/check.py` (111 tests), `git diff --check`, and `git fsck --full --no-dangling` passed. The `sha256sum docs/validation_config.json` was identical to the accepted D-04 pin. No provider calls, additional datasets, subscriptions, empirical model fitting or holdout reads were part of the planning session.

**Exit gate.** Owner approval of scope, field gates and budget precedes any acquisition. The authorized GitHub branch preflight matched `cbbf4c5`. Git transport could not resolve `github.com`, so synchronization of the new checkpoint is pending.

### S05R.02 — Freeze the approved panel and record the acquisition stop

**Verified 2026-12-10 UTC.** Checkpoint subject `S05R.02: Freeze approved pilot panel and record preflight stop`, based on published `7a95258`. This work package records the approved Texas A&M panel, unchanged qualification gates, bounded official-source authorization and the provider preflight blocker. The parent acquisition task remains open. All three seven-day sentinel repeats remain pending for a separately initiated session. [Approved protocol](docs/S05R_ACQUISITION_PILOT.md) · [Preflight evidence](docs/S05R_ACQUISITION_PREFLIGHT.md)

**Acceptance evidence.** The [offline freeze command](README.md#s05r02-offline-panel-freeze) and an independent SQLite JSON extraction agreed on 1,194 final team-games, matching cached team boxes and 54 cutoff selections. The full offline regression command `env -u CBBD_API_KEY python3 tools/check.py` passed 111 tests. The D-04 SHA-256 pin, `git diff --check` and Git object integrity were verified. Acquisition attempt and spending totals were zero.

### S05R.02 — Persist the request ledger and reconcile available preflight evidence

**Verified 2026-12-10 UTC.** Checkpoint subject `S05R.02: Record request ledger and unresolved acquisition gate`, based on synchronized `e36d470`. The work package establishes a persistent private request ledger, reconstructs the evidenced December lower bound and separates account charges from project attempts and commitments. The resumed account check exited before transport because the execution process lacked the credential. The acquisition task stays open pending the authenticated result and dated bounds on unrecorded attempts and outstanding commitments. [Resumed preflight](docs/S05R_ACQUISITION_PREFLIGHT.md#resumed-preflight-from-e36d470)

**Acceptance evidence.** The [preflight commands](README.md#s05r02-private-request-ledger-and-account-check) passed four targeted tests and 115 offline regressions from a clean source snapshot. The regenerated frozen panel matched its private manifest byte-for-byte. The D-04 SHA-256 pin, Git object integrity and staged whitespace checks passed. The private ledger contained zero live attempts and the pilot spent $0. All three sentinel repeats are pending.

### S05R.02 — Prepare the owner-operated acquisition runner

**Verified 2026-12-10 UTC.** Checkpoint subject S05R.02: Prepare gated owner acquisition runner. The owner's authenticated dashboard evidence is in the private ledger directory. The runner ties budget, rights and entitlement evidence to approved initial requests and reserves capacity for the separately initiated sentinel repeats. Budget approval for live acquisition still requires dated bounds on unrecorded attempts and outstanding commitments. [Owner execution and verification](README.md#s05r02-owner-operated-initial-acquisition)

**Acceptance evidence.** The frozen manifest reproduced byte-for-byte. The full offline regression command passed 124 tests, including the simulated initial request grid, cache reuse, strict budget and storage stops, one bounded retry, player-box split coverage, quarantine and credential handling. The real offline command stopped on incomplete owner evidence with zero provider requests. Git object integrity, staged publication checks and the D-04 pin passed. Initial acquisition, supplemental source review and qualification remain pending.

### S05R.02 — Adopt the Tier 6 acquisition policy and prepare the historical strategy

**Verified 2026-12-10 UTC.** Checkpoint subject S05R.02: Adopt Tier 6 acquisition budget and historical strategy, based on published 5d76ecb. The approved 400,000-attempt project ceiling supersedes the original 500-attempt ceiling. The owner-confirmed dashboard balance and historical usage tally were updated separately in private evidence. The runner verifies known tier contracts, six-digit balance headers and other ledger reservations while preserving the frozen pilot scope and limits. The legacy coverage diagnostic rejects unapproved years before cache or network access. [Strategy and owner review gate](docs/CBBD_TIER6_ACQUISITION_STRATEGY.md)

**Acceptance evidence.** The offline command env -u CBBD_API_KEY python3 tools/check.py passed 127 tests, including a paid-tier simulation with historical usage independent of remaining calls, cross-job budget accounting, tier mismatch and partition guards. The private frozen-panel verification reproduced the original manifest. The validation configuration SHA-256, model controls, Git objects and publication diff were checked. The private request ledger confirms zero provider attempts from this session. Comprehensive backfill, older-era research, prospective operations and model fitting remain pending.

### S05R.02 — Audit the frozen player-box and roster pilot

**Verified 2026-12-10 UTC.** Checkpoint subject S05R.02: Audit the frozen player box and roster pilot, based on published 01edb5c. Reconciled the owner's private acquisition manifest, request ledger and 94 accepted data captures. Audited the frozen 1,194 final team-games, 36 team-seasons and 54 cutoff slots. Recorded each approved gate, program flags, the 2018 NIT duration exception, provider-key continuity, optional source attribution and independent evidence gaps. Comprehensive acquisition is recommended for deferral pending owner review and remediation. The three sentinel repeats remain pending. [Qualification results](docs/S05R_QUALIFICATION_RESULTS.md)

**Acceptance evidence.** The [offline qualification command](README.md#s05r02-offline-qualification) reproduced the private report byte-for-byte. An independent SQLite calculation matched the per-season coverage, starters, scoring, minutes diagnostics, fouls and roster joins. The full offline command passed 130 tests. The D-04 SHA-256 pin, Git object integrity and staged publication security checks passed. No CBBD requests, protected-season access or empirical model fitting occurred during the audit.

### S05R.02 — Prepare comprehensive historical player-box and roster acquisition

**Verified 2026-12-10 UTC.** Checkpoint subject S05R.02: Prepare comprehensive historical player and roster capture, based on published a2ef000. Recorded the owner's research and qualification scope while retaining the execution gate. The offline plan pins 2017–2025, 52,756 provider finals, 5,925 program-season IDs and 72 reusable pilot captures. Proposed limits are 5,000 attempts and 10 GiB. The owner runner implements immutable capture and resume accounting, bounded fallback and scope stops. The paired offline audit measures roster and box reconciliation, namespace persistence and leakage-resistant prior-appearance proxies. [Scope, evidence and gate](docs/S05R_HISTORICAL_ACQUISITION.md)

**Acceptance evidence.** The [offline preparation command](README.md#s05r-historical-research-acquisition) reproduced the frozen plan and verified its exact reference versions. The 54-slot pilot replay demonstrated the first-game cold start without inferring roster availability. The provider contract reviewed did not establish minutes precision. The research audit reuses the independently documented NIT period handling. The offline regression suite passed 139 tests, including synthetic owner execution, same-query resume, quota stops, scope protection and cutoff-local identity conflicts. D-04, archived benchmarks and the protected holdout were preserved. No acquisition, sentinel replay or empirical fit occurred.

### S05R.02 — Independently verify the historical capture and offline audit

**Verified 2026-12-11 UTC.** Checkpoint subject `S05R.02: Verify historical acquisition and correct audit reconciliation`, based on published `fdc0d0a`. Independently reconcile the 375 historical attempts, frozen coverage and reconciliation denominators, hashes, storage utilization, missing rosters, minutes and identity transitions. Preserve the original report and raw evidence, and correct confirmed audit defects within the approved thresholds. [Results and owner review gate](docs/S05R_HISTORICAL_ACQUISITION.md#verified-historical-capture-and-offline-audit)

**Acceptance evidence.** The original offline command at the acquisition checkpoint reproduced the private v1 report byte for byte. The [corrected CLI with a new private report name](README.md#s05r-historical-research-acquisition) produced v2. A separate read-only checker reconstructed all seasons from the request ledger and pinned cache bodies. It verified the exact plan and approval lineage, 373 retained historical bodies, 165 cache pins and 72 pilot reuse bodies, and matched the aggregate coverage, reconciliation, signed differences and longitudinal counts. Player foul validity and team-side reconciliation now retain their separate thresholds and populations. The historical figures were reproduced with 103,671 of 105,512 exact team foul comparisons. The 10 targeted tests, all 140 clean-checkout offline regressions, frozen D-04 pin, documentation links, `git diff --check`, staged disclosure audit and `git fsck --full --no-dangling` passed. [Current checkpoint](system_state.md)

**Exit gate.** Owner review of the corrected evidence. Data remain retrospective research material. The verification commit is local under GOV-03.

## S07.P01 — Specify prospective CBBD acquisition

**Verified 2026-12-12 UTC.** Checkpoint subject `S07.P01: Specify prospective CBBD acquisition`, based on published `9c1d99ef2203c080478b2c13e79d5e2410cd4988`. Design a persistent, restart-resilient ending-year-2027 collector on the System76. Verify the public provider contracts and terms, document cadence and resource estimates for each family, preserve exact-version capture evidence, reuse shared quota controls, and isolate protected 2026. Define owner-controlled activation, monitored recovery, acceptance checks and separate historical, prospective, qualification and model gates. [Architecture](docs/PROSPECTIVE_ACQUISITION_SPEC.md)

**Acceptance evidence.** Reviewed provider route, tier, coverage, quota and rights references and systemd 249 timer behavior. Recomputed 16,700 planned peak calls, 20,040 attempts with contingency and about 1.05–3.11 GiB of raw monthly data. Verified calendar parsing with `systemd-analyze calendar '*-*-* *:00/15:00 UTC'`. The documented offline setup and `python tools/check.py` passed all 140 synthetic tests. The D-04 config SHA-256 `2ae0ab81ee56e7a18c10888864a947e50b4443feb85f1b48c212887e4763356c`, DATA-02, code, benchmark specifications and historical qualification findings were preserved. The changed documentation links, staged disclosure audit, `git diff --check` and `git fsck --full --no-dangling` passed. [Verification commands](README.md#prospective-acquisition-architecture)

**Exit gate.** Owner architecture review. The design is proposed. Live endpoint behavior and workstation recovery remain for separately authorized verification. Git transport is blocked in the sandbox. [Current checkpoint](system_state.md)

## S07.P02 — Offline prospective acquisition foundations

**Verified 2026-12-12 UTC.** Checkpoint subject `S07.P02: Implement offline prospective acquisition foundations`, based on published `c1eec84c4277772a28be0042e5cc039e221a7a6f`. The owner accepted S07.P01 with a two-hour active-season schedule, durable dedicated checkout and explicit unattended, priority and peak-load tests. The offline foundations implement typed request validation, kernel role confinement, the shared ledger and lock migration, quota reservations, due-slot recovery and immutable versioned capture. [Reviewed design and verification boundaries](docs/PROSPECTIVE_ACQUISITION_SPEC.md#offline-foundations-and-verification)

**Acceptance evidence.** Verified the 400,000-attempt ceiling, known-versus-unknown shared commitments, recurring `/info`, UTC reset guard, legacy lock contention and SQL fence with disposable fixtures. Verified zero sends for rejected selectors or unknown game IDs, no redirect follow, and zero protected sentinel reads under real Linux Landlock and seccomp. Covered seven process-kill boundaries, exact A→B→A and identical recaptures, inclusive splits, rejection of mixed scopes, bounded quarantine without as-of evidence, corrupted-object detection and byte-identical restore. The dispatcher ran a 48-hour outage simulation and a 2,160-request peak-day queue scenario with all priority slots. Independently recalculated 16,948 peak calls, 20,338 attempts including contingency and 1.15–3.48 GiB of raw monthly data before deduplication.

**Verification commands and limits.** The targeted prospective tests and full `python tools/check.py` run passed. The final full run completed 160 synthetic tests, including 20 prospective checks. The systemd calendar expression, D-04 checksum, frozen controls, changed local links, staged disclosure review, `git diff --check` and `git fsck --full --no-dangling` passed. The sandbox denied real `SO_PEERCRED`, so the offline suite verified fail-closed handling and the peer comparison against a fixture. Provisioned distinct host UIDs, real peer authentication and workstation boot/logout are S07.P03 checks. [Exact commands](README.md#s07p02-offline-prospective-foundations)

**Exit gate.** Owner acceptance of the durable local checkpoint. The operational ledger, services, protected data and model state were outside the offline test scope. [Current checkpoint](system_state.md)

## S07.P03 — Offline workstation implementation and verification

**Verified 2026-12-12 UTC.** Checkpoint subject `S07.P03: Implement offline workstation acquisition rehearsal`, based on published `eda84f440f5bbfd8921f1fd7e84100819f41c6ae`. The owner accepted S07.P02 and authorized offline production component work and a transient System76 rehearsal with synthetic identities and a dummy credential. Implemented the fixed-host HTTPS transport, owner-controlled launcher and configuration, local health records and inactive systemd units. Addressed manifest and software evolution, endpoint structural schemas, late finals and expired postgame slots, and conservative reconciliation of ambiguous metered failures. [Workstation controls](docs/PROSPECTIVE_WORKSTATION_REHEARSAL.md)

**Acceptance evidence.** The focused suite passed 30 prospective tests, and `python tools/check.py` passed all 170 tests. Covered immutable lineage across a reviewed manifest transition, schema and quota failures, TLS and credential handling through a fixture connection, no implicit ledger migration, the two-day outage and 2,160-request queue, and bounded canary restart. Static systemd 249 system and user verification exited successfully, and UTC calendar parsing matched the quarter-hour schedule. A local kernel clock sample reported 64.524 ms of uncertainty. D-04, protected controls, staged disclosure review, changed links, `git diff --check` and `git fsck --full --no-dangling` passed. [Commands](README.md#s07p03-offline-workstation-checks)

**Remaining at the gate.** The runner has one mapped UID, no effective capabilities and denied access to both systemd buses and real `SO_PEERCRED`. The owner-approved transient cross-UID probe, real dummy credential delivery and detached timer behavior were not exercised on the host. The manual authenticated canary is proposed at 15 nominal calls, with ceilings of 18 attempts, 512 MiB and 45 minutes. No authenticated calls, operational ledger migration, privileged workstation configuration or persistent activation occurred. [Host probe and evidence requirements](docs/PROSPECTIVE_WORKSTATION_REHEARSAL.md#offline-and-host-verification) · [Canary manifest](docs/PROSPECTIVE_CANARY_MANIFEST.json)

**S07.P03 rehearsal archive correction, 2026-12-12 UTC.** Checkpoint subject `S07.P03: Fix the transient host rehearsal archive`. A fresh extraction of the documented `git archive` failed to import the normalization module used by the request-ledger dependency chain. Added the missing tracked module to the archive command. The exact revised archive imported under isolated Python and reached the expected unmanaged-invocation refusal. The full `python tools/check.py` run passed all 170 tests. Cross-UID authentication and detached timer delivery still require the authorized host rehearsal. [Corrected rehearsal](docs/PROSPECTIVE_WORKSTATION_REHEARSAL.md#offline-and-host-verification)

## S07.P03 — Final offline corrections and canary preparation

**Verified 2026-12-12 UTC.** Checkpoint subject `S07.P03: Finalize offline canary controls and provisioning runbook`, based on published `00a8e446c9b0cbbe4a70507625c07980fd4b3bfa`. The owner accepted the transient System76 rehearsal based on the host journal's successful cross-UID authentication, kernel denials, synthetic credential delivery, synchronized clock, timer execution and service termination.

**Offline requirements.** Enforce the exact 15-leg canary sequence and the aggregate 18-attempt ceiling. Use distinct canary opening and closing account evidence. Resume completed and temporarily failed work under the original approval and the same hard 45-minute deadline. Prepare the private pin, production identities, filesystem paths, secure credential delivery, operational ledger cutover and same-inode rollback. [Provisioning runbook](docs/PROSPECTIVE_CANARY_PROVISIONING.md) · [Pinned request policy](docs/PROSPECTIVE_CANARY_MANIFEST.json)

**Acceptance evidence.** `env -u CBBD_API_KEY python3 tools/check.py` passed all 175 tests, including 15 workstation checks in the focused run. The offline suite exercises a resume beyond a ten-minute tranche, a near-expiry transport deadline, expired approval denial, an 18-attempt completion with three retries, rejection of a further retry that would consume a nominal leg's capacity, refusal to reuse a daily probe, a zero-send completed replay, both finals' team identity checks, and rejection of reordered, extended or shortened request plans. Verified the private configuration generator with synthetic host identities, all eight Bash runbook blocks, the release archive fingerprint, and the cutover and rollback Python on a disposable ledger. Static systemd verification, UTC calendar parsing, staged disclosure review, changed-link checks, `git diff --check` and `git fsck --full --no-dangling` passed. Verified the D-04 digest and the unchanged standing research controls. [Verification commands](README.md#s07p03-offline-workstation-checks)

**Remaining at the gate.** The owner must approve and render the private live configuration using the reviewed match date, final game and team IDs, provider contract digest, local production UIDs and current quota evidence. The completed work is offline. Host provisioning, operational ledger migration, authenticated provider access, persistent activation and protected data access were outside this authorization.

## S07.P03 — Standalone CBBD discovery runner

**Verified 2026-12-12 UTC.** Checkpoint subject `S07.P03: Add a one-attempt CBBD discovery runner`, based on local `3756b1d`. The owner authorized a local implementation and commit for a single `/games` request scoped to ending year 2027 and the December 6, 2026 UTC day. The runner uses the original private account lock and ledger, conservative quota evidence, the owner-terminal credential handoff and bounded private response capture. It permits one attempt with zero retries. It reports the first two completed matchups with independently reviewed Division I teams, known UTC starts and CBBD game and participant IDs. [Owner setup and commands](README.md#one-time-cbbd-discovery)

**Acceptance evidence.** The targeted discovery suite passed 12 tests, including exact transport scope, pre-transport reservation, lock contention, stale evidence, exhausted quotas, failed and interrupted attempts, and mixed-season rejection. The offline verification command `env -u CBBD_API_KEY python3 tools/check.py` passed all 187 synthetic regressions. The local provider contract confirmed the requested date filters and report fields. The D-04 digest, Git integrity and staged disclosure checks were verified.

**Exit gate.** The runner awaits owner-provided private approval and Division I membership evidence, then the owner's authenticated terminal execution. No live request, operational ledger migration, service activation or protected data access occurred during implementation.

### S07.P03 — Report unqualified CBBD discovery candidates

**Verified 2026-12-12 UTC.** Checkpoint subject `S07.P03: Report unqualified CBBD discovery candidates`. The owner requested raw acquisition without a Division I crosswalk and explicit qualification labels. The runner reports up to two CBBD-reported finals with resolved team IDs and names and known UTC start times. It labels each result as unqualified pending independent Division I membership verification. The pinned season and day, one-attempt ledger identity, quota checks and owner-terminal credential procedure continue to govern acquisition. [Discovery runbook](README.md#one-time-cbbd-discovery)

**Acceptance evidence.** The 13 targeted discovery tests cover capture without membership evidence, incomplete or empty candidate reports, the exact scope and durable single-attempt controls. The full offline command `env -u CBBD_API_KEY python3 tools/check.py` passed all 188 synthetic regressions. Verified the frozen D-04 configuration, Git integrity, staged disclosure review and the published commit identity on the prepared review branch.

**Exit gate.** Prepared `data/cbbd-discovery-review` for independent review and a separate synchronization step. The branch preserves the original implementation tree under the published Git identity. No authenticated request, provider communication or GitHub synchronization occurred.

### S07.P03 — Reconcile discovery and automate canary quota checks

**Verified 2026-12-13 UTC.** Checkpoint subject `S07.P03: Reconcile canary quota from authenticated account evidence`, based on reviewed `9db7932`. Reconciled the single accepted discovery request under the account lock and verified the raw and budget evidence hashes. Corroborated the two scheduled tips and finals and verified NCAA Division I men's basketball membership for all four teams in the contest season. Prepared the private 15-leg configuration with the verified game and team identities, host role UIDs, a narrow calendar window, an OpenAPI contract digest and the code fingerprint. The linked IDs, results, ledger evidence and configuration remain private.

**Acceptance evidence.** `env -u CBBD_API_KEY python3 tools/check.py` passed all 191 synthetic tests. Tests verify opening reconciliation from a legacy observation without dashboard input, new-month bootstrap, unexplained metering changes, uncertain charges, failed probes and the existing bounded canary controls. Verified the legacy anchor on the operational ledger with a read-only connection, checked the private configuration and code fingerprint, and confirmed the D-04 digest, staged disclosure review, Git integrity and `git diff --check`.

**Exit gate.** Automatic prospective metering reconciliation replaces routine dashboard inputs and latches anomalies for review. The owner can independently review the configuration and the quota implementation before any separately authorized cutover or authenticated canary. No additional authenticated requests, operational ledger migration, host installation or persistent activation occurred.

### S07.P03 — Operational ledger cutover acceptance

**Owner accepted 2026-12-13 UTC.** Checkpoint subject `S07.P03: Record owner acceptance of operational ledger cutover`, based on installed, published release `c90ba7c25fe8f07a58134297283270423e5b8d8b`. The owner reported that the installed configuration matched the private canary pin and systemd validation passed. The owner verified preservation of all 471 original request rows, the backup checksum, the original account lock inode and the legacy dispatcher fence. The production socket was disabled and inactive at acceptance. Raw records, host checksums, inode values and the configuration remain private. [Cutover and rollback procedure](docs/PROSPECTIVE_CANARY_PROVISIONING.md#operational-ledger-cutover)

**Documentation verification.** `env -u CBBD_API_KEY python3 tools/check.py` passed all 191 offline tests. Link, disclosure and Git integrity checks passed.

**Exit gate.** This accepts the ledger cutover. Credential installation is the next owner-operated step. Authenticated canary execution and persistent activation each require separate authorization. [Credential delivery procedure](docs/PROSPECTIVE_CANARY_PROVISIONING.md#deliver-the-credential-and-stage-the-separate-canary-approval)

### S07.P03 — Production provisioning complete

**Owner confirmed 2026-12-13 UTC.** Checkpoint subject `S07.P03: Record production provisioning completion`, following the accepted operational ledger cutover. The owner confirmed successful installation of the systemd CBBD credential source with `root:root` ownership and mode `0600`. The installed release is `c90ba7c25fe8f07a58134297283270423e5b8d8b`. Private host evidence, credential contents and the configuration remain outside Git. [Provisioning and credential procedure](docs/PROSPECTIVE_CANARY_PROVISIONING.md#deliver-the-credential-and-stage-the-separate-canary-approval)

**Documentation verification.** All 191 offline tests passed with `env -u CBBD_API_KEY python3 tools/check.py`. The installed authorization schema was checked offline against the private pin.

**Exit gate.** Production provisioning is complete. The owner must separately authorize the manual 15-leg canary with at most 18 attempts, 512 MiB, 45 minutes and zero incremental cost. Verified opening and closing account observations reconcile automatically against the shared ledger. Protected evaluation data and persistent scheduling are outside the canary scope.

### S07.P03 — Correct prospective OpenAPI response validation

**Verified 2026-12-13 UTC.** Checkpoint subject `S07.P03: Correct prospective OpenAPI response validation`. The owner confirmed that the first manual canary stopped on an HTTP 200 play response with a response-contract incident and reconciled quota. The validator now accepts a null shot object and independently nullable coordinates. The audit covered all prospective endpoint validators against the pinned OpenAPI v1.32.1 contract, including required presence, nullable values and nested structures. [Response contract audit](docs/PROSPECTIVE_WORKSTATION_REHEARSAL.md#pinned-response-contract-audit)

**Acceptance evidence.** The focused schema tests exercise all data route profiles, and the simulated canary uses nonempty synthetic play responses with both classes of null values. The play fixtures were independently checked against the pinned OpenAPI properties. `env -u CBBD_API_KEY python3 tools/check.py` passed all 193 offline tests. The frozen D-04 digest, staged disclosure audit, `git diff --check` and strict Git integrity checks passed. The operational quarantine is owner-only. Its raw bytes and receipt were outside the implementation workspace.

**Exit gate.** Review the correction and its new software fingerprint before any separately authorized deployment or canary. The closed authorization, incident latch and operational evidence remain intact. This work issued no API requests.

### S07.P03 — Validator acceptance and controlled canary recovery

**Owner accepted 2026-12-13 UTC.** Checkpoint subject `S07.P03: Record canary validator acceptance and recovery plan`. The owner verified the original quarantine hash and reported that all 545 play records passed read-only replay with validator commit `d654081d7e580742dadaac2f39f7476d023820ae`. The replay distinguished null shot objects from shots with missing or observed coordinates. The original response, receipt, availability disposition and request history remain the evidence record.

**Verification.** An exact release archive reproduced the corrected software fingerprint. An in-memory repin of the private predecessor configuration changed the manifest and configuration digests while preserving the requests, game identities, paths and contract digest. The recovery procedure accounts for verified captures, offline revalidation and unfinished live legs without changing production. All 193 offline regressions passed with `env -u CBBD_API_KEY python3 tools/check.py`. [Controlled recovery procedure](docs/PROSPECTIVE_CANARY_RECOVERY.md)

**Exit gate.** The recovery checkpoint is local for independent GitHub review. The original authorization remains closed and the incident latched. Review the successor pin and a recovery-only implementation before separately authorizing production installation, incident resolution or further authenticated work.

### S07.P03 — Bounded canary recovery runtime

**Verified 2026-12-14 UTC.** Checkpoint subject `S07.P03: Implement bounded canary recovery`, based on independently reviewed `111a3de`. The owner accepted the architecture and authorized offline implementation. The recovery-only runtime verifies and reuses five existing captures and the quarantined play response with its offline validation. Its separate offline maintenance command records approved manifest succession and an immutable incident resolution under the original account lock. Original captures, quarantine disposition, receipt timestamps, availability evidence and ledger request history are preserved. Recovery requires fresh automated opening and closing quota reconciliation, nine new nominal requests, at most ten new attempts and at most 18 cumulative attempts. [Recovery procedure](docs/PROSPECTIVE_CANARY_RECOVERY.md)

**Acceptance evidence.** `env -u CBBD_API_KEY python3 tools/check.py` passed all 198 offline regressions. Five synthetic recovery tests cover restart after a temporary failure, interrupted incident resolution, evidence tampering, successor binding, expiry, nominal completion, the cumulative cap and zero-send replay after completion. Verified the frozen D-04 digest, runbook Bash syntax, staged disclosure and Git integrity.

**Exit gate.** Independent review, deployment, production incident resolution and live continuation are separate steps. No production files or records were changed, and no authenticated requests were made.

### S07.P03 — Owner procedure for offline recovery deployment

**Verified 2026-12-14 UTC.** Checkpoint subject `S07.P03: Prepare verified recovery deployment procedure`. The owner confirmed independent review of the published recovery release `3578d3d83e021884f5d5312e7e60f5f70cd329bd`. Prepared owner-executed blocks for a locked, verified backup, release fingerprint and successor configuration verification, a read-only private evidence audit, and the paired software and configuration exchange and rollback. The procedure keeps offline deployment, incident resolution and authenticated recovery at separate approval gates. [Production recovery deployment](docs/PROSPECTIVE_RECOVERY_DEPLOYMENT.md)

**Verification.** `env -u CBBD_API_KEY python3 tools/check.py` passed 198 offline regressions. The release archive reproduced the reviewed fingerprint. All nine Bash blocks passed syntax checks. Disposable fixtures verified the backup, successor pin, accepted source and rejection of a wrong quarantine hash without database changes, pair exchange and rollback, and the SQLite sidecar stop. The production latch, service and evidence were outside the verification workspace.

### S07.P03 — Automated private recovery candidate preparation

**Verified 2026-12-14 UTC.** Checkpoint subject `S07.P03: Automate private recovery candidate preparation`. The owner reported successful successor configuration generation and fingerprint verification. The owner-run generator matches the archived approval, retrieves exact receipt hashes and verifies original evidence under the account lock using read-only databases and the dispatcher identity. It reuses a linked recorded replay time when uniquely available, otherwise records the actual completion of a fresh offline validation. A unique ID and a proposed 45-minute window are generated within the original quota month. The new candidate is written only to the private deployment backup. [Gate 1 procedure](docs/PROSPECTIVE_RECOVERY_DEPLOYMENT.md#generate-the-private-candidate-automatically)

**Verification.** All 198 offline regressions passed with `env -u CBBD_API_KEY python3 tools/check.py`. Synthetic checks exercised archived approval matching and ambiguity, both timestamp paths, unique IDs, read-only constrained validation, preservation of database bytes, and runbook syntax. The production evidence, dispatcher binding, incident and services were outside verification.

### S07.P03 — Redacted candidate verification diagnostic

**Verified 2026-12-14 UTC.** Checkpoint subject `S07.P03: Diagnose recovery candidate verification offline`. The owner reported that candidate generation stopped inside dispatcher verification. Prepared a read-only, per-check diagnostic using the original account lock, dispatcher identity, offline socket filter and same Landlock policy. A clean-process synthetic replay isolated an access denial at the lazy schema import. Preloading the same reviewed schema before confinement allowed all checks to pass without changing the policy or evidence. The production cause remains to be confirmed by the owner-run diagnostic. [Read-only diagnostic procedure](docs/PROSPECTIVE_RECOVERY_DEPLOYMENT.md#diagnose-a-failed-candidate-generation)

**Verification.** All 198 offline regressions passed with `env -u CBBD_API_KEY python3 tools/check.py`. The synthetic comparison tested both dispatcher paths and per-response checks, verified redaction and confirmed unchanged SQLite bytes. The diagnostic leaves the generator and runtime unchanged and writes no candidate file.

### S07.P03 — Candidate schema preload under Landlock

**Verified 2026-12-14 UTC.** Checkpoint subject `S07.P03: Preload candidate schemas before Landlock`. The owner confirmed the candidate helper encountered the lazy validator import after entering Landlock. The helper now loads the reviewed validator before confinement, using the existing account lock, dispatcher identity, read-only database and offline kernel controls. The production recovery broker and incident-resolution entry point already preload the validators through the reviewed worker. Their source and release fingerprint remain unchanged. [Gate 1 candidate procedure](docs/PROSPECTIVE_RECOVERY_DEPLOYMENT.md#generate-the-private-candidate-automatically)

**Verification.** All 200 offline regressions passed with `env -u CBBD_API_KEY python3 tools/check.py`. The clean-process regressions invoke the corrected helper, incident resolution and the completed recovery broker through actual Landlock against disposable evidence. They verify denied reads outside the allowed roots, preserve the candidate source database bytes and assert zero transport on completed recovery. The same candidate probe reproduced the original failure against `afc070f`. No production files, evidence, incident or services were touched.

### S07.P03 — Recovery exchange fingerprint and read-only preflight

**Verified 2026-12-14 UTC.** Checkpoint subject `S07.P03: Verify recovery pairs with the reviewed fingerprint action`. Corrected the paired exchange helper to invoke the worker's explicit fingerprint action. The read-only mode verifies both software and configuration pairs, the original lock and backup, and the private candidate window. It leaves both pairs in place.

**Verification.** All 200 offline tests passed with `env -u CBBD_API_KEY python3 tools/check.py`. Extracted software from both reviewed Git releases and ran their actual worker entry points. Disposable files verified both pinned fingerprints, paired exchange and rollback, and read-only handling of expired and future windows. The sandbox ran the workers as the test identity because it cannot switch service UIDs. The production candidate is owner-private and its expiry was unavailable in the workspace. [Production preflight](docs/PROSPECTIVE_RECOVERY_DEPLOYMENT.md#verify-the-current-pair-and-window-without-exchanging-either-path)

### S07.P03 — Gate 1 acceptance and Gate 2 incident-resolution preparation

**Owner accepted 2026-12-14 UTC.** Checkpoint subject `S07.P03: Record Gate 1 acceptance and prepare incident resolution`. The owner confirmed “Verified recovery installation” for the independently reviewed release `3578d3d83e021884f5d5312e7e60f5f70cd329bd`. The installed successor, retained rollback pair and candidate evidence remain private. The runbook separates read-only preflight, owner-approved maintenance staging and the reviewed resolution command. The helper derives the exact private pins, UTC approval time and maintenance identity. [Gate 2 production procedure](docs/PROSPECTIVE_RECOVERY_DEPLOYMENT.md#gate-2--offline-incident-resolution)

**Verification.** All 200 offline tests passed with `env -u CBBD_API_KEY python3 tools/check.py`. Disposable tests ran both reviewed worker fingerprint actions and exercised preflight, approval staging, confirmation, invalid approval and backup stops, and unchanged database bytes under real Landlock. No production approval was staged and incident resolution was not executed.

### S07.P03 — Gate 2 acceptance and Gate 3 preparation

**Owner accepted 2026-12-14 UTC.** Checkpoint subject `S07.P03: Record Gate 2 acceptance and prepare authenticated recovery`. The owner confirmed “Recovery manifest and incident resolution recorded.” The Gate 3 runbook keeps read-only verification and explicit authenticated authorization separate. The preflight verifies the immutable resolution, successor binding, original fence and lock, UTC window, original captures, workspace headroom and cumulative budget. It derives conservative budget bounds from the original archived approval and reservation evidence, and leaves fresh shared-account reconciliation to the authorized opening and closing probes. [Gate 3 procedure](docs/PROSPECTIVE_RECOVERY_DEPLOYMENT.md#gate-3--authenticated-recovery)

**Verification.** All 200 offline regressions passed with `env -u CBBD_API_KEY python3 tools/check.py`. Disposable tests used the reviewed fingerprint entry point and real Landlock to verify the resolved evidence, carry forward conservative quota bounds, generate and parse a private activation, refuse expiry and preserve database bytes. No production activation or API request was executed.

### S07.P03 — Renewal of expired Gate 3 execution authorization

**Verified 2026-12-17 UTC.** Checkpoint subject `S07.P03: Renew expired canary execution authorization`. The local Gate 3 checkpoint had no renewal path. The reviewed 3578d3d production fingerprint matched on disk during read-only inspection. The live approval and socket paths were absent. The systemd bus, private plan and operational ledger were inaccessible from the sandbox, so owner-side runtime state awaits preflight.

**Implementation and verification.** Keep the completed Gate 2 resolution, original plan, successor binding, existing attempt history and original source evidence. Derive a fresh same-month execution window and distinct authorization from verified UTC time and bind it to the reviewed execution fingerprint. Carry forward conservative quota bounds from the archived approval and reservations. Leave current provider balance reconciliation to the authorized opening and closing probes. Require all nine nominal requests to remain for a new window and allow at most one retry under the cumulative ceiling of 18. Tested nine nominal sends, eighteen cumulative with a retry, refusal of a later window after attempts, rejection before expiry and outside the quota month, unchanged resolution and evidence, and completed replay through the real Landlock broker on disposable state. All 202 offline regressions passed with `env -u CBBD_API_KEY python3 tools/check.py`. [Owner procedure](docs/PROSPECTIVE_RECOVERY_DEPLOYMENT.md#renew-the-expired-execution-window)

**Exit gate.** Reviewed software-only installation and explicit Gate 3 authorization remain separate. No production files, services or API requests were changed during implementation.

### S07.P03 — Renewal installation acceptance and fresh-terminal preflight

**Owner accepted 2026-12-17 UTC.** Checkpoint subject `S07.P03: Record renewal installation and fresh-terminal preflight`. The owner confirmed verified software-only installation of `f6f345dab307cd11c50a0f0fafbd8ae3680335a9` and retention of the prior reviewed application for rollback. Read-only inspection reproduced the running and retained fingerprints and found the live approval and socket paths absent. The private plan, ledger and systemd bus require the owner-side check. [Fresh-terminal preflight](docs/PROSPECTIVE_RECOVERY_DEPLOYMENT.md#read-only-preflight-from-a-fresh-terminal)

**Verification.** The documented command uses the reviewed helper in read-only mode, matches the resolved candidate and installed successor hash to a unique Gate 1 backup, and compares the observed lock inode when acquired. It reconstructs the quota bounds and derives the proposed timestamps. Disposable shell fixtures verified missing, stale, unique and duplicate backup cases. Runbook Bash syntax passed, along with all 202 offline regressions from `env -u CBBD_API_KEY python3 tools/check.py`. No live approval was staged.

### S07.P03 — Recovered canary execution checkpoint

**Owner reported completion 2026-12-17 UTC.** Checkpoint subject `S07.P03: Record recovered canary and prepare final acceptance audit`. Production reported `canary-complete`, client exit zero, 17 cumulative attempts and nine new nominal requests. Five original capture legs and one offline-revalidated quarantine leg were carried forward, with zero ready slots reported. The production fingerprint matched the reviewed renewal release. Read-only inspection found the approval and socket paths absent and a private recovery archive directory. The owner-side audit remains pending for the archived approval contents, current systemd status, private ledger, endpoint coverage, receipt integrity, evidence preservation and independent quota reconciliation. [Final audit and next acquisition gates](docs/PROSPECTIVE_RECOVERY_DEPLOYMENT.md#final-read-only-acceptance-audit)

**Verification.** All 202 offline tests passed with `env -u CBBD_API_KEY python3 tools/check.py`. The disposable completion audit verified 15 accounted legs, byte-preserved original evidence and ledger databases, approval-window identity, both account observations and balance calculations. It rejected altered quota reports. Raw evidence, request identifiers, private approval values and provider balances stay on the workstation. Historical expansion and persistent scheduling remain separate operating work packages.

### S07.P03 — Completion audit diagnostics

**Verified 2026-12-17 UTC.** Checkpoint subject `S07.P03: Diagnose completion audit checks individually`. The owner reported the original generic audit stop. The original global planner timer check was reproduced locally: filtered `systemctl list-unit-files` returned exit 1 with empty output and no error because no timer matched. The throwing subprocess helper stopped before the absence assertion could evaluate. The revised audit handles that empty result and reports PASS, FAIL or SKIP for individual checks. Provider and evidence values are omitted from failure output. The full production outcome remains for the owner-side command.

**Verification.** All 203 offline regressions passed with `env -u CBBD_API_KEY python3 tools/check.py`. Clean-process tests invoke the actual audit entry point under real Landlock with disposable private evidence and simulated host identities. They verify schema preload, confined SQLite and payload reads, denial outside the allowed roots, continued independent checks, and sanitized detection of a service failure and a database permission failure. The local unprivileged run reported the blocked systemd bus and dispatcher identity switch without disclosing evidence. [Final audit procedure](docs/PROSPECTIVE_RECOVERY_DEPLOYMENT.md#final-read-only-acceptance-audit)

### S07.P03 — Accepted production canary and recovery

**Owner accepted 2026-12-17 UTC.** Checkpoint subject `S07.P03: Record accepted production canary`. The production canary completed with client exit zero. The owner-side read-only acceptance audit passed. S07.P03 is complete. The canary requirements were a bounded ending-year-2027 execution, shared-ledger reservation and quota reconciliation, verified coverage of the pinned sequence, and immutable receipts and original evidence. The accepted sequence accounted for 17 cumulative attempts, nine renewed requests, five reused captures, one offline-revalidated response, and zero ready slots. The passing audit covered the original and successor evidence, two account probes, endpoint dispositions, archived authorization and service inactivity. [Final acceptance procedure](docs/PROSPECTIVE_RECOVERY_DEPLOYMENT.md#final-read-only-acceptance-audit)

**Handoff.** The reported acceptance applies to the canary scope. Persistent collection requires S07.P04 approval and its separate host, scheduling and monitoring evidence. Historical expansion, independent qualification, model admission and protected evaluation remain separately governed. The public checkpoint contains aggregate counts and release history.

### S07.P04 — Historical and daily acquisition planning checkpoint

**Verified 2026-12-17 UTC.** Checkpoint subject `S07.P04: Inventory CBBD gaps and plan bulk and daily acquisition`. Enumerated all 42 GET paths in the archived contract and compared permitted historical evidence against immutable reference pins, cache metadata, historical raw captures and the independently verified audit. Reconstructed 52,756 provider-proxy finals and localized 141 player-box side gaps across 80 games, 70 team-box side gaps and three roster gaps in ending years 2017–2025. The private gap manifest holds the exact keys and positive game dates. The plan distinguishes the accepted 2027 canary slice from unverified later 2027 evidence and separates source absence, qualification gaps, equivalent lookups and rights or scope gates. [Historical and incremental acquisition plan](docs/CBBD_HISTORICAL_AND_INCREMENTAL_PLAN.md)

**Verification.** The raw inventory and pinned reference checks reproduced the accepted historical side denominators, the 42-path comparison passed, and batch accounting was recalculated independently. All 203 offline regressions passed with `env -u CBBD_API_KEY python3 tools/check.py`. The publication diff passed disclosure and repository integrity checks. Historical batch execution, warehouse implementation and persistent collection are separate from this planning checkpoint.

### S07.P04 — Offline bounded historical engine

**Verified 2026-12-17 UTC.** Checkpoint subject `S07.P04: Implement bounded historical acquisition`, based on accepted `98a9aa4fa1dc3ba10e2dc895dad221d47812e816`. Derived 1,449 historical queries and 17 sentinel checks from the private development inventory and archived contract. The 106 gap repair queries run before the remaining bulk work after the sentinels pass. The approval draft sets 2,000 cumulative attempts, 6 GiB private workspace, $0 incremental cost and a 7,224-call current-season reservation against each ceiling. The draft is disabled pending approved UTC bounds and conservative usage and commitment inputs.

**Verification.** The targeted suite passed synthetic capture, split and deduplication, retry, crash and checkpoint, tamper, budget and holdout checks, read-only CLI replay and real Linux Landlock in a clean process. It also verified ingestion of accepted 2027 observations without changing their captured availability. Optional DuckDB was unavailable, so actual Parquet generation remains unverified. The experimental branch contains synthetic fixtures, aggregate counts and reviewed code only. Operational execution, broader route coverage and production warehouse qualification remain pending. [Batch runbook](docs/CBBD_HISTORICAL_BATCH_EXECUTION.md)

### S07.P04 — Address historical batch source review

**Verified 2026-12-21 UTC.** Checkpoint subject `S07.P04: Close historical batch source review findings`, based on independently reviewed `6491bcd23144e0804df4362d49c679ed3d5a76ff`. Added post-expiry authorization succession with a six-hour active-window ceiling and a single cumulative attempt cap across billing months. The quota refresh slot follows the last verified shared-ledger anchor. Warehouse replay checks exact leaf windows and materializes directory conferences alongside team records, with distinct natural keys. Added the separate owner deployment and runtime-only activation procedure, automatic approval closure and final read-only audit.

**Verification.** Targeted tests cover same-UTC-date repeated lease expiry, interrupted refresh and staged-receipt recovery, cumulative caps across month rollover, split-child scope, shared lock contention and preservation, and the legacy fence. The offline Parquet test checks publication, actual file replay and repeatability when DuckDB is available. The isolated environment could not access PyPI and no local DuckDB wheel was available for the test. Production deployment, authenticated calls and scheduling remain separately gated. [Owner procedure and verification](docs/CBBD_HISTORICAL_BATCH_EXECUTION.md)

### S07.P04 — Verify Parquet and prepare deployment

**Verified 2026-12-21 UTC.** Checkpoint subject `S07.P04: Verify Parquet and prepare historical deployment`. The verified implementation is `50f88f1506b4e1d057c65c5bd6aa89abd0f2fca7`, with deployment fingerprint `c9017df7c35c57d26b8e920637d5edcb63dce0ba792780b795e465ef12165ebd`. The owner supplied the DuckDB 1.5.6 CPython 3.10 x86-64 manylinux wheel. Its SHA-256 is `dbd348e9ebdc8b28f1f9930efb5a74a382063c35d9c43901075566fbae50ab5c`. Installed it into an isolated Python 3.10.12 environment from the local file with package index access and dependency resolution disabled.

**Acceptance evidence.** The targeted DuckDB test passed real Parquet publication and file replay, including distinct team and conference keys, NULL historical availability and repeat publication with the same manifest. The full offline suite passed all 220 tests with no skips from a clean export of the implementation commit. Offline preparation reproduced the frozen 1,449-query plan and disabled approval template byte for byte. The historical systemd unit passed static verification, and the runbook Bash blocks passed syntax checks. The wheel and synthetic output files remain outside Git. [Reproduction commands and owner gates](docs/CBBD_HISTORICAL_BATCH_EXECUTION.md)

### S07.P04 — Historical Batch 1 validation investigation

**Verified 2026-12-21 UTC.** Checkpoint subject `S07.P04: Diagnose historical validation and prepare bounded recovery`, based on `375a2a6`. Reproduced the likely attempt 493 failure offline with the installed validator, isolated the failed predicate, reviewed all seven endpoint families, implemented bounded schema quarantine and prepared a separately gated software transition preserving five starts, three captures and the original authorization lineage. The historical acquisition remains stopped. [Evidence and recovery procedure](docs/CBBD_HISTORICAL_VALIDATION.md)

**Acceptance evidence.** The installed validator rejected both postponed sides individually and passed the 162 other sides together. The correction with separate schedule evidence passed the reconstructed 68 player and 35 team windows while excluding 20 and 16 nonfinal sides respectively. The plan and disabled template reproduced byte for byte. The corrected historical software fingerprint is `76fd3614ead86c9b9eadc34a2f39a689ad9e3579a9e5c61150dd40cdc49e9c14`. All 24 targeted tests and all 227 clean-export tests passed without skips on CPython 3.10.12 with verified DuckDB 1.5.6. The socket guard, syntax, indentation, whitespace, Parquet, Landlock, interrupted quarantine, cumulative attempts and synthetic cross-version audit checks passed. The unchanged unit's static verification returned zero with sandbox connection warnings. No host acceptance is claimed. [Replay and regression commands](README.md#batch-1-validation-replay)

### S07.P04 — Prepare historical recovery gates for attempt 493

**Verified offline 2026-12-21 UTC.** Checkpoint subject `S07.P04: Prepare isolated recovery gates for attempt 493`, based on owner-reviewed `4da0a74723bdb490d9f2bed23cd629b8e7accc39`. Prepared a private workstation installation block with verified backups and separate read-only review, owner resolution and bounded activation commands. Preserved original expiry, software fingerprint, all five starts, three captures and 1,995 remaining starts. Production maintenance and activation remain pending. [Operator gates](docs/CBBD_RECOVERY_493.md)

**Acceptance evidence.** Verified original and corrected fingerprints, the release archive and the private plan and schedule pins. Syntax checked the private Bash blocks, both helpers and the embedded installer code. All 28 targeted and 231 full offline tests passed without skips from a clean export using CPython 3.10.12 and verified DuckDB 1.5.6. Synthetic review left database bytes unchanged. The rehearsal rejected early resolution, mismatched evidence, intervening work and replay, rolled back drift, and preserved quota exposure while changing only the latch. No deployment, production ledger inspection, incident resolution or API request was performed. [Verification commands](README.md#attempt-493-operator-procedures)

### S07.P04 — Simplify historical acquisition and current refresh planning

**2026-12-21 UTC.** Checkpoint subject `S07.P04: Plan monthly acquisition and deferred qualification`. Prepared the [monthly plan](docs/CBBD_MONTHLY_ACQUISITION.md) for private raw capture, append-only accounting, empty and quarantine continuation, bounded retries, resumable backfill, priority refresh and protected isolation. Preserved existing evidence and removed attempt-specific recovery from the active queue. Implementation remains open.

**Offline verification.** Recounted the existing nine-season inventory and checked selectors in the archived contract. Estimated 4,101 core requests and 77,826 direct event requests before overhead. Checked plan links and `git diff --check`. The existing baseline passed 28 focused tests and all 231 tests with no skips using the [offline commands](README.md#attempt-493-operator-procedures). The proposed downloader has not been implemented or tested.

### S07.P04 — Monthly historical downloader and authorization

**Verified offline 2026-12-21 UTC.** Local subject `S07.P04: Implement monthly historical downloader and offline audit`, based on `b1279cc`. Implement the serial downloader using the existing shared ledger, account controls and private immutable storage. Separate scope safety from downstream validation. Record valid empties, isolate unexpected schemas, continue independent queries, resume interrupted work and stop on genuine safety failures. Prepare one inactive installation command and one monthly owner activation. Preserve earlier evidence.

**Acceptance evidence.** The empty ratings regression was written first. It verifies exact bytes, the next independent capture and restart without another send. The Linux fixture ran all twelve route families through a checkpoint, denied an unrelated protected fixture and accounted for 160 starts including the probe. Covered retry limits, quota reconciliation, prior usage, rollover, conflicting approvals, low space, credential failure, scope rejection, saturation, route blocking, systemic stops, durable and missing receipts and tamper rejection. A separate socket-disabled audit of a disposable ledger preserved all ledger and raw file hashes and marked no inputs eligible.

**Offline checks.** All 15 focused tests and all 246 regression tests passed without skips using CPython 3.10.12 and DuckDB 1.5.6. Verified Bash and embedded source syntax. The unit verifier returned zero with sandbox connection warnings. A clean archive reproduced the seed, software digest and 81,927 planned requests from 54,369 schedule records. A separate read-only development replay grouped historical records by route, season and applicable UTC day. Scope checks accepted 108,666 team-box, 182,666 player-box and 13,923 roster rows including repeated captures. These are compatibility counts. They establish neither completeness nor model eligibility. [Commands](README.md#s07p04-monthly-historical-downloader) · [Operating limits](docs/CBBD_MONTHLY_ACQUISITION.md#historical-operation)

**Boundary.** No production changes, authenticated traffic, operational ledger inspection, protected data access, deployment, activation or publication. The monthly allocation, current refresh and model admission remain separate owner decisions.

### S07.P04 — Monthly quota diagnostics

**2026-12-22 UTC · Local subject `S07.P04: Distinguish monthly quota stops and verify receipt evidence offline`.** Investigate the deployed `f1218d6` quota stop, distinguish provider refusals from local reconciliation, and preserve account controls, evidence and DATA-02 isolation. The installed unit and Python source matched the checkout. The service journal ended at 17:55:49 UTC on December 21 with exit 2 after 85 of 100,000 starts. The 41 captures and 43 empties cover all 84 schedule windows through ending year 2023. The next planned window was July 2023 for ending year 2024. There were 81,843 pending queries.

**Diagnostic defect.** Replayed the same summary offline from a prior account observation and synthetic responses using the 81,927-query inventory. An HTTP 200 with an unexpected balance, an explicit monthly 429 and an unknown 429 were indistinguishable in the original journal. A recognized concurrency limit with consistent quota evidence followed bounded backoff. The revised report distinguishes the three stops and retains both signals for a 429 with a contradictory header. All three hard stops still latch. Tested the [read-only inspector](README.md#s07p04-monthly-historical-downloader) using the installed modules and disposable old-format evidence for HTTP 200 and 429. Verified hash checks and kernel denial of writes and raw object reads.

**Verification.** All 18 focused tests and 249 full regression tests passed without skips under the [offline commands](README.md#s07p04-monthly-historical-downloader). The staged archive reproduced the schedule count, seed and updated software digest. Both Bash syntax checks passed. The unit verifier returned zero with sandbox connection and unrelated unit access warnings. Git whitespace and integrity checks passed.

**Open investigation.** Host permissions denied access to the production ledger and receipts and blocked sudo. The journal does not establish which branch ran. The diagnostic change does not alter accounting or authorize a restart. No authenticated requests, production changes, protected data access or synchronization.

### S07.P04 — Asynchronous monthly quota accounting

**2026-12-22 UTC · Local subject `S07.P04: Reconcile asynchronous monthly balances and resume verified upward stops`.** The owner supplied verified receipt and ledger diagnostics for the stopped `/games` request. The provider returned HTTP 200 with eight more calls than the local post-start estimate. The exact arithmetic check in `f1218d6` caused the stop. The diagnostic showed no HTTP 429 or exhausted balance. The reason for the provider adjustment is unknown.

**Requirements and implementation.** Record adjustments without stopping for an upward discrepancy, reduce usable capacity on lower readings, preserve all starts and keep the 100,000 historical and 400,000 project limits independent. Preserve genuine provider, credential and partition stops. The monthly downloader retains observed balances privately, debits each metered start and carries the lower bound through retries, checkpoints and verified lease refreshes. The [single owner command](README.md#s07p04-monthly-historical-downloader) updates the installed module and pin, verifies and disposes only the selected upward stop, then starts the existing service under the unchanged monthly scope. [DATA-07 accounting](docs/CBBD_MONTHLY_ACQUISITION.md#quota-stops)

**Offline rehearsal.** Using the original release and a synthetic ledger, reproduced 85 starts, 41 captures and 43 empties. Verified refusal and software rollback for the wrong ID. The correct ID retained the original stopped result. After a simulated lease expiry the updated downloader made one counted probe and retried only the missing schedule window. The total reached 87 starts. The conservative bound decreased by one metered call, and all 128 original private fixture files retained their hashes. The rehearsal used disposable paths and simulated host identity, controls and clock. No production installation, service start, incident change, authenticated traffic, protected data access or publication.

**Verification.** All 29 focused and 260 total offline tests passed without skips using the [monthly verification commands](README.md#s07p04-monthly-historical-downloader). Covered delayed and missing headers, upward and downward discrepancies, inconsistent account readings, exhausted capacity, credential failures, 429 handling, receipt replay, both attempt ceilings and protected isolation. The staged package reproduced the seed and 81,927 queries. Bash syntax, staged file hashes, Git whitespace and integrity checks passed. The unit verifier returned zero with sandbox warnings for connections and an unrelated unit.
