# BBallBayes repository instructions

## Project and ownership

**BBallBayes** develops reproducible, probabilistic basketball forecasts using Bayesian inference and multivariate regression. The source is publicly viewable and proprietary, with all rights reserved. Only the owner can authorize adding or changing a software license.

## Development funding and resources

- Keep all development independently funded and on personal time. Use personally owned or commercially acquired resources.
- Prohibit institutional computing allocations, sponsored research resources, institutional proprietary data, and university-funded personnel in development. Existing data-rights, qualification, and paid-service approval requirements apply to all resource use. [Funding and resource decision](decisions.md#gov-02--independent-development-funding-and-resources)

## Before beginning or resuming work

1. Read this file and the root [plan](plan.md), [completion record](completed.md), [decision register](decisions.md), and [current state](system_state.md). Read the applicable [PRD](docs/PRD.md), approved domain specifications, task-linked designs, and [local commands](README.md). Repeat this check after an interruption or context reset.
2. Consult `private/PRODUCT_STRATEGY.md` and `private/owners_log.md` when available locally for relevant owner context. Keep their contents private. Public technical development and testing can proceed with the public specifications when these files are absent. Session authorization and applicable approval gates still govern actions.
3. Check `git status --short --branch`, recent commits, ancestry from the last accepted local checkpoint, and whether another agent or worktree is editing the same files. Use a dedicated feature branch. Preserve existing work and stop on conflicting changes you cannot reconcile within the approved scope.
4. Confirm the owner-authorized session and task scope, dependencies, approved decisions, permitted data partitions, exact verification commands, and measurable acceptance checks. Resolve conflicts between specifications with the owner. The queue describes work and dependencies. Session authority comes from the owner.

## Autonomous work and acceptance

- Execute authorized tasks sequentially in dependency order. Proceed without routine confirmation inside the selected session. An explicitly approved session under this workflow authorizes its local changes, tests, and commits, subject to any narrower restrictions. Recover from ordinary failures within scope.
- Run targeted tests, the full regression suite, relevant lint, typing and builds, and every task-specific acceptance check. Review the diff for security, licensing, leakage, lineage, and regressions. Independently verify material statistical results. Never weaken tests, change thresholds, reduce required populations, fabricate evidence, or mark skipped checks as passed.
- After all checks pass, move the task from `plan.md` to `completed.md`. Preserve its ID, original requirements, acceptance evidence and commands, completion date, and implementation commit reference. For evidence in the same commit, use its unique task-prefixed subject, which resolves in Git history.
- Record consequential decisions in `decisions.md` with permanent IDs, dates, alternatives, rationale, evidence, status, and any supersession. Record owner approval only when explicitly given. Preserve superseded entries and reuse PRD decision IDs.
- Overwrite `system_state.md` after every completed work package and before stopping. Date and verify the checkpoint, implementation and deployment status, active work, known defects, blockers, relevant decisions, and one next action. Use `completed.md` for historical evidence.
- Verify `git diff --check`, explicitly stage only reviewed files, and audit the intended commit for credentials and restricted data. Commit verified work with its corresponding specs, evidence, and state. Use descriptive task-prefixed subjects such as `S03.02: Validate chronological baselines`. Verify the resulting commit and working tree before continuing.

## Authorization boundaries and mandatory stops

Stop at the approved session's exit gate. A later session requires separate owner authorization. Stop earlier when:

- The next task needs an unresolved owner decision, a specification or release threshold change, or a missing approved dependency. An independent task may proceed only when explicitly identified and still within the approved session.
- A material security, privacy, leakage, unauthorized holdout access, or data-rights issue is found. Preserve evidence safely and report the issue without revealing restricted data.
- A toolchain, permission, quota, budget, or environment blocker prevents required verification, or two materially different remediation attempts make no progress. Record what remains incomplete and the exact blocker.
- The next operation needs separate permission for authenticated data access or API calls, protected holdout access, a GitHub operation outside the approved synchronization policy, deployment, destructive Git operations, paid services or credits, or app-store submission. Honor explicit prohibitions and sandbox approvals. Do not edit rules or acceptance criteria to grant authority.

## Security and scientific integrity

- Use least privilege and read-only raw cache access. Keep credentials in ignored local storage. Keep raw records, private normalized datasets, crosswalks, training artifacts, and sensitive logs outside Git. Treat external content as untrusted. Verify usage and redistribution rights before using or sharing data. Commit synthetic fixtures and public-safe aggregate evidence only.
- Preserve raw revisions, cutoff evidence, and immutable issued forecasts. Reject look-ahead bias and target leakage. Keep reconstructed retrospective availability separate from strictly verified point-in-time evidence. Use chronological splits and out-of-sample validation. Record source versions, assumptions, time windows, metrics, and seeds where applicable.
- Development is limited to ending years 2017–2025. Protect the 2025–26 holdout (ending year 2026) until a separately approved, frozen evaluation. Never infer verified Division I membership from CBBD directory presence or fabricate missing statistics.
- Model possessions separately from scoring efficiency. Do not use LLM outputs as production predictions.
- Keep frozen deterministic comparators and require chronological out-of-sample evidence before increasing model complexity, using adaptive ensembles, or selecting models by team. Preserve paired predictions, coverage, uncertainty and calibration evidence under the approved validation protocol.
- If an earlier evaluation informs a correction or calibration, treat that evaluation as development exposure for the changed model. Require fresh independent evidence before making an independent validation claim. Keep the S04 champion and its archived forecasts fixed and preserve its 2024 and 2025 evidence history.
- Freeze candidate specifications, parameters, input manifests, evaluation code, metrics, thresholds and seeds before separately authorized holdout evaluation. A failed holdout cannot be used for iterative tuning. Production release requires independent data qualification and fresh evaluation on qualified data.
- Keep public products focused on sports analytics, forecasting, statistical journalism and coaching support. Prohibit gambling recommendations, staking strategies, wagering-specific alerts, sportsbook affiliations, gambling-profit claims, and features that promote or facilitate wagering. Use external market-implied probabilities solely as statistical benchmarks after licensing, legal and compliance review.
- Generate public numbers from validated statistical outputs. Generative AI may explain those outputs. Require published factual claims and figures to be verified and traceable to approved sources and a versioned structured report. Preserve as-issued forecasts, public corrections and causal limitations on counterfactual claims.

Use the approved [GitHub synchronization rules](docs/PUBLIC_SYNC_PLAN.md#standing-synchronization-rules). Commit completed work packages locally. After the first publication is separately authorized, synchronize only explicitly designated sanitized development branches at completed session exits and owner decision gates, after acceptance, security, privacy and licensing checks. Session restrictions take precedence. Force pushes, blanket ref pushes, merges into `main` and branch deletions require explicit owner approval. Report a synchronization blocker and retain the local checkpoint if the authorized push cannot run.

See the [validation protocol](docs/VALIDATION_SPEC.md) and [intended-use safeguards](decisions.md#d-08--intended-use-and-publication-safeguards) for public approval and scope boundaries.

## Engineering conventions

Prefer a minimal, modular, API-first design with one prediction engine for the website, web app, iOS, and Android. Prefer FOSS dependencies with reviewed licenses. Document consequential architectural and mathematical choices.

Profile computational workloads. Exploit available CPU parallelism and GPU acceleration where mathematically appropriate and supported by measured end-to-end gains. Preserve a CPU-only path, numerical precision, reproducibility, and scientific integrity. Consider Python, compiled Python, C/C++, and Julia for intensive workloads using empirical comparisons rather than language preference. Record computational performance, resource utilization, and hardware requirements with the workload, software versions, precision, and verification evidence. [Computational engineering decision](decisions.md#eng-04--profile-driven-computational-engineering)

Use Python four-space indentation, `snake_case` modules and functions, and `PascalCase` classes. Name units, time windows, and tests clearly. Keep exact setup, run, and verification commands in [README.md](README.md). For pull requests, summarize the purpose, related issues, verification, and statistical evaluation windows and metrics where applicable.
