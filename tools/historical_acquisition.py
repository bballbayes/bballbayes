"""Prepare, inspect or execute one explicitly approved historical batch."""

import argparse
from contextlib import ExitStack, closing, contextmanager
from datetime import timedelta
import fcntl
from hashlib import sha256
import os
import sqlite3
import stat
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.cbbd_cache import CacheError, canonical_json, require_private
from scripts.prospective.clock import host_clock
from scripts.prospective.configuration import code_sha256, read_control
from scripts.prospective.contracts import Rejected, decode_json, digest, stamp
from scripts.prospective.historical_engine import (
    ORIGINAL_CODE, RECOVERY_PINS, Batch, HistoricalStore, approval_budget, approval_chain,
)
from scripts.prospective.historical_plan import (
    CURRENT_FLOOR, EXTRA_ROUTES, HEX, MAX_ATTEMPTS, WORKSPACE_BYTES, inventory,
)
from scripts.prospective.historical_warehouse import publish, publish_current
from scripts.prospective.isolation import close_inherited, kernel_filesystem
from scripts.prospective.ledger import Ledger, account_session
from scripts.prospective.transport import HttpsTransport, credential

DATA = Path("/var/lib/bballbayes-prospective")
CONTROL = Path("/etc/bballbayes-prospective/historical")
CONTROL_BYTES = 16 * 1024**2
HOST_FILES = ("/etc/hosts", "/etc/resolv.conf", "/etc/nsswitch.conf", "/etc/gai.conf", "/etc/host.conf")


def confirmed_plan(plan, scope, contract_body):
    if inventory(scope, sha256(contract_body).hexdigest()) != plan:
        raise Rejected("Historical query plan differs from the frozen positive inventory.")
    return digest(plan)


def prepare(scope_path, contract_path, workspace):
    scope = decode_json(scope_path.read_bytes())
    contract = contract_path.read_bytes()
    plan = inventory(scope, sha256(contract).hexdigest())
    from scripts.prospective.filesystem import immutable_write, private_root
    workspace = private_root(workspace)
    immutable_write(workspace / "plan.json", canonical_json(plan).encode())
    template = {"plan_sha256": digest(plan), "enabled": False, "not_before": None, "expires": None,
                "additional_cost_usd": 0, "max_attempts": MAX_ATTEMPTS,
                "workspace_bytes": WORKSPACE_BYTES, "current_season_reserve": CURRENT_FLOOR,
                "budget": {"nonledger_attempts": None, "outside_project": None, "outside_metered": None}}
    immutable_write(workspace / "approval.template.json", canonical_json(template).encode())
    return {"plan_sha256": digest(plan), "nominal_queries": len(plan["queries"]),
            "sentinels": len(plan["sentinels"]), "max_attempts": MAX_ATTEMPTS,
            "current_season_reserve": CURRENT_FLOOR}


def archived_approval(pin):
    if not isinstance(pin, str) or not HEX.fullmatch(pin):
        raise Rejected("Invalid historical approval archive name.")
    return read_control(CONTROL / "approvals" / f"{pin}.json")


def approval_head():
    try:
        value = read_control(CONTROL / "last-approval.json")
    except FileNotFoundError:
        return None
    pin = value.get("approval_pin") if isinstance(value, dict) else None
    if not isinstance(pin, str) or not HEX.fullmatch(pin) or value != {"approval_pin": pin}:
        raise Rejected("Historical approval head is invalid.")
    return pin


def installed_plan():
    plan = read_control(CONTROL / "plan.json", maximum_bytes=CONTROL_BYTES)
    scope = read_control(CONTROL / "inventory.json", maximum_bytes=CONTROL_BYTES)
    contract_path = CONTROL / "contract.json"
    read_control(contract_path, maximum_bytes=CONTROL_BYTES)
    pin = confirmed_plan(plan, scope, contract_path.read_bytes())
    code = code_sha256(ROOT)
    lock = (DATA / "ledger" / "pilot.lock").stat(follow_symlinks=False)
    if not stat.S_ISREG(lock.st_mode) or read_control(CONTROL / "execution.json") != {
            "plan_sha256": pin, "code_sha256": code, "lock_device": lock.st_dev, "lock_inode": lock.st_ino}:
        raise Rejected("Historical software, plan or original account lock differs from its owner pin.")
    return plan, scope, pin, code, (lock.st_dev, lock.st_ino)


