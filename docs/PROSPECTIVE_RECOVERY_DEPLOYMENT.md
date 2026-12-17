# Owner procedure for the reviewed recovery release

The independently reviewed release is `3578d3d83e021884f5d5312e7e60f5f70cd329bd`. Run each block in the same dedicated Bash terminal. Stop on any error and retain the private artifacts. The three gates require separate owner approvals. Keep CBBD and CFBD clients paused throughout. Use the established encrypted storage, including the backup directory, and keep all operational evidence and digests private.

## Gate 1 — Offline production deployment

With separate owner approval, perform local snapshots, offline verification and replacement of the application and dispatcher configuration. Leave the incident latched and both dispatch and scheduling inactive. Retain the previous release and configuration as a pair.

### 1. Pin the reviewed object and confirm quiescence

Run from the local review checkout with both the reviewed release object and the reviewed procedure commit already present.

```bash
set +x
set -euo pipefail
umask 077
rev=3578d3d83e021884f5d5312e7e60f5f70cd329bd
new=7d55621178d2777d5276a5732ad67b85db94f1c5a927529921beb18ff9ed3b7e
old=b64225fc59a46f098a0c1d79472902461d2f9d3bce328bbc042c2ae6bae56c0e
opt=/opt/bballbayes
etc=/etc/bballbayes-prospective
data=/var/lib/bballbayes-prospective
lock=$data/ledger/pilot.lock
test "$(git rev-parse --verify "$rev^{commit}")" = "$rev"
read -r -p 'Full SHA of the reviewed procedure commit: ' procedure
test "$(git rev-parse --verify "$procedure^{commit}")" = "$procedure"
git merge-base --is-ancestor "$rev" "$procedure"
sudo -v
```

```bash
quiet() {
    local enabled active brokers
    enabled=$(systemctl is-enabled bballbayes-prospective.socket) || test "$enabled" = disabled || return 1
    active=$(systemctl is-active bballbayes-prospective.socket) || test "$active" = inactive || return 1
    test "$enabled:$active" = disabled:inactive || return 1
    brokers=$(systemctl list-units --plain --no-legend --no-pager \
        --state=activating,active,deactivating,failed 'bballbayes-prospective@*.service') || return 1
    test -z "$brokers" && sudo test ! -e /run/bballbayes-prospective.sock &&
        sudo test ! -L /run/bballbayes-prospective.sock &&
        sudo test ! -e "$etc/approval.json" && sudo test ! -L "$etc/approval.json"
}
fp() { /usr/bin/python3 -IB "$1/tools/prospective_worker.py" fingerprint; }
quiet
sudo test -f "$lock"
sudo test ! -L "$lock"
inode=$(sudo stat -c '%d:%i' "$lock")
test "$(fp "$opt/app")" = "$old"
```

Expect the installed production fingerprint to match the previously verified `c90ba7c` release. Independently confirm the planner timer is inactive for its provisioned identity and other account clients are paused. Stop if that verification is unavailable, if a broker instance appears above, or if the recorded lock identity differs from the migration acceptance.

### 2. Stage the release and make a verified private backup

```bash
stage=$(sudo mktemp -d "$opt/app.before-recovery.XXXXXX")
sudo chmod 0755 "$stage"
git archive "$rev" scripts/prospective scripts/cbbd_cache.py scripts/cbbd_normalization.py \
    scripts/check_cbbd_coverage.py scripts/s05r_preflight.py tools/prospective_worker.py \
    tools/prospective_canary_plan.py deploy/prospective |
    sudo tar --no-same-owner -xf - -C "$stage"
sudo chmod -R a+rX,go-w "$stage"
test -z "$(sudo find "$stage" \( ! -user root -o -perm /022 -o -type l \) -print -quit)"
test "$(fp "$stage")" = "$new"
for unit in bballbayes-prospective.socket bballbayes-prospective@.service; do
    sudo cmp "$stage/deploy/prospective/$unit" "/etc/systemd/system/$unit"
done
```

Expect the reviewed fingerprint and byte-identical installed units. Retain the existing rollback release from the original provisioning.

