#!/bin/bash
# Fresh installation only. Build the historical seed offline as its owner.
set -euo pipefail
umask 077
unset CBBD_API_KEY CREDENTIALS_DIRECTORY
cd "$(dirname "$0")/../.."
[[ $EUID != 0 && -z $(git status --porcelain) ]]
stage=$(mktemp -d /tmp/bballbayes-monthly.XXXXXXXX)
trap 'rm -rf -- "$stage"' EXIT
git archive --format=tar HEAD scripts tools/historical_acquisition.py tools/monthly_acquisition.py deploy/monthly > "$stage/release.tar"
tar -xf "$stage/release.tar" -C "$stage"
/usr/bin/python3 -IB "$stage/tools/monthly_acquisition.py" prepare --destination "$stage" > "$stage/report.json"
cat "$stage/report.json"
cd "$stage"
sha256sum release.tar seed.json report.json > hashes
sudo /bin/bash -s -- "$stage" "$(sha256sum hashes | cut -d' ' -f1)" <<'ROOT'
set -euo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
unset CBBD_API_KEY CREDENTIALS_DIRECTORY
cd /
[[ $EUID == 0 && $2 =~ ^[0-9a-f]{64}$ ]]
exec 9>>/run/lock/bballbayes-historical-admin.lock
flock -n 9
role=bballbayes-dispatch
base=/opt/bballbayes-monthly
config=/etc/bballbayes-prospective/monthly
data=/var/lib/bballbayes-prospective
unit=/etc/systemd/system/bballbayes-monthly.service
[[ $(realpath -e "$data/ledger") == "$data/ledger" ]]
for file in "$base" "$config" "$unit" "$data"/monthly-{2017-2025,findings}; do
    [[ ! -e $file && ! -L $file ]]
done
tmp=$(mktemp -d /opt/.monthly.XXXXXXXX)
trap 'rm -rf -- "$tmp"' EXIT
cd "$tmp"
for file in release.tar seed.json report.json hashes; do
    install -m 0600 -- "$1/$file" "$file"
done
printf '%s  hashes\n' "$2" | sha256sum -c -
sha256sum -c hashes
mkdir app
tar --no-same-owner -xf release.tar -C app
find app -type d -exec chmod 0755 {} +
find app -type f -exec chmod 0644 {} +
systemd-analyze verify --man=no app/deploy/monthly/bballbayes-monthly.service
/usr/bin/python3 -IB - <<'PY'
from pathlib import Path
import stat
import sys
sys.path.insert(0, str(Path("app").resolve()))
from tools.monthly_acquisition import CONTROL, LEDGER, canonical_json, decode_json, digest, fingerprint, load_seed, read_control
original = read_control(CONTROL / "execution.json")
lock = (LEDGER / "pilot.lock").lstat()
report = decode_json(Path("report.json").read_bytes())
rows = decode_json(Path("seed.json").read_bytes())
load_seed(rows)
installation = dict(lock_device=lock.st_dev, lock_inode=lock.st_ino,
                    code_sha256=fingerprint(), seed_sha256=digest(rows))
if (not stat.S_ISREG(lock.st_mode) or any(installation[k] != original[k] for k in ("lock_device", "lock_inode"))
        or any(installation[k] != report[k] for k in ("code_sha256", "seed_sha256"))):
    raise SystemExit("Account lock, schedule or software pin differs")
Path("installation.json").write_text(canonical_json(installation))
PY
install -d -m 0755 "$base"
mv -T app "$base/app"
install -d -g "$role" -m 0750 "$config"
install -g "$role" -m 0440 seed.json installation.json "$config/"
install -d -o "$role" -g "$role" -m 0700 "$data"/monthly-{2017-2025,findings}
install -m 0644 "$base/app/deploy/monthly/bballbayes-monthly.service" "$unit"
systemctl daemon-reload
echo 'Installed inactive. No monthly allocation has been opened.'
ROOT