def installed_schedule(approval):
    if "schedule_sha256" not in approval:
        return None
    schedule = read_control(CONTROL / "schedule.json")
    if digest(schedule) != approval["schedule_sha256"] or schedule["plan_sha256"] != approval["plan_sha256"]:
        raise Rejected("The nonfinal schedule differs from the reviewed supplement.")
    return schedule


def review_incident():
    """Read-only, no credentials. Never change the latch or grant retry authority."""
    if os.path.lexists(CONTROL / "approval.json"):
        raise Rejected("Close the historical authorization before review.")
    plan, scope, pin, code, lock_identity = installed_plan()
    head = approval_head()
    old = archived_approval(head)
    archive = CONTROL / "approvals"
    if (code == ORIGINAL_CODE or digest([old, ORIGINAL_CODE]) != head or "previous_approval" in old
            or not (archive / f"{head}.json").samefile(archive / f"{head}.started")):
        raise Rejected("Expected the original activated historical approval and reviewed correction.")
    with locked_read(DATA / "ledger", lock_identity) as source:
        ledger = Ledger(source, historical_batch=pin)
        ledger.verify_legacy_fence()
        if (not ledger.transition_ready(expected_incident="historical-validation")
                or source.execute("SELECT fenced FROM prospective_control WHERE id=1").fetchone() != (1,)
                or source.execute("PRAGMA integrity_check").fetchall() != [("ok",)]):
            raise Rejected("Unexpected account state during incident review.")
        batch = Batch(ledger, HistoricalStore(DATA / "historical-2017-2025", create=False),
                      plan, scope, None, None, None, execution_code_sha256=code)
        batch.authorizations = approval_chain(old, plan, ORIGINAL_CODE, archived_approval)
        if batch.issued() != 5:
            raise Rejected("Expected exactly five prior starts.")
        return {"status": "incident-open", "attempts": 5, "captures": 3, "previous_approval": head,
                "prefix_sha256": batch.original_prefix(head), "code_sha256": code,
                "schedule_sha256": digest(read_control(CONTROL / "schedule.json"))}


def proposed_approval(args):
    plan, _, pin, code, _ = installed_plan()
    reading = host_clock()
    if not reading.trusted:
        raise Rejected("Historical acquisition requires trusted UTC.")
    now = reading.now
    from scripts.s05r_preflight import next_reset
    stop = min(now + timedelta(hours=args.hours), next_reset(now) - timedelta(minutes=5))
    approval = {"plan_sha256": pin, "enabled": True, "not_before": stamp(now), "expires": stamp(stop),
                "additional_cost_usd": 0, "max_attempts": MAX_ATTEMPTS, "workspace_bytes": WORKSPACE_BYTES,
                "current_season_reserve": CURRENT_FLOOR, "budget": {
                    "nonledger_attempts": args.nonledger_attempts, "outside_project": args.outside_project,
                    "outside_metered": args.outside_metered}}
    previous = approval_head()
    if args.renew != (previous is not None):
        raise Rejected("Use explicit renewal only after a prior historical authorization.")
    if previous is not None:
        approval["previous_approval"] = previous
        old = archived_approval(previous)
        if "schedule_sha256" in old:
            approval.update({key: old[key] for key in RECOVERY_PINS})
    if args.recovery_prefix:
        if not previous or "schedule_sha256" in approval:
            raise Rejected("Recovery applies only to the original historical approval.")
        approval.update(prefix_sha256=args.recovery_prefix, schedule_sha256=args.recovery_schedule)
    elif args.recovery_schedule:
        raise Rejected("A schedule requires explicit incident recovery.")
    approval_chain(approval, plan, code, archived_approval)
    installed_schedule(approval)
    # The caller installs the returned private document only at the owner execution gate.
    return approval


