"""Read-only, redacted acceptance audit of a completed manual canary renewal."""

from collections import Counter
from contextlib import ExitStack, closing
import errno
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
FAILED = object()


def failure_reason(error):
    if isinstance(error, subprocess.CalledProcessError):
        details = (error.stderr or "").lower()
        if "failed to connect to bus" in details:
            return "systemd bus unavailable"
        if "permission denied" in details or "access denied" in details:
            return "command permission denied"
        return f"command exit {error.returncode}"
    if isinstance(error, sqlite3.Error):
        name = getattr(error, "sqlite_errorname", None)
        if str(error) == "unable to open database file":
            return "SQLITE_CANTOPEN"
        return name or "SQLite error"
    if isinstance(error, OSError):
        return errno.errorcode.get(error.errno, "OS error")
    if isinstance(error, ImportError):
        return "import unavailable"
    if isinstance(error, KeyError):
        return "missing field"
    if isinstance(error, AttributeError):
        return "unexpected evidence shape"
    if isinstance(error, ValueError):
        return "validation rejected"
    return type(error).__name__


class Audit:
    def __init__(self):
        self.failed = False

    def run(self, label, operation, *dependencies):
        if any(dependency is FAILED for dependency in dependencies):
            return self.skip(label)
        try:
            result = operation()
        except Exception as error:
            self.failed = True
            print(f"FAIL {label} [{failure_reason(error)}]", flush=True)
            return FAILED
        if result is False:
            self.failed = True
            print(f"FAIL {label} [condition not met]", flush=True)
            return FAILED
        print(f"PASS {label}", flush=True)
        return result

    @staticmethod
    def skip(label):
        print(f"SKIP {label}", flush=True)
        return FAILED


def command(*args, **kwargs):
    return subprocess.check_output(args, text=True, stderr=subprocess.PIPE, **kwargs).strip()


def enabled_timer_absent(*args):
    result = subprocess.run(args, capture_output=True, text=True)
    # list-unit-files can return 1 for a silent, empty match set.
    if result.returncode == 1 and not result.stdout.strip() and not result.stderr.strip():
        return True
    result.check_returncode()
    return not result.stdout.strip()


def verify_units(a):
    socket = "bballbayes-prospective.socket"
    def socket_disabled():
        result = subprocess.run(["systemctl", "is-enabled", socket], capture_output=True, text=True)
        if result.stderr.strip():
            result.check_returncode()
        return result.stdout.strip() == "disabled"

    a.run("manual socket disabled", socket_disabled)
    a.run("manual socket inactive", lambda: command(
        "systemctl", "show", "-p", "ActiveState", "--value", socket) == "inactive")
    active = ("list-units", "--no-legend", "--no-pager",
              "--state=active,activating,deactivating,reloading", "bballbayes-prospective*")
    a.run("no active prospective system units", lambda: not command("systemctl", *active))
    timer = "bballbayes-prospective-tick.timer"
    enabled = ("list-unit-files", "--no-legend", "--no-pager",
               "--state=enabled,enabled-runtime,linked,linked-runtime", timer)
    a.run("planner timer disabled globally", lambda: enabled_timer_absent("systemctl", "--global", *enabled))
    planner = a.run("planner identity available", lambda: pwd.getpwnam("bballbayes-planner"))
    manager = a.run("planner manager state readable", lambda: command(
        "systemctl", "show", "-p", "ActiveState", "--value", f"user@{planner.pw_uid}.service"), planner)
    if manager is FAILED or manager == "inactive":
        a.skip("no active planner user units")
        a.skip("planner user timer disabled")
    else:
        invoke = ("runuser", "-u", planner.pw_name, "--", "env",
                  f"XDG_RUNTIME_DIR=/run/user/{planner.pw_uid}", "systemctl", "--user")
        a.run("no active planner user units", lambda: not command(*invoke, *active))
        a.run("planner user timer disabled", lambda: enabled_timer_absent(*invoke, *enabled))
    a.run("no persistent planner timer links", lambda: not any(
        os.path.lexists(path)
        for relative in (".config/systemd/user", ".local/share/systemd/user")
        for kind in ("wants", "requires")
        for path in (Path(planner.pw_dir) / relative).glob(f"*.{kind}/{timer}")
    ), planner)
    a.run("socket path absent", lambda: not os.path.lexists("/run/bballbayes-prospective.sock"))
    a.run("live approval absent", lambda: not os.path.lexists(ETC / "approval.json"))


