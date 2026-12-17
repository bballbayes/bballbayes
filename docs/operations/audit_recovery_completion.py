"""Read-only acceptance audit of a completed manual canary renewal."""

from collections import Counter
from contextlib import ExitStack, closing
import fcntl
import json
import os
from pathlib import Path
import pwd
import sqlite3
import stat
import subprocess
import sys

APP = Path("/opt/bballbayes/app")
ETC = Path("/etc/bballbayes-prospective")
DATA = Path("/var/lib/bballbayes-prospective")
REVIEWED = "95c2ae4200fb33315ffcc2be6f3ed1a834f2408a19ab32198f6630876740ff1f"


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def command(*args, **kwargs):
    return subprocess.check_output(args, text=True, **kwargs).strip()


def verify_units():
    socket = "bballbayes-prospective.socket"
    state = subprocess.run(["systemctl", "is-enabled", socket], capture_output=True, text=True)
    check(state.stdout.strip() == "disabled", "Manual socket is not disabled.")
    check(not command("systemctl", "list-units", "--no-legend", "--no-pager",
                      "--state=active,activating,deactivating,reloading", "bballbayes-prospective*")
          and command("systemctl", "show", "-p", "ActiveState", "--value", socket) == "inactive",
          "A prospective system unit is active.")
    timer = "bballbayes-prospective-tick.timer"
    check(not command("systemctl", "--global", "list-unit-files", "--no-legend", "--no-pager",
                      "--state=enabled,enabled-runtime,linked,linked-runtime", timer),
          "The planner timer is enabled globally.")
    planner = pwd.getpwnam("bballbayes-planner")
    manager = f"user@{planner.pw_uid}.service"
    if command("systemctl", "show", "-p", "ActiveState", "--value", manager) != "inactive":
        runtime = f"/run/user/{planner.pw_uid}"
        invoke = ("runuser", "-u", planner.pw_name, "--", "env", f"XDG_RUNTIME_DIR={runtime}",
                  "systemctl", "--user")
        check(not command(*invoke, "list-units", "--no-legend", "--no-pager",
                          "--state=active,activating,deactivating,reloading", "bballbayes-prospective*"),
              "A prospective planner unit is active.")
        check(not command(*invoke, "list-unit-files", "--no-legend", "--no-pager",
                          "--state=enabled,enabled-runtime,linked,linked-runtime", timer),
              "The planner timer is enabled.")
    for directory in (Path(planner.pw_dir) / ".config/systemd/user",
                      Path(planner.pw_dir) / ".local/share/systemd/user"):
        check(not any(os.path.lexists(path) for path in directory.glob(f"*.wants/{timer}"))
              and not any(os.path.lexists(path) for path in directory.glob(f"*.requires/{timer}")),
              "A persistent planner timer link exists.")
    check(not any(os.path.lexists(path) for path in (
        "/run/bballbayes-prospective.sock", ETC / "approval.json"
    )), "A live approval or socket path exists.")


def archived_approval(read_control, config, plan, completed):
    from scripts.prospective.configuration import Authorization

    approvals = []
    for folder in ETC.glob(".recovery-closed.*"):
        if not (folder.is_dir() and folder.resolve() == folder and folder.stat().st_uid == 0
                and not folder.stat().st_mode & 0o077):
            continue
        path = folder / "approval.json"
        if path.is_file():
            doc = read_control(path)
            if doc.get("recovery_sha256") == plan.pin:
                approvals.append(doc)
    check(len(approvals) == 1, "Expected one archived approval matching the resolved plan.")
    approval = Authorization.read(approvals[0], config, "recovery", completed)
    plan.check_activation(approval, config)
    check(approval.execution_code_sha256 == REVIEWED, "Closed approval fingerprint differs.")
    return approval


def database(path):
    check(path.resolve() == path and path.is_file() and not any(
        os.path.lexists(str(path) + suffix) for suffix in ("-wal", "-shm", "-journal")
    ), "A private database is missing or has journal sidecars.")
    return closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True))


