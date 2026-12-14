"""Owner-only offline exchange of a verified application and configuration pair."""

import ctypes
from datetime import datetime, timezone
import fcntl
import hashlib
import os
from pathlib import Path
import subprocess
import sys


def swap(a, b):
    exchange = ctypes.CDLL(None, use_errno=True).renameat2
    exchange.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    if exchange(-100, os.fsencode(a), -100, os.fsencode(b), 2) != 0:
        raise OSError(ctypes.get_errno(), "Atomic exchange failed")


def fingerprint(tree):
    worker = tree / "tools/prospective_worker.py"
    return subprocess.check_output(["/usr/bin/python3", "-IB", str(worker), "fingerprint"], text=True,
                                   user="bballbayes-dispatch", group="bballbayes-dispatch",
                                   extra_groups=[]).strip()


def verify_window(staged, backup, candidate):
    # The staged code and both file hashes have already passed locked verification.
    sys.path.insert(0, str(staged))
    from scripts.prospective.configuration import Configuration, read_control
    from scripts.prospective.recovery import RecoveryPlan

    try:
        plan = RecoveryPlan.read(read_control(backup / "recovery.json"))
        config = Configuration.from_document(read_control(candidate))
        if (plan.successor_config != config.pin
                or not config.manifest.start <= plan.begin < plan.expires <= config.manifest.stop):
            raise ValueError("candidate plan does not match the staged configuration")
    except (OSError, ValueError, TypeError, KeyError):
        print("Proposed recovery window could not be verified.", file=sys.stderr)
        return 2
    now = datetime.now(timezone.utc)
    state = "expired" if now >= plan.expires else "upcoming" if now < plan.begin else "in progress"
    print(f"Proposed recovery window: {state} (UTC expiry {plan.expires.isoformat()}).")
    return 2 if state == "expired" else 0


def main():
    args = sys.argv[1:]
    verify_only = args[-1:] == ["--verify-only"]
    if verify_only:
        args.pop()
    opt, etc, data, backup, staged, candidate = map(Path, args[:6])
    inode, running, standby, installed_hash, candidate_hash = args[6:]
    app, config = opt / "app", etc / "dispatcher.json"
    with os.fdopen(os.open(data / "ledger/pilot.lock", os.O_RDONLY | os.O_NOFOLLOW), "rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        locked = os.fstat(lock.fileno())
        assert f"{locked.st_dev}:{locked.st_ino}" == inode
        assert not os.path.lexists(etc / "approval.json")
        assert not os.path.lexists("/run/bballbayes-prospective.sock")
        for db in (data / "ledger/requests.sqlite3", data / "2027/observations.sqlite3"):
            for suffix in ("-wal", "-shm", "-journal"):
                assert not os.path.lexists(str(db) + suffix)
        assert fingerprint(app) == running and fingerprint(staged) == standby
        assert hashlib.sha256(config.read_bytes()).hexdigest() == installed_hash
        assert hashlib.sha256(candidate.read_bytes()).hexdigest() == candidate_hash
        subprocess.run(["sha256sum", "--quiet", "-c", "SHA256SUMS"], cwd=backup, check=True)
        subprocess.run(["tar", "--atime-preserve=system", "-df", str(backup / "state.tar"),
                        "-C", str(data)], check=True)
        if verify_only:
            print("Verified production and staged software, configuration hashes, lock and backup.")
            return verify_window(staged, backup, candidate)
        swap(app, staged)
        try:
            swap(config, candidate)
        except OSError:
            swap(app, staged)
            raise
        for parent in (opt, etc):
            descriptor = os.open(parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
