#!/bin/bash
# Owner-only entry point. The candidate is the explicit bounded approval.
set -euo pipefail
umask 077
[[ "$EUID" == 0 && "$#" == 1 ]]
candidate=$1
app=/opt/bballbayes-historical/app
control=/etc/bballbayes-prospective/historical
unit=bballbayes-historical-batch.service
runtime_unit=/run/systemd/system/$unit
tool=$app/tools/historical_acquisition.py
exec 9>/run/lock/bballbayes-historical-admin.lock
flock -n 9
[[ ! -e "$control/approval.json" && ! -L "$control/approval.json" ]]
[[ "$(systemctl show "$unit" -p ActiveState --value)" =~ ^(inactive|failed)$ ]]
for prospective in bballbayes-prospective.socket bballbayes-prospective-tick.timer bballbayes-prospective-tick.service; do
    [[ "$(systemctl show "$prospective" -p ActiveState --value)" == inactive ]]
done
temporary=$(mktemp "$control/approval.XXXXXXXX")
cleanup() {
    rm -f -- "$temporary"
    if [[ -n "$head" ]]; then rm -f -- "$head"; fi
    if [[ -e "$control/approval.json" && "$control/approval.json" -ef "$archived" ]]; then
        systemctl stop "$unit"
        rm -f -- "$control/approval.json"
    fi
}
archived=/dev/null
head=""
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
install -o root -g bballbayes-dispatch -m 0440 -- "$candidate" "$temporary"
pin=$(/usr/bin/python3 -I "$tool" activation-pin "$temporary")
[[ "$pin" =~ ^[0-9a-f]{64}$ ]]
archived=$control/approvals/$pin.json
if [[ -e "$archived" ]]; then
    cmp -s -- "$temporary" "$archived"
else
    ln -T -- "$temporary" "$archived"
    sync -f "$control/approvals"
fi
install -o root -g root -m 0644 -- "$app/deploy/historical/$unit" "$runtime_unit"
systemd-analyze verify "$runtime_unit"
systemctl daemon-reload
head=$(mktemp "$control/.head.XXXXXXXX")
printf '{"approval_pin":"%s"}\n' "$pin" > "$head"
chgrp bballbayes-dispatch "$head"
chmod 0440 "$head"
mv -fT -- "$head" "$control/last-approval.json"
sync -f "$control"
# systemd closes the active link even if this terminal disconnects.
started=0
systemctl start "$unit" || started=$?
[[ ! -e "$control/approval.json" && ! -L "$control/approval.json" ]]
[[ "$(systemctl show "$unit" -p ActiveState --value)" =~ ^(inactive|failed)$ ]]
printf 'Archived historical authorization %s\n' "$pin"
audited=0
runuser -u bballbayes-dispatch -- /usr/bin/python3 -I "$tool" audit "$pin" || audited=$?
if [[ "$started" != 0 ]]; then
    printf 'Historical unit stopped with exit %s. Keep the archived approval for review.\n' "$started" >&2
    exit "$started"
fi
exit "$audited"
