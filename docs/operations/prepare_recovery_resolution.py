"""Owner-only Gate 2 verification and private approval staging."""

from contextlib import ExitStack, closing
from datetime import timedelta
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import pwd
import re
import sqlite3
import stat
import subprocess
import sys
from tempfile import NamedTemporaryFile
from uuid import uuid4

APP = Path("/opt/bballbayes/app")
ETC = Path("/etc/bballbayes-prospective")
DATA = Path("/var/lib/bballbayes-prospective")
EXPECTED_OLD = "b64225fc59a46f098a0c1d79472902461d2f9d3bce328bbc042c2ae6bae56c0e"
EXPECTED_NEW = "7d55621178d2777d5276a5732ad67b85db94f1c5a927529921beb18ff9ed3b7e"


class GateStopped(ValueError):
    """An operator-facing stop with a fixed message."""


def check(condition, message):
    if not condition:
        raise GateStopped(message)


def file_sha(path):
    digest = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_backup(backup, config_path, rollback_config, data):
    check((backup / "SHA256SUMS").read_text().splitlines() == [
        f"{file_sha(backup / name)}  {name}" for name in ("state.tar", "app.tar", "dispatcher.original.json")
    ], "Private backup checksum verification failed.")
    check(file_sha(rollback_config) == file_sha(backup / "dispatcher.original.json"),
          "Retained predecessor configuration changed.")
    check(file_sha(config_path) == (backup / "successor.file.sha256").read_text().strip(),
          "Installed successor file hash changed.")
    result = subprocess.run(
        ["tar", "--atime-preserve=system", "-df", str(backup / "state.tar"), "-C", str(data)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
    )
    check(result.returncode == 0, "Backup no longer matches the operational state.")


def readonly_database(path):
    check(path.is_file() and path.resolve() == path and not any(
        os.path.lexists(str(path) + suffix) for suffix in ("-wal", "-shm", "-journal")
    ), "An evidence database is missing or has journal sidecars.")
    return closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True))


def verify_source(role, config, plan, now):
    from scripts.prospective.contracts import PARTITION
    from scripts.prospective.isolation import kernel_filesystem
    from scripts.prospective.ledger import Ledger
    from scripts.prospective.recovery import INCIDENT, require_source
    from scripts.prospective.store import CaptureStore

    os.setgroups([])
    os.setgid(role.pw_gid)
    os.setuid(role.pw_uid)
    kernel_filesystem((Path("/usr/lib"), config.ledger, config.state), ())
    with ExitStack() as stack:
        db = stack.enter_context(readonly_database(config.ledger / "requests.sqlite3"))
        index = stack.enter_context(readonly_database(config.state / "observations.sqlite3"))
        for connection in (db, index):
            check(connection.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
                  and connection.execute("PRAGMA foreign_key_check").fetchone() is None,
                  "An evidence database failed integrity verification.")
        ledger = Ledger(db)
        check(db.execute("SELECT fenced,incident FROM prospective_control").fetchall() == [(1, INCIDENT)]
              and ledger.transition_ready(expected_incident=INCIDENT)
              and db.execute("SELECT 1 FROM requests WHERE result_json IS NULL LIMIT 1").fetchone() is None
              and ledger.month_counts(plan.begin.strftime("%Y-%m"))[1] == len(plan.attempts),
              "Expected a quiescent account, original attempt count and response-contract latch.")
        check(index.execute("SELECT manifest FROM partition_binding WHERE partition=?", (PARTITION,)
                            ).fetchall() == [(plan.predecessor,)], "Expected the original manifest binding.")
        store = CaptureStore(config.state, index, config.manifest)
        check(store.verify(ledger) == 5, "Expected five verified original captures.")
        require_source(ledger, store, config, plan, now)


def check_window(config, plan, reading):
    check(reading.trusted and plan.validated_at <= reading.now < plan.expires
          and config.manifest.start <= plan.begin < plan.expires <= config.manifest.stop,
          "The proposed recovery window expired or did not verify.")


def publish_control(path, body, gid):
    with NamedTemporaryFile(dir=path.parent) as stream:
        os.fchown(stream.fileno(), 0, gid)
        os.fchmod(stream.fileno(), 0o640)
        stream.write(body)
        stream.flush()
        os.fsync(stream.fileno())
        os.link(stream.name, path)
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def verify_maintenance(approval, config, plan, now):
    from scripts.prospective.configuration import exact_fields
    from scripts.prospective.contracts import parse_stamp

    exact_fields(approval, ("configuration_sha256", "recovery_sha256", "approved_at", "authorization"))
    authorization = approval["authorization"]
    check(approval["configuration_sha256"] == config.pin and approval["recovery_sha256"] == plan.pin
          and isinstance(authorization, str) and re.fullmatch(r"[A-Za-z0-9._-]{1,80}", authorization)
          and authorization != plan.authorization
          and timedelta(0) <= now - parse_stamp(approval["approved_at"]) <= timedelta(minutes=45),
          "Installed maintenance approval expired or did not verify.")