def archived_approval(read_control, plan):
    matches = []
    for folder in ETC.glob(".recovery-closed.*"):
        if not (folder.is_dir() and folder.resolve() == folder and folder.stat().st_uid == 0
                and not folder.stat().st_mode & 0o077):
            continue
        path = folder / "approval.json"
        if path.is_file():
            doc = read_control(path)
            if doc.get("recovery_sha256") == plan.pin:
                matches.append(doc)
    return matches[0] if len(matches) == 1 else False


def private_report(config, role):
    with os.fdopen(os.open(config.state / "health.json", os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != role.pw_uid
                or info.st_mode & 0o077 or info.st_size > 16384):
            return False
        return json.load(stream)


def database(a, stack, label, path):
    safe = a.run(f"{label} canonical file and no sidecars", lambda: path.resolve() == path
                 and path.is_file() and not any(
                     os.path.lexists(str(path) + suffix) for suffix in ("-wal", "-shm", "-journal")))
    db = a.run(f"{label} immutable open", lambda: stack.enter_context(
        closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True))), safe)
    integrity = a.run(f"{label} integrity", lambda: db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], db)
    foreign_keys = a.run(f"{label} foreign keys",
                         lambda: db.execute("PRAGMA foreign_key_check").fetchone() is None, db)
    return db if integrity is not FAILED and foreign_keys is not FAILED else FAILED


