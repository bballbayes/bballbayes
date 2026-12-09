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