def audit(config, plan, approved, ledger, store, reported, completed):
    from scripts.cbbd_cache import canonical_json
    from scripts.prospective.configuration import MAX_CANARY_BYTES
    from scripts.prospective.contracts import INFO, PARTITION, parse_stamp, stamp
    from scripts.prospective.filesystem import private_bytes
    from scripts.prospective.recovery import (
        check_renewal_history, check_resolution, original_slots, recovery_slots, require_source,
    )
    from scripts.prospective.ledger import SHARED_LIMIT
    from scripts.s05r_preflight import PROJECT_ATTEMPT_LIMIT, next_reset

    check_resolution(ledger, config, plan)
    check_renewal_history(ledger, config, plan, approved)
    require_source(ledger, store, config, plan, completed, execution_expires=approved.permit.expires)
    check(store.db.execute("SELECT manifest FROM partition_binding WHERE partition=?", (PARTITION,)
                           ).fetchall() == [(config.manifest.sha256,)]
          and store.known_manifest(config.manifest.sha256)
          and store.db.execute("SELECT previous FROM manifest_history WHERE manifest=?",
                               (config.manifest.sha256,)).fetchall() == [(plan.predecessor,)],
          "Resolved successor binding or predecessor history changed.")
    check(ledger.db.execute("SELECT fenced,incident FROM prospective_control").fetchall() == [(1, None)]
          and ledger.transition_ready() and not ledger.db.execute(
              "SELECT 1 FROM requests WHERE result_json IS NULL LIMIT 1").fetchone(),
          "Dispatcher fence or outstanding-attempt state did not verify.")
    check(store.verify(ledger) == 12, "Expected twelve hash-valid original and renewed captures.")

    budget = approved.budget
    issued, prospective = ledger.month_counts(budget.month)
    check(prospective == 17 and ledger.reserved(budget.month) == (0, 0), "Attempt reconciliation failed.")
    coverage = Counter((slot.request.route, "reused") for slot in original_slots(config, plan)[1:6])
    coverage[(original_slots(config, plan)[6].request.route, "offline-revalidated")] += 1
    previous = plan.attempts[-1]
    for _, slot in recovery_slots(config, approved):
        bound = slot.request.bind(config.manifest, store.game)
        route = slot.request.route
        history = ledger.attempts(slot.id)
        is_probe = route == INFO
        expected = "verified" if is_probe else "captured"
        check(len(history) == 1 and history[0][1] and history[0][1].get("outcome") == expected
              and store.queue.disposition(slot.id) == expected, "A renewed slot did not reconcile.")
        attempt, result = history[0]
        received = parse_stamp(result["received"])
        row = ledger.db.execute("SELECT endpoint,params_json,metered,started_at_utc FROM requests WHERE id=?",
                                (attempt,)).fetchone()
        check(attempt > previous and row[:3] == (route, canonical_json(bound.params), int(not is_probe))
              and approved.begin <= parse_stamp(row[3]) <= received <= completed
              and received < approved.permit.expires and result["http_status"] == 200,
              "Renewed request identity or timestamp did not verify.")
        balance = ledger.db.execute("SELECT observed,remaining FROM prospective_balances WHERE request_id=?",
                                    (attempt,)).fetchone()
        if is_probe:
            account = result["account"]
            check(balance == (result["received"], account["remaining_calls"])
                  and account["tier"] == "Tier 6" and account["monthly_limit"] == SHARED_LIMIT
                  and account["shared_pool"] is True and account["reset_at_utc"] == next_reset(received).isoformat()
                  and ledger.validate_provider_balance(budget, received, attempt, balance[1])
                  == result["reconciliation"], "Opening or closing quota observation did not reconcile.")
            coverage[(route, "verified")] += 1
        else:
            receipt = store.receipt(attempt)
            check(receipt["execution_code_sha256"] == REVIEWED and receipt["target"] == bound.target
                  and receipt["route"] == route and receipt["params"] == bound.params
                  and receipt["slot"] == slot.id and receipt["partition"] == PARTITION
                  and receipt["manifest"] == config.manifest.sha256 and not receipt["saturated"]
                  and receipt["available_by"] is not None and receipt["rows"] == result["rows"]
                  and receipt["bytes"] == result["bytes"], "Renewed receipt lineage did not verify.")
            body = private_bytes(store.object_path(bound.namespace, receipt["payload_sha256"]))
            rows, saturated = bound.validate(body, store.game)
            check(not saturated and len(rows) == receipt["rows"], "Renewed response validation failed.")
            header = receipt["remaining_header"]
            check(balance == ((result["received"], header) if header is not None else None),
                  "Metered balance header does not match the ledger.")
            ledger.validate_provider_balance(budget, received, attempt, header, successful_metered=True)
            coverage[(route, "captured" if rows else "empty")] += 1
        previous = attempt

    check(ledger.latest_id() == previous, "The ledger has activity after the closing observation.")
    ready = store.db.execute("SELECT COUNT(*) FROM due_slots WHERE disposition IS NULL AND ready<=?",
                             (stamp(completed),)).fetchone()[0]
    summary = {
        "status": "canary-complete", "issued_attempts": 17, "nominal_recovery_requests": 9,
        "reused_capture_legs": 5, "offline_revalidated_legs": 1, "ready_slots": ready,
        "project_remaining": PROJECT_ATTEMPT_LIMIT - issued - budget.nonledger_attempts - budget.outside_project,
        "shared_remaining": ledger.shared_remaining(budget, completed) - budget.outside_metered,
    }
    check(ready == 0 and all(reported.get(key) == value for key, value in summary.items())
          and 0 <= reported["workspace_bytes"] <= MAX_CANARY_BYTES,
          "The private completion report does not match ledger and queue evidence.")
    metadata = (path.lstat() for path in store.root.rglob("*"))
    current_bytes = sum(info.st_size for info in metadata if stat.S_ISREG(info.st_mode))
    check(current_bytes <= MAX_CANARY_BYTES, "Current workspace exceeds the approved capacity.")
    summary["workspace_bytes_at_completion"] = reported["workspace_bytes"]
    summary["workspace_bytes_now"] = current_bytes
    summary["completion_utc"] = reported["at"]
    summary["endpoint_coverage"] = [
        {"route": route, "disposition": disposition, "legs": count}
        for (route, disposition), count in sorted(coverage.items())
    ]
    print(json.dumps(summary, sort_keys=True))


