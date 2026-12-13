# S07.P03 System76 provisioning and manual canary

The owner accepted the transient synthetic rehearsal. The host journal confirmed cross-UID authentication, kernel denials, delivery of the dummy credential, synchronized clock, timer execution and successful service termination. Provisioning, operational ledger cutover and authenticated execution require separate owner approval. Keep this runbook and its tracked request policy public. Keep the rendered host configuration, approvals, ledger, responses, credentials and host acceptance evidence private. [Request policy](PROSPECTIVE_CANARY_MANIFEST.json)

## Prepare the host after provisioning approval

Use a dedicated System76 terminal and the reviewed commit of the designated branch. Replace shell input values with the private owner-reviewed ones. Run each block in order and stop on any error. Confirm Python 3.10+, systemd 249 or compatible, Landlock ABI 3+, host libseccomp, UTC synchronization, and encrypted owner-controlled storage for /etc, the private review files, capture state, the ledger and its backup. Confirm at least 5 GiB plus 32 MiB free on the capture volume. Verify the host mount sources with `findmnt -T` and the encrypted backing devices with `lsblk -o NAME,TYPE,FSTYPE,MOUNTPOINTS`. Keep raw evidence and historical paths inaccessible to the production identities.

Create the three dedicated accounts once. If a name exists, inspect its UID, primary and supplementary groups and purpose before adopting it. These accounts require no interactive login or home directory for the canary.

```bash
set -euo pipefail
umask 077
read -r -p 'Reviewed full commit SHA: ' canary_commit
test "$(git rev-parse --verify "$canary_commit^{commit}")" = "$canary_commit"
git merge-base --is-ancestor 00a8e446c9b0cbbe4a70507625c07980fd4b3bfa "$canary_commit"
for role in planner dispatch canary; do
  sudo useradd --system --user-group --no-create-home --home-dir /nonexistent \
    --shell /usr/sbin/nologin "bballbayes-$role"
done
sudo usermod -a -G bballbayes-planner bballbayes-canary
id bballbayes-planner
id bballbayes-dispatch
id bballbayes-canary

canary_opt=/opt/bballbayes
canary_etc=/etc/bballbayes-prospective
canary_data=/var/lib/bballbayes-prospective
sudo install -d -o root -g root -m 0755 "$canary_opt" "$canary_etc" "$canary_data"
sudo install -d -o root -g root -m 0700 "$canary_etc/credentials" "$canary_data/cutover-backup"
sudo install -d -o bballbayes-dispatch -g bballbayes-dispatch -m 0700 \
  "$canary_data/ledger" "$canary_data/2027"
test ! -e "$canary_opt/app"
release="$(sudo mktemp -d "$canary_opt/.p03.XXXXXX")"
git archive "$canary_commit" scripts/prospective scripts/cbbd_cache.py scripts/cbbd_normalization.py \
  scripts/check_cbbd_coverage.py scripts/s05r_preflight.py tools/prospective_worker.py \
  tools/prospective_canary_plan.py deploy/prospective | sudo tar --no-same-owner -xf - -C "$release"
sudo chmod 0755 "$release"
sudo chmod -R a+rX,go-w "$release"
sudo mv -T -- "$release" "$canary_opt/app"
```

Use an already reviewed, rights-cleared contract snapshot and already known finals from a single completed UTC day in ending year 2027. Enter the provider game, home and away IDs in the approved order. The preparation tool resolves the three local UIDs, calculates the installed software fingerprint and validates the rendered manifest without credentials, network or account access. The complete private configuration and its canonical digest are the request pin. Compare the installed fingerprint with the tracked 15-leg policy and review the complete private pin before signing off. A plain file SHA-256 also identifies the exact rendered bytes.

