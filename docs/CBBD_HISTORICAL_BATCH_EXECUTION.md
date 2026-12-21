# S07.P04 bounded historical acquisition

**Batch 1 is stopped.** Follow the [incident review and bounded recovery gates](CBBD_HISTORICAL_VALIDATION.md) for the existing installation. Keep its approval history and all five starts. The fresh installation and ordinary renewal steps below cannot recover attempt 493.

The owner accepted the acquisition design at `98a9aa4fa1dc3ba10e2dc895dad221d47812e816`. This checkpoint implements the first batch offline. An authenticated run requires a separately authorized deployment and a single active batch approval.

## First batch

| Control | Bound |
| --- | --- |
| Development data | Explicit ending years 2017–2025. Box rows also need a game ID and UTC start date from the pinned positive schedule |
| Data requests | 1,449 nominal across seven endpoint families. Opening and closing account observations bring the total to 1,451 nominal including quota probes |
| Sentinel gates | 17 first-in-era queries across the represented route and era pairs. A nonempty, scope-checked capture is required for each before the remaining work starts |
| Attempts | 2,000 cumulative starts, including probes, retries, saturated parents and split children. Up to three starts for one logical request. Up to 120 starts or ten minutes per lock tranche |
| Reserved current-season capacity | At least 7,224 attempts and 7,224 shared metered calls above separate outside commitments. All starts still count against the shared project and account ceilings |
| Quota evidence | Opening and closing authenticated `/info`, additional account observations only when the shared lease goes stale, and conservative reconciliation against the existing ledger |
| Storage and cost | 6 GiB private raw workspace, existing disk-free margin, Tier 6 shared pool, $0 incremental cost |
| Authorization | One frozen plan and one active UTC window of at most six hours within a billing month. Owner renewal after expiry shares the original cumulative cap, storage limit and current-season reserve |
| Time | Approximately 48 minutes of minimum serial pacing for nominal starts, around 1.6 hours at four seconds per start, before interruptions and retries |

The repair phase covers the approved missing team-box dates, player-box dates and roster seasons. The bulk phase covers the season directory, recruiting players and teams, and one ratings snapshot per day in the frozen first-to-last-final ranges. Sentinel saturation and ordinary saturation on the two box routes invoke nonoverlapping UTC splits in the same approval. Those routes expose date bounds. The other first-batch routes expose no reviewed pagination or subdivision, so saturation there stops the batch. Temporary transport or provider failures use bounded backoff and retain the charged-attempt upper bound. Scope, fence, quota and evidence failures require review. Empty bulk results remain explicit coverage observations. Candidate rows never confer Division I membership or verified historical availability.

## Gate 1. Offline owner deployment

Use the reviewed checkout and set `reviewed` to the independently accepted full commit SHA. Set `inventory` and `contract` to the existing private gap manifest and archived OpenAPI file. The alternatives below concern a fresh historical installation. A previous historical installation with evidence requires its own reviewed software transition. This release uses a separate application path and preserves the installed prospective release, original dispatcher identity, ledger, lock and systemd credential source. Run no service in this gate.

```bash
set -euo pipefail
umask 077
: "${reviewed:?Set the independently reviewed commit SHA}"
: "${inventory:?Set the absolute private inventory path}"
: "${contract:?Set the absolute archived contract path}"
[[ "$(git rev-parse HEAD)" == "$reviewed" && -z "$(git status --porcelain)" ]]
stage="$(mktemp -d "${TMPDIR:-/tmp}/bballbayes-historical.XXXXXXXX")"
python3 tools/historical_acquisition.py prepare \
  --inventory "$inventory" --contract "$contract" --workspace "$stage"
git archive --format=tar "$reviewed" > "$stage/release.tar"
fingerprint="$(python3 -I tools/historical_acquisition.py fingerprint)"
plan_pin="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["plan_sha256"])' "$stage/approval.template.json")"
```

Expected output is 1,449 nominal data queries, 17 sentinels and a disabled template. The deployment block refuses an existing historical app or control directory. Preserve a failed staging directory locally for inspection.

