#!/bin/bash
# Monthly owner entry point. Never invoked during installation.
set -euo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
unset CBBD_API_KEY CREDENTIALS_DIRECTORY
[[ $EUID == 0 ]]
cd /opt/bballbayes-monthly/app
exec 9>>/run/lock/bballbayes-historical-admin.lock
flock -n 9
control=/etc/bballbayes-prospective
for file in "$control"/{historical/,}approval.json; do
    [[ ! -e $file && ! -L $file ]]
done
for unit in bballbayes-historical-batch.service bballbayes-prospective.socket bballbayes-prospective-tick.{timer,service}; do
    [[ $(systemctl show -p ActiveState --value "$unit") =~ ^(inactive|failed)$ ]]
done
if [[ $# == 0 ]]; then
    read -r -p 'Prior starts outside ledger, other project commitments, other shared calls (three integers) > ' a b c
    set -- "$a" "$b" "$c"
fi
[[ $# -ge 3 && $1 =~ ^[0-9]+$ && $2 =~ ^[0-9]+$ && $3 =~ ^[0-9]+$ ]]
/usr/bin/python3 -IB tools/monthly_acquisition.py authorize "$@"
systemctl enable --now bballbayes-monthly.service
