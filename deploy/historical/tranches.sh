#!/bin/bash
set -eu
while :; do
    if /usr/bin/python3 -I /opt/bballbayes-historical/app/tools/historical_acquisition.py run; then
        break
    else
        code=$?
        [ "$code" -eq 75 ] || exit "$code"
    fi
    sleep 5
done
