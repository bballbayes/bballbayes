#!/bin/bash
# Root wrapper. The dispatcher alone opens the private operational ledger.
set -euo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
unset CBBD_API_KEY CREDENTIALS_DIRECTORY
[[ $EUID == 0 ]]
cd /
base=/opt/bballbayes-historical
control=/etc/bballbayes-prospective/historical
backup=/var/lib/bballbayes-prospective/backup-493
role=bballbayes-dispatch
tool=$base/app/tools/historical_acquisition.py
exec 9</run/lock/bballbayes-historical-admin.lock
flock -n 9
[[ ! -e "$control/approval.json" && ! -L "$control/approval.json" ]]
state=$(systemctl show -p ActiveState --value bballbayes-historical-batch.service)
[[ $state == inactive || $state == failed ]]
for unit in bballbayes-prospective.socket bballbayes-prospective-tick.timer bballbayes-prospective-tick.service; do
    state=$(systemctl show -p ActiveState --value "$unit")
    [[ $state == inactive ]]
done
instances=$(systemctl list-units --no-legend --plain --state=active,activating,deactivating 'bballbayes-prospective@*.service')
[[ -z $instances ]]
(cd "$backup" && sha256sum --quiet --check SHA256SUMS)
sha256sum --quiet --check "$backup/installed.sha256"
run_493_check() {
    runuser -u "$role" -- /usr/bin/python3 -IB "$base/recovery_493.py" "$1"
}
seal_493_control() {
    local dest=$control/$1 tmp
    tmp=$(mktemp "$control/.493.XXXXXXXX")
    printf '%s\n' "$2" > "$tmp"
    chgrp "$role" "$tmp"
    chmod 0440 "$tmp"
    ln -T "$tmp" "$dest"
    rm -- "$tmp"
    sync -f "$control"
}
case "$*" in
    review)
        run_493_check review
        ;;
    authorize-resolution-of-493-only)
        proof=$(run_493_check prepare)
        seal_493_control resolution-493.json "$proof"
        resolved=$(run_493_check resolve-only-493-preserve-possible-charge)
        [[ $resolved == "$proof" ]]
        seal_493_control resolved-493.json "$resolved"
        run_493_check ready
        printf '%s\n' 'Resolution recorded. No activation or request.'
        ;;
    authorize-bounded-batch-1-successor)
        proof=$(run_493_check ready)
        prefix=$(/usr/bin/python3 -IB -c 'import json,sys;print(json.load(sys.stdin)["prefix_sha256"])' <<< "$proof")
        schedule=$(/usr/bin/python3 -IB -c 'import json,sys;print(json.load(sys.stdin)["schedule_sha256"])' <<< "$proof")
        printf 'Enter current bounds for nonledger attempts, outside project and outside metered, separated by spaces\n' >/dev/tty
        read -r nonledger project metered extra </dev/tty
        [[ -z $extra && $nonledger =~ ^[0-9]+$ && $project =~ ^[0-9]+$ && $metered =~ ^[0-9]+$ ]]
        candidate=$(mktemp "$control/.candidate-493.XXXXXXXX")
        trap 'rm -f -- "$candidate"' EXIT
        /usr/bin/python3 -IB "$tool" candidate --renew --hours 6 \
            --recovery-prefix "$prefix" --recovery-schedule "$schedule" \
            --nonledger-attempts "$nonledger" --outside-project "$project" --outside-metered "$metered" > "$candidate"
        # Recheck after operator input. The reviewed launcher re-locks and checks the head.
        ready=$(run_493_check ready)
        [[ $ready == "$proof" ]]
        flock -u 9
        exec 9<&-
        /bin/bash "$base/app/deploy/historical/activate.sh" "$candidate"
        ;;
    *) exit 2 ;;
esac