```bash
quiet
backup=$(sudo mktemp -d "$data/cutover-backup/recovery.XXXXXX")
sudo bash -s -- "$backup" "$opt" "$etc" "$data" "$inode" <<'BACKUP'
set -euo pipefail
umask 077
backup=$1 opt=$2 etc=$3 data=$4 inode=$5
exec 9<"$data/ledger/pilot.lock"
flock -xn 9
test "$(stat -Lc '%d:%i' /proc/self/fd/9)" = "$inode"
for db in "$data/ledger/requests.sqlite3" "$data/2027/observations.sqlite3"; do
    test -f "$db" && test ! -L "$db" || exit 1
    for suffix in -wal -shm -journal; do
        test ! -e "$db$suffix" && test ! -L "$db$suffix" || exit 1
    done
done
tar --atime-preserve=system -cf "$backup/state.tar" -C "$data" ledger/requests.sqlite3 2027
tar --atime-preserve=system -cf "$backup/app.tar" -C "$opt" app
tar --atime-preserve=system -df "$backup/state.tar" -C "$data"
tar --atime-preserve=system -df "$backup/app.tar" -C "$opt"
cp -a "$etc/dispatcher.json" "$backup/dispatcher.original.json"
cmp "$etc/dispatcher.json" "$backup/dispatcher.original.json"
cd "$backup"
sha256sum state.tar app.tar dispatcher.original.json > SHA256SUMS
sync -f "$backup"
sha256sum --quiet -c SHA256SUMS
BACKUP
```

Expect a successful archive comparison and checksum verification. This snapshot includes both databases and the 2027 state tree, including private capture objects and quarantine. The original lock is held but excluded from the archive. Stop on SQLite sidecars, a busy lock, changed bytes, or an unexpected path. Preserve the archived closed approval and original replay evidence separately on the same protected storage.

### 3. Generate and verify the successor configuration

Use the canonical configuration digest from the original private acceptance record. The release archive changes only the software fingerprint in the configuration.

```bash
read -r -s -p 'Original canonical configuration SHA-256: ' prior_pin
printf '\n'
next=$(sudo mktemp "$etc/.dispatcher.before-recovery.XXXXXX")
sudo /usr/bin/python3 -IB - "$stage" "$backup" "$next" "$new" "$prior_pin" <<'CONFIG'
import json
from pathlib import Path
import sys

app, backup, target = map(Path, sys.argv[1:4])
expected, prior = sys.argv[4:]
sys.path.insert(0, str(app))
from scripts.prospective.configuration import Configuration, code_sha256

doc = json.loads((backup / "dispatcher.original.json").read_bytes())
before = Configuration.from_document(doc)
assert before.pin == prior
doc["manifest"]["code_sha256"] = code_sha256(app)
after = Configuration.from_document(doc)
assert after.manifest.code_sha256 == expected and after.pin != before.pin
assert after.requests == before.requests and after.canary_games == before.canary_games
target.write_text(json.dumps(doc, sort_keys=True) + "\n", encoding="utf-8")
(backup / "successor.canonical.sha256").write_text(after.pin + "\n", encoding="ascii")
CONFIG
sudo chown root:bballbayes-dispatch "$next"
sudo chmod 0640 "$next"
before_bytes=$(sudo sha256sum "$backup/dispatcher.original.json" | cut -d' ' -f1)
after_bytes=$(sudo sha256sum "$next" | cut -d' ' -f1)
printf '%s\n' "$after_bytes" | sudo tee "$backup/successor.file.sha256" >/dev/null
```

Retain the exact successor file hash and canonical configuration digest in the private evidence record.

### Generate the private candidate automatically

Use the same Gate 1 shell, the first attempt ID from the private original canary inventory and the full SHA of the reviewed candidate-preparation procedure commit. Review the [candidate generator](operations/prepare_recovery_candidate.py) before running it.

```bash
read -r -p 'Full SHA of the reviewed candidate-procedure commit: ' candidate_procedure
test "$(git rev-parse --verify "$candidate_procedure^{commit}")" = "$candidate_procedure"
git merge-base --is-ancestor "$rev" "$candidate_procedure"
read -r -p 'First original canary attempt ID: ' first_attempt
quiet
git show "$candidate_procedure:docs/operations/prepare_recovery_candidate.py" |
    sudo /usr/bin/python3 -IB - "$stage" "$backup" "$next" "$inode" "$first_attempt"
```

The corrected generator preloads the reviewed endpoint schemas before Landlock. The broker and incident-resolution command already preload the same schemas through the reviewed worker entry point. Use the existing staged release and successor fingerprint.

