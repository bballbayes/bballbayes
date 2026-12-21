"""Offline planning by default. Only the installed dispatcher may run historical traffic."""

import argparse
from collections import Counter
from contextlib import closing, ExitStack
from hashlib import sha256
from itertools import chain
import os
from pathlib import Path
import pwd
import sqlite3
import stat
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.cbbd_cache import canonical_json
from scripts.monthly import CONTRACT, MAX_STARTS, Downloader, budget_for, policy
from scripts.monthly_scope import DIRECTORY, load_seed, remaining_queries, schedules
from scripts.prospective.clock import host_clock
from scripts.prospective.configuration import read_control
from scripts.prospective.contracts import Game, Rejected, decode_json, digest, stamp
from scripts.prospective.filesystem import immutable_write, private_root, sync_directory
from scripts.prospective.historical_engine import HistoricalStore
from scripts.prospective.historical_plan import CURRENT_FLOOR
from scripts.prospective.historical_schedule import reference_rows
from scripts.prospective.isolation import close_inherited, kernel_filesystem
from scripts.prospective.ledger import account_session
from scripts.prospective.transport import HttpsTransport, credential
from tools.historical_acquisition import CONTROL, CONTROL_BYTES, DATA, HOST_FILES, locked_read, read_only_db

CONFIG = CONTROL.parent / "monthly"
ACTIVE = CONFIG / "active.json"
LEDGER = DATA / "ledger"
RAW = DATA / "monthly-2017-2025"
ROLE = "bballbayes-dispatch"


def fingerprint():
    files = [*ROOT.glob("scripts/**/*.py"), ROOT / "tools/historical_acquisition.py", Path(__file__).resolve()]
    return digest({str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in files})


def prepare(destination=None):
    home = Path.home() / ".local/share/bballbayes"
    evidence = home / "experiments/s05r02-historical"
    source = (evidence / "historical-plan.json").read_bytes()
    audit = decode_json((evidence / "historical-audit-verified-v2.json").read_bytes())
    if (sha256(source).hexdigest() != audit["plan_sha256"]
            or sha256((home / "contracts/cbbd-openapi.json").read_bytes()).hexdigest() != CONTRACT):
        raise Rejected("Historical source pins differ.")
    unique = {}
    with closing(read_only_db(home / "cbbd/responses.sqlite3")) as db:
        for row in reference_rows(db, decode_json(source), "/games"):
            game = Game.from_row(row)
            item = [row["season"], game.game_id, stamp(game.tip), game.home, game.away, game.status]
            if unique.setdefault(game.game_id, item) != item:
                raise Rejected("Conflicting historical schedule evidence.")
    rows = [unique[key] for key in sorted(unique)]
    games = load_seed(rows)
    counts = Counter(q.route for q in chain(schedules(), remaining_queries(games)))
    if len(games) != 54369 or counts["/plays/game"] != 52756 or sum(counts.values()) != 81927:
        raise Rejected("Unexpected historical schedule population.")
    if destination:
        immutable_write(private_root(destination) / "seed.json", canonical_json(rows).encode())
    return {"status": "offline", "scheduled": sum(counts.values()), "routes": counts,
            "seed_sha256": digest(rows), "code_sha256": fingerprint()}


def installed():
    document = read_control(CONFIG / "installation.json")
    rows = read_control(CONFIG / "seed.json", maximum_bytes=CONTROL_BYTES)
    lock = (LEDGER / "pilot.lock").lstat()
    if (not stat.S_ISREG(lock.st_mode) or document != {
            "code_sha256": fingerprint(), "seed_sha256": digest(rows),
            "lock_device": lock.st_dev, "lock_inode": lock.st_ino}):
        raise Rejected("Installed release, schedule or account lock differs.")
    return document, load_seed(rows), (lock.st_dev, lock.st_ino)


def authorize(args):
    if os.geteuid() != 0:
        raise Rejected("Owner authorization requires root.")
    installation, _, _ = installed()
    clock = host_clock()
    if not clock.trusted:
        raise Rejected("Untrusted UTC.")
    approval = policy(clock.now, args.nonledger, args.outside_project, args.outside_metered,
                      starts=args.starts, storage_gib=args.storage_gib, reserve=args.reserve,
                      sweep=args.sweep, seed_sha256=installation["seed_sha256"])
    archive = CONFIG / (approval["month"] + ".json")
    with tempfile.NamedTemporaryFile(dir=CONFIG) as file:
        file.write(canonical_json(approval).encode())
        file.flush()
        os.fchown(file.fileno(), 0, pwd.getpwnam(ROLE).pw_gid)
        os.fchmod(file.fileno(), 0o440)
        os.fsync(file.fileno())
        try:
            os.link(file.name, archive)
        except FileExistsError:
            if read_control(archive) != approval:
                raise Rejected("Different monthly allocation already archived.")
        link = Path(file.name + ".active")
        os.link(archive, link, follow_symlinks=False)
        os.replace(link, ACTIVE)
        sync_directory(CONFIG)
    return {"status": "authorized", "month": approval["month"], "limit": approval["starts"],
            "policy_sha256": digest(approval)}


