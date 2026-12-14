"""Read-only, redacted checks for the failed Gate 1 candidate preparation."""

from contextlib import ExitStack
from datetime import timedelta
import errno
import fcntl
from hashlib import sha256
import importlib
import json
import os
from pathlib import Path
import pwd
import sqlite3
import stat
import sys
from uuid import uuid4

APP, BACKUP, SUCCESSOR = map(Path, sys.argv[1:4])
LOCK_ID = sys.argv[4]
FIRST = int(sys.argv[5])
ATTEMPTS = tuple(range(FIRST, FIRST + 8))
ETC = Path("/etc/bballbayes-prospective")
DATA = Path("/var/lib/bballbayes-prospective")
REPLAY_COMMITS = (
    "d654081d7e580742dadaac2f39f7476d023820ae",
    "3578d3d83e021884f5d5312e7e60f5f70cd329bd",
)
REVIEWED_CODE = "7d55621178d2777d5276a5732ad67b85db94f1c5a927529921beb18ff9ed3b7e"
FAILED = object()
failures = 0

sys.path.insert(0, str(APP))
from scripts.cbbd_cache import canonical_json
from scripts.prospective.clock import host_clock
from scripts.prospective.configuration import Configuration, code_sha256, read_control
from scripts.prospective.contracts import PARTITION, Rejected, decode_json, parse_stamp, stamp
from scripts.prospective.filesystem import private_bytes
from scripts.prospective.isolation import close_inherited, kernel_filesystem, seal_socket_creation
from scripts.prospective.ledger import Ledger, PACKAGE
from scripts.prospective.recovery import INCIDENT, RecoveryPlan, check_reused, original_slots, require_source
from scripts.prospective.store import CaptureStore


def classify(error):
    if isinstance(error, sqlite3.Error):
        code = getattr(error, "sqlite_errorcode", None)
        return f"sqlite-code-{code}" if type(code) is int else "sqlite"
    if isinstance(error, OSError):
        return errno.errorcode.get(error.errno, "os-error")
    if isinstance(error, ImportError):
        return "import-error"
    if isinstance(error, KeyError):
        return "missing-field"
    if isinstance(error, Rejected):
        return "validation-rejected"
    if isinstance(error, (TypeError, ValueError, AttributeError)):
        return "invalid-type-or-value"
    return "unexpected-error"


def check(label, action, *dependencies):
    global failures
    if any(value is FAILED for value in dependencies):
        print(f"SKIP {label}", flush=True)
        return FAILED
    try:
        result = action()
        if result is False:
            raise Rejected("check failed")
    except Exception as error:
        failures += 1
        print(f"FAIL {label} [{classify(error)}]", flush=True)
        return FAILED
    print(f"PASS {label}", flush=True)
    return result


def closed_approval(old):
    candidates = {}
    for directory in (ETC, BACKUP):
        for path in sorted(directory.glob("approval.closed*.json")):
            approval = read_control(path)
            if approval.get("mode") == "canary" and approval.get("configuration_sha256") == old.pin:
                candidates[json.dumps(approval, sort_keys=True)] = approval
    if len(candidates) != 1:
        return False
    return next(iter(candidates.values()))


def open_db(stack, name, path):
    location = check(f"{name} canonical regular file", lambda: path.is_file() and path.resolve() == path)
    sidecars = check(f"{name} has no journal sidecars", lambda: not any(
        os.path.lexists(str(path) + suffix) for suffix in ("-wal", "-shm", "-journal")))
    if location is FAILED or sidecars is FAILED:
        return check(f"{name} immutable open", lambda: None, FAILED)
    db = check(f"{name} immutable open", lambda: stack.enter_context(
        sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)))
    integrity = check(f"{name} integrity", lambda: db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], db)
    foreign_keys = check(f"{name} foreign keys",
                         lambda: db.execute("PRAGMA foreign_key_check").fetchone() is None, db)
    return db if integrity is not FAILED and foreign_keys is not FAILED else FAILED


def attempt_record(ledger, number):
    row = ledger.db.execute(
        "SELECT r.quota_month,r.work_package,r.endpoint,r.params_json,r.metered,r.started_at_utc,"
        "r.result_json,a.slot,a.ordinal,a.target,p.manifest FROM requests r "
        "JOIN prospective_attempts a ON a.request_id=r.id "
        "JOIN prospective_reservations p ON p.id=a.reservation_id WHERE r.id=?", (number,)
    ).fetchone()
    return row if row is not None else False


def receipt_text(store, number, quarantined):
    table = "quarantine" if quarantined else "captures"
    row = store.db.execute(f"SELECT receipt FROM {table} WHERE attempt=?", (number,)).fetchone()
    return row[0] if row is not None and isinstance(row[0], str) else False