def run():
    import pwd
    role = pwd.getpwnam("bballbayes-dispatch")
    if os.getuid() != role.pw_uid or os.geteuid() != role.pw_uid:
        raise Rejected("Historical transport requires the provisioned dispatcher identity.")
    plan, scope, pin, code, lock_identity = installed_plan()
    approval_path = CONTROL / "approval.json"
    credential_dir = Path(os.environ.get("CREDENTIALS_DIRECTORY", ""))
    if not credential_dir.is_absolute() or not credential_dir.is_dir():
        raise Rejected("A provisioned systemd credential directory is required.")
    ledger_path = DATA / "ledger"
    workspace = DATA / "historical-2017-2025"

    def approval():
        return read_control(approval_path)

    reading = host_clock()
    if not reading.trusted:
        raise Rejected("Historical acquisition requires trusted UTC.")
    active = approval()
    approval_budget(active, plan, reading.now)
    active_pin = digest([active, code])
    if approval_head() != active_pin or archived_approval(active_pin) != active:
        raise Rejected("The active historical approval must already be archived.")
    chain = approval_chain(active, plan, code, archived_approval)
    schedule = installed_schedule(active)

    def fixed_approval():
        if approval() != active:
            raise Rejected("Historical approval changed after verification.")
        return active

    def load_key():
        batch.check()
        return credential(credential_dir)

    transport = HttpsTransport(load_key, extra_routes=EXTRA_ROUTES)
    close_inherited()
    with ExitStack() as stack:
        try:
            account = stack.enter_context(account_session(ledger_path, allow_migration=False))
        except BlockingIOError:
            return {"status": "account-lock-busy"}
        lock = (ledger_path / "pilot.lock").stat(follow_symlinks=False)
        if (lock.st_dev, lock.st_ino) != lock_identity:
            raise Rejected("Original account lock changed before dispatch.")
        kernel_filesystem((credential_dir, Path("/usr/lib")), (ledger_path, workspace),
                          (approval_path, *(Path(path).resolve() for path in HOST_FILES if Path(path).is_file())))
        batch = Batch(Ledger(account.db, historical_batch=pin), HistoricalStore(workspace),
                      plan, scope, fixed_approval, host_clock, transport, execution_code_sha256=code, archive=chain.get,
                      schedule=schedule)
        return batch.run(time.sleep)


def read_only_db(path):
    require_private(path, stat.S_IFREG)
    if any(os.path.lexists(str(path) + suffix) for suffix in ("-wal", "-shm", "-journal")):
        raise Rejected("Reconcile journal files before offline inspection.")
    return sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)