```bash
read -r -p 'Private reviewed contract snapshot path: ' contract_file
read -r contract_sha _ < <(sha256sum -- "$contract_file")
read -r -p 'Reviewed 2027 UTC matchup day (YYYY-MM-DD): ' game_day
read -r -p 'First game, home, away IDs: ' game_a home_a away_a
read -r -p 'Second game, home, away IDs: ' game_b home_b away_b
read -r -p 'Approved active-season start (UTC ISO 8601): ' active_start
read -r -p 'Approved active-season stop (UTC ISO 8601): ' active_stop
canary_review="$(mktemp -d "$HOME/.local/share/bballbayes/canary-review.XXXXXX")"
python3 -I "$canary_opt/app/tools/prospective_canary_plan.py" \
  --utc-day "$game_day" --game "$game_a" "$home_a" "$away_a" --game "$game_b" "$home_b" "$away_b" \
  --active-start "$active_start" --active-stop "$active_stop" --contract-sha256 "$contract_sha" \
  > "$canary_review/dispatcher.json" 2> "$canary_review/configuration.pin"
cat "$canary_review/configuration.pin"
sha256sum "$canary_review/dispatcher.json"
sudo install -o root -g bballbayes-dispatch -m 0640 \
  "$canary_review/dispatcher.json" "$canary_etc/dispatcher.json"
sudo install -o root -g root -m 0644 "$canary_opt/app/deploy/prospective/bballbayes-prospective.socket" \
  "$canary_opt/app/deploy/prospective/bballbayes-prospective@.service" /etc/systemd/system/
sudo systemd-analyze --man=no verify /etc/systemd/system/bballbayes-prospective.socket \
  /etc/systemd/system/bballbayes-prospective@.service
sudo systemctl daemon-reload
sudo systemctl is-enabled bballbayes-prospective.socket || true
sudo systemctl is-active bballbayes-prospective.socket || true
```

Require `disabled` and `inactive`. The planner service and timer stay in the release snapshot. Leave linger and boot settings as they are. Keep the broker's clock, peer checks, cgroup limit and filesystem policy in force.

## Operational ledger cutover

After separate cutover approval, quiesce every legacy sender and suspend all other CFBD/CBBD use. Reconcile usage missing from the ledger, all commitments and outstanding sends. The broker reconciles the shared provider balance from the opening authenticated account probe and the ledger. Treat any unknown account usage or owner-approved bound as a gate blocker. The existing database and lock must move by rename on the same filesystem. If /home and /var differ, arrange an owner-approved encrypted bind mount for the receiving ledger directory on the original filesystem and recheck. Never use a cross-filesystem copy of the live lock. Retain the existing legacy evidence files with the owner.

```bash
canary_legacy="$HOME/.local/share/bballbayes/experiments/s05r02-request-ledger"
canary_owner="$(id -un)"
canary_group="$(id -gn)"
test -f "$canary_legacy/requests.sqlite3"
test -f "$canary_legacy/pilot.lock"
test "$(stat -c %d "$canary_legacy")" = "$(sudo stat -c %d "$canary_data/ledger")"
canary_inode="$(stat -c '%d:%i' "$canary_legacy/pilot.lock")"
canary_sealed="${canary_legacy}.p03-quiesced"
sudo test ! -e "$canary_sealed"
sudo test ! -e "$canary_data/cutover-backup/requests.pre-p03.sqlite3"
sudo flock --exclusive --nonblock "$canary_legacy/pilot.lock" bash -s -- \
  "$canary_legacy" "$canary_sealed" "$canary_data" <<'CUTOVER'
set -euo pipefail
umask 077
legacy=$1
sealed=$2
data=$3
test -z "$(ls -A -- "$data/ledger")"
python3 -I - "$legacy/requests.sqlite3" "$data/cutover-backup/requests.pre-p03.sqlite3" <<'PYTHON'
from contextlib import closing
import sqlite3
import sys

with closing(sqlite3.connect(sys.argv[1])) as source:
    assert source.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] == 0
    assert source.execute("PRAGMA journal_mode=DELETE").fetchone() == ("delete",)
    assert source.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
    with closing(sqlite3.connect(sys.argv[2])) as backup:
        source.backup(backup)
        assert backup.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
PYTHON
test ! -e "$legacy/requests.sqlite3-wal"
test ! -e "$legacy/requests.sqlite3-shm"
test ! -e "$legacy/requests.sqlite3-journal"
sha256sum "$data/cutover-backup/requests.pre-p03.sqlite3" > "$data/cutover-backup/pre-p03.sha256"
sync -f "$data/cutover-backup"
mv -T -- "$legacy" "$sealed"
install -d -m 0700 -o root -g root "$legacy"
mv -t "$data/ledger" -- "$sealed/requests.sqlite3" "$sealed/pilot.lock"
chown bballbayes-dispatch:bballbayes-dispatch "$data/ledger/"{requests.sqlite3,pilot.lock}
chmod 0600 "$data/ledger/"{requests.sqlite3,pilot.lock}
sync -f "$data/ledger"
CUTOVER
test "$canary_inode" = "$(sudo stat -c '%d:%i' "$canary_data/ledger/pilot.lock")"
sudo -u bballbayes-dispatch /usr/bin/python3 -I - "$canary_opt/app" "$canary_data/ledger" <<'PYTHON'
from pathlib import Path
import sys

sys.path.insert(0, sys.argv[1])
from scripts.prospective.ledger import account_session

with account_session(Path(sys.argv[2])) as ledger:
    ledger.fence()
    assert ledger.db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
    assert ledger.db.execute("PRAGMA foreign_key_check").fetchall() == []
    assert ledger.transition_ready()
PYTHON
```