def candidate_document(old, config, approval, receipts, started):
    proposed = started + timedelta(minutes=10)
    return {
        "configuration_sha256": config.pin, "predecessor": old.manifest.sha256,
        "original_configuration_sha256": old.pin, "original_authorization": approval["authorization"],
        "original_begin": approval["not_before"], "original_expires": approval["expires"],
        "attempts": list(ATTEMPTS), "receipt_sha256": [sha256(value.encode()).hexdigest() for value in receipts],
        "validated_at": stamp(started), "authorization": f"recovery-{uuid4().hex}",
        "not_before": stamp(proposed), "expires": stamp(proposed + timedelta(minutes=45)),
    }


def retained_body(store, bound, receipt, number, quarantined):
    if quarantined:
        row = store.db.execute("SELECT body FROM quarantine WHERE attempt=?", (number,)).fetchone()
        return row[0] if row is not None else False
    return private_bytes(store.object_path(bound.namespace, receipt["payload_sha256"]))


def check_retained(label, store, config, plan, number, leg, slot, bound, result, schemas):
    quarantined = leg == 6
    raw_receipt = check(f"{label} exact stored receipt", lambda: receipt_text(store, number, quarantined))
    receipt = check(f"{label} receipt JSON and pinned manifest",
                    lambda: (record if isinstance(record := decode_json(raw_receipt), dict)
                             and store.receipt_manifest(record) else False), raw_receipt)
    check(f"{label} original disposition and receipt lineage", lambda: (
        result.get("outcome") == ("quarantined" if quarantined else "captured")
        and result.get("payload_sha256") == receipt["payload_sha256"]
        and result.get("received") == receipt["received"]
        and (not quarantined or (
            result.get("incident") == INCIDENT and receipt.get("available_by") is None))
    ), result, receipt)
    body = check(f"{label} retained response readable", lambda: retained_body(
        store, bound, receipt, number, quarantined), bound, receipt)
    body_hash = check(f"{label} retained response hash and byte count", lambda: (
        len(body) == receipt["bytes"] and sha256(body).hexdigest() == receipt["payload_sha256"]), body, receipt)

    def validate_body():
        successor_bound = slot.request.bind(config.manifest, store.game)
        rows, saturated = successor_bound.validate(body, store.game)
        return not saturated and (quarantined or receipt["rows"] == len(rows))

    check(f"{label} corrected response contract", validate_body, body_hash, schemas)
    check(f"{label} reviewed receipt validation", lambda: check_reused(
        store, config, plan, number, leg, slot, bound, result), result, bound, schemas)


def check_original_attempts(ledger, store, config, old, approval, plan, schemas):
    slots = original_slots(config, plan)
    for index, (number, leg) in enumerate(zip(ATTEMPTS, (0, 1, 2, 3, 4, 5, 5, 6)), start=1):
        label = f"original attempt {index}"
        meta = check(f"{label} ledger and reservation join", lambda: attempt_record(ledger, number))
        slot = slots[leg]
        bound = check(f"{label} route binding", lambda: slot.request.bind(old.manifest, store.game))
        check(f"{label} scope, target, slot and ordinal", lambda: (
            meta[:5] == (plan.begin.strftime("%Y-%m"), PACKAGE, slot.request.route,
                         canonical_json(bound.params), int(leg != 0))
            and meta[7:] == (slot.id, 2 if index == 7 else 1, bound.target, old.manifest.sha256)), meta, bound)
        check(f"{label} original send timestamp", lambda: (
            parse_stamp(approval["not_before"]) <= parse_stamp(meta[5]) < parse_stamp(approval["expires"])), meta)
        result = check(f"{label} disposition JSON", lambda: decode_json(meta[6]), meta)
        if index == 1:
            balance = check(f"{label} recorded account observation", lambda: ledger.db.execute(
                "SELECT observed,remaining FROM prospective_balances WHERE request_id=?", (number,)
            ).fetchone() or False)
            check(f"{label} account reconciliation evidence", lambda: (
                result.get("outcome") == "verified"
                and balance == (result.get("received"), result.get("account", {}).get("remaining_calls"))
                and plan.original_begin <= parse_stamp(balance[0]) < plan.original_expires), balance, result)
        elif index == 6:
            check(f"{label} temporary player-box disposition", lambda: (
                result.get("outcome") in {"temporary-http", "temporary-transport"}), result)
        else:
            check_retained(label, store, config, plan, number, leg, slot, bound, result, schemas)


