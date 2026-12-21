# The private workstation copy supplies the absolute checkout, supplement and pins.
set -euo pipefail
umask 077
unset CBBD_API_KEY CREDENTIALS_DIRECTORY
: "${checkout:?}" "${schedule:?}" "${schedule_pin:?}" "${plan_pin:?}"
release=4da0a74723bdb490d9f2bed23cd629b8e7accc39
git -C "$checkout" cat-file -e "$release^{commit}"
stage=$(mktemp -d /tmp/historical-493.XXXXXXXX)
git -C "$checkout" archive --format=tar "$release" > "$stage/release.tar"
cp -- "$schedule" "$stage/schedule.json"
cp -- "$checkout"/deploy/historical/{recovery_493.py,gates-493.sh} "$stage/"
sudo /bin/bash -s -- "$stage" "$schedule_pin" "$plan_pin" <<'ROOT_493'
set -euo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
unset CBBD_API_KEY CREDENTIALS_DIRECTORY
cd /
base=/opt/bballbayes-historical
app=$base/app
control=/etc/bballbayes-prospective/historical
data=/var/lib/bballbayes-prospective
ledger=$data/ledger
raw=$data/historical-2017-2025
backup=$data/backup-493
role=bballbayes-dispatch
old=c9017df7c35c57d26b8e920637d5edcb63dce0ba792780b795e465ef12165ebd
new=76fd3614ead86c9b9eadc34a2f39a689ad9e3579a9e5c61150dd40cdc49e9c14
helper=57a6084bd131c32a2a13acc2eaf2af4eb0111bc131d980a58ea53873520bd5e3
gates=9439344d0462639bb81d340356e7de53703bd8fc1c9da3b6e0d16cadf2b56990
archive=461c90eba1f78d2c1b2062ba85ad3b2eb5a7e0fc276a4f4f28e67d4e6c341519
[[ $EUID == 0 && $2 =~ ^[a-f0-9]{64}$ && $3 =~ ^[a-f0-9]{64}$ ]]
exec 9>>/run/lock/bballbayes-historical-admin.lock
flock -n 9
state=$(systemctl show -p ActiveState --value bballbayes-historical-batch.service)
[[ $state == inactive || $state == failed ]]
for unit in bballbayes-prospective.socket bballbayes-prospective-tick.timer bballbayes-prospective-tick.service; do
    state=$(systemctl show -p ActiveState --value "$unit")
    [[ $state == inactive ]]
done
instances=$(systemctl list-units --no-legend --plain --state=active,activating,deactivating 'bballbayes-prospective@*.service')
[[ -z $instances ]]
for absent in "$backup" "$control"/{approval,schedule,installation-493,resolution-493,resolved-493}.json \
    "$control/../approval.json" "$base"/{before-493,recovery_493.py,gates-493.sh} \
    "$ledger"/requests.sqlite3-{wal,shm,journal}; do
    [[ ! -e $absent && ! -L $absent ]]
done
for tree in "$app" "$control" "$ledger" "$raw"; do
    [[ -d $tree && $(realpath -e "$tree") == "$tree" ]]
    odd=$(find "$tree" ! -type d ! -type f -print -quit)
    [[ -z $odd ]]
done
exec 8<"$ledger/pilot.lock"
flock -n 8
lock=$(stat -Lc '%d:%i' /proc/self/fd/8)
[[ $(stat -c '%d:%i' "$ledger/pilot.lock") == "$lock" ]]
[[ $(/usr/bin/python3 -IB "$app/tools/historical_acquisition.py" fingerprint) == "$old" ]]
prospective=$(/usr/bin/python3 -IB /opt/bballbayes/app/tools/prospective_worker.py fingerprint)
tmp=$(mktemp -d "$base/.493.XXXXXXXX")
for file in release.tar schedule.json recovery_493.py gates-493.sh; do
    install -m 0600 -- "$1/$file" "$tmp/$file"
done
printf '%s  %s\n' "$archive" "$tmp/release.tar" "$helper" "$tmp/recovery_493.py" \
    "$gates" "$tmp/gates-493.sh" "$2" "$tmp/schedule.json" "$3" "$control/plan.json" | sha256sum --check --status
mkdir "$tmp/app"
tar --extract --file="$tmp/release.tar" --directory="$tmp/app" --no-same-owner
find "$tmp/app" -type d -exec chmod 0755 {} +
find "$tmp/app" -type f -exec chmod 0644 {} +
[[ $(/usr/bin/python3 -IB "$tmp/app/tools/historical_acquisition.py" fingerprint) == "$new" ]]
systemd-analyze --man=no verify "$tmp/app/deploy/historical/bballbayes-historical-batch.service"
mkdir -m 0700 "$backup"
cp -a -- "$app" "$control" "$ledger" "$raw" "$backup/"
for tree in "$app" "$control" "$ledger" "$raw"; do
    diff -qr -- "$tree" "$backup/${tree##*/}"
