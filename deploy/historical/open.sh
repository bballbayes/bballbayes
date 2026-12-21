#!/bin/bash
# Invoked by systemd after it has taken ownership of cleanup.
set -euo pipefail
control=/etc/bballbayes-prospective/historical
tool=/opt/bballbayes-historical/app/tools/historical_acquisition.py
pin=$(/usr/bin/python3 -I "$tool" open-pin)
[[ "$pin" =~ ^[0-9a-f]{64}$ ]]
archived=$control/approvals/$pin.json
ln -T -- "$archived" "$control/approvals/$pin.started"
sync -f "$control/approvals"
ln -T -- "$archived" "$control/approval.json"
sync -f "$control"