def matching_replay_timestamps(records, receipt_text, plan, finished):
    receipt = decode_json(receipt_text)
    expected = (ATTEMPTS[-1], receipt["payload_sha256"], sha256(receipt_text.encode()).hexdigest(),
                receipt["contract_sha256"], "passed")
    timestamps = set()
    for record in records:
        if not isinstance(record, dict) or (record.get("attempt"), record.get("payload_sha256"),
                record.get("receipt_sha256"), record.get("contract_sha256"), record.get("result")) != expected:
            continue
        if record.get("validator_commit") not in REPLAY_COMMITS:
            continue
        try:
            when = parse_stamp(record.get("validated_at"))
        except ValueError:
            continue
        if plan.original_expires <= when <= finished.now:
            timestamps.add(when)
    print("INFO archived replay timestamp eligible" if len(timestamps) == 1
          else "INFO archived replay timestamp unavailable; fresh replay path applies", flush=True)


def trusted_clock():
    reading = host_clock()
    return reading if reading.trusted else False


def diagnose_evidence(old, config, approval, replay_records):
    clock = check("trusted UTC start clock", trusted_clock)
    with ExitStack() as stack:
        ledger_db = open_db(stack, "ledger", config.ledger / "requests.sqlite3")
        state_db = open_db(stack, "observation index", config.state / "observations.sqlite3")
        ledger = Ledger(ledger_db) if ledger_db is not FAILED else FAILED
        store = CaptureStore(config.state, state_db, config.manifest) if state_db is not FAILED else FAILED
        check("legacy dispatcher fence", lambda: ledger_db.execute(
            "SELECT fenced FROM prospective_control WHERE id=1").fetchall() == [(1,)], ledger_db)
        check("expected incident latch", lambda: ledger.incident() == INCIDENT, ledger)
        check("no unresolved prospective attempts", lambda: not ledger.unresolved(), ledger)
        check("no unspent reservations", lambda: ledger_db.execute(
            "SELECT 1 FROM prospective_reservations WHERE remaining>0 LIMIT 1").fetchone() is None, ledger_db)
        check("no unresolved shared ledger requests", lambda: ledger_db.execute(
            "SELECT 1 FROM requests WHERE result_json IS NULL LIMIT 1").fetchone() is None, ledger_db)
        check("original manifest binding", lambda: state_db.execute(
            "SELECT manifest FROM partition_binding WHERE partition=?", (PARTITION,)
        ).fetchall() == [(old.manifest.sha256,)], state_db)
        check("original manifest digest", lambda: store.known_manifest(old.manifest.sha256), store)
        check("capture staging area empty", lambda: not any((config.state / "stage").iterdir()), store)
        check("five captures and full store-to-ledger integrity", lambda: store.verify(ledger) == 5, store, ledger)
        receipts = []
        numbers = (*ATTEMPTS[1:5], ATTEMPTS[-2], ATTEMPTS[-1])
        for index, number in enumerate(numbers, start=1):
            receipts.append(check(f"stored receipt {index} present and text",
                                  lambda: receipt_text(store, number, index == 6), store))
        check("quarantine bytes and null availability", lambda: store.quarantined(ATTEMPTS[-1]) or False, store)
        check("both approved final game identities", lambda: all(
            game is not None and (game.game_id, game.home, game.away) == expected
            for expected in config.canary_games
            for game in (store.game(expected[0], schedule_attempt=ATTEMPTS[1]),)
        ) and len(config.canary_games) == 2, store)
        draft = check("original approval fields and candidate pins", lambda: candidate_document(
            old, config, approval, receipts, clock.now), approval, clock, *receipts)
        plan = check("original month, expiry, duration and reset guard", lambda: RecoveryPlan.read(draft), draft)
        check("eight original monthly prospective attempts", lambda: (
            ledger.month_counts(plan.begin.strftime("%Y-%m"))[1] == 8), ledger, plan)
        # Deliberately probe the lazy import after installing the original Landlock policy.
        schemas = check("validator schema import under original Landlock", lambda: importlib.import_module(
            "scripts.prospective.schemas"))
        if all(value is not FAILED for value in (ledger, store, approval, plan)):
            check_original_attempts(ledger, store, config, old, approval, plan, schemas)
        else:
            for index in range(1, 9):
                check(f"original attempt {index} detailed checks", lambda: None, FAILED)
        source = check("reviewed complete recovery source validator", lambda: require_source(
            ledger, store, config, plan, clock.now), ledger, store, plan, clock, schemas)
        finished = check("trusted UTC finish clock", trusted_clock)
        check("nondecreasing UTC clock", lambda: finished.now >= clock.now, finished, clock)
        check("archived replay timestamp provenance assessed", lambda: matching_replay_timestamps(
            replay_records, receipts[-1], plan, finished), receipts[-1], plan, finished)
        check("final proposed window within reviewed manifest and quota month", lambda: (
            config.manifest.start <= (final := RecoveryPlan.read(candidate_document(
                old, config, approval, receipts, finished.now))).begin < final.expires <= config.manifest.stop
        ), source, finished)
        return {"schema_import_failed": schemas is FAILED}