```bash
app=/opt/bballbayes-historical/app
control=/etc/bballbayes-prospective/historical
ledger=/var/lib/bballbayes-prospective/ledger
raw=/var/lib/bballbayes-prospective/historical-2017-2025
group=bballbayes-dispatch
old_app=/opt/bballbayes/app/tools/prospective_worker.py
[[ ! -e "$app" && ! -L "$app" && ! -e "$control" && ! -L "$control" && ! -e "$raw" && ! -L "$raw" ]]
old_code="$(sudo /usr/bin/python3 -I "$old_app" fingerprint)"
lock_before="$(sudo stat -c '%d %i' "$ledger/pilot.lock")"
read -r lock_dev lock_ino <<< "$lock_before"
sudo install -d -o root -g root -m 0755 /opt/bballbayes-historical
staged_app="$(sudo mktemp -d /opt/bballbayes-historical/.stage.XXXXXXXX)"
sudo tar --extract --file="$stage/release.tar" --directory="$staged_app" --no-same-owner
[[ "$(sudo /usr/bin/python3 -I "$staged_app/tools/historical_acquisition.py" fingerprint)" == "$fingerprint" ]]
sudo find "$staged_app" -type d -exec chmod 0755 {} +
sudo find "$staged_app" -type f -exec chmod 0644 {} +
sudo mv -nT "$staged_app" "$app"
[[ ! -e "$staged_app" ]]
sudo install -d -o root -g "$group" -m 0750 "$control" "$control/approvals"
sudo install -d -o "$group" -g "$group" -m 0700 "$raw" "$raw/objects" "$raw/receipts"
sudo install -o root -g "$group" -m 0440 "$stage/plan.json" "$control/plan.json"
sudo install -o root -g "$group" -m 0440 "$inventory" "$control/inventory.json"
sudo install -o root -g "$group" -m 0440 "$contract" "$control/contract.json"
printf '{"plan_sha256":"%s","code_sha256":"%s","lock_device":%s,"lock_inode":%s}\n' \
  "$plan_pin" "$fingerprint" "$lock_dev" "$lock_ino" > "$stage/execution.json"
sudo install -o root -g "$group" -m 0440 "$stage/execution.json" "$control/execution.json"
sudo systemd-analyze verify "$app/deploy/historical/bballbayes-historical-batch.service"
[[ "$(sudo stat -c '%d %i' "$ledger/pilot.lock")" == "$lock_before" ]]
[[ "$(sudo /usr/bin/python3 -I "$old_app" fingerprint)" == "$old_code" ]]
sudo test ! -e "$control/approval.json"
printf '%s\n' 'Verified separate historical installation'
```

Keep the existing prospective socket and timer inactive for the first run. The already-installed prospective release predates historical per-job attribution and includes historical rows when computing its own job usage. A later concurrent activation requires prospective software that distinguishes the two reservation types. Both releases share the same account ceiling and original lock without a ledger migration. This procedure installs no persistent unit. The historical app is separate, so disabling its active authorization leaves the prospective installation available with its existing fingerprint.

## Gate 2. One bounded authenticated authorization

Run this gate only after explicit permission to dispatch. Set `nonledger_attempts`, `outside_project` and `outside_metered` to the independently established conservative integer bounds. These exclude the separately reserved current-season floor. The script timestamps the active window at the trusted host clock and caps it at six hours or five minutes before UTC billing reset, whichever is earlier. If a prior window expired, append `--renew` to the candidate command. The helper resolves the previous archived approval automatically. Same-month quota bounds cannot decrease. A new billing month requires new conservative bounds.

```bash
set -euo pipefail
umask 077
: "${nonledger_attempts:?Set the conservative nonledger bound}"
: "${outside_project:?Set the conservative outside-project bound}"
: "${outside_metered:?Set the conservative outside-metered bound}"
app=/opt/bballbayes-historical/app
candidate="$(mktemp "${TMPDIR:-/tmp}/historical-approval.XXXXXXXX.json")"
sudo /usr/bin/python3 -I "$app/tools/historical_acquisition.py" candidate \
  --nonledger-attempts "$nonledger_attempts" --outside-project "$outside_project" \
  --outside-metered "$outside_metered" > "$candidate"
sudo /bin/bash "$app/deploy/historical/activate.sh" "$candidate"
```

Activation archives the exact approval before launch. A runtime-only oneshot links the archived approval as active once, validates the original account lock and fence, and runs tranches automatically. Its stop handler removes the active link on completion, failure, timeout or an explicit stop. A reboot also removes the runtime unit. If a reboot or abrupt shutdown leaves the active link on disk, use the closure block after verifying service inactivity before considering renewal. A surviving activation marker prevents the same approval from being reopened. The approved plan and all issued attempts, including ambiguous attempts, remain recorded. The closing probe uses the existing quota controls. A stale lease rotates to a slot pinned to the billing month and last verified ledger observation. An interrupted refresh retries that slot, and a subsequent expiry may create a new slot on the same UTC date.

Expected success is an archived approval pin and JSON with `"status":"audit-pass"`. Authorization expiry, exhausted quota or storage, an empty sentinel, an ambiguous send, or a validation or quota incident stops the run. Investigate these dispositions before reconsidering execution. Renewal requires expiry, inherits the original plan and limits, and cannot clear an incident or reset retries, data slots or issued starts. There is no timer to enable.