done
(
    cd "$backup"
    find app historical ledger historical-2017-2025 -type f -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS
    sha256sum --quiet --check SHA256SUMS
)
printf '%s\n' "$lock" > "$backup/lock-identity"
sync -f "$backup"
/usr/bin/python3 -IB - "$app" "$backup" "$tmp" "$old" "$new" "$2" "$3" "$helper" <<'PY493'
import json, sqlite3, sys
from pathlib import Path
app, backup, tmp = map(Path, sys.argv[1:4])
old, new, schedule, plan, helper = sys.argv[4:]
sys.path.insert(0, str(app / "tools"))
import historical_acquisition as h
def check(value):
    if not value:
        raise SystemExit("Original historical installation or backup failed verification.")
_, _, pin, code, identity = h.installed_plan()
head = h.approval_head()
approval = h.archived_approval(head)
check((pin, code) == (plan, old) and h.digest([approval, old]) == head and "previous_approval" not in approval)
check((backup / "lock-identity").read_text().strip() == "%d:%d" % identity)
for root in (h.CONTROL, backup / "historical"):
    path = root / "approvals" / (head + ".json")
    check(path.samefile(path.with_suffix(".started")))
db = sqlite3.connect((backup / "ledger/requests.sqlite3").as_uri() + "?mode=ro&immutable=1", uri=True)
ledger = h.Ledger(db, historical_batch=pin)
ledger.verify_legacy_fence()
check(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
      and db.execute("PRAGMA foreign_key_check").fetchone() is None
      and ledger.transition_ready(expected_incident="historical-validation")
      and db.execute("SELECT fenced FROM prospective_control WHERE id=1").fetchone() == (1,)
      and ledger.latest_id() == 493)
db.close()
supplement = h.decode_json((tmp / "schedule.json").read_bytes())
check(h.digest(supplement) == schedule and supplement["plan_sha256"] == plan and len(supplement["nonfinal"]) == 10)
binding = {"plan_sha256": plan, "code_sha256": new, "schedule_sha256": schedule,
           "previous_approval": head, "helper_sha256": helper}
(tmp / "installation-493.json").write_text(h.canonical_json(binding))
execution = h.read_control(h.CONTROL / "execution.json")
(tmp / "execution.json").write_text(h.canonical_json(execution | {"code_sha256": new}))
PY493
# Only the application and execution software pin change. Never restore the account database.
rollback_493_install() {
    local rc=$?
    trap - EXIT
    if [[ -d $base/before-493 ]]; then
        if [[ -d $app ]]; then mv -T "$app" "$tmp/failed-app"; fi
        mv -T "$base/before-493" "$app"
        cp -a -- "$backup/historical/execution.json" "$tmp/old-execution.json"
        install -o root -g "$role" -m 0440 "$tmp/old-execution.json" "$control/.493-restore"
        mv -T "$control/.493-restore" "$control/execution.json"
    fi
    printf 'Installation stopped. Keep approval closed. Inspect %s and %s\n' "$backup" "$tmp" >&2
    exit "$rc"
}
trap rollback_493_install EXIT
install -o root -g root -m 0644 "$tmp/recovery_493.py" "$base/recovery_493.py"
install -o root -g root -m 0700 "$tmp/gates-493.sh" "$base/gates-493.sh"
install -o root -g "$role" -m 0440 "$tmp"/{schedule,installation-493}.json "$control/"
install -o root -g "$role" -m 0440 "$tmp/execution.json" "$control/.493-next"
mv -T "$app" "$base/before-493"
mv -T "$tmp/app" "$app"
mv -T "$control/.493-next" "$control/execution.json"
[[ $(/usr/bin/python3 -IB "$app/tools/historical_acquisition.py" fingerprint) == "$new" ]]
[[ $(/usr/bin/python3 -IB /opt/bballbayes/app/tools/prospective_worker.py fingerprint) == "$prospective" ]]
[[ $(stat -c '%d:%i' "$ledger/pilot.lock") == "$lock" ]]
diff -qr -- "$backup/ledger" "$ledger"
diff -qr -- "$backup/historical-2017-2025" "$raw"
diff -qr -x execution.json -x installation-493.json -x schedule.json "$backup/historical" "$control"
cmp "$tmp/execution.json" "$control/execution.json"
cmp "$tmp/schedule.json" "$control/schedule.json"
cmp "$tmp/installation-493.json" "$control/installation-493.json"
printf '%s  %s\n' "$helper" "$base/recovery_493.py" "$gates" "$base/gates-493.sh" > "$backup/installed.sha256"
sha256sum "$control"/{execution,plan,inventory,contract,schedule,installation-493,last-approval}.json \
    "$app"/deploy/historical/* >> "$backup/installed.sha256"
sha256sum --quiet --check "$backup/installed.sha256"
sync -f "$base"
sync -f "$control"
sync -f "$backup"
trap - EXIT
printf 'Offline install verified. Backup %s. Approval closed. Incident remains open.\n' "$backup"
ROOT_493
rm -- "$stage"/{release.tar,schedule.json,recovery_493.py,gates-493.sh}
rmdir "$stage"