def dispatcher_pass(role, old, config, approval, replay_records, *, preload=False):
    child = os.fork()
    if child != 0:
        return os.waitstatus_to_exitcode(os.waitpid(child, 0)[1])
    print("BEGIN comparison with preloaded schema" if preload else "BEGIN original dispatcher path", flush=True)
    groups = check("dispatcher supplementary groups dropped", lambda: os.setgroups([]))
    gid = check("dispatcher group switch", lambda: os.setgid(role.pw_gid), groups)
    uid = check("dispatcher user switch", lambda: os.setuid(role.pw_uid), gid)
    prerequisite = uid
    if preload:
        prerequisite = check("preload reviewed schema before Landlock", lambda: importlib.import_module(
            "scripts.prospective.schemas"), uid)
    isolation = check("original dispatcher Landlock rules", lambda: kernel_filesystem(
        (Path("/usr/lib"), config.ledger, config.state), ()), prerequisite)
    result = check("dispatcher diagnostic completed", lambda: diagnose_evidence(
        old, config, approval, replay_records), isolation)
    code = 2 if result is not FAILED and result["schema_import_failed"] else int(bool(failures))
    os._exit(code)


def main():
    backup = check("root-private canonical deployment backup", lambda: (
        BACKUP.parent == DATA / "cutover-backup" and BACKUP.resolve() == BACKUP
        and BACKUP.is_dir() and BACKUP.stat().st_uid == 0 and not BACKUP.stat().st_mode & 0o077))
    original = check("archived original configuration readable",
                     lambda: read_control(BACKUP / "dispatcher.original.json"), backup)
    updated = check("staged successor configuration readable", lambda: read_control(SUCCESSOR))
    old = check("original configuration parses", lambda: Configuration.from_document(original), original)
    config = check("successor configuration parses", lambda: Configuration.from_document(updated), updated)
    fingerprint = check("reviewed staged software fingerprint", lambda: code_sha256(APP) == REVIEWED_CODE)
    unchanged = check("successor changes only reviewed code pin", lambda: updated == (
        original | {"manifest": original["manifest"] | {"code_sha256": REVIEWED_CODE}}), original, updated)
    pin = check("successor canonical configuration pin", lambda: config.pin == (
        BACKUP / "successor.canonical.sha256").read_text().strip(), config, backup)
    scope = check("approved ledger, state and activation paths", lambda: (
        config.ledger, config.state, config.approval) == (
            DATA / "ledger", DATA / "2027", ETC / "approval.json"), config)
    role = check("dispatcher identity exists", lambda: pwd.getpwnam("bballbayes-dispatch"))
    role_pin = check("dispatcher identity matches configuration", lambda: role.pw_uid == config.broker_uid, role, config)
    if any(value is FAILED for value in (old, config, fingerprint, unchanged, pin, scope, role_pin)):
        return 1
    close_inherited()
    if check("offline socket creation filter", seal_socket_creation) is FAILED:
        return 1
    with ExitStack() as stack:
        lock = check("open original lock without creating it", lambda: stack.enter_context(
            os.fdopen(os.open(config.ledger / "pilot.lock", os.O_RDONLY | os.O_NOFOLLOW), "rb")))
        if check("original account lock acquired", lambda: fcntl.flock(
                lock, fcntl.LOCK_EX | fcntl.LOCK_NB), lock) is FAILED:
            return 1
        info = check("original lock metadata readable", lambda: os.fstat(lock.fileno()))
        inode = check("original lock inode matches private pin", lambda: f"{info.st_dev}:{info.st_ino}" == LOCK_ID, info)
        mode = check("original lock ownership and permissions", lambda: (
            stat.S_ISREG(info.st_mode) and info.st_uid == role.pw_uid and not info.st_mode & 0o077), info)
        inactive = check("active approval absent", lambda: not os.path.lexists(config.approval))
        socket = check("socket path absent", lambda: not os.path.lexists("/run/bballbayes-prospective.sock"))
        approval = check("matching archived approval is unique", lambda: closed_approval(old))
        replay_records = check("archived replay controls parse if present", lambda: tuple(
            read_control(path) for path in (BACKUP / "offline-replay.json", ETC / "offline-replay.json")
            if os.path.lexists(path)))
        if any(value is FAILED for value in (inode, mode, inactive, socket, approval, replay_records)):
            return 1
        original_status = dispatcher_pass(role, old, config, approval, replay_records)
        if original_status == 2:
            comparison = dispatcher_pass(role, old, config, approval, replay_records, preload=True)
            if comparison == 0:
                print("INFO original failure isolated to the schema import under Landlock", flush=True)
            else:
                print("INFO comparison also failed; review its failed checks", flush=True)
        return int(original_status != 0 or bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