def emit(report):
    # Keep the frequent journal entry short. Emit detailed checkpoint counts by season.
    if "groups" in report:
        if report["status"] != "running":
            for year in sorted({k.split(":")[0] for k in report["groups"]}):
                emit({"group": year, "routes": {k: v for k, v in report["groups"].items()
                                                if k.split(":")[0] == year}})
        report = {k: v for k, v in report.items() if k != "groups"}
    print(canonical_json(report), flush=True)


def execute(action):
    role = pwd.getpwnam(ROLE)
    if os.getuid() != role.pw_uid or os.geteuid() != role.pw_uid:
        raise Rejected("Expected the provisioned dispatcher.")
    installation, games, identity = installed()
    code = installation["code_sha256"]
    if action == "audit":
        from scripts.monthly_validation import audit
        from scripts.prospective.isolation import seal_role
        destination = DATA / "monthly-findings"
        seal_role((RAW, LEDGER, Path("/usr/lib")), (destination,))
        with locked_read(LEDGER, identity) as db:
            return audit(db, HistoricalStore(RAW, create=False), games, destination, code)
    approval = read_control(ACTIVE)
    budget_for(approval, host_clock().now)
    if (read_control(CONFIG / (approval["month"] + ".json")) != approval
            or approval["seed_sha256"] != installation["seed_sha256"]):
        raise Rejected("Unarchived scope or mismatched schedule.")
    directory = Path(os.environ.get("CREDENTIALS_DIRECTORY", ""))
    if not directory.is_absolute() or not directory.is_dir():
        raise Rejected("Missing systemd credentials directory.")

    def key():
        job.check()
        return credential(directory)

    transport = HttpsTransport(key, extra_routes=(DIRECTORY, "/teams"))
    close_inherited()
    with ExitStack() as stack:
        try:
            account = stack.enter_context(account_session(LEDGER, allow_migration=False))
        except BlockingIOError:
            return {"status": "lock-busy"}
        lock = (LEDGER / "pilot.lock").lstat()
        if identity != (lock.st_dev, lock.st_ino):
            raise Rejected("Original account lock changed.")
        kernel_filesystem((directory, Path("/usr/lib")), (LEDGER, RAW),
                          (ACTIVE, *(Path(p).resolve() for p in HOST_FILES if Path(p).is_file())))
        job = Downloader(account.db, RAW, approval, host_clock, transport, games=games, code=code,
                         active=lambda: read_control(ACTIVE) == approval, progress=emit)
        return job.run(None, time.sleep)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action")
    actions.add_parser("prepare").add_argument("--destination", type=Path)
    actions.add_parser("run")
    actions.add_parser("audit")
    activate = actions.add_parser("authorize")
    for name in ("nonledger", "outside_project", "outside_metered"):
        activate.add_argument(name, type=int)
    activate.add_argument("--starts", type=int, default=MAX_STARTS)
    activate.add_argument("--storage-gib", type=int, default=80)
    activate.add_argument("--reserve", type=int, default=CURRENT_FLOOR)
    activate.add_argument("--sweep", type=int, default=1)
    args = parser.parse_args()
    if args.action in (None, "prepare"):
        report = prepare(getattr(args, "destination", None))
    elif args.action == "authorize":
        report = authorize(args)
    else:
        report = execute(args.action)
    emit(report)
    if report["status"] in ("checkpoint", "lock-busy"):
        return 75
    return 0 if report["status"] in ("complete", "authorized", "offline", "audited") else 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Rejected as error:
        reasons = {
            "Reservation exceeds an attempt ceiling.": "project-or-monthly-limit",
            "Reservation exceeds the verified shared balance.": "shared-capacity",
            "Untrusted clock or inactive authorization.": "clock-or-authorization",
            "Monthly authority expired or scope differs.": "month-or-scope",
            "Account dispatch has a latched incident.": "incident",
            "Dispatch is inside the UTC reset guard.": "month-reset",
            "Different monthly allocation already archived.": "monthly-policy-conflict",
        }
        emit({"status": "stopped", "reason": reasons.get(str(error), "control-or-evidence")})
        sys.exit(2)
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError, RuntimeError) as error:
        emit({"status": "stopped", "reason": type(error).__name__})
        sys.exit(2)
