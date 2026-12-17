"""Owner-only Gate 3 verification and live approval preparation."""

from contextlib import ExitStack, closing
from datetime import timedelta
import fcntl
import json
import os
from pathlib import Path
import pwd
import sqlite3
import stat
import subprocess
import sys
from tempfile import NamedTemporaryFile
from uuid import uuid4

APP = Path("/opt/bballbayes/app")
ETC = Path("/etc/bballbayes-prospective")
DATA = Path("/var/lib/bballbayes-prospective")
EXPECTED_CODE = "7d55621178d2777d5276a5732ad67b85db94f1c5a927529921beb18ff9ed3b7e"
NOMINAL = 9
MAX_NEW = 10
BOUND_FIELDS = ("nonledger_attempts", "outside_project", "outside_metered")


class GateStopped(ValueError):
    """An operator-facing stop with a fixed message."""


def check(condition, message):
    if not condition:
        raise GateStopped(message)


def readonly_database(path):
    check(path.is_file() and path.resolve() == path and not any(
        os.path.lexists(str(path) + suffix) for suffix in ("-wal", "-shm", "-journal")
    ), "An evidence database is missing or has journal sidecars.")
    return closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True))


def original_budget(read_control, plan, backup):
    from scripts.prospective.contracts import parse_stamp

    approvals = {}
    for directory in (ETC, backup):
        for path in sorted(directory.glob("approval.closed*.json")):
            doc = read_control(path)
            if (doc.get("mode"), doc.get("configuration_sha256"), doc.get("authorization")) != (
                    "canary", plan.original_config, plan.original_authorization):
                continue
            if (parse_stamp(doc["not_before"]), parse_stamp(doc["expires"])) == (
                    plan.original_begin, plan.original_expires):
                budget = doc["budget"]
                approvals[json.dumps(budget, sort_keys=True)] = budget
    check(len(approvals) == 1, "Expected one archived original canary budget matching the resolved plan.")
    return next(iter(approvals.values()))


def budget_from_evidence(ledger, plan, archived, now):
    from scripts.prospective.configuration import MAX_CANARY_ATTEMPTS
    from scripts.prospective.contracts import decode_json
    from scripts.prospective.ledger import Budget

    month = plan.begin.strftime("%Y-%m")
    bounds = []
    for attempt in plan.attempts:
        row = ledger.db.execute(
            "SELECT p.evidence FROM prospective_attempts a "
            "JOIN prospective_reservations p ON p.id=a.reservation_id WHERE a.request_id=?", (attempt,)
        ).fetchone()
        check(row is not None, "An original reservation is missing its quota evidence.")
        bounds.append(decode_json(row[0])["budget"])
    for evidence in (archived, *bounds):
        check(evidence["month"] == month and evidence["job_limit"] == MAX_CANARY_ATTEMPTS and all(
            type(evidence[field]) is int and evidence[field] >= 0 for field in BOUND_FIELDS
        ), "Existing conservative quota evidence failed validation.")
    budget = Budget(month=month, job_limit=MAX_CANARY_ATTEMPTS,
                    **{field: max(evidence[field] for evidence in (archived, *bounds)) for field in BOUND_FIELDS})
    _, issued = ledger.month_counts(month)
    reserved, metered = ledger.reserved(month)
    check(issued == len(plan.attempts) and reserved == metered == 0
          and MAX_CANARY_ATTEMPTS - issued == MAX_NEW,
          "Expected the original eight attempts and the full nine-plus-one recovery budget.")
    # Check the full project/attempt envelope offline. The opening /info obtains a
    # fresh shared balance and the reviewed broker gates metered legs on that balance.
    ledger.check_budget(budget, now, MAX_NEW, 0)
    return {"month": budget.month, "job_limit": budget.job_limit,
            **{field: getattr(budget, field) for field in BOUND_FIELDS}}


