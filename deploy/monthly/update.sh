#!/bin/bash
# Owner-operated in-place update for the installed DATA-07 release.
set -euo pipefail
umask 077
unset CBBD_API_KEY CREDENTIALS_DIRECTORY
cd "$(dirname "$0")/../.."
[[ $EUID != 0 && $# == 1 && $1 =~ ^[1-9][0-9]*$ && -z $(git status --porcelain) ]]
base=f1218d6dd4b4b48a329098e52e48954854628020
git merge-base --is-ancestor "$base" HEAD
git diff --quiet "$base" HEAD -- scripts tools/{historical,monthly}_acquisition.py ':!scripts/monthly.py'
stage=$(mktemp -d /tmp/bballbayes-update.XXXXXXXX)
trap 'rm -rf -- "$stage"' EXIT
git show HEAD:scripts/monthly.py > "$stage/monthly.py"
git show HEAD:tools/monthly_quota.py > "$stage/quota.py"
cd "$stage"
sha256sum monthly.py quota.py > hashes
sudo /bin/bash -s -- "$1" "$stage" "$(sha256sum hashes | cut -d' ' -f1)" <<'ROOT'
set -euo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
unset CBBD_API_KEY CREDENTIALS_DIRECTORY
[[ $EUID == 0 && $3 =~ ^[0-9a-f]{64}$ ]]
exec 9>>/run/lock/bballbayes-historical-admin.lock
flock -n 9
cd /opt/bballbayes-monthly/app
control=/etc/bballbayes-prospective
for file in "$control"/{historical/,}approval.json; do
    [[ ! -e $file && ! -L $file ]]
done
for unit in bballbayes-monthly.service bballbayes-historical-batch.service bballbayes-prospective.socket bballbayes-prospective-tick.{timer,service}; do
    [[ $(systemctl show -p ActiveState --value "$unit") =~ ^(inactive|failed)$ ]]
done
cmp deploy/monthly/bballbayes-monthly.service /etc/systemd/system/bballbayes-monthly.service
backup=$(mktemp -d /opt/bballbayes-monthly/.before-update.XXXXXXXX)
for file in monthly.py quota.py hashes; do
    install -m 0600 -- "$2/$file" "$backup/$file"
done
(cd "$backup" && printf '%s  hashes\n' "$3" | sha256sum -c - && sha256sum -c hashes)
/usr/bin/python3 -IB - "$backup" "$1" <<'PY'
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path.cwd()))
from tools.monthly_acquisition import CONFIG, canonical_json, fingerprint, installed, sync_directory

backup = Path(sys.argv[1])
pin = CONFIG / "installation.json"
module = Path("scripts/monthly.py")
document, _, _ = installed()
if document["code_sha256"] != "cdafd20f2f03e05f1ca184e04bbd8585a204e6860111545dff361579b0c4428a":
    raise SystemExit("Expected the verified f1218d6 installation")
old_pin = CONFIG / backup.name
os.link(pin, old_pin)
os.link(module, backup / "original.py")
replacement = backup / "monthly.py"
replacement.chmod(0o644)
os.replace(replacement, module)
try:
    document["code_sha256"] = fingerprint()
    with tempfile.NamedTemporaryFile(dir=CONFIG, delete=False) as temp:
        temp.write(canonical_json(document).encode())
        temp.flush()
        os.fchown(temp.fileno(), 0, pin.stat().st_gid)
        os.fchmod(temp.fileno(), 0o440)
        os.fsync(temp.fileno())
    os.replace(temp.name, pin)
    sync_directory(CONFIG)
    sync_directory(module.parent)
    with (backup / "quota.py").open("rb") as helper:
        subprocess.run(["runuser", "-u", "bballbayes-dispatch", "--", "/usr/bin/python3",
                        "-IB", "-", "--dispose", sys.argv[2]], stdin=helper, check=True)
except BaseException:
    os.replace(backup / "original.py", module)
    os.replace(old_pin, pin)
    raise
PY
systemctl start bballbayes-monthly.service
ROOT