Compare every retained legacy request row with the backup while still quiesced. The read-only SQLite URI used for the backup keeps it outside the broker role.

```bash
sudo /usr/bin/python3 -I - "$canary_data" <<'PYTHON'
from contextlib import closing
from itertools import zip_longest
from pathlib import Path
import sqlite3
import sys

root = Path(sys.argv[1])
with closing(sqlite3.connect((root / "ledger/requests.sqlite3").as_uri() + "?mode=ro", uri=True)) as live:
    with closing(sqlite3.connect((root / "cutover-backup/requests.pre-p03.sqlite3").as_uri()
                                 + "?mode=ro", uri=True)) as backup:
        query = "SELECT * FROM requests ORDER BY id"
        assert all(a == b for a, b in zip_longest(backup.execute(query), live.execute(query)))
PYTHON
```

If any step stops midway, leave senders paused and the socket stopped. Inspect both directories and verify the recorded inode, ownership, SQLite integrity, request history and fence before resuming cutover or rolling back. Preserve the backup and checksum as recovery evidence.

## Deliver the credential and stage the separate canary approval

Load the key into the systemd per-service mount only after owner approval for key installation. Use a local privileged terminal with shell tracing disabled. The root-only file lives on encrypted storage. The worker reads the credential only after a validated approval, authenticated peer, and a durable attempt reservation.

```bash
sudo bash -s -- "$canary_etc/credentials" <<'KEY'
set +x
set -euo pipefail
umask 077
export LC_ALL=C
test ! -e "$1/cbbd-api-key"
read -r -s -p 'CBBD API key: ' secret </dev/tty
printf '\n' >/dev/tty
[[ "$secret" =~ ^[[:graph:]]{1,4096}$ ]]
pending="$(mktemp "$1/.credential.XXXXXX")"
trap 'rm -f -- "$pending"' EXIT
printf '%s' "$secret" > "$pending"
unset secret
ln "$pending" "$1/cbbd-api-key"
KEY
sudo stat -c '%a %U %G' "$canary_etc/credentials/cbbd-api-key"
```

At the authenticated approval gate, create private JSON at `$canary_review/approval.json` with the following keys and substitute the reviewed values. Set `enabled` true only under authenticated approval. Use a unique authorization ID, the exact configuration pin, and a maximum 45-minute UTC interval wholly inside one quota month and outside the final four-minute reset guard. The UTC query day must already have ended. `job_limit=18` includes all prospective attempts in that month, including existing attempts, both canary probes, failed and unresolved sends, and retries. If fewer than 15 attempts remain, keep the gate closed. Supply documented disjoint bounds per the existing quota policy. The broker obtains the current balance from the canary’s opening and closing authenticated `/info` slots. Routine dashboard readings are unnecessary. Investigate a latched quota discrepancy against the private observations and ledger before any resume.

```text
authorization, mode="canary", not_before, expires, configuration_sha256, enabled, workspace_bytes=536870912
budget={month, nonledger_attempts, outside_project, outside_metered, job_limit=18}
```

