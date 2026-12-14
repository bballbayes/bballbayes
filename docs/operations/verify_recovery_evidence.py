"""Owner-only offline check of the original canary evidence."""

from contextlib import closing
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import pwd
import sqlite3
import sys

app, candidate, plan_path, closed_path = map(Path, sys.argv[1:5])
payload_pin, inode = sys.argv[5:]
sys.path.insert(0, str(app))
from scripts.prospective.configuration import Configuration, read_control
from scripts.prospective.contracts import PARTITION, parse_stamp
from scripts.prospective.ledger import Ledger
from scripts.prospective.recovery import INCIDENT, RecoveryPlan, require_source
from scripts.prospective.store import CaptureStore

config = Configuration.from_document(read_control(candidate))
plan = RecoveryPlan.read(json.loads(plan_path.read_bytes()))
closed = json.loads(closed_path.read_bytes())
assert (closed["mode"], closed["authorization"], closed["configuration_sha256"]) == (
    "canary", plan.original_authorization, plan.original_config)
assert (parse_stamp(closed["not_before"]), parse_stamp(closed["expires"])) == (
    plan.original_begin, plan.original_expires)
base = Path("/var/lib/bballbayes-prospective")
assert (config.ledger, config.state, config.approval) == (
    base / "ledger", base / "2027", Path("/etc/bballbayes-prospective/approval.json"))
role = pwd.getpwnam("bballbayes-dispatch")
assert role.pw_uid == config.broker_uid
assert config.pin == plan.successor_config
assert len(payload_pin) == 64
os.setgroups([])
os.setgid(role.pw_gid)
os.setuid(role.pw_uid)

def open_readonly(path):
    for suffix in ("-wal", "-shm", "-journal"):
        assert not os.path.lexists(str(path) + suffix)
    assert path.is_file() and path.resolve() == path
    return closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True))

with os.fdopen(os.open(config.ledger / "pilot.lock", os.O_RDONLY | os.O_NOFOLLOW), "rb") as lock:
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    locked = os.fstat(lock.fileno())
    assert f"{locked.st_dev}:{locked.st_ino}" == inode
    now = datetime.now(timezone.utc)
    with open_readonly(config.ledger / "requests.sqlite3") as ledger_db:
        with open_readonly(config.state / "observations.sqlite3") as state_db:
            for db in (ledger_db, state_db):
                assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
                assert db.execute("PRAGMA foreign_key_check").fetchall() == []
            ledger = Ledger(ledger_db)
            assert ledger_db.execute("SELECT fenced,incident FROM prospective_control").fetchall() == [(1, INCIDENT)]
            assert ledger.transition_ready(expected_incident=INCIDENT)
            assert ledger_db.execute("SELECT 1 FROM requests WHERE result_json IS NULL LIMIT 1").fetchone() is None
            assert ledger.month_counts(plan.begin.strftime("%Y-%m"))[1] == 8
            assert state_db.execute("SELECT manifest FROM partition_binding WHERE partition=?", (PARTITION,)).fetchall() == [(plan.predecessor,)]
            store = CaptureStore(config.state, state_db, config.manifest)
            assert store.verify(ledger) == 5
            require_source(ledger, store, config, plan, now)
            payload, = state_db.execute("SELECT body FROM quarantine WHERE attempt=?", (plan.attempts[-1],)).fetchone()
            assert hashlib.sha256(payload).hexdigest() == payload_pin
print("Verified 8 attempts, 5 captures, 1 quarantine and the original fence and binding.")