def verify_leg(a, label, slot, config, approved, ledger, store, completed, previous, coverage):
    from scripts.cbbd_cache import canonical_json
    from scripts.prospective.contracts import INFO, PARTITION, parse_stamp
    from scripts.prospective.filesystem import private_bytes
    from scripts.prospective.ledger import SHARED_LIMIT
    from scripts.s05r_preflight import next_reset

    route = slot.request.route
    probe = route == INFO
    expected = "verified" if probe else "captured"
    bound = a.run(f"{label} request binding", lambda: slot.request.bind(config.manifest, store.game))
    history = a.run(f"{label} ledger attempt history readable", lambda: ledger.attempts(slot.id))
    attempt_result = a.run(f"{label} one attempt with expected ledger outcome", lambda: history[0]
                           if len(history) == 1 and history[0][1]
                           and history[0][1]["outcome"] == expected else False, history)
    a.run(f"{label} queue disposition", lambda: store.queue.disposition(slot.id) == expected)
    if attempt_result is FAILED:
        a.skip(f"{label} ledger identity, timestamps and evidence")
        return FAILED
    attempt, result = attempt_result
    received = a.run(f"{label} received timestamp parses", lambda: parse_stamp(result["received"]))
    row = a.run(f"{label} ledger route and metering row", lambda: ledger.db.execute(
        "SELECT endpoint,params_json,metered,started_at_utc FROM requests WHERE id=?", (attempt,)
    ).fetchone() or False)
    a.run(f"{label} request route, parameters and metering", lambda: row[:3] == (
        route, canonical_json(bound.params), int(not probe)), row, bound)
    a.run(f"{label} attempts ordered", lambda: attempt > previous, previous)
    a.run(f"{label} timestamps inside the original execution approval", lambda: (
        approved.begin <= parse_stamp(row[3]) <= received <= completed and received < approved.permit.expires
    ), row, received)
    a.run(f"{label} HTTP success", lambda: result["http_status"] == 200)
    balance = a.run(f"{label} balance row readable", lambda: ledger.db.execute(
        "SELECT observed,remaining FROM prospective_balances WHERE request_id=?", (attempt,)
    ).fetchone())
    if probe:
        account = a.run(f"{label} account metadata present", lambda: result["account"])
        balance_ok = a.run(f"{label} account observation matches ledger", lambda: balance == (
            result["received"], account["remaining_calls"]), balance, account)
        a.run(f"{label} account tier and reset", lambda: (
            account["tier"] == "Tier 6" and account["monthly_limit"] == SHARED_LIMIT
            and account["shared_pool"] is True and account["reset_at_utc"] == next_reset(received).isoformat()
        ), account, received)
        a.run(f"{label} account quota reconciliation", lambda: ledger.validate_provider_balance(
            approved.budget, received, attempt, balance[1]) == result["reconciliation"], received, balance_ok)
        coverage[(route, "verified")] += 1
        return attempt

    receipt = a.run(f"{label} capture receipt readable", lambda: store.receipt(attempt) or False)
    a.run(f"{label} receipt provenance and lineage", lambda: (
        receipt["execution_code_sha256"] == REVIEWED and receipt["target"] == bound.target
        and receipt["route"] == route and receipt["params"] == bound.params and receipt["slot"] == slot.id
        and receipt["partition"] == PARTITION and receipt["manifest"] == config.manifest.sha256
        and not receipt["saturated"] and receipt["available_by"] is not None
        and receipt["rows"] == result["rows"] and receipt["bytes"] == result["bytes"]
    ), receipt, bound)
    body = a.run(f"{label} private payload readable", lambda: private_bytes(
        store.object_path(bound.namespace, receipt["payload_sha256"])), receipt, bound)
    shape = a.run(f"{label} response contract validation", lambda: bound.validate(body, store.game), body, bound)
    a.run(f"{label} row count and saturation", lambda: not shape[1] and len(shape[0]) == receipt["rows"],
          shape, receipt)
    header = a.run(f"{label} receipt quota header readable", lambda: receipt["remaining_header"], receipt)
    a.run(f"{label} quota header matches ledger", lambda: balance == (
        (result["received"], header) if header is not None else None), balance, header)
    a.run(f"{label} metered quota reconciliation", lambda: ledger.validate_provider_balance(
        approved.budget, received, attempt, header, successful_metered=True), received, header)
    if shape is not FAILED:
        coverage[(route, "captured" if shape[0] else "empty")] += 1
    return attempt