Only after that approval, install the file and start the socket for the manual window. Each invocation runs for at most ten minutes. If it reports an eligible temporary failure or waiting, use the private ledger and journal to confirm the result and ready time, then invoke the same command within the original authorization. Keep the exact activation and configuration bytes. A completed replay issues zero calls. A terminal failure, missing schedule identity, expired authorization, cap or incident requires stopping and preserving evidence.

```bash
sudo install -o root -g bballbayes-dispatch -m 0640 \
  "$canary_review/approval.json" "$canary_etc/approval.json"
sudo systemctl start bballbayes-prospective.socket
if sudo -u bballbayes-canary /usr/bin/python3 -I "$canary_opt/app/tools/prospective_worker.py" canary; then
  printf '%s\n' 'Canary completed.'
else
  printf '%s\n' 'Inspect the private ledger and journal before any resume.'
fi
sudo journalctl -u 'bballbayes-prospective@*.service' --no-pager
```

For normal stop or rollback, revoke approval first, stop new connections and stop any active service instances. Allow bounded termination and reconcile all issued, in-flight, held or interrupted attempts before clearing the fence. Keep a private copy of the approved configuration, journal evidence and reports.

```bash
sudo mv -- "$canary_etc/approval.json" "$canary_etc/approval.closed.json"
sudo systemctl stop bballbayes-prospective.socket 'bballbayes-prospective@*.service'
sudo systemctl list-units --state=active,activating 'bballbayes-prospective*'
```

For the response-contract incident in the closed canary, follow the separately gated [controlled recovery procedure](PROSPECTIVE_CANARY_RECOVERY.md).

## Roll back the ledger handover

Keep senders quiesced. A rollback always moves the **current** migrated ledger and original lock back. The pre-cutover backup is evidence and may be used for separately reviewed disaster recovery only. Restoring it over post-cutover attempts would lose account history. Reconcile ledger and raw store hashes, reconcile actual shared charges including transport ambiguity, and retain the 2027 evidence privately. Leave the fence in place and refer any incident, unresolved attempt or live reservation for owner review.

```bash
sudo -u bballbayes-dispatch /usr/bin/python3 -I - "$canary_opt/app" "$canary_data/ledger" <<'PYTHON'
from pathlib import Path
import sys

sys.path.insert(0, sys.argv[1])
from scripts.prospective.ledger import account_session

with account_session(Path(sys.argv[2]), allow_migration=False) as ledger:
    assert ledger.db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
    assert ledger.db.execute("PRAGMA foreign_key_check").fetchall() == []
    assert ledger.db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] == 0
    assert ledger.db.execute("PRAGMA journal_mode=DELETE").fetchone() == ("delete",)
    ledger.unfence()
PYTHON
sudo flock --exclusive --nonblock "$canary_data/ledger/pilot.lock" bash -s -- \
  "$canary_data/ledger" "$canary_legacy" "$canary_sealed" "$canary_owner" "$canary_group" <<'ROLLBACK'
set -euo pipefail
ledger=$1
legacy=$2
sealed=$3
test -d "$sealed"
test ! -e "$sealed/requests.sqlite3"
test ! -e "$sealed/pilot.lock"
test ! -e "$ledger/requests.sqlite3-wal"
test ! -e "$ledger/requests.sqlite3-shm"
test ! -e "$ledger/requests.sqlite3-journal"
rmdir -- "$legacy"
mv -t "$sealed" -- "$ledger/requests.sqlite3" "$ledger/pilot.lock"
chown "$4:$5" "$sealed/"{requests.sqlite3,pilot.lock}
chmod 0600 "$sealed/"{requests.sqlite3,pilot.lock}
mv -T -- "$sealed" "$legacy"
sync -f "$legacy"
ROLLBACK
test "$canary_inode" = "$(stat -c '%d:%i' "$canary_legacy/pilot.lock")"
```

Review the restored location and independently authorize any later sender or persistent activation. The production identities, unit files and credential source can remain dormant pending owner disposition. Delete the credential source under the owner's credential-retention decision.