def main():
    verify_units()
    role = pwd.getpwnam("bballbayes-dispatch")
    check(command("/usr/bin/python3", "-IB", str(APP / "tools/prospective_worker.py"), "fingerprint",
                  user=role.pw_uid, group=role.pw_gid, extra_groups=[]) == REVIEWED,
          "Installed software fingerprint changed.")
    sys.path.insert(0, str(APP))
    from scripts.prospective import schemas
    from scripts.prospective.configuration import Configuration, read_control
    from scripts.prospective.contracts import parse_stamp
    from scripts.prospective.isolation import close_inherited, kernel_filesystem, seal_socket_creation
    from scripts.prospective.ledger import Ledger
    from scripts.prospective.monitoring import last_health
    from scripts.prospective.recovery import RecoveryPlan
    from scripts.prospective.store import CaptureStore

    config = Configuration.from_document(read_control(ETC / "dispatcher.json"))
    plan = RecoveryPlan.read(read_control(ETC / "recovery.json"))
    check((config.ledger, config.state, config.approval, config.broker_uid) ==
          (DATA / "ledger", DATA / "2027", ETC / "approval.json", role.pw_uid), "Audit scope did not verify.")
    close_inherited()
    seal_socket_creation()
    with os.fdopen(os.open(config.ledger / "pilot.lock", os.O_RDONLY | os.O_NOFOLLOW), "rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        lock_info = os.fstat(lock.fileno())
        check(stat.S_ISREG(lock_info.st_mode) and lock_info.st_uid == role.pw_uid
              and not lock_info.st_mode & 0o077, "Account lock metadata did not verify.")
        # Read the private report and controls before switching to the dispatcher.
        report_path = config.state / "health.json"
        with os.fdopen(os.open(report_path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
            metadata = os.fstat(stream.fileno())
            check(stat.S_ISREG(metadata.st_mode) and metadata.st_uid == role.pw_uid
                  and not metadata.st_mode & 0o077 and metadata.st_size <= 16384,
                  "Private completion report metadata did not verify.")
            report = json.load(stream)
        completed = parse_stamp(report["at"])
        approved = archived_approval(read_control, config, plan, completed)
        os.setgroups([])
        os.setgid(role.pw_gid)
        os.setuid(role.pw_uid)
        kernel_filesystem((Path("/usr/lib"), config.ledger, config.state), ())
        check(last_health(config.state) == report, "Private completion report changed.")
        with ExitStack() as stack:
            db = stack.enter_context(database(config.ledger / "requests.sqlite3"))
            index = stack.enter_context(database(config.state / "observations.sqlite3"))
            for connection in (db, index):
                check(connection.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
                      and connection.execute("PRAGMA foreign_key_check").fetchone() is None,
                      "A private database failed integrity checking.")
            audit(config, plan, approved, Ledger(db), CaptureStore(config.state, index, config.manifest),
                  report, completed)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, AttributeError, sqlite3.Error, subprocess.SubprocessError):
        raise SystemExit("Read-only completion audit stopped. Review the private production evidence.") from None
