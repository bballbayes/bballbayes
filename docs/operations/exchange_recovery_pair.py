"""Owner-only offline exchange of a verified application and configuration pair."""

import ctypes
import fcntl
import hashlib
import os
from pathlib import Path
import subprocess
import sys

opt, etc, data, backup, staged, candidate = map(Path, sys.argv[1:7])
inode, running, standby, installed_hash, candidate_hash = sys.argv[7:]
app, config = opt / "app", etc / "dispatcher.json"
exchange = ctypes.CDLL(None, use_errno=True).renameat2
exchange.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]

def swap(a, b):
    if exchange(-100, os.fsencode(a), -100, os.fsencode(b), 2) != 0:
        raise OSError(ctypes.get_errno(), "Atomic exchange failed")

def fingerprint(tree):
    worker = tree / "tools/prospective_worker.py"
    return subprocess.check_output(["/usr/bin/python3", "-IB", str(worker)], text=True,
                                   user="bballbayes-dispatch", group="bballbayes-dispatch",
                                   extra_groups=[]).strip()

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
