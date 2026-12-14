"""Generate the private candidate for the original production canary, offline."""

from contextlib import closing
from datetime import timedelta
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import pwd
import sqlite3
import stat
import sys
import tempfile
from uuid import uuid4

APP, BACKUP, SUCCESSOR = map(Path, sys.argv[1:4])
LOCK_ID = sys.argv[4]
ETC = Path("/etc/bballbayes-prospective")
DATA = Path("/var/lib/bballbayes-prospective")
FIRST_ATTEMPT = int(sys.argv[5])
ATTEMPTS = tuple(range(FIRST_ATTEMPT, FIRST_ATTEMPT + 8))
REVIEWED_CODE = "7d55621178d2777d5276a5732ad67b85db94f1c5a927529921beb18ff9ed3b7e"
REPLAY_COMMITS = (
    "d654081d7e580742dadaac2f39f7476d023820ae",
    "3578d3d83e021884f5d5312e7e60f5f70cd329bd",
)

sys.path.insert(0, str(APP))
from scripts.prospective import schemas  # Preload reviewed endpoint checks before Landlock.
from scripts.cbbd_cache import CacheError
from scripts.prospective.clock import host_clock
from scripts.prospective.configuration import Configuration, code_sha256, read_control
from scripts.prospective.contracts import PARTITION, Rejected, decode_json, parse_stamp, stamp
from scripts.prospective.isolation import close_inherited, kernel_filesystem, seal_socket_creation
from scripts.prospective.ledger import Ledger
from scripts.prospective.recovery import INCIDENT, RecoveryPlan, require_source
from scripts.prospective.store import CaptureStore


def checked_now():
    reading = host_clock()
    if not reading.trusted:
        raise Rejected("The host clock is unverified.")
    return reading.now


def closed_approval(original):
    candidates = {}
    for directory in (ETC, BACKUP):
        for path in sorted(directory.glob("approval.closed*.json")):
            approval = read_control(path)
            if approval.get("mode") == "canary" and approval.get("configuration_sha256") == original.pin:
                candidates[json.dumps(approval, sort_keys=True)] = approval
    if len(candidates) != 1:
        raise Rejected("Expected one matching archived canary approval.")
    return next(iter(candidates.values()))


def replay_timestamp(record, receipt, receipt_hash, expired, verified):
    if not isinstance(record, dict) or (
        record.get("attempt"), record.get("payload_sha256"), record.get("receipt_sha256"),
        record.get("contract_sha256"), record.get("result"),
    ) != (ATTEMPTS[-1], receipt["payload_sha256"], receipt_hash, receipt["contract_sha256"], "passed"):
        return None
    if record.get("validator_commit") not in REPLAY_COMMITS:
        return None
    try:
        when = parse_stamp(record.get("validated_at"))
    except ValueError:
        return None
    return when if expired <= when <= verified else None


def read_only(path):
    if not path.is_file() or path.resolve() != path or any(
        os.path.lexists(str(path) + ending) for ending in ("-wal", "-shm", "-journal")
    ):
        raise Rejected("Unexpected SQLite file or journal sidecar.")
    return closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True))


def verify_candidate(old, config, approval, replay_records):
    with read_only(config.ledger / "requests.sqlite3") as ledger_db:
        with read_only(config.state / "observations.sqlite3") as state_db:
            for db in (ledger_db, state_db):
                if (db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]
                        or db.execute("PRAGMA foreign_key_check").fetchone() is not None):
                    raise Rejected("An evidence database failed integrity checks.")
            ledger = Ledger(ledger_db)
            if (ledger_db.execute("SELECT fenced,incident FROM prospective_control").fetchall() != [(1, INCIDENT)]
                    or not ledger.transition_ready(expected_incident=INCIDENT)
                    or ledger_db.execute("SELECT 1 FROM requests WHERE result_json IS NULL LIMIT 1").fetchone()
                    or state_db.execute("SELECT manifest FROM partition_binding WHERE partition=?", (PARTITION,)
                                        ).fetchall() != [(old.manifest.sha256,)]):
                raise Rejected("Expected the original binding, fenced incident and a quiescent ledger.")
            store = CaptureStore(config.state, state_db, config.manifest)
            if store.verify(ledger) != 5:
                raise Rejected("Expected five validated captures.")
            receipts = []
            for attempt in (*ATTEMPTS[1:5], ATTEMPTS[-2]):
                row = state_db.execute("SELECT receipt FROM captures WHERE attempt=?", (attempt,)).fetchone()
                if row is None:
                    raise Rejected("A required capture receipt is missing.")
                receipts.append(row[0])
            quarantine = state_db.execute("SELECT receipt FROM quarantine WHERE attempt=?",
                                          (ATTEMPTS[-1],)).fetchone()
            if quarantine is None:
                raise Rejected("The original quarantine receipt is missing.")
            receipts.append(quarantine[0])
            hashes = [sha256(item.encode("utf-8")).hexdigest() for item in receipts]

            expired = parse_stamp(approval["expires"])
            started = checked_now()
            proposed = started + timedelta(minutes=10)
            document = {
                "configuration_sha256": config.pin, "predecessor": old.manifest.sha256,
                "original_configuration_sha256": old.pin, "original_authorization": approval["authorization"],
                "original_begin": approval["not_before"], "original_expires": approval["expires"],
                "attempts": list(ATTEMPTS), "receipt_sha256": hashes, "validated_at": stamp(started),
                "authorization": f"recovery-{uuid4().hex}", "not_before": stamp(proposed),
                "expires": stamp(proposed + timedelta(minutes=45)),
            }
            draft = RecoveryPlan.read(document)
            if ledger.month_counts(draft.begin.strftime("%Y-%m"))[1] != len(ATTEMPTS):
                raise Rejected("The original monthly attempt count changed.")
            require_source(ledger, store, config, draft, started)
            verified = checked_now()
            if verified < started:
                raise Rejected("The UTC clock moved backward during verification.")
            quarantine_receipt = decode_json(receipts[-1])
            timestamps = {
                when for record in replay_records
                if (when := replay_timestamp(record, quarantine_receipt, hashes[-1], expired, verified)) is not None
            }
            prior = timestamps.pop() if len(timestamps) == 1 else None
            proposed = verified + timedelta(minutes=10)
            document.update(validated_at=stamp(prior or verified), not_before=stamp(proposed),
                            expires=stamp(proposed + timedelta(minutes=45)))
            plan = RecoveryPlan.read(document)
            if not config.manifest.start <= plan.begin < plan.expires <= config.manifest.stop:
                raise Rejected("The proposed recovery window is outside the reviewed manifest.")
            return {"plan": document, "validation": "archived" if prior else "fresh"}