def main():
    mode = sys.argv[1]
    check(mode in {"check", "stage", "confirm"}, "Choose check, stage or confirm.")
    backup, rollback_app, rollback_config = map(Path, sys.argv[2:5])
    inode, = sys.argv[5:]
    check(backup.parent == DATA / "cutover-backup" and backup.resolve() == backup
          and backup.is_dir() and backup.stat().st_uid == 0 and not backup.stat().st_mode & 0o077,
          "Use the original private Gate 1 backup.")
    check(rollback_app.parent == APP.parent and rollback_app.resolve() == rollback_app
          and rollback_config.parent == ETC and rollback_config.resolve() == rollback_config,
          "Use the retained Gate 1 rollback pair.")
    role = pwd.getpwnam("bballbayes-dispatch")
    for app, expected in ((APP, EXPECTED_NEW), (rollback_app, EXPECTED_OLD)):
        observed = subprocess.check_output(
            ["/usr/bin/python3", "-IB", str(app / "tools/prospective_worker.py"), "fingerprint"], text=True,
            user=role.pw_uid, group=role.pw_gid, extra_groups=[],
        ).strip()
        check(observed == expected, "Installed or retained software fingerprint changed.")
    sys.path.insert(0, str(APP))
    from scripts.prospective import schemas  # Load the pinned validator before Landlock in the child.
    from scripts.prospective.clock import host_clock
    from scripts.prospective.configuration import Configuration, read_control
    from scripts.prospective.contracts import stamp
    from scripts.prospective.isolation import close_inherited, seal_socket_creation
    from scripts.prospective.recovery import RecoveryPlan

    config_path = ETC / "dispatcher.json"
    config = Configuration.from_document(read_control(config_path))
    old = Configuration.from_document(read_control(backup / "dispatcher.original.json"))
    plan_path = backup / "recovery.json"
    check(config.broker_uid == role.pw_uid and config.manifest.code_sha256 == EXPECTED_NEW
          and old.manifest.code_sha256 == EXPECTED_OLD
          and config.pin == (backup / "successor.canonical.sha256").read_text().strip()
          and (config.ledger, config.state, config.approval) == (DATA / "ledger", DATA / "2027", ETC / "approval.json"),
          "Installed configuration or original plan evidence disagrees with the private pins.")
    close_inherited()
    seal_socket_creation()
    final_plan = ETC / "recovery.json"
    maintenance = ETC / "recovery-resolution.json"
    with os.fdopen(os.open(config.ledger / "pilot.lock", os.O_RDONLY | os.O_NOFOLLOW), "rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        info = os.fstat(lock.fileno())
        check(stat.S_ISREG(info.st_mode) and info.st_uid == role.pw_uid and not info.st_mode & 0o077
              and f"{info.st_dev}:{info.st_ino}" == inode
              and not os.path.lexists(config.approval) and not os.path.lexists("/run/bballbayes-prospective.sock"),
              "Original lock or closed activation did not verify.")
        plan = RecoveryPlan.read(read_control(plan_path))
        plan_bytes = plan_path.read_bytes()
        check(config.pin == plan.successor_config and old.pin == plan.original_config
              and old.manifest.sha256 == plan.predecessor, "Private plan disagrees with the deployment pins.")
        for path in (config.ledger / "requests.sqlite3", config.state / "observations.sqlite3"):
            with readonly_database(path):
                pass
        verify_backup(backup, config_path, rollback_config, DATA)
        check_window(config, plan, reading := host_clock())
        child = os.fork()
        if child == 0:
            try:
                verify_source(role, config, plan, reading.now)
            except Exception as error:
                message = str(error) if isinstance(error, GateStopped) else "Read-only source verification failed."
                print(message, file=sys.stderr, flush=True)
                os._exit(1)
            os._exit(0)
        check(os.waitpid(child, 0)[1] == 0, "Gate 2 source evidence did not verify.")
        check_window(config, plan, reading := host_clock())
        if mode != "check" and os.path.lexists(final_plan):
            check(RecoveryPlan.read(read_control(final_plan)).pin == plan.pin
                  and file_sha(final_plan) == file_sha(plan_path), "Installed recovery plan differs from the candidate.")
        if mode == "confirm":
            check(final_plan.is_file(), "The reviewed plan is not installed.")
            verify_maintenance(read_control(maintenance), config, plan, reading.now)
            print("Gate 2 approved controls verified. Socket and live approval remain inactive.")
        elif mode == "stage":
            check(not os.path.lexists(maintenance), "A private maintenance approval already exists.")
            if not os.path.lexists(final_plan):
                publish_control(final_plan, plan_bytes, role.pw_gid)
            approval = {"configuration_sha256": config.pin, "recovery_sha256": plan.pin,
                        "approved_at": stamp(reading.now), "authorization": f"maintenance-{uuid4().hex}"}
            publish_control(maintenance, (json.dumps(approval, sort_keys=True) + "\n").encode(), role.pw_gid)
            print("Private Gate 2 plan and maintenance approval staged.")
        else:
            print("Gate 2 preflight passed. Installed pair, private plan, window, lock, backup and expected incident verified.")


if __name__ == "__main__":
    try:
        main()
    except GateStopped as error:
        raise SystemExit(str(error)) from None
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error, subprocess.SubprocessError):
        raise SystemExit("Gate 2 stopped. Keep the socket inactive and review the failed preflight.") from None