def inspect_evidence(config, plan, archived, now, expires):
    from scripts.prospective.configuration import MAX_CANARY_BYTES
    from scripts.prospective.contracts import PARTITION
    from scripts.prospective.dispatcher import storage_room
    from scripts.prospective.ledger import Ledger
    from scripts.prospective.recovery import check_resolution, require_source
    from scripts.prospective.store import CaptureStore

    with ExitStack() as stack:
        db = stack.enter_context(readonly_database(config.ledger / "requests.sqlite3"))
        index = stack.enter_context(readonly_database(config.state / "observations.sqlite3"))
        for connection in (db, index):
            check(connection.execute("PRAGMA quick_check").fetchall() == [("ok",)]
                  and connection.execute("PRAGMA foreign_key_check").fetchone() is None,
                  "Evidence database integrity failed.")
        ledger = Ledger(db)
        check_resolution(ledger, config, plan)
        check(index.execute("SELECT manifest FROM partition_binding WHERE partition=?", (PARTITION,)
                            ).fetchall() == [(config.manifest.sha256,)],
              "The successor manifest is not the active observation binding.")
        check(db.execute("SELECT fenced,incident FROM prospective_control").fetchall() == [(1, None)]
              and ledger.transition_ready() and db.execute(
                  "SELECT 1 FROM requests WHERE result_json IS NULL LIMIT 1").fetchone() is None,
              "The original fence, incident state or quiescent ledger did not verify.")
        budget = budget_from_evidence(ledger, plan, archived, now)
        store = CaptureStore(config.state, index, config.manifest)
        check(store.known_manifest(config.manifest.sha256) and index.execute(
            "SELECT previous FROM manifest_history WHERE manifest=?", (config.manifest.sha256,)
        ).fetchall() == [(plan.predecessor,)], "Successor manifest history did not verify.")
        check(store.verify(ledger) == 5, "The original capture evidence did not verify.")
        require_source(ledger, store, config, plan, now, execution_expires=expires)
        check(storage_room(config.state, MAX_CANARY_BYTES), "The workspace lacks required storage headroom.")
        return budget


def as_dispatcher(role, config, plan, archived, now, expires):
    from scripts.prospective.isolation import kernel_filesystem

    read_fd, write_fd = os.pipe()
    child = os.fork()
    if child == 0:
        os.close(read_fd)
        try:
            os.setgroups([])
            os.setgid(role.pw_gid)
            os.setuid(role.pw_uid)
            kernel_filesystem((Path("/usr/lib"), config.ledger, config.state), ())
            budget = inspect_evidence(config, plan, archived, now, expires)
            with os.fdopen(write_fd, "w", encoding="utf-8") as stream:
                json.dump(budget, stream)
        except Exception as error:
            message = str(error) if isinstance(error, GateStopped) else "Read-only Gate 3 evidence check failed."
            print(message, file=sys.stderr, flush=True)
            os._exit(1)
        os._exit(0)
    os.close(write_fd)
    with os.fdopen(read_fd, "rb") as stream:
        result = stream.read()
    check(os.waitpid(child, 0)[1] == 0, "Gate 3 stopped before live approval.")
    return json.loads(result)


def publish_approval(path, document, gid):
    with NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8") as stream:
        os.fchown(stream.fileno(), 0, gid)
        os.fchmod(stream.fileno(), 0o640)
        json.dump(document, stream, sort_keys=True)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
        os.link(stream.name, path)
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def execution_window(config, plan, reading, installed, *, stage):
    check(reading.trusted and reading.now >= plan.validated_at, "Trusted UTC time is required.")
    if reading.now >= plan.expires:
        check(installed != config.manifest.code_sha256, "Install the reviewed renewal runtime before renewal.")
        expires = reading.now + timedelta(minutes=45)
        plan.check_renewal_window(config, reading.now, expires)
        return reading.now, expires, f"renewal-{uuid4().hex}"
    check(installed == config.manifest.code_sha256, "The original window must expire before renewal.")
    check(config.manifest.start <= plan.begin < plan.expires <= config.manifest.stop,
          "The proposed execution window is outside the manifest.")
    check(not stage or reading.now >= plan.begin, "The approved UTC window has not opened.")
    return plan.begin, plan.expires, plan.authorization