def as_dispatcher(role, old, config, approval, replay_records):
    read_fd, write_fd = os.pipe()
    child = os.fork()
    if child == 0:
        os.close(read_fd)
        try:
            os.setgroups([])
            os.setgid(role.pw_gid)
            os.setuid(role.pw_uid)
            kernel_filesystem((Path("/usr/lib"), config.ledger, config.state), ())
            result = verify_candidate(old, config, approval, replay_records)
            with os.fdopen(write_fd, "w", encoding="utf-8") as stream:
                json.dump(result, stream)
        except (OSError, ValueError, TypeError, KeyError, CacheError, sqlite3.Error) as error:
            print(str(error) if isinstance(error, Rejected) else "Private evidence verification failed.",
                  file=sys.stderr, flush=True)
            os._exit(1)
        os._exit(0)
    os.close(write_fd)
    with os.fdopen(read_fd, "rb") as stream:
        result = stream.read()
    if os.waitpid(child, 0)[1] != 0:
        raise Rejected("Candidate generation stopped during dispatcher verification.")
    return decode_json(result)


def main():
    if BACKUP.parent != DATA / "cutover-backup" or BACKUP.resolve() != BACKUP:
        raise Rejected("Use the private deployment backup directory.")
    backup_stat = BACKUP.stat()
    if backup_stat.st_uid != 0 or backup_stat.st_mode & 0o077:
        raise Rejected("The deployment backup must be root-private.")
    candidate = BACKUP / "recovery.json"
    if os.path.lexists(candidate):
        raise Rejected("The private recovery candidate already exists.")
    original = read_control(BACKUP / "dispatcher.original.json")
    updated = read_control(SUCCESSOR)
    old, config = map(Configuration.from_document, (original, updated))
    if (code_sha256(APP) != REVIEWED_CODE or updated != original | {
            "manifest": original["manifest"] | {"code_sha256": REVIEWED_CODE}}
            or config.pin != (BACKUP / "successor.canonical.sha256").read_text().strip()
            or (config.ledger, config.state, config.approval) != (
                DATA / "ledger", DATA / "2027", ETC / "approval.json")):
        raise Rejected("The successor or deployment scope differs from the verified pin.")
    role = pwd.getpwnam("bballbayes-dispatch")
    if role.pw_uid != config.broker_uid:
        raise Rejected("The dispatcher identity disagrees with the pin.")
    close_inherited()
    seal_socket_creation()
    with os.fdopen(os.open(config.ledger / "pilot.lock", os.O_RDONLY | os.O_NOFOLLOW), "rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        info = os.fstat(lock.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != role.pw_uid or info.st_mode & 0o077
                or f"{info.st_dev}:{info.st_ino}" != LOCK_ID
                or os.path.lexists(config.approval) or os.path.lexists("/run/bballbayes-prospective.sock")):
            raise Rejected("The original account lock or closed activation did not verify.")
        approval = closed_approval(old)
        replay_paths = (BACKUP / "offline-replay.json", ETC / "offline-replay.json")
        replay_records = tuple(read_control(path) for path in replay_paths if os.path.lexists(path))
        result = as_dispatcher(role, old, config, approval, replay_records)
        plan = RecoveryPlan.read(result["plan"])
        with tempfile.NamedTemporaryFile(dir=BACKUP, mode="w", encoding="utf-8") as stream:
            json.dump(result["plan"], stream, sort_keys=True, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
            os.link(stream.name, candidate)
        directory = os.open(BACKUP, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    print(f"Private candidate: {candidate}")
    print(f"Canonical recovery SHA-256: {plan.pin}")
    print(f"Validation timestamp source: {result['validation']}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError, CacheError, sqlite3.Error) as error:
        raise SystemExit(str(error) if isinstance(error, Rejected) else "Private candidate generation stopped.") from None