def audit(a, config, plan, approved, ledger, store, reported, completed):
    from scripts.prospective.configuration import MAX_CANARY_BYTES
    from scripts.prospective.contracts import PARTITION, stamp
    from scripts.prospective.recovery import (
        check_renewal_history, check_resolution, original_slots, recovery_slots, require_source,
    )
    from scripts.s05r_preflight import PROJECT_ATTEMPT_LIMIT

    a.run("immutable incident resolution", lambda: check_resolution(ledger, config, plan))
    a.run("same-window recovery attempt provenance", lambda: check_renewal_history(ledger, config, plan, approved))
    a.run("original attempts and preserved source evidence", lambda: require_source(
        ledger, store, config, plan, completed, execution_expires=approved.permit.expires))
    a.run("active successor binding", lambda: store.db.execute(
        "SELECT manifest FROM partition_binding WHERE partition=?", (PARTITION,)
    ).fetchall() == [(config.manifest.sha256,)])
    a.run("successor digest and predecessor history", lambda: store.known_manifest(config.manifest.sha256)
          and store.db.execute("SELECT previous FROM manifest_history WHERE manifest=?",
                               (config.manifest.sha256,)).fetchall() == [(plan.predecessor,)])
    a.run("original legacy fence and cleared incident", lambda: ledger.db.execute(
        "SELECT fenced,incident FROM prospective_control").fetchall() == [(1, None)])
    a.run("no unresolved attempts or reservations", lambda: ledger.transition_ready() and not ledger.db.execute(
        "SELECT 1 FROM requests WHERE result_json IS NULL LIMIT 1").fetchone())
    a.run("twelve original and renewed captures and observation hashes", lambda: store.verify(ledger) == 12)

    budget = approved.budget
    counts = a.run("monthly issued counts readable", lambda: ledger.month_counts(budget.month))
    reserved = a.run("no remaining monthly reservations", lambda: ledger.reserved(budget.month) == (0, 0))
    a.run("seventeen cumulative prospective attempts", lambda: counts[1] == 17, counts)
    original = a.run("original route coverage plan", lambda: original_slots(config, plan))
    legs = a.run("renewed route coverage plan", lambda: recovery_slots(config, approved))
    coverage = Counter()
    if original is not FAILED:
        coverage.update((slot.request.route, "reused") for slot in original[1:6])
        coverage[(original[6].request.route, "offline-revalidated")] += 1
    previous = plan.attempts[-1]
    if legs is not FAILED:
        for position, (_, slot) in enumerate(legs, 1):
            previous = verify_leg(a, f"renewed leg {position} {slot.request.route}", slot,
                                  config, approved, ledger, store, completed, previous, coverage)
    a.run("closing observation is the ledger tail", lambda: ledger.latest_id() == previous, previous, legs)
    ready = a.run("ready slot count readable", lambda: store.db.execute(
        "SELECT COUNT(*) FROM due_slots WHERE disposition IS NULL AND ready<=?", (stamp(completed),)
    ).fetchone()[0])
    a.run("zero ready slots", lambda: ready == 0, ready)
    project = a.run("project quota recalculated", lambda:
                    PROJECT_ATTEMPT_LIMIT - counts[0] - budget.nonledger_attempts - budget.outside_project,
                    counts, reserved)
    shared = a.run("shared quota recalculated", lambda:
                   ledger.shared_remaining(budget, completed) - budget.outside_metered)
    summary = {
        "status": "canary-complete", "issued_attempts": 17, "nominal_recovery_requests": 9,
        "reused_capture_legs": 5, "offline_revalidated_legs": 1, "ready_slots": ready,
        "project_remaining": project, "shared_remaining": shared,
    }
    for key, value in summary.items():
        a.run(f"completion report {key}", lambda: reported.get(key) == value, value)
    a.run("workspace at completion within approved cap",
          lambda: 0 <= reported["workspace_bytes"] <= MAX_CANARY_BYTES)
    current = a.run("current workspace size readable", lambda: sum(
        info.st_size for info in (path.lstat() for path in store.root.rglob("*"))
        if stat.S_ISREG(info.st_mode)))
    a.run("current workspace within approved cap", lambda: current <= MAX_CANARY_BYTES, current)
    if not a.failed:
        summary["workspace_bytes_at_completion"] = reported["workspace_bytes"]
        summary["workspace_bytes_now"] = current
        summary["completion_utc"] = reported["at"]
        summary["endpoint_coverage"] = [
            {"route": route, "disposition": disposition, "legs": count}
            for (route, disposition), count in sorted(coverage.items())
        ]
        print(json.dumps(summary, sort_keys=True))