@contextmanager
def locked_read(ledger, lock_identity=None):
    lock = ledger / "pilot.lock"
    require_private(lock, stat.S_IFREG)
    with os.fdopen(os.open(lock, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        info = os.fstat(stream.fileno())
        if lock_identity is not None and (info.st_dev, info.st_ino) != lock_identity:
            raise Rejected("Original account lock changed before inspection.")
        with closing(read_only_db(ledger / "requests.sqlite3")) as source:
            yield source


def installed_audit(pin):
    if os.path.lexists(CONTROL / "approval.json"):
        raise Rejected("Close the historical authorization before final audit.")
    plan, scope, batch_pin, code, lock_identity = installed_plan()
    approval = archived_approval(pin)
    if (digest([approval, code]) != pin
            or not (CONTROL / "approvals" / f"{pin}.json").samefile(CONTROL / "approvals" / f"{pin}.started")):
        raise Rejected("Archived historical authorization or activation evidence did not verify.")
    with locked_read(DATA / "ledger", lock_identity) as source:
        batch = Batch(Ledger(source, historical_batch=batch_pin),
                      HistoricalStore(DATA / "historical-2017-2025", create=False),
                      plan, scope, None, None, None, execution_code_sha256=code,
                      schedule=installed_schedule(approval))
        return batch.audit(approval, archived_approval)


def open_pin():
    if os.getuid() != 0 or os.path.lexists(CONTROL / "approval.json"):
        raise Rejected("Opening an authorization requires the privileged service entry point.")
    plan, _, _, code, _ = installed_plan()
    pin = approval_head()
    approval = archived_approval(pin)
    if digest([approval, code]) != pin:
        raise Rejected("The archived activation does not match its pin.")
    reading = host_clock()
    if not reading.trusted:
        raise Rejected("Historical acquisition requires trusted UTC.")
    approval_budget(approval, plan, reading.now)
    approval_chain(approval, plan, code, archived_approval)
    return pin


def activation_pin(path):
    plan, _, _, code, _ = installed_plan()
    approval = decode_json(path.read_bytes())
    reading = host_clock()
    if not reading.trusted:
        raise Rejected("Historical acquisition requires trusted UTC.")
    approval_budget(approval, plan, reading.now)
    if approval.get("previous_approval") != approval_head():
        raise Rejected("Historical approval must succeed the last owner activation.")
    approval_chain(approval, plan, code, archived_approval)
    installed_schedule(approval)
    return digest([approval, code])


def inspect(args):
    from scripts.prospective.filesystem import private_root

    ledger = private_root(args.ledger, create=False)
    with closing(sqlite3.connect(":memory:")) as snapshot:
        with locked_read(ledger) as source:
            if args.action == "warehouse-current":
                if args.raw.name != "2027":
                    raise Rejected("Current-season warehouse requires the explicit 2027 root.")
                root = private_root(args.raw, create=False)
                with closing(read_only_db(root / "observations.sqlite3")) as index:
                    return publish_current(root, index, Ledger(source), args.destination)
            source.backup(snapshot)
        scope, plan = (decode_json(path.read_bytes()) for path in (args.inventory, args.plan))
        pin = confirmed_plan(plan, scope, args.contract.read_bytes())
        schedule = decode_json(args.schedule.read_bytes()) if args.schedule else None
        batch = Batch(Ledger(snapshot, historical_batch=pin), HistoricalStore(args.raw, create=False),
                      plan, scope, None, None, None, schedule=schedule)
        if args.action == "warehouse":
            return publish(batch, args.destination)
        return batch.progress()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    draft = sub.add_parser("prepare")
    for key in ("inventory", "contract", "workspace"):
        draft.add_argument(f"--{key}", type=Path, required=True)
    sub.add_parser("run")
    sub.add_parser("fingerprint")
    candidate = sub.add_parser("candidate")
    for key in ("nonledger-attempts", "outside-project", "outside-metered"):
        candidate.add_argument(f"--{key}", required=True, type=int)
    candidate.add_argument("--hours", type=int, choices=range(1, 7), default=6)
    candidate.add_argument("--renew", action="store_true")
    candidate.add_argument("--recovery-prefix")
    candidate.add_argument("--recovery-schedule")
    sub.add_parser("review-493")
    sub.add_parser("open-pin")
    sub.add_parser("activation-pin").add_argument("candidate", type=Path)
    sub.add_parser("audit").add_argument("approval_pin")
    for action in ("status", "warehouse"):
        task = sub.add_parser(action)
        task.add_argument("--schedule", type=Path)
        for key in ("inventory", "contract", "plan", "ledger", "raw"):
            task.add_argument(f"--{key}", type=Path, required=True)
        if action == "warehouse":
            task.add_argument("--destination", type=Path, required=True)
    current = sub.add_parser("warehouse-current")
    for key in ("ledger", "raw", "destination"):
        current.add_argument(f"--{key}", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.action == "prepare":
            result = prepare(args.inventory, args.contract, args.workspace)
        elif args.action == "run":
            result = run()
        elif args.action == "review-493":
            result = review_incident()
        elif args.action == "candidate":
            result = proposed_approval(args)
        elif args.action == "open-pin":
            print(open_pin())
            return
        elif args.action == "activation-pin":
            print(activation_pin(args.candidate))
            return
        elif args.action == "audit":
            result = installed_audit(args.approval_pin)
        elif args.action == "fingerprint":
            print(code_sha256(ROOT))
            return
        else:
            result = inspect(args)
        print(canonical_json(result))
        if args.action == "run":
            if result["status"] in {"tranche-paused", "account-lock-busy"}:
                raise SystemExit(75)
            if result["status"] != "complete":
                raise SystemExit(1)
    except (CacheError, OSError, ValueError, KeyError, TypeError, sqlite3.Error) as error:
        parser.exit(1, (str(error) if isinstance(error, Rejected) else "Historical acquisition stopped.") + "\n")


if __name__ == "__main__":
    main()