The generator finds the uniquely matching archived canary approval in the existing control directory or private deployment backup, using the `approval.closed*.json` convention. It takes the original account lock and checks the original binding, fence and incident. As the dispatcher identity, it opens both SQLite databases read-only, retrieves the six exact stored receipt hashes and verifies all eight original attempts, the retained captures and the quarantine against the corrected validator.

The original replay procedure did not mandate a timestamp artifact. If an existing root-controlled `offline-replay.json` in the private deployment backup or control directory contains a matching attempt, payload, receipt and contract hash, `result` of `passed`, trusted `validator_commit` and an eligible `validated_at`, the generator retains that timestamp. The field names are `attempt`, `payload_sha256`, `receipt_sha256`, `contract_sha256`, `result`, `validator_commit` and `validated_at`. When no uniquely matching timestamp is available, the successful read-only replay's UTC completion time becomes the validation timestamp. Original receipt times and availability remain unchanged.

The generator writes a new private `$backup/recovery.json` and prints its canonical digest and timestamp provenance. It creates a unique authorization ID and proposes a 45-minute window beginning ten minutes after verification. If that interval cannot fit the reviewed manifest, original quota month or reset guard, it stops without creating the file. The proposal grants no authority. Keep the file and digest private, and leave activation and maintenance approvals absent.

### Diagnose a failed candidate generation

Use the reviewed [read-only diagnostic](operations/diagnose_recovery_candidate.py) from the candidate diagnostic commit. Use the same Gate 1 shell and first original attempt ID.

```bash
read -r -p 'Full SHA of the reviewed diagnostic commit: ' diagnostic
test "$(git rev-parse --verify "$diagnostic^{commit}")" = "$diagnostic"
git merge-base --is-ancestor "$rev" "$diagnostic"
quiet
git show "$diagnostic:docs/operations/diagnose_recovery_candidate.py" |
    sudo /usr/bin/python3 -IB - "$stage" "$backup" "$next" "$inode" "$first_attempt"
```

The diagnostic holds the original lock and checks the root-owned pins and archived approval, identity switch, Landlock, database opens and integrity, fence and incident, binding, receipt and disposition evidence, corrected validation, clock and window. Its output contains check labels, status and fixed error categories. Dependent checks are marked `SKIP` when their inputs fail. It writes no candidate or operational files.

The owner confirmed the original candidate generator failed on the lazy validator import with `EACCES`. Clean-process regression tests reproduce that failure on the original helper and exercise the corrected helper, recovery broker and incident-resolution entry point under actual Landlock confinement. The reviewed production worker preloads the schema module, while the original candidate generator enters Landlock before loading it. If the original path fails at schema loading, the diagnostic repeats verification in a second dispatcher child with the pinned schema loaded before the same Landlock rules. Both paths use the same lock, private evidence, limits and validators. The command exits nonzero when the original path fails, even if the comparison succeeds. A comparison pass identifies the import-order defect. It does not authorize candidate generation or deployment.

### 4. Verify the source evidence without writing to the ledger or store

Review the [offline verifier](operations/verify_recovery_evidence.py). Supply private paths and the SHA-256 from the accepted quarantine replay. On success, the verifier prints only a summary. It uses immutable SQLite reads after ruling out journal sidecars under the original lock. It opens raw evidence as the existing dispatcher identity.

```bash
read -r -p 'Private candidate recovery plan path: ' plan
read -r -p 'Private archived original approval path: ' closed
read -r -s -p 'Accepted quarantine payload SHA-256: ' quarantine_hash
printf '\n'
quiet
git show "$procedure:docs/operations/verify_recovery_evidence.py" |
    sudo /usr/bin/python3 -IB - "$stage" "$next" "$plan" "$closed" "$quarantine_hash" "$inode"
```

Stop on any discrepancy. Keep the original receipts, capture and quarantine bytes, and availability timestamps private. This verification runs the corrected validator on the original payloads and verifies both final matchup identities. It preserves the original quarantine disposition and its null availability.

### 5. Install the verified pair under the lock

Review the [paired exchange helper](operations/exchange_recovery_pair.py). Each path exchange is atomic on its own filesystem. The two together can be interrupted between exchanges. Keep the socket inactive and the activation absent. The helper checks the old pair before changing paths and reverses the first exchange if the second exchange fails. The original release and configuration are retained in the two staging entries.

### Verify the current pair and window without exchanging either path

