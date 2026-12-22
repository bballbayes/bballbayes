# BBallBayes

**Predict. Update. Validate.**

BBallBayes is under development. Its mission is to provide explainable, statistically rigorous basketball analytics and probabilistic forecasting.

## Planned Scope

- **Initial focus** — Pregame predictions for NCAA Division I men's basketball.
- **Architecture** — One versioned engine for pregame forecasts, with separately evaluated extensions. [Technical roadmap](plan.md#technical-roadmap-and-feasibility)

## Development workflow

Check the current checkpoint before starting a task. The remaining queue defines session dependencies and acceptance checks. Owner authorization sets the session scope. [Current state](system_state.md) · [Operating instructions](AGENTS.md) · [Remaining plan](plan.md) · [Completed work](completed.md) · [Decision register](decisions.md)

Keep private material outside version control. Public technical work and offline tests use the committed files. The [synchronization plan](docs/PUBLIC_SYNC_PLAN.md) records the approved synchronization controls and the separate first-publication gate.

### Local verification

Use CPython 3.10 or later on POSIX with `sqlite3`, `venv`, and `unittest`. The S04 solver tests use GNU C++ and its system linker on Linux. The locked Python requirements file has no third-party packages. From the repository root, create an isolated environment and run the checks.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip --isolated --disable-pip-version-check --no-cache-dir install --no-index --no-deps --require-hashes -r requirements.txt
python -m pip --isolated --disable-pip-version-check --no-cache-dir check
python tools/check.py
```

`tools/check.py` checks Python syntax, indentation, and whitespace, then runs the full synthetic suite with a clean environment and a Python socket guard. The fixture tests create their own temporary SQLite caches and reference inputs. They need no credentials or provider data. For a focused run, use `python -m unittest discover -s tests -p test_normalize_cbbd.py -v`. [Engineering decision and license inventory](docs/adr/ENG-02-local-python-foundation.md)

### Prospective acquisition architecture

The [System76 acquisition specification](docs/PROSPECTIVE_ACQUISITION_SPEC.md) covers the proposed ending-year-2027 shadow collector and its owner review gate. To verify the architecture checkpoint from its clean checkout, run the local verification above, then check the proposed UTC timer expression and Git integrity.

```bash
systemd-analyze calendar '*-*-* *:00/15:00 UTC'
git diff --check 9c1d99ef2203c080478b2c13e79d5e2410cd4988
git fsck --full --no-dangling
```

### S07.P02 offline prospective foundations

Use the [offline acquisition specification](docs/PROSPECTIVE_ACQUISITION_SPEC.md#offline-foundations-and-verification). The isolation tests exercise Linux Landlock ABI 3+ and the system `libseccomp.so.2` on x86-64 or AArch64. The System76 offline environment uses libseccomp 2.5.3 under LGPL-2.1 from the host distribution. No Python dependency or provider credential is needed. Run from the dedicated checkout.

```bash
env -u CBBD_API_KEY PYTHONPATH="$PWD/tools/offline" python3 -m unittest discover -s tests -p 'test_prospective*.py' -v
python3 tools/check.py
systemd-analyze calendar --iterations=3 '*-*-* *:00/15:00 UTC'
git diff --check c1eec84c4277772a28be0042e5cc039e221a7a6f
git fsck --full --no-dangling
```

The tests create their own ledger, capture directory, synthetic sentinels, local Unix frames and simulated clock. Do not point them at the operational account state. Service configuration and authenticated canary execution are separate work packages.

### S07.P03 offline workstation checks

The [workstation rehearsal](docs/PROSPECTIVE_WORKSTATION_REHEARSAL.md) documents the inactive units, owner-controlled configuration, accepted host probe, [15-leg canary policy](docs/PROSPECTIVE_CANARY_MANIFEST.json) and [owner provisioning runbook](docs/PROSPECTIVE_CANARY_PROVISIONING.md). The [recovery procedure](docs/PROSPECTIVE_CANARY_RECOVERY.md) covers successor configuration, offline incident resolution and bounded continuation. Run repository verification without loading credentials, opening the operational ledger or changing a service.

```bash
env -u CBBD_API_KEY PYTHONPATH="$PWD/tools/offline" python3 -m unittest discover -s tests -p 'test_prospective*.py' -v
env -u CBBD_API_KEY python3 tools/check.py
systemd-analyze --man=no verify deploy/prospective/bballbayes-prospective*
systemd-analyze --user --man=no verify deploy/prospective/bballbayes-prospective-tick.{service,timer}
systemd-analyze calendar --iterations=3 '*-*-* *:00/15:00 UTC'
git diff --check 00a8e446c9b0cbbe4a70507625c07980fd4b3bfa
sha256sum docs/validation_config.json
git fsck --full --no-dangling
```

## One-time CBBD discovery

The owner-only runner requests `/games` for ending year 2027 and the December 6, 2026 UTC day. It reserves one metered attempt in the existing legacy ledger under `pilot.lock`. The runner uses a same-day dashboard observation and the lower of the dashboard and ledger balance bounds. It conservatively counts the entire dashboard tally and all ledger attempts toward the project ceiling, plus unrecorded attempts and outstanding commitments. It issues zero retries and uses the existing subscription.

Prepare a mode-`0600` `approval.json` file in the mode-`0700` `discovery-2027-2026-12-06` directory inside the existing ledger at `$HOME/.local/share/bballbayes/experiments/s05r02-request-ledger`. Review current access, terms and private retention for this endpoint. Pause other basketball and football account clients and keep them paused through reconciliation.

In `approval.json`, replace the null values with the owner-reviewed dashboard observation timestamp in UTC, the latest current-month ledger request ID covered by that observation, both dashboard figures and nonnegative upper bounds. The nonledger bound covers unrecorded attempts outside both tallies. Include pending project work in the project commitment bound and include the shared metered portion of that work plus other metered account commitments in the shared bound. The observation must be from the UTC day of dispatch.

```json
{
  "authorize": "S07.P03-discovery-2027-2026-12-06",
  "tier": "Tier 6",
  "terms_effective_date": "2026-08-12",
  "additional_cost_usd": 0,
  "other_account_clients_paused": true,
  "dashboard_observed_at_utc": null,
  "ledger_through_id": null,
  "dashboard_remaining_calls": null,
  "dashboard_total_api_calls": null,
  "unrecorded_attempts_upper_bound": null,
  "outstanding_project_commitments_upper_bound": null,
  "outstanding_shared_metered_commitments_upper_bound": null
}
```

Run from the discovery checkout in the owner's local Bash terminal. The hidden prompt passes the credential only to the runner's process.

```bash
(
    set +ax
    umask 077
    unset cbbd_discovery_key
    read -r -s -p 'CBBD API key: ' cbbd_discovery_key </dev/tty &&
    printf '\n' >/dev/tty &&
    CBBD_API_KEY="$cbbd_discovery_key" exec python3 -m scripts.cbbd_discovery
)
```

The runner prints up to two CBBD-reported finals ordered by UTC start time and game ID. Each needs a known start time, distinct team IDs and both team names. Each result is labeled “Unqualified pending independent Division I membership verification.” A valid capture can yield one candidate or an empty list. Independently verify both teams’ 2026–27 Division I membership before using a candidate as a Division I matchup. [Membership evidence workflow](docs/DATA_SOURCES.md#build-a-private-reference-file)

The ledger records the disposition and capture hash. Capture paths are relative to the private discovery directory. A response outside the pinned season or UTC day is never promoted from private staging. Every reserved attempt, including an interrupted one, consumes the one-attempt allowance.

```bash
env -u CBBD_API_KEY python3 -m unittest discover -s tests -p test_cbbd_discovery.py -v
env -u CBBD_API_KEY python3 tools/check.py
```

## CBBD coverage diagnostic

[`scripts/check_cbbd_coverage.py`](scripts/check_cbbd_coverage.py) accepts only approved development ending years 2017–2025 and defaults to that range. It uses Python 3.10 or later and the standard library.

Follow the [local verification setup](#local-verification) to run the synthetic tests.

Use the following command only with separate owner authorization for provider access. It fills the private cache as needed and reports CBBD internal completeness. Run it from the repository root in a local Bash terminal. The prompt hides the API key and passes it to Python through the environment.

```bash
(
    read -rs -p 'CBBD API key ' CBBD_API_KEY &&
    printf '\n' &&
    CBBD_API_KEY="$CBBD_API_KEY" python3 scripts/check_cbbd_coverage.py \
        --start-season 2017 --end-season 2025 \
        --cache-dir "$HOME/.local/share/bballbayes/cbbd"
)
```

Rerun from the cache with zero API calls and no API key. The offline command fails if a required response is missing or a payload fails hash verification.

```bash
python3 scripts/check_cbbd_coverage.py --offline \
    --start-season 2017 --end-season 2025 \
    --cache-dir "$HOME/.local/share/bballbayes/cbbd"
```

Both season flags are inclusive ending years. Each season uses `/teams`, `/games`, and `/games/teams`. The game endpoints use two-month UTC windows from July 1 of the previous year up to July 1 of the ending year. Responses at the 3,000-row cap trigger narrower, disjoint queries. A fresh default range starts with 117 requests before any splits. All network attempts share a hard limit of 250, including failures and splits. Successful captures remain available after an incomplete run, so the next cache-first run can resume from them. Use `--refresh` to fetch current versions for the selected seasons while retaining earlier captures. [Data availability](https://api.collegebasketballdata.com/data-availability) · [Games reference](https://api.collegebasketballdata.com/api/games) · [Usage and quota reference](https://api.collegebasketballdata.com/usage-and-access)

### Private cache

The cache directory must be outside Git worktrees. The default is `~/.local/share/bballbayes/cbbd`. On the supported local POSIX environment, the script creates the directory with mode `0700` and `responses.sqlite3` with mode `0600`. Keep the database private under CBBD's API terms. [CBBD Terms of Use, §§ 2 and 4–5](https://collegebasketballdata.com/terms)

- `captures` records the API origin, HTTP method, endpoint, normalized query parameters, UTC response receipt time, payload SHA-256, and row count. Each accepted response is a separate capture, including capped responses. The cache stores the response body in `payloads` and reuses its stored bytes when multiple captures have an identical hash.
- `record_observations` indexes the original zero-based array position, endpoint record ID tuple where available, and SHA-256 of each row serialized as compact, sorted-key ASCII JSON. Compare record versions by season, endpoint, and ID tuple, then locate the exact row through its capture and array position. Unresolved record keys still retain an observation and content hash.
- For subsequent model work, use the report's per-season `input_capture_ids` to select the exact input captures, excluding capped parent windows. Join `captures.payload_sha256` to `payloads.sha256` and decode `payloads.body` with Python's `json.loads`. Cache-first and offline runs select the latest capture per exact request. The stored UTC time establishes when this copy was received and leaves the original publication time unknown.

### Optional independent reference

Generate this file from private exports and reviewed ID mappings with [`scripts/build_cbb_reference.py`](scripts/build_cbb_reference.py). The [independent-source review and builder instructions](docs/DATA_SOURCES.md#independent-ncaa-mens-basketball-reference) cover the required CSVs and the offline command.

Use a reviewed men's basketball membership crosswalk for each season, with CBBD team IDs. Record the membership source and apply its season-specific treatment of independents and reclassifying programs. Confirm each Division I and non-Division I team explicitly. CBBD's `/teams?season=…` supplies season-specific conference affiliations and serves as an internal baseline. Opponents with unresolved IDs or missing membership evidence stay in `unknown_membership`. Omitting `--reference` runs the internal diagnostic with unknown matchup membership. [NCAA historical membership](https://www.ncaa.org/news/media-center-new-ncaa-historical-resource-details-membership-history-of-schools-conferences/) · [NCAA sport sponsorship](https://www.ncaa.org/what-we-do/research/sport-sponsorship-and-participation-data/) · [CBBD teams implementation](https://github.com/CFBD/cbb-api/blob/main/src/app/teams/service.ts)

The example uses synthetic IDs. Repeat the season object for each year in the requested range. Include `final_schedule` for seasons with a reviewed independent list of completed games. Record the source, version, and scope in its `source` string. Give each reference game a unique ID and the CBBD game ID from a reviewed crosswalk. Use `null` when a CBBD ID cannot be established, and retain that game in the denominator. Keep reference datasets and crosswalks local.

```json
{
  "2025": {
    "membership_source": "Reviewed men's basketball membership, 2024–25",
    "division_i_team_ids": [10, 20],
    "non_division_i_team_ids": [30],
    "final_schedule": {
      "source": "Independent completed-game schedule, 2024–25, reviewed crosswalk",
      "games": [
        {"reference_game_id": "example-1", "cbbd_game_id": 101},
        {"reference_game_id": "example-2", "cbbd_game_id": null}
      ]
    }
  }
}
```

For supplementary score comparison with approved Kaggle 2025 files, use `scripts/reconcile_kaggle_2025.py`. It reads the local CBBD cache only and writes a private report for team and contest review. [Kaggle audit commands and coverage limits](docs/S02_QUALIFICATION.md#kaggle-2025-supplementary-audit)

### Report

- `internal_completeness` uses CBBD's own schedule and team list. The report counts all schedule statuses and measures scores and box completeness on final games. It shows Division I vs. Division I, Division I vs. non-Division I, non-Division I vs. non-Division I, and games with unknown membership. Overall rates pool season-level numerators and denominators, so games and teams from different seasons contribute separately.
- `independent_coverage` measures confirmed CBBD coverage of the supplied reference games by season and independent division class. Unmapped reference games remain in the denominator and are counted separately from mapped games absent from the CBBD schedule. When reference participant IDs and scores are present, the checker compares final scores by participant and reports agreement, conflicts and unavailable comparisons. The aggregate identifies which seasons contributed. External coverage depends on the supplied schedule's scope and the quality of the crosswalk. The builder instructions include the offline `--propose-game-matches` review workflow and the proposed qualification criteria. [Independent reference workflow](docs/DATA_SOURCES.md#build-a-private-reference-file) · [Qualification proposal](docs/S02_QUALIFICATION.md)
- Unmatched box diagnostics count invalid keys, games absent from the schedule, games without a final status, unresolved scheduled participants, and team IDs outside fully resolved final matchups. The sample keys support local follow-up. CBBD's published box endpoint joins both teams' stats records, so a missing underlying stats row for either team can cause both boxes to be absent. [CBBD games implementation](https://github.com/CFBD/cbb-api/blob/main/src/app/games/service.ts)
- Possession diagnostics count absent team boxes, missing or nonnumeric own possessions, and nonpositive own possessions. They also count gaps with a positive reciprocal opponent value tied to the same team ID and field gaps with all four inputs for a box-score estimate (field-goal attempts, free-throw attempts, offensive rebounds, and turnovers). The report uses stored values for coverage. Numeric zero counts as present in general field checks, while the possession-specific availability metric requires a positive number. A field gap in any duplicate row counts against that key.

## Historical data normalization

Run the normalizer with Python 3.10 or later from the repository root. It reads the private SQLite cache in read-only mode and accepts ending years 2017–2025. The command prints progress for each season to stderr and a JSON summary with the bundle path to stdout.

```bash
python3 scripts/normalize_cbbd.py --start-season 2017 --end-season 2025
python3 -m unittest discover -s tests -v
```

The default output is `~/.local/share/bballbayes/normalized`. Use `--output-dir` to select another private directory outside Git and separate from the raw cache. Each bundle contains `games.jsonl`, `team_games.jsonl`, `issues.jsonl`, and `manifest.json`. An identical run verifies and reuses the same bundle. Use the manifest to resolve row provenance against the source cache.

The default snapshot is for data quality review. Use `--mode verified --as-of <timestamp>` to gate by exact-version capture evidence, or `--mode retrospective --as-of <timestamp> --reporting-delay 24` to use reconstructed historical eligibility. Supply the target's input cutoff with a UTC offset. The retrospective sensitivity options are 12 and 48 hours. Never construct pregame features from the ungated snapshot. [Data schema and quality rules](docs/DATA_PROCESSING.md#normalized-bundles) · [Cutoff and membership policy](docs/GAME_ELIGIBILITY.md)

## S03 development features

For a fixture with a known occurrence, build a normalized bundle at its 60-minute pregame cutoff, then extract the cutoff-bound history. The following values are illustrative fixture inputs. Use `--profile synthetic` for synthetic fixtures or `--profile provider-proxy` for the approved private development cache. Use new output paths in a private directory outside Git.

```bash
python3 scripts/normalize_cbbd.py --start-season 2025 --end-season 2025 \
    --mode retrospective --as-of 2024-11-14T17:00:00Z --reporting-delay 24
python3 scripts/build_development_features.py --bundle "$normalized_bundle" \
    --output "$private_features_dir/game-99.json" --profile provider-proxy \
    --mode retrospective --reporting-delay 24 --season 2025 --game-id 99 \
    --home-team 1 --away-team 2 --tip 2024-11-14T18:00:00Z
python3 -m unittest discover -s tests -p test_build_development_features.py -v
```

Set `normalized_bundle` to the path printed by the normalizer. Select `--mode verified` on both commands for strict cutoff evidence, or use the same alternate retrospective delay on both. The output contains histories, scope and lineage, with outcomes read separately for fitting or scoring. [Development interface](docs/S03_DEVELOPMENT_FEATURES.md)

## S03 provider-proxy baselines

Run the two approved chronological folds from the existing read-only CBBD cache. Use a fresh private output file outside Git. The runner reads only ending years 2017–2025, emits three retrospective delay runs and a separate strict run, and keeps fixture-level output private.

```bash
baseline_dir=$(mktemp -d /tmp/bballbayes-baselines.XXXXXX)
env -u CBBD_API_KEY PYTHONHASHSEED=1 python3 scripts/run_development_baselines.py \
    --output "$baseline_dir/run-1.json"
env -u CBBD_API_KEY PYTHONHASHSEED=19 python3 scripts/run_development_baselines.py \
    --output "$baseline_dir/run-2.json"
cmp "$baseline_dir/run-1.json" "$baseline_dir/run-2.json"
sha256sum "$baseline_dir/run-1.json"
python3 -m unittest discover -s tests -p test_development_baselines.py -v
python3 tools/check.py
```

The primary metric is paired team-score MAE in points per team. The report also contains score, margin and total errors, common scored subsets, and coverage against the fixed forecast target cohort. [Approved method](docs/S03_DEVELOPMENT_FEATURES.md#methodological-decisions-for-s0302) · [Aggregate benchmark evidence](completed.md#s0302--backtest-runner-and-simple-baselines)

## S03 evaluation protocol

The offline evaluator expects a pinned private development cohort and forecast input. It rejects protected seasons and writes a private report. For probabilistic inputs, add `--reliability-svg "$private_eval_dir/reliability.svg"` to export a calibration diagram.

```bash
python3 scripts/evaluate_development.py score \
    --cohort "$private_eval_dir/cohort.json" --input "$private_eval_dir/forecasts.json" \
    --output "$private_eval_dir/evaluation.json"
python3 scripts/evaluate_development.py freeze \
    --model-spec "$private_eval_dir/model-spec.json" --parameters "$private_eval_dir/parameters.json" \
    --training-manifest "$private_eval_dir/training-manifest.json" \
    --references "$private_eval_dir/references.json" --model-seeds "$private_eval_dir/seeds.json" \
    --output "$private_eval_dir/freeze.json"
sha256sum docs/validation_config.json
python3 -m unittest discover -s tests -p test_evaluate_development.py -v
python3 tools/check.py
```

The freeze command prepares reproducibility hashes for review. The approved holdout procedure remains separately gated. [Evaluation specification and input formats](docs/VALIDATION_SPEC.md)

## S04 point models

The experimental fitter uses the standard-library Python runner and a locally built C++17 shared library. On the verified Linux setup, GNU C++ and its system linker are required for the fit and its synthetic tests. The Python dependency lock is empty.

Use the byte-identical S03 report from [the baseline run](#s03-provider-proxy-baselines) as `reference`. The experiment directory must be private and outside Git worktrees and the raw cache. The benchmark and solver outputs are local artifacts. The archived S04/S05 experiments pin source bytes as well as data. Replay an existing archive from its exact source checkpoint using the private provenance record. The public tree retains the accepted methods and frozen D-04 evaluator.

```bash
s04_dir=$(mktemp -d /tmp/bballbayes-s04.XXXXXX)
g++ -std=c++17 -O3 -Wall -Wextra -Werror -fPIC -shared \
    scripts/s04_solver.cpp -o "$s04_dir/solver.so"
env -u CBBD_API_KEY PYTHONHASHSEED=1 python3 scripts/run_development_point_models.py benchmark \
    --solver "$s04_dir/solver.so" --reference "$reference" --output-dir "$s04_dir/experiment"
env -u CBBD_API_KEY PYTHONHASHSEED=1 python3 scripts/run_development_point_models.py tune \
    --solver "$s04_dir/solver.so" --reference "$reference" --output-dir "$s04_dir/experiment" --jobs 6
env -u CBBD_API_KEY PYTHONHASHSEED=1 python3 scripts/evaluate_s04_point_models.py \
    --solver "$s04_dir/solver.so" --reference "$reference" --output-dir "$s04_dir/experiment"
env -u CBBD_API_KEY PYTHONHASHSEED=19 python3 tools/audit_s04.py \
    --solver "$s04_dir/solver.so" --archive "$s04_dir/experiment"
python3 -m unittest discover -s tests -p 'test_s04*.py' -v
python3 -m unittest discover -s tests -p test_evaluate_development.py -v
python3 tools/check.py
```

The solver reuses sparse matchup rows and checks the full additive prediction domain by searching for its most violated constraints. Warm fits use the last cutoff's coefficients and retry from a feasible prior if needed. The benchmark measures full chronological replay for both links and independently starts selected cutoffs cold. [Approved objective and selection grid](docs/MODEL_SPEC.md)

The tune phase saves each recipe and fold's chronological forecasts and hashes the recipe lock. Outer evaluation checks that lock before reading the outer seasons' cached records. The outer timing directories contain separate outcome cohorts, training and cutoff manifests, candidate forecasts, and per-fixture scores, signed margins and totals in the evaluator inputs. Keep these artifacts in private local storage for reproducibility and future ensemble work. [Aggregate results](docs/S04_POINT_MODEL_RESULTS.md)

## S05 probabilistic preflight

Build the conditional HMC pilot with the local C++17 compiler. Use the private S04 archive directory for earlier chronologies and the frozen replay workload counts. Set `s05_julia` to the already installed Julia executable if running the optional singular-value and kernel checks.

```bash
s05_dir=$(mktemp -d /tmp/bballbayes-s05.XXXXXX)
s04_archive="${BBALLBAYES_S04_ARCHIVE:?Set the path to the pinned private S04 archive}"
g++ -std=c++17 -O3 -Wall -Wextra -Werror -fPIC -shared \
    scripts/s05_conditional.cpp -o "$s05_dir/solver.so"
for panel_size in 320 5000; do
    python3 -m scripts.s05_pilot --solver "$s05_dir/solver.so" --archive "$s04_archive" \
        --output "$s05_dir/drift-$panel_size.json" --games "$panel_size" --warmup 600 --samples 1200
done
python3 -m scripts.s05_evidence cost --archive "$s04_archive" \
    --early-probe "$s05_dir/drift-320.json" --late-probe "$s05_dir/drift-5000.json" \
    --output "$s05_dir/cost.json"
python3 -m scripts.s05_evidence residual --archive "$s04_archive" --output "$s05_dir/residual.json"
python3 -m scripts.s05_evidence precision --max-draws 32768 --output "$s05_dir/precision.json"
python3 -m scripts.s05_probe --archive "$s04_archive" --solver "$s05_dir/solver.so" \
    --output "$s05_dir/probe.json"
python3 -m scripts.s05_evidence rank --archive "$s04_archive" --julia "$s05_julia" \
    --output "$s05_dir/rank.json"
"$s05_julia" --startup-file=no --threads=1 tools/s05_numeric.jl benchmark 1048576
python3 -m unittest discover -s tests -p 'test_s05*.py' -v
python3 -m unittest discover -s tests -p test_evaluate_development.py -v
python3 tools/check.py
```

Add `--fixed-anchor` for a matched fixed-anchor conditional run or `--prior-multiplier 2` for the wider conditional prior sensitivity. The CPU comparison uses `--games 2500 --warmup 250 --samples 500` with `--jobs 1` and `--jobs 4` and different output filenames. On the measured NVIDIA device, the optional parity benchmark uses `nvcc -O3 -std=c++17 -arch=sm_75 tools/benchmark_s05_count.cu -o "$s05_dir/gpu-count"` and then `"$s05_dir/gpu-count"` with host device access. Keep all generated artifacts outside Git. [Measured preflight and blocker](docs/S05_PREFLIGHT_RESULTS.md)

## S05 bounded compute study

Use local Python, a C++17 compiler and the preinstalled Julia standard libraries. The study inputs are synthetic and the pinned ending-year 2023 archive. The cost tool uses the previously archived aggregate counts. The 48-fixture codec probe uses synthetic data through the frozen evaluator. These commands create private working files outside Git.

```bash
s05_study=$(mktemp -d)
s04_archive="${BBALLBAYES_S04_ARCHIVE:?Set the path to the pinned private S04 archive}"
s05_preflight="${BBALLBAYES_S05_PREFLIGHT:?Set the path to the private S05 preflight archive}"
g++ -std=c++17 -O3 -Wall -Wextra -Werror -fPIC -shared \
    scripts/s05_conditional.cpp -o "$s05_study/reference.so"
g++ -std=c++17 -O3 -Wall -Wextra -Werror -fPIC -shared \
    tools/s05_study_kernels.cpp -o "$s05_study/kernels.so"
for panel in synthetic early late wider; do
    python3 -m scripts.s05_study reference --panel "$panel" --archive "$s04_archive" \
        --solver "$s05_study/reference.so" --directory "$s05_study/$panel"
    python3 -m scripts.s05_study approximate --panel "$panel" \
        --solver "$s05_study/kernels.so" --directory "$s05_study/$panel"
done
for panel in early wider; do
    # Preserve immutable initial outputs before increasing reference precision.
    mv "$s05_study/$panel/hmc.tsv" "$s05_study/$panel/hmc-2400.tsv"
    mv "$s05_study/$panel/hmc.json" "$s05_study/$panel/hmc-2400.json"
    python3 -m scripts.s05_study reference --panel "$panel" --archive "$s04_archive" \
        --solver "$s05_study/reference.so" --directory "$s05_study/$panel" --samples 9600
done
for panel in synthetic early; do
    python3 -m scripts.s05_study numerical --panel "$panel" \
        --solver "$s05_study/kernels.so" --directory "$s05_study/$panel"
done
for panel in early late; do
    python3 -m scripts.s05_study profile --panel "$panel" \
        --solver "$s05_study/kernels.so" --directory "$s05_study/$panel"
done
for panel in synthetic early late wider; do
    python3 -m scripts.s05_study compare --panel "$panel" \
        --solver "$s05_study/kernels.so" --directory "$s05_study/$panel"
done
for workers in 1 4; do
    /usr/bin/time -v python3 -m scripts.s05_study reference --panel late --archive "$s04_archive" \
        --solver "$s05_study/reference.so" --directory "$s05_study/timing-$workers" \
        --warmup 250 --samples 500 --jobs "$workers"
done
python3 -m scripts.s05_replay_budget --study "$s05_study" --counts "$s05_preflight/cost.json"
python3 -m scripts.s05_replay_budget --draws 2048
python3 -m scripts.s05_replay_budget --draws 16384
python3 -m unittest discover -s tests -p 'test_s05*.py' -v
python3 -m unittest discover -s tests -p test_evaluate_development.py -v
python3 tools/check.py
```

Use a fresh directory for repeated runs that write immutable JSON. The fixed-seed serial and parallel `timing-*/hmc.tsv` files must match byte for byte. See the [proposed screen](docs/S05_COMPUTE_PROTOCOL.md) and [bounded-study evidence](docs/S05_COMPUTE_RESULTS.md).

## S05 paired residual evaluation

Run the approved paired residual benchmark and its independent diagnostic from the pinned S04 archive and the existing read-only cache. The bounded invocation uses a fresh private directory. The time limit covers bank construction, the earlier precision pilot, full chronological scoring and the independent audit. Keep all bank, row-level and draw artifacts outside Git.

```bash
s05_residual=$(mktemp -d)
s04_archive="${BBALLBAYES_S04_ARCHIVE:?Set the path to the pinned private S04 archive}"
g++ -std=c++17 -O3 -Wall -Wextra -Werror -fPIC -shared \
    scripts/s05_residual_kernel.cpp -o "$s05_residual/residual.so"
env -u CBBD_API_KEY PYTHONHASHSEED=1 timeout 1800 bash -e -c '
    umask 077
    python3 -m scripts.s05_residual_inputs --archive "$1" --output "$2"
    python3 -m scripts.s05_residual_replay pilot --archive "$1" --output "$2" \
        --library "$2/residual.so"
    /usr/bin/time -v python3 -m scripts.s05_residual_replay evaluate --archive "$1" --output "$2" \
        --library "$2/residual.so" --jobs 4
    python3 -m tools.audit_s05_residual --archive "$1" --output "$2" --library "$2/residual.so"
' _ "$s04_archive" "$s05_residual"
python3 -m unittest discover -s tests -p 'test_s05*.py' -v
python3 -m unittest discover -s tests -p test_evaluate_development.py -v
python3 tools/check.py
```

Each mode's private `report.json` includes pooled and subgroup reliability bins with counts, CRPS, interval coverage and width, and common-set results. The private audit exports reliability diagrams. The packed chunks store unsigned little-endian 16-bit home and away counts in canonical cohort order. Each chunk covers 64 eligible rows (or the final remainder). For each scored row, the paired method's draws precede the independent method's draws. Missing rows consume no byte range. Start a fresh output directory if a run stops before final reports. See the [predeclared protocol](docs/S05_RESIDUAL_PROTOCOL.md), [evaluation evidence](docs/S05_RESIDUAL_RESULTS.md) and [Bayesian pathway proposal](docs/S05_REVISED_PATHWAY.md).

## Copyright and Source Code

Copyright © 2026 Joseph Endreola. All rights reserved.

The source code is publicly viewable and proprietary. It carries no open-source software license.

### S05.04 component calibration preflight

Run the approved candidate only on the pinned earlier S04 and residual sensitivity archives and read-only cache. Use a fresh private output directory outside Git. The input builder validates the 2023 inner S04 source pin and reads provider records for ending years 2017–2023. It writes pregame forecasts and scoring labels to separate files. The frozen evaluator and the existing S04, residual and HMC code are used at their frozen checkpoints.

```bash
s05_calibration="${BBALLBAYES_S05_CALIBRATION:?Set a fresh private evidence directory}"
s04_archive="${BBALLBAYES_S04_ARCHIVE:?Set the pinned private S04 archive}"
s05_residual="${BBALLBAYES_S05_RESIDUAL:?Set the pinned private residual archive}"
s05_julia="${BBALLBAYES_JULIA:?Set the installed Julia executable}"
mkdir -m 700 "$s05_calibration"
g++ -O3 -std=c++17 -Wall -Wextra -Werror -shared -fPIC \
    scripts/s05_component_kernel.cpp -o "$s05_calibration/component.so"
python3 -m scripts.run_s05_component inputs --output "$s05_calibration" \
    --archive "$s04_archive" --sensitivity "$s05_residual"
for stage in forecasts reference pilot diagnostics benchmark; do
    python3 -m scripts.run_s05_component "$stage" --output "$s05_calibration" \
        --library "$s05_calibration/component.so" --julia "$s05_julia" || break
done
python3 -m unittest discover -s tests -p test_s05_component.py -v
python3 tools/check.py
```

The reference uses Julia's bundled MPFR at 256 bits. The native CPU kernel uses checked uint16 scores. The benchmark cycles 2023 cutoff inputs and scores against synthetic outcomes. It writes private packed draws, verifies their byte counts and hashes, then removes the temporary draw packs and retains the aggregate report and per-chunk digests. Each run uses 11,490 targets per timing mode and checks the packed calculations against the frozen evaluator. A failed accuracy or resource gate requires owner review before outer evaluation. [Approved mathematics](docs/S05_COMPONENT_CALIBRATION_SPEC.md) · [Preflight evidence](docs/S05_COMPONENT_CALIBRATION_RESULTS.md)

### S05.05 frozen outer development evaluation

Use the approved archives and a fresh private evidence directory. The runner verifies the S05.04 fit, cutoff manifests, comparison artifacts, exact native build and evaluator, then writes the freeze. The run hashes all candidate issues and draw packs before parsing the pinned scoring outcomes. The only retrospective folds are ending years 2024 and 2025.

```bash
s05_outer="${BBALLBAYES_S05_OUTER:?Set a fresh private evidence directory}"
s04_archive="${BBALLBAYES_S04_ARCHIVE:?Set the pinned private S04 archive}"
s05_residual="${BBALLBAYES_S05_RESIDUAL:?Set the pinned private residual archive}"
s05_preflight="${BBALLBAYES_S05_CALIBRATION:?Set the audited private S05.04 evidence directory}"
mkdir -m 700 "$s05_outer"
g++ -std=c++17 -O3 -Wall -Wextra -Werror -shared -fPIC \
    scripts/s05_component_kernel.cpp -o "$s05_outer/component.so"
python3 -m scripts.s05_outer_evaluation freeze --output "$s05_outer" \
    --archive "$s04_archive" --residual "$s05_residual" --preflight "$s05_preflight" \
    --library "$s05_outer/component.so"
python3 -m scripts.s05_outer_evaluation run --output "$s05_outer" \
    --archive "$s04_archive" --residual "$s05_residual" --library "$s05_outer/component.so"
python3 -m unittest discover -s tests -p test_s05_outer_evaluation.py -v
python3 tools/check.py
```

Retain the private forecast, score and draw packs, audit summaries, and per-mode reliability diagrams. The statistical report applies the original D-04 gates and marks the 24-hour run primary. [Frozen replay protocol](docs/S05_OUTER_EVALUATION_PROTOCOL.md)

### S05R.02 offline panel freeze

Use the pinned development cache and a new output file in a private directory outside Git. The command uses a read-only cache connection and requires no provider credential. Preserve the resulting manifest with its exact cached response versions.

```bash
umask 077
s05r_evidence=$(mktemp -d)
env -u CBBD_API_KEY python3 -m scripts.s05r_freeze_panel \
    --cache-dir "$HOME/.local/share/bballbayes/cbbd" --output "$s05r_evidence/panel.json"
env -u CBBD_API_KEY python3 tools/check.py
```

[Approved pilot](docs/S05R_ACQUISITION_PILOT.md) · [Preflight evidence](docs/S05R_ACQUISITION_PREFLIGHT.md)

### S05R.02 private request ledger and account check

Use the same private ledger directory across acquisition sessions. Keep it outside any Git worktree, with an owner-only directory and database. The authorized check reads `CBBD_API_KEY` from the process environment. After the offline budget gate passes, the command issues one authenticated `GET /info` with no query parameters. The database records the request before transport, so interrupted and failed checks still occupy an attempt. The command stops if a check has already been reserved for this quota month. The key, response body and error text stay out of the database.

```bash
s05r_ledger="$HOME/.local/share/bballbayes/experiments/s05r02-request-ledger"
python3 -m scripts.s05r_preflight --ledger-dir "$s05r_ledger"
env -u CBBD_API_KEY python3 -m unittest discover -s tests -p test_s05r_preflight.py -v
env -u CBBD_API_KEY python3 tools/check.py
```

Keep the dated historical baseline and commitment bounds beside `requests.sqlite3`. Add each new issued request to the ledger before transport, including retries and unmetered attempts. Count reserved rows with missing results as attempts. Reconcile historical counts with the ledger start time so a later cache capture and its ledger entry count once. Keep account charges and outstanding shared commitments separate from project attempts and project commitments. Unknown historical usage and commitments require evidence before the acquisition gate can pass. [Quota gate](docs/S05R_ACQUISITION_PILOT.md#quota-cost-and-private-storage)

### S05R.02 owner-operated initial acquisition

From the checkout containing [scripts/s05r_acquire.py](scripts/s05r_acquire.py), use the existing owner-only ledger directory. It contains the authenticated dashboard reconciliation in dashboard.json, the frozen reference panel and checksum, and the owner-budget.json template. Keep the dashboard and budget evidence outside Git.

Fill in owner-budget.json before acquiring data. Use the current UTC date for owner_reviewed_on_utc. Document the upper bounds for transport failures absent from the dashboard, all other project attempts absent from both the historical dashboard tally and the shared project request ledger, outstanding project commitments, and outstanding metered commitments across both products. Include any project metered commitments in the shared bound as well. Use dated request logs, job limits and cancellation or schedule evidence to justify the numbers. A zero needs evidence. The routine refresh plan is a planning allocation. Count the portion still committed. Confirm you paused other clients on the shared account, the licensee and active terms, private retention and publication restrictions, the four authorized core endpoints under the active tier, and zero additional pilot spending beyond the existing subscription. Set core_endpoints_confirmed only after reviewing the current entitlement. Keep credentials out of all evidence files. On a partial-run resume with a completed /info entry, also record the currently observed dashboard balance in resume_dashboard_remaining_metered_calls. [Provider terms](https://collegebasketballdata.com/terms) · [Account tiers](https://collegebasketballdata.com/api-tiers) · [Approved pilot](docs/S05R_ACQUISITION_PILOT.md)

Run the offline gate first. It requires no credential and issues no requests.

    s05r_ledger="$HOME/.local/share/bballbayes/experiments/s05r02-request-ledger"
    s05r_cache="$HOME/.local/share/bballbayes/cbbd"
    env -u CBBD_API_KEY python3 -m scripts.s05r_acquire \
        --ledger-dir "$s05r_ledger" --cache-dir "$s05r_cache"

After the offline gate passes, run the initial acquisition from an owner terminal with CBBD_API_KEY securely supplied in its environment. The command runs the authorized /info check before data retrieval unless that check is already recorded in this pilot ledger. Run it against the same ledger on a resume.

    python3 -m scripts.s05r_acquire --execute \
        --ledger-dir "$s05r_ledger" --cache-dir "$s05r_cache"

The runner captures the four authorized CBBD endpoints serially. The private ledger counts each reservation before transport, including failures and retries. It preserves three attempts for the separately authorized seven-day sentinel session. The private acquisition manifest and its checksum identify accepted captures, empty responses and saturated originals superseded by the approved split queries. A stop leaves the ledger intact. Only the custodian may review quarantined .pending bodies. University source rights review, supplemental retrieval and qualification use the approved protocol after the initial capture. [Qualification protocol](docs/S05R_ACQUISITION_PILOT.md#qualification-and-reconciliation)


For broader acquisition, use the [Tier 6 strategy and review gates](docs/CBBD_TIER6_ACQUISITION_STRATEGY.md). Preserve pre-upgrade dashboard versions. Store the current tier, advertised limit and dated available balance separately from historical endpoint counts. The runner counts other jobs already reserved in the same private SQLite ledger toward the project ceiling. Keep owner attestation bounds exclusive of rows counted in the dashboard tally or request ledger.


### S05R.02 offline qualification

Run against the original authenticated acquisition workspace and pinned read-only CBBD cache. Use a new output filename in the private ledger directory. The command verifies the acquisition manifest, raw capture hashes and exact reference versions before analysis. It requires no key and issues no provider requests.

    s05r_ledger="$HOME/.local/share/bballbayes/experiments/s05r02-request-ledger"
    s05r_cache="$HOME/.local/share/bballbayes/cbbd"
    env -u CBBD_API_KEY python3 -m scripts.s05r_qualify \
        --ledger-dir "$s05r_ledger" --cache-dir "$s05r_cache" \
        --output "$s05r_ledger/qualification-replay.json"
    env -u CBBD_API_KEY python3 tools/check.py

The private output contains program, season, era, exception and cutoff aggregates. Keep it with the acquisition evidence. The public summary conveys the measured gates and independent evidence gaps. [Qualification results](docs/S05R_QUALIFICATION_RESULTS.md)

### S05R historical research acquisition

Prepare the frozen player-box and roster plan with no key and no provider requests.

    s05r_job="$HOME/.local/share/bballbayes/experiments/s05r02-historical"
    s05r_ledger="$HOME/.local/share/bballbayes/experiments/s05r02-request-ledger"
    s05r_cache="$HOME/.local/share/bballbayes/cbbd"
    env -u CBBD_API_KEY python3 -m scripts.s05r_historical prepare \
        --workspace "$s05r_job" --ledger-dir "$s05r_ledger" --cache-dir "$s05r_cache"

After separate owner authorization, copy owner-approval.example.json to owner-approval.json inside the private historical workspace and keep mode 0600. Use the printed plan digest, current UTC date, reviewed rights evidence and current commitments. Include all project attempts and failures outside the shared ledger in the nonledger bound, while the runner counts existing ledger rows itself. Include basketball and football commitments in the shared bound. Replace the nulls with owner-reviewed values. Keep the API key out of the file.

    {
      "authorize": null,
      "plan_sha256": null,
      "approved_utc_date": null,
      "quota_month_utc": null,
      "terms_effective_date": "2026-08-12",
      "core_endpoints_confirmed": null,
      "other_account_clients_paused": null,
      "licensee": null,
      "accounting_evidence": null,
      "additional_cost_usd": 0,
      "approved_attempts": null,
      "approved_workspace_bytes": null,
      "dashboard_remaining_metered_calls": null,
      "nonledger_project_attempts_upper_bound": null,
      "other_project_commitments_upper_bound": null,
      "other_shared_metered_commitments_upper_bound": null
    }

The authorization value for the later approved session is execute historical player-box and roster acquisition. The proposed limits are 5,000 attempts and 10,737,418,240 workspace bytes. Run the following only from the authorized owner terminal with CBBD_API_KEY securely supplied in its environment. Use the same paths and a refreshed approval for a later UTC date.

    python3 -m scripts.s05r_historical execute \
        --workspace "$s05r_job" --ledger-dir "$s05r_ledger" --cache-dir "$s05r_cache" \
        --approval "$s05r_job/owner-approval.json"

If a process was interrupted after making a reservation, review its private ledger row and any retained partial body. To mark the examined attempt and allow its bounded retry, run:

    env -u CBBD_API_KEY python3 -m scripts.s05r_historical mark-interrupted \
        --workspace "$s05r_job" --ledger-dir "$s05r_ledger" --request-id REVIEWED_REQUEST_ID

After capture, audit offline with a new private report name.

    env -u CBBD_API_KEY python3 -m scripts.s05r_historical_audit \
        --workspace "$s05r_job" --ledger-dir "$s05r_ledger" --cache-dir "$s05r_cache" \
        --report-name historical-audit-verified-v2.json
    env -u CBBD_API_KEY PYTHONPATH="$PWD/tools/offline" PYTHONDONTWRITEBYTECODE=1 \
        python3 -m unittest discover -s tests -p 'test_s05r_historical.py' -v
    env -u CBBD_API_KEY python3 tools/check.py

[Historical research scope, qualification and owner review](docs/S05R_HISTORICAL_ACQUISITION.md)

## S07.P04 bounded historical acquisition

Run the isolated offline checks with
`env -u CBBD_API_KEY python3 -m unittest discover -s tests -p test_historical_acquisition.py -v`
and the full suite with `env -u CBBD_API_KEY python3 tools/check.py`.
The [batch runbook](docs/CBBD_HISTORICAL_BATCH_EXECUTION.md) gives the private preparation command, scope, approval inputs, progress report and DuckDB/Parquet export.

### Batch 1 validation replay

From the reviewed checkout, set `inventory`, `plan`, `contract`, `cache`, `historical` and `pilot` to the absolute private paths for the gap inventory, original Batch 1 plan, archived OpenAPI JSON, reference SQLite cache, original historical workspace and quiesced pilot directory. This offline comparison requires the original installed validator. It creates a private supplement for review and no execution approval. Use the verified local [DuckDB environment](docs/CBBD_HISTORICAL_BATCH_EXECUTION.md#duckdb-release-check) for regression tests.

```bash
set -euo pipefail
umask 077
workspace="$(mktemp -d "$HOME/.local/share/bballbayes/experiments/s07-validation.XXXXXXXX")"
env -u CBBD_API_KEY python3 -IB tools/replay_historical_validation.py \
  --inventory "$inventory" --plan "$plan" --contract "$contract" --cache "$cache" \
  --historical "$historical" --pilot "$pilot" --workspace "$workspace"
env -u CBBD_API_KEY PYTHONPATH="$PWD/tools/offline:$PWD/tests" PYTHONDONTWRITEBYTECODE=1 \
  "$venv/bin/python" -m unittest test_historical_acquisition -v
env -u CBBD_API_KEY "$venv/bin/python" tools/check.py
python3 -IB tools/historical_acquisition.py fingerprint
git diff --check
```

See the [incident report and owner gates](docs/CBBD_HISTORICAL_VALIDATION.md) before any transition. The existing installation and ledger must be preserved.

### Attempt 493 operator procedures

The [offline installation, review, resolution and activation gates](docs/CBBD_RECOVERY_493.md) use the reviewed application at `4da0a74723bdb490d9f2bed23cd629b8e7accc39`. The private workstation runbook contains the complete Bash block with absolute paths and frozen digests. The maintenance sources stay outside the reviewed application. For offline checks only, use the verified DuckDB environment from the [batch runbook](docs/CBBD_HISTORICAL_BATCH_EXECUTION.md#duckdb-release-check).

```bash
bash -n deploy/historical/install-493.sh
bash -n deploy/historical/gates-493.sh
git archive --format=tar 4da0a74723bdb490d9f2bed23cd629b8e7accc39 | sha256sum
env -u CBBD_API_KEY PYTHONPATH="$PWD/tools/offline:$PWD/tests" PYTHONDONTWRITEBYTECODE=1 \
  "$venv/bin/python" -m unittest test_historical_493 test_historical_acquisition -v
env -u CBBD_API_KEY "$venv/bin/python" tools/check.py
git diff --check
```

## S07.P04 monthly historical downloader

[DATA-07 operation, limits and outcomes](docs/CBBD_MONTHLY_ACQUISITION.md#historical-operation). Use the reviewed checkout. The default command is an offline count using the private development references and archived contract. For tests, use the [verified local Python environment](docs/CBBD_HISTORICAL_BATCH_EXECUTION.md#duckdb-release-check).

```bash
env -u CBBD_API_KEY /usr/bin/python3 -IB tools/monthly_acquisition.py
env -u CBBD_API_KEY PYTHONPATH="$PWD/tools/offline:$PWD/tests" PYTHONDONTWRITEBYTECODE=1 \
  "$venv/bin/python" -m unittest test_monthly_acquisition -v
env -u CBBD_API_KEY "$venv/bin/python" tools/check.py
bash -n deploy/monthly/deploy.sh && bash -n deploy/monthly/activate.sh && bash -n deploy/monthly/update.sh
systemd-analyze verify --man=no --generators=no deploy/monthly/bballbayes-monthly.service
```

**Deploy once after approval** from a clean reviewed checkout as the workstation owner. Installation creates a separate inactive service.

```bash
bash deploy/monthly/deploy.sh
```

**Activate once per UTC month after approval.** This command authorizes live requests. Enter the three reviewed bounds in the order described in the [runbook](docs/CBBD_MONTHLY_ACQUISITION.md#historical-operation).

```bash
sudo /bin/bash /opt/bballbayes-monthly/app/deploy/monthly/activate.sh
```

Inspect progress with `sudo journalctl -u bballbayes-monthly.service -n 12 -o cat`. Pause with `sudo systemctl disable --now bballbayes-monthly.service`. Run the separate offline audit when the account lock is free.

```bash
sudo -u bballbayes-dispatch /usr/bin/python3 -IB /opt/bballbayes-monthly/app/tools/monthly_acquisition.py audit
```

**Inspect a quota stop without installing or resuming.** From the reviewed checkout on the host, run the following read-only checks. Keep private balances out of public reports.

```bash
journalctl --utc -u bballbayes-monthly.service --no-pager -n 16
sudo -u bballbayes-dispatch /usr/bin/python3 -IB - < tools/monthly_quota.py
```

The diagnostic uses the installed modules, verifies the installation and acquires the account lock. It checks the latest DATA-07 result against the immutable receipt, reports the previous balances and reservation bound, and leaves the incident and all charges intact. It needs no service credential. [Interpret the result](docs/CBBD_MONTHLY_ACQUISITION.md#quota-stops)

**Update the stopped `f1218d6` release and resume only after owner authorization.** From a clean reviewed checkout as the workstation owner, supply the shared ledger attempt ID from the verified diagnostic. This command uses sudo and starts live requests under the existing monthly approval.

```bash
bash deploy/monthly/update.sh "$attempt_id"
```

The update verifies the prior installation, backs up its module and software pin, and replaces only the monthly module and its pin. The dispatcher checks the active approval, account lock and receipt before recording a disposition and clearing the matching incident. A rejected disposition prevents startup and restores the previous software. No new activation, sweep or approval is required. [Balance accounting and resumption](docs/CBBD_MONTHLY_ACQUISITION.md#quota-stops)