def main():
    mode, backup_path, inode, *reviewed = sys.argv[1:]
    check(mode in {"check", "stage"} and len(reviewed) <= 1, "Choose check or stage and an optional reviewed pin.")
    expected = reviewed[0] if reviewed else EXPECTED_CODE
    backup = Path(backup_path)
    check(backup.parent == DATA / "cutover-backup" and backup.resolve() == backup and backup.is_dir()
          and backup.stat().st_uid == 0 and not backup.stat().st_mode & 0o077, "Use the original private backup.")
    role = pwd.getpwnam("bballbayes-dispatch")
    installed = subprocess.check_output(
        ["/usr/bin/python3", "-IB", str(APP / "tools/prospective_worker.py"), "fingerprint"],
        text=True, user=role.pw_uid, group=role.pw_gid, extra_groups=[],
    ).strip()
    check(installed == expected, "Installed recovery software fingerprint changed.")
    sys.path.insert(0, str(APP))
    from scripts.prospective import schemas  # Preload pinned validation before child Landlock.
    from scripts.prospective.clock import host_clock
    from scripts.prospective.configuration import Authorization, Configuration, MAX_CANARY_BYTES, read_control
    from scripts.prospective.contracts import stamp
    from scripts.prospective.isolation import close_inherited, seal_socket_creation
    from scripts.prospective.recovery import RecoveryPlan

    close_inherited()
    seal_socket_creation()
    with os.fdopen(os.open(DATA / "ledger/pilot.lock", os.O_RDONLY | os.O_NOFOLLOW), "rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        info = os.fstat(lock.fileno())
        check(stat.S_ISREG(info.st_mode) and info.st_uid == role.pw_uid and not info.st_mode & 0o077
              and f"{info.st_dev}:{info.st_ino}" == inode, "The original lock did not verify.")
        config = Configuration.from_document(read_control(ETC / "dispatcher.json"))
        plan = RecoveryPlan.read(read_control(ETC / "recovery.json"))
        check(config.broker_uid == role.pw_uid and config.manifest.code_sha256 == EXPECTED_CODE
              and config.pin == (backup / "successor.canonical.sha256").read_text().strip() == plan.successor_config
              and (config.ledger, config.state, config.approval) == (DATA / "ledger", DATA / "2027", ETC / "approval.json"),
              "Installed configuration and resolved plan do not match the private pins.")
        check(not os.path.lexists(config.approval) and not os.path.lexists("/run/bballbayes-prospective.sock"),
              "Live approval or socket already exists.")
        reading = host_clock()
        _, expires, _ = execution_window(config, plan, reading, installed, stage=mode == "stage")
        budget = as_dispatcher(role, config, plan, original_budget(read_control, plan, backup), reading.now, expires)
        reading = host_clock()
        begin, end, identity = execution_window(config, plan, reading, installed, stage=mode == "stage")
        document = {
            "authorization": identity, "mode": "recovery", "not_before": stamp(begin),
            "expires": stamp(end), "configuration_sha256": config.pin, "recovery_sha256": plan.pin,
            "enabled": True, "workspace_bytes": MAX_CANARY_BYTES, "budget": budget,
        }
        if installed != config.manifest.code_sha256:
            document["execution_code_sha256"] = installed
        approval = Authorization.read(document, config, "recovery", max(begin, reading.now))
        plan.check_activation(approval, config)
        if mode == "stage":
            publish_approval(config.approval, document, role.pw_gid)
            print("Gate 3 live approval staged. Socket remains inactive.")
        else:
            phase = "upcoming" if reading.now < begin else "available"
            print(f"Gate 3 read-only preflight passed. UTC window {phase}: {stamp(begin)} to {stamp(end)}.")
            remaining = int((end - max(begin, reading.now)).total_seconds())
            print(f"Proposed window remaining or upcoming: {remaining} seconds.")
            print(f"Budget verified: {NOMINAL} nominal, {MAX_NEW} maximum new, {budget['job_limit']} cumulative, "
                  "512 MiB workspace. Fresh shared balance awaits the authorized opening probe.")


if __name__ == "__main__":
    try:
        main()
    except GateStopped as error:
        raise SystemExit(str(error)) from None
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error, subprocess.SubprocessError):
        raise SystemExit("Gate 3 preflight stopped. Keep the socket inactive.") from None