Supply the full SHA of the reviewed exchange-helper correction. The helper runs the real worker fingerprint action for both application trees, verifies both configuration hashes and the backup under the account lock, and reports the proposed window from the private plan. A mixed pair, invalid backup, unreadable window or expired window is a stop for this preflight. An expired proposal remains private evidence and cannot authorize recovery.

```bash
read -r -p 'Full SHA of the reviewed exchange-helper correction: ' exchange_revision
test "$(git rev-parse --verify "$exchange_revision^{commit}")" = "$exchange_revision"
git merge-base --is-ancestor "$rev" "$exchange_revision"
quiet
git show "$exchange_revision:docs/operations/exchange_recovery_pair.py" |
    sudo /usr/bin/python3 -IB - "$opt" "$etc" "$data" "$backup" "$stage" "$next" \
        "$inode" "$old" "$new" "$before_bytes" "$after_bytes" --verify-only
```

After the read-only preflight and separate deployment approval, use the same reviewed helper for the exchange.

```bash
exchange_pair() {
    git show "$exchange_revision:docs/operations/exchange_recovery_pair.py" |
        sudo /usr/bin/python3 -IB - "$opt" "$etc" "$data" "$backup" "$stage" "$next" "$inode" "$1" "$2" "$3" "$4"
}
```

```bash
quiet
exchange_pair "$old" "$new" "$before_bytes" "$after_bytes"
test "$(fp "$opt/app")" = "$new"
test "$(fp "$stage")" = "$old"
test "$(sudo sha256sum "$etc/dispatcher.json" | cut -d' ' -f1)" = "$after_bytes"
test "$(sudo stat -c '%U:%G:%a' "$etc/dispatcher.json")" = root:bballbayes-dispatch:640
quiet
printf 'Verified recovery installation. Keep these rollback paths private.\n%s\n%s\n' "$stage" "$next"
```

Expect the new fingerprint, the successor file hash, the retained predecessor and an inactive socket. No systemd reload is needed because the installed units matched the release. The private plan remains a candidate until Gate 2. Record the rollback paths in the encrypted owner record before closing the terminal.

If the paired exchange is interrupted, keep the socket inactive. Check both fingerprints and both configuration file hashes before proceeding. A mixed pair requires review of which exchange completed. The verified predecessor remains in the staging pair or the backup. Never restore either operational database to undo an application installation.

### Gate 1 rollback before manifest succession

Use only while the original binding and incident are independently verified to be intact and before Gate 2. If the complete software and configuration exchange succeeded, reverse it with the same checks and lock.

```bash
quiet
exchange_pair "$new" "$old" "$after_bytes" "$before_bytes"
test "$(fp "$opt/app")" = "$old"
test "$(sudo sha256sum "$etc/dispatcher.json" | cut -d' ' -f1)" = "$before_bytes"
quiet
```

Expect the verified predecessor pair. After manifest succession, a rollback needs a separately reviewed forward transition that preserves the ledger and both manifest histories.

## Gate 2 — Offline incident resolution

Gate 1 is owner-accepted. Use the same private Gate 1 terminal, where `stage` and `next` now refer to the retained predecessor pair. Keep shared account clients paused. The [Gate 2 helper](operations/prepare_recovery_resolution.py) verifies the installed and retained software fingerprints, the exact configuration files and canonical pins, the private candidate and UTC window, the original lock, backup integrity, and the expected fence, incident and predecessor binding. It reruns source validation as the dispatcher with read-only databases and network access disabled.

Run the read-only preflight. The proposed window may still be upcoming. It must have time remaining when maintenance runs.

```bash
read -r -p 'Full SHA of the reviewed Gate 2 procedure commit: ' gate2_revision
test "$(git rev-parse --verify "$gate2_revision^{commit}")" = "$gate2_revision"
gate2() (
    set -euo pipefail
    git show "$gate2_revision:docs/operations/prepare_recovery_resolution.py" |
        sudo /usr/bin/python3 -IB - "$1" "$backup" "$stage" "$next" "$inode"
)
quiet && gate2 check
```

Expect `Gate 2 preflight passed`. If the window expired, preserve the expired candidate and prepare a fresh private candidate against the installed reviewed application and configuration, using the corrected generator. Then rerun the preflight. Keep any existing installed maintenance approval for review if an earlier Gate 2 attempt reached staging.