def main():
    a = Audit()
    verify_units(a)
    role = a.run("dispatcher identity available", lambda: pwd.getpwnam("bballbayes-dispatch"))
    pin = a.run("installed reviewed software fingerprint", lambda: command(
        "/usr/bin/python3", "-IB", str(APP / "tools/prospective_worker.py"), "fingerprint",
        user=role.pw_uid, group=role.pw_gid, extra_groups=[],
    ) == REVIEWED, role)
    if pin is FAILED:
        a.skip("private controls and confined evidence checks")
        return 1

    sys.path.insert(0, str(APP))

    def preload():
        from scripts.prospective import configuration, isolation, ledger, monitoring, recovery, schemas, store
        from scripts.prospective.contracts import parse_stamp

        return configuration, isolation, ledger, monitoring, recovery, store, parse_stamp

    modules = a.run("reviewed modules and endpoint schemas loaded before Landlock", preload)
    if modules is FAILED:
        a.skip("private controls and confined evidence checks")
        return 1
    config_module, isolation, ledger_module, monitoring, recovery, storage, parse_stamp = modules
    read_control = config_module.read_control
    config = a.run("installed dispatcher control parsed", lambda: config_module.Configuration.from_document(
        read_control(ETC / "dispatcher.json")))
    plan = a.run("installed recovery plan parsed", lambda: recovery.RecoveryPlan.read(
        read_control(ETC / "recovery.json")))
    scope = a.run("installed control paths and dispatcher UID", lambda: (
        config.ledger, config.state, config.approval, config.broker_uid
    ) == (DATA / "ledger", DATA / "2027", ETC / "approval.json", role.pw_uid), config)
    closed = a.run("unneeded inherited descriptors closed", isolation.close_inherited)
    sealed = a.run("offline socket creation filter", isolation.seal_socket_creation, closed)
    with ExitStack() as stack:
        lock = a.run("account lock opened read-only without following symlinks", lambda: stack.enter_context(
            os.fdopen(os.open(config.ledger / "pilot.lock", os.O_RDONLY | os.O_NOFOLLOW), "rb")), scope, sealed)
        locked = a.run("exclusive account lock acquired", lambda: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB), lock)
        info = a.run("held lock metadata readable", lambda: os.fstat(lock.fileno()), locked)
        verified_lock = a.run("held lock owner and mode", lambda: stat.S_ISREG(info.st_mode)
                              and info.st_uid == role.pw_uid and not info.st_mode & 0o077, info)
        report = a.run("private completion report owner, mode and JSON",
                       lambda: private_report(config, role), verified_lock)
        completed = a.run("completion timestamp parsed", lambda: parse_stamp(report["at"]), report)
        archived = a.run("unique private closed approval matches resolved digest",
                         lambda: archived_approval(read_control, plan), plan, verified_lock)
        approved = a.run("archived approval valid at recorded completion", lambda: config_module.Authorization.read(
            archived, config, "recovery", completed), archived, config, completed)
        linked = a.run("archived approval matches resolved plan", lambda: plan.check_activation(approved, config),
                       approved, plan, config)
        a.run("archived execution fingerprint matches reviewed software",
              lambda: approved.execution_code_sha256 == REVIEWED, approved)
        groups = a.run("dispatcher supplementary groups cleared", lambda: os.setgroups([]), verified_lock)
        gid = a.run("dispatcher group selected", lambda: os.setgid(role.pw_gid), groups)
        uid = a.run("dispatcher identity selected", lambda: os.setuid(role.pw_uid), gid)
        confined = a.run("read-only Landlock rules installed", lambda: isolation.kernel_filesystem(
            (Path("/usr/lib"), config.ledger, config.state), ()), uid)
        same = a.run("completion report readable and unchanged as dispatcher",
                     lambda: monitoring.last_health(config.state) == report, confined, report)
        if confined is FAILED:
            a.skip("database integrity and ledger reconciliation")
            return 1
        db = database(a, stack, "ledger", config.ledger / "requests.sqlite3")
        index = database(a, stack, "observation index", config.state / "observations.sqlite3")
        if any(value is FAILED for value in (db, index, linked, same)):
            a.skip("ledger reconciliation, endpoint coverage and preserved evidence")
        else:
            audit(a, config, plan, approved, ledger_module.Ledger(db),
                  storage.CaptureStore(config.state, index, config.manifest), report, completed)
    return int(a.failed)


if __name__ == "__main__":
    try:
        status = main()
    except Exception as error:
        print(f"FAIL audit orchestration [{failure_reason(error)}]", flush=True)
        status = 1
    raise SystemExit(status)
