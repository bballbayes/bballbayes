"""Prepare, inspect or execute one explicitly approved historical batch."""

import argparse
from hashlib import sha256
import os
import sqlite3
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.cbbd_cache import CacheError, canonical_json
from scripts.prospective.clock import host_clock
from scripts.prospective.configuration import code_sha256, read_control
from scripts.prospective.contracts import Rejected, decode_json, digest
from scripts.prospective.historical_engine import Batch, HistoricalStore
from scripts.prospective.historical_plan import (
    CURRENT_FLOOR, EXTRA_ROUTES, MAX_ATTEMPTS, WORKSPACE_BYTES, inventory,
)
from scripts.prospective.historical_warehouse import publish, publish_current
from scripts.prospective.isolation import close_inherited, kernel_filesystem
from scripts.prospective.ledger import Ledger, account_session
from scripts.prospective.transport import HttpsTransport, credential

DATA = Path("/var/lib/bballbayes-prospective")
CONTROL = Path("/etc/bballbayes-prospective/historical")
CONTROL_BYTES = 16 * 1024**2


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


def run():
    import pwd
    role = pwd.getpwnam("bballbayes-dispatch")
    if os.getuid() != role.pw_uid or os.geteuid() != role.pw_uid:
        raise Rejected("Historical transport requires the provisioned dispatcher identity.")
    plan_path = CONTROL / "plan.json"
    source_path = CONTROL / "inventory.json"
    approval_path = CONTROL / "approval.json"
    pin_path = CONTROL / "execution.json"
    contract_path = CONTROL / "contract.json"
    plan = read_control(plan_path, maximum_bytes=CONTROL_BYTES)
    scope = read_control(source_path, maximum_bytes=CONTROL_BYTES)
    # Validate file provenance before reading its exact bytes for the contract pin.
    read_control(contract_path, maximum_bytes=CONTROL_BYTES)
    pin = confirmed_plan(plan, scope, contract_path.read_bytes())
    code = code_sha256(ROOT)
    if read_control(pin_path) != {"plan_sha256": pin, "code_sha256": code}:
        raise Rejected("Historical execution software and plan require an exact owner pin.")
    credential_dir = Path(os.environ.get("CREDENTIALS_DIRECTORY", ""))
    if not credential_dir.is_absolute() or not credential_dir.is_dir():
        raise Rejected("A provisioned systemd credential directory is required.")
    ledger_path = DATA / "ledger"
    workspace = DATA / "historical-2017-2025"

    def approval():
        return read_control(approval_path)

    from scripts.prospective.historical_engine import approval_budget
    reading = host_clock()
    if not reading.trusted:
        raise Rejected("Historical acquisition requires trusted UTC.")
    approval_budget(approval(), plan, reading.now)
    def load_key():
        batch.check()
        return credential(credential_dir)

    transport = HttpsTransport(load_key, extra_routes=EXTRA_ROUTES)
    close_inherited()
    from contextlib import ExitStack
    with ExitStack() as stack:
        try:
            account = stack.enter_context(account_session(ledger_path, allow_migration=False))
        except BlockingIOError:
            return {"status": "account-lock-busy"}
        kernel_filesystem((credential_dir, Path("/usr/lib")), (ledger_path, workspace),
                          (approval_path, *(Path(path).resolve() for path in
                            ("/etc/hosts", "/etc/resolv.conf", "/etc/nsswitch.conf") if Path(path).is_file())))
        batch = Batch(Ledger(account.db, historical_batch=pin), HistoricalStore(workspace),
                      plan, scope, approval, host_clock, transport, execution_code_sha256=code)
        return batch.run(time.sleep)


def read_only_db(path):
    import stat
    from scripts.cbbd_cache import require_private

    require_private(path, stat.S_IFREG)
    if any(os.path.lexists(str(path) + suffix) for suffix in ("-wal", "-shm", "-journal")):
        raise Rejected("Reconcile journal files before offline inspection.")
    return sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)


def inspect(args):
    from contextlib import closing
    import fcntl
    import stat
    from scripts.cbbd_cache import require_private
    from scripts.prospective.filesystem import private_root

    ledger = private_root(args.ledger, create=False)
    path = ledger / "requests.sqlite3"
    lock = ledger / "pilot.lock"
    require_private(lock, stat.S_IFREG)
    with closing(sqlite3.connect(":memory:")) as snapshot:
        with os.fdopen(os.open(lock, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with closing(read_only_db(path)) as source:
                if args.action == "warehouse-current":
                    if args.raw.name != "2027":
                        raise Rejected("Current-season warehouse requires the explicit 2027 root.")
                    root = private_root(args.raw, create=False)
                    with closing(read_only_db(root / "observations.sqlite3")) as index:
                        return publish_current(root, index, Ledger(source), args.destination)
                source.backup(snapshot)
        scope, plan = (decode_json(path.read_bytes()) for path in (args.inventory, args.plan))
        pin = confirmed_plan(plan, scope, args.contract.read_bytes())
        batch = Batch(Ledger(snapshot, historical_batch=pin), HistoricalStore(args.raw, create=False),
                      plan, scope, None, None, None)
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
    for action in ("status", "warehouse"):
        task = sub.add_parser(action)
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