Under distinct owner approval for offline maintenance, stage the controls. The helper derives both digests, the actual UTC approval time and a distinct maintenance identifier. It preserves the private candidate and refuses to overwrite an existing maintenance approval.

```bash
read -r -p 'Type APPROVE-GATE-2 to approve offline incident resolution: ' gate2_approval
test "$gate2_approval" = APPROVE-GATE-2 && quiet && gate2 stage
```

Expect `Private Gate 2 plan and maintenance approval staged.` Run the execution block only under that approval. It repeats the preflight and checks the installed plan and maintenance approval immediately before invoking the reviewed worker.

```bash
quiet && gate2 confirm &&
    sudo -u bballbayes-dispatch /usr/bin/python3 -IB \
        /opt/bballbayes/app/tools/prospective_worker.py resolve-recovery
```

Expect `Recovery manifest and incident resolution recorded.` This command advances the manifest and releases the expected incident latch under the original lock. Stop on any failed check. An interrupted command can leave the successor bound with the latch still held. Keep the socket inactive and retain the controls and backup for review. [Offline incident procedure](PROSPECTIVE_CANARY_RECOVERY.md#4-resolve-the-incident-only-under-a-separate-maintenance-approval)

## Gate 3 — Authenticated recovery

The owner reported that Gate 2 recorded the manifest succession and incident resolution. Confirm independent acceptance of that record and keep all other CBBD and CFBD clients paused. Use the private Gate 1 backup. The fresh-terminal preflight below locates it by matching installed evidence. The [Gate 3 helper](operations/prepare_recovery_activation.py) verifies the installed fingerprint, private plan and immutable resolution, successor binding, original lock, dispatcher fence, window, source evidence, storage headroom and the nine-plus-one attempt allowance. It derives conservative bounds from the archived original approval and original reservation records, taking the highest recorded value for each bound. The owner must confirm those bounds still cover outstanding commitments and unrecorded attempts.

### Renew the expired execution window

The completed Gate 2 resolution continues to pin the original plan and successor manifest. The renewal runtime verifies that exact record, its source receipts and the existing fence. A root-owned execution approval pins the reviewed renewal software separately. New receipts and ledger reservations record the execution software fingerprint alongside the existing manifest lineage.

Renewal is available after the original execution window expires, within the original UTC quota month and reset guard, while all nine nominal requests remain. Once any recovery attempt is issued, only that exact execution approval can resume within its own window. A later window would require review of the remaining work and attempts.

From the Gate 1 terminal, set `renewal_revision` to the full reviewed local commit. Extract the exact code offline and derive the new fingerprint. This block makes a private local archive.

```bash
set -euo pipefail
git cat-file -e "$renewal_revision^{commit}"
umask 077
renewal_archive=$(mktemp --suffix=.tar)
git archive "$renewal_revision" scripts/prospective scripts/cbbd_cache.py \
    scripts/cbbd_normalization.py scripts/check_cbbd_coverage.py scripts/s05r_preflight.py \
    tools/prospective_worker.py tools/prospective_canary_plan.py deploy/prospective > "$renewal_archive"
renewal_preview=$(mktemp -d)
tar -xf "$renewal_archive" -C "$renewal_preview"
renewal_code=$(fp "$renewal_preview")
```

After separate deployment approval, stage and exchange only the reviewed application tree. Keep the socket disabled and inactive. The staged directory becomes the rollback application after the atomic exchange. Keep its path private.

```bash
quiet
test "$(fp "$opt/app")" = "$new"
renewal_stage=$(sudo mktemp -d "$opt/app.before-renewal.XXXXXX")
sudo tar --no-same-owner -xf "$renewal_archive" -C "$renewal_stage"
sudo chmod 0755 "$renewal_stage"
sudo chmod -R a+rX,go-w "$renewal_stage"
test "$(fp "$renewal_stage")" = "$renewal_code"
quiet
```

```bash
sudo /usr/bin/python3 -IB - "$opt/app" "$renewal_stage" "$lock" "$inode" "$etc" <<'PYTHON'
import ctypes
import fcntl
import os
from pathlib import Path
import sys

live, staged, lock_path, inode, controls = sys.argv[1:]
with os.fdopen(os.open(lock_path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as lock:
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    info = os.fstat(lock.fileno())
    assert f"{info.st_dev}:{info.st_ino}" == inode
    assert not os.path.lexists(Path(controls) / "approval.json")
    assert not os.path.lexists("/run/bballbayes-prospective.sock")
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.renameat2(-100, os.fsencode(live), -100, os.fsencode(staged), 2) != 0:
        raise OSError(ctypes.get_errno(), "Application exchange failed")
    directory = os.open(Path(live).parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)
PYTHON
test "$(fp "$opt/app")" = "$renewal_code"
test "$(fp "$renewal_stage")" = "$new"
quiet
```

Run the read-only preflight with the fingerprint derived from the reviewed archive. It verifies the installed configuration, exact resolution, bound successor, fence, quota commitments and eight original attempts. On explicit live approval, staging repeats the checks and computes the actual UTC start, 45-minute expiry, unique execution identifier and software and plan pins. Stop if the window cannot fit the original quota month.

```bash
gate3() (
    set -euo pipefail
    git show "$renewal_revision:docs/operations/prepare_recovery_activation.py" |
        sudo /usr/bin/python3 -IB - "$1" "$backup" "$inode" "$renewal_code"
)
quiet && gate3 check
```

### Read-only preflight from a fresh terminal

The owner confirmed the renewal installation and retained the previous reviewed application. Run this block from the owner account on the workstation. It selects one private Gate 1 backup by matching the installed plan bytes and dispatcher file hash. The helper checks the observed lock inode after acquiring the lock. The original migration inode was captured in the Gate 1 terminal, so this fresh-terminal command cannot independently compare against that historical value.

```bash
(
  set -euo pipefail
  repo="$HOME/.local/share/bballbayes/experiments/cbbd-discovery-review-checkout"
  revision=f6f345dab307cd11c50a0f0fafbd8ae3680335a9
  reviewed=95c2ae4200fb33315ffcc2be6f3ed1a834f2408a19ab32198f6630876740ff1f
  socket=bballbayes-prospective.socket
  test "$(systemctl is-enabled "$socket" || true)" = disabled
  test "$(systemctl show -p ActiveState --value "$socket")" = inactive
  units=$(systemctl list-units --no-legend --no-pager \
    --state=active,activating,deactivating,reloading 'bballbayes-prospective*')
  test -z "$units"

  backup=$(sudo bash -euc '
    shopt -s nullglob
    controls=/etc/bballbayes-prospective
    read -r live_hash _ <<< "$(sha256sum "$controls/dispatcher.json")"
    matches=()
    for dir in /var/lib/bballbayes-prospective/cutover-backup/recovery.*; do
      [[ -d "$dir" && ! -L "$dir" && -f "$dir/successor.file.sha256" ]] || continue
      cmp -s "$dir/recovery.json" "$controls/recovery.json" || continue
      [[ $(<"$dir/successor.file.sha256") == "$live_hash" ]] && matches+=("$dir")
    done
    if (( ${#matches[@]} != 1 )); then
      printf "%s\n" "Expected exactly one matching private Gate 1 backup." >&2
      exit 1
    fi
    printf "%s\n" "${matches[0]}"
  ')
  inode=$(sudo stat -c '%d:%i' /var/lib/bballbayes-prospective/ledger/pilot.lock)
  git -C "$repo" show "$revision:docs/operations/prepare_recovery_activation.py" |
    sudo /usr/bin/python3 -IB - check "$backup" "$inode" "$reviewed"
)
```

Expect `Gate 3 read-only preflight passed`. The helper derives the proposed window from trusted workstation time and reconstructs conservative quota bounds from the archived approval and original reservations. Fresh provider reconciliation occurs during the separately authorized opening and closing probes. Stop on a failed check.

### Prepare normal and failure shutdown

```bash
close_gate3() {
    local closed result=0
    if sudo test -f "$etc/approval.json"; then
        closed=$(sudo mktemp -d "$etc/.recovery-closed.XXXXXX") &&
            sudo mv -T -- "$etc/approval.json" "$closed/approval.json" || result=1
    fi
    sudo systemctl stop bballbayes-prospective.socket 'bballbayes-prospective@*.service' || result=1
    quiet || result=1
    return "$result"
}
```

### Execute only after explicit Gate 3 authorization

Confirm the exact resolved plan, covered quota commitments, paused shared-account clients, applicable data-use rights, the existing Tier 6 account and zero incremental cost. Keep the persistent timer disabled. Use the existing credential delivery and manual socket.

```bash
(
    set -euo pipefail
    read -r -p 'Type AUTHORIZE-GATE-3 only after approving this live recovery: ' consent
    test "$consent" = AUTHORIZE-GATE-3
    quiet
    gate3 stage
    trap 'rc=$?; trap - EXIT; close_gate3 || rc=1; exit "$rc"' EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
    sudo systemctl start bballbayes-prospective.socket
    sudo -u bballbayes-canary /usr/bin/python3 -IB \
        /opt/bballbayes/app/tools/prospective_worker.py recovery
)
```

Expect a successful client exit and private journal status `canary-complete`. The opening and closing authenticated `/info` calls count toward nine nominal requests. The opening reconciliation gates all metered work, and closing reconciliation is required for completion. The runtime enforces at most ten new attempts and 18 cumulative, at most 512 MiB, and the existing authorization window of at most 45 minutes. Routine manual dashboard checks are unnecessary. Keep raw evidence private, exclude protected data and preserve the ledger and the closed approval. The exit handler revokes the live approval and stops the manual socket and broker instances. On any nonzero exit, anomaly or partial result, keep dispatch closed and review the original window and ledger before any separately reviewed resume. [Bounded continuation](PROSPECTIVE_CANARY_RECOVERY.md#5-authorize-a-bounded-continuation)

## Final read-only acceptance audit

The owner reported `canary-complete` with client exit zero on December 17, 2026. The reported run used 17 cumulative attempts and nine new requests, carried five previously validated captures and revalidated one quarantined response offline. The private report includes quota and storage values. Treat these as owner-reported until the workstation audit passes.

Run from the checkout containing the reviewed audit commit. Set `audit_revision` to that commit and run:

```bash
(
    set -euo pipefail
    git show "$audit_revision:docs/operations/audit_recovery_completion.py" |
        sudo /usr/bin/python3 -IB -
)
```

The command checks socket and broker inactivity, timer state and closed approval archival. Under the original lock it verifies the immutable resolution, successor binding, legacy fence, original attempt and receipt pins, five preserved captures and the original quarantine. It reconciles all nine renewed slots, recalculates quota from the opening and closing observations and metered headers, and verifies receipt provenance, hashes, observation versions and response contracts. It compares the recalculated report with the private completion evidence, and distinguishes an empty response from a populated capture. Each verification reports PASS, FAIL or SKIP. Failure details are fixed categories, with no private values or subprocess error output. A successful audit prints aggregate results and route-level counts. The audit treats a silent exit 1 from systemd's filtered unit-file listing as an empty match set. Other command failures fail the check. The client exit code comes from the owner report. The earlier confirmed migration audit remains the evidence for the 471 migrated rows.

Keep exact request identifiers, approval bodies, balance values, timestamps finer than the public checkpoint and raw responses in private storage. A passing scoped audit establishes the canary's planned coverage and reconciliation. Data admission still depends on the independent qualification requirements.

## Next acquisition gates

1. Reuse the completed ending-year 2017–2025 historical player-box and roster capture and pinned schedule and team-box caches. Freeze a gap-only work package for the missing endpoint families. Sample unresolved route contracts and rights under separate bounded permission, then size and approve resumable batches by season and endpoint. Keep the existing fence and use a historical partition with a ledger-aware sender that cooperates with prospective reservations. The fenced legacy runner requires a reviewed integration before dispatch. Protect ending year 2026 and preserve historical availability labels. [Historical capture](S05R_HISTORICAL_ACQUISITION.md#verified-historical-capture-and-offline-audit) · [Acquisition priorities](CBBD_TIER6_ACQUISITION_STRATEGY.md)
2. Prepare 2027 incremental collection under S07.P04. Define daily incremental scope, priority freshness, resource ceilings, service identities and rollback, then rehearse boot, logout, restart and missed-slot recovery offline. Make the daily job idempotent and retain exact-version receipts, explicit gap dispositions and automatic provider reconciliation. A separately approved limited activation must produce seven consecutive reviewed days with at least 95% priority-slot dispatch by due time plus 15 minutes, full slot and attempt accounting, valid hashes and zero partition or secret leaks. Historical and prospective writers share the original ledger and lock. Qualification and model admission remain separately gated. [Operating acceptance](PROSPECTIVE_ACQUISITION_SPEC.md#implementation-phases-and-acceptance)