## Gate 3. Closure and read-only audit

The activation command runs the audit after successful closure. To repeat it, set `approval_pin` to the displayed archived pin. The shell checks service state and approval closure, and the audit verifies the archived chain, ledger integrity, original lock, fence, receipt hashes, opening and closing quota evidence, each expected query and every sentinel. The audit uses no credential or authenticated transport.

```bash
set -euo pipefail
: "${approval_pin:?Set the archived approval pin}"
unit=bballbayes-historical-batch.service
app=/opt/bballbayes-historical/app
control=/etc/bballbayes-prospective/historical
[[ "$(sudo systemctl show "$unit" -p ActiveState --value)" =~ ^(inactive|failed)$ ]]
sudo test ! -e "$control/approval.json"
sudo test ! -L "$control/approval.json"
sudo runuser -u bballbayes-dispatch -- /usr/bin/python3 -I "$app/tools/historical_acquisition.py" audit "$approval_pin"
```

For an interrupted boot, after verifying `ActiveState` is `inactive` or `failed`, close a surviving active link with `sudo rm -f -- /etc/bballbayes-prospective/historical/approval.json`. The archived authorization, activation marker, receipts and ledger stay intact. For operational rollback keep the private historical tree, controls and archive, leave the historical approval closed, and use the separately installed prospective release. Neither procedure changes the prospective credential or original ledger.

## Progress and warehouse

Use `status` or `warehouse` as the owner of the private ledger snapshot and capture root. Both inspect a consistent read-only snapshot acquired under the original lock and use explicit paths.

```bash
python3 tools/historical_acquisition.py status \
  --inventory "$inventory" --contract "$contract" --plan "$stage/plan.json" \
  --ledger "$ledger_root" --raw "$historical_root"
```

For Parquet, replace `status` with `warehouse` and add `--destination "$private_warehouse_root"`. The optional DuckDB package is needed only for export. The exporter revalidates hashes and scope, stages private Zstandard Parquet tables for receipts, observations and deduplicated row versions, then publishes an immutable checksummed generation. Directory teams and conferences have distinct natural keys and retain their common receipt. The exporter validates split captures against the exact child query. Repeated bytes retain separate attempt receipts. Historical availability is NULL. The same schema is available for existing verified 2027 observations with `warehouse-current --ledger "$ledger_root" --raw "$current_2027_root" --destination "$current_warehouse_root"`. The current export preserves the captured availability evidence and omits saturated and quarantined bodies. It takes the original lock for a consistent read, so use an offline maintenance interval. Keep historical and 2027 roots physically separate when registering analytical views. Build strict as-of relations only from rows with a verified availability time and use the historical relation for retrospective work. No protected partition is an input.

The broader endpoint catalog remains the roadmap for subsequent batches. High-volume plays, substitutions, lineups, unfiltered catalogs, additional low-frequency families and production warehouse qualification require their reviewed selectors, sentinel coverage and capacity checks. The existing prospective planner continues to own 2027 due slots, late finals and versioned current-season captures under its own authorization. Persistent scheduling still has a separate approval and host acceptance gate.

## DuckDB release check

Use the verified DuckDB 1.5.6 CPython 3.10 x86-64 wheel. Its SHA-256 is `dbd348e9ebdc8b28f1f9930efb5a74a382063c35d9c43901075566fbae50ab5c`. Set `wheel` to the absolute local path. This verification uses only synthetic fixtures.

```bash
set -euo pipefail
: "${wheel:?Set the local DuckDB wheel path}"
printf '%s  %s\n' dbd348e9ebdc8b28f1f9930efb5a74a382063c35d9c43901075566fbae50ab5c "$wheel" |
  sha256sum --check --status
venv="$(mktemp -d "${TMPDIR:-/tmp}/bballbayes-duckdb.XXXXXXXX")"
python3.10 -m venv "$venv"
"$venv/bin/python" -m pip --isolated --disable-pip-version-check install --no-index --no-deps --no-cache-dir "$wheel"
env -u CBBD_API_KEY PYTHONPATH="$PWD/tools/offline:$PWD/tests" PYTHONDONTWRITEBYTECODE=1 \
  "$venv/bin/python" -m unittest test_historical_acquisition.HistoricalTest.test_actual_parquet_generation -v
env -u CBBD_API_KEY "$venv/bin/python" tools/check.py
```

Require the Parquet test to pass. It publishes immutable files, reopens them with DuckDB, checks the separate team and conference keys, confirms historical availability stays NULL, and verifies that repeat publication yields the same manifest. [Offline deployment checkpoint](../completed.md#s07p04--verify-parquet-and-prepare-deployment)
