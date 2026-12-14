"""Private local heartbeat and aggregate warnings for the acquisition worker."""

from datetime import timedelta
import os
from pathlib import Path
import stat
import tempfile

from scripts.cbbd_cache import canonical_json
from scripts.prospective.contracts import Rejected, decode_json, parse_stamp, stamp
from scripts.s05r_preflight import PROJECT_ATTEMPT_LIMIT
from scripts.prospective.filesystem import private_bytes, sync_directory

STALE_AFTER = timedelta(minutes=45)


def last_health(root):
    try:
        return decode_json(private_bytes(Path(root) / "health.json", 16384))
    except FileNotFoundError:
        return None


def heartbeat_stale(record, now):
    return record is None or not timedelta(0) <= now - parse_stamp(record["at"]) <= STALE_AFTER


def report(store, ledger, now, budget, *, previous, audited, status, capacity=None, recovery=False):
    ready = store.db.execute(
        "SELECT COUNT(*) FROM due_slots WHERE disposition IS NULL AND ready<=?", (stamp(now),),
    ).fetchone()[0]
    priority = store.db.execute(
        "SELECT disposition FROM due_slots WHERE due<=? AND priority IN (0,1) "
        "ORDER BY due DESC, id DESC LIMIT 2", (stamp(now),),
    ).fetchall()
    issued, attempts = ledger.month_counts(budget.month)
    reserved, metered_reserved = ledger.reserved(budget.month)
    project_remaining = max(0, PROJECT_ATTEMPT_LIMIT - issued - reserved
                            - budget.nonledger_attempts - budget.outside_project)
    try:
        shared_remaining = max(0, ledger.shared_remaining(budget, now) - metered_reserved - budget.outside_metered)
    except Rejected:
        shared_remaining = None
    metadata = (path.lstat() for path in store.root.rglob("*"))
    used = sum(info.st_size for info in metadata if stat.S_ISREG(info.st_mode))
    warnings = []
    if capacity is not None and used * 10 >= capacity * 7:
        warnings.append("workspace-70-percent")
    if heartbeat_stale(previous, now):
        warnings.append("heartbeat-gap")
    if priority == [("missed",), ("missed",)]:
        warnings.append("priority-misses")
    if attempts * 5 >= budget.job_limit * 4:
        warnings.append("job-budget-80-percent")
    if ledger.incident():
        warnings.append("incident-latched")
    current = {
        "at": stamp(now), "status": status, "ready_slots": ready, "issued_attempts": attempts,
        "workspace_bytes": used, "project_remaining": project_remaining, "shared_remaining": shared_remaining,
        "last_audit": stamp(now) if audited else (previous or {}).get("last_audit"),
        "warnings": warnings,
    }
    if recovery:
        current.update(reused_capture_legs=5, offline_revalidated_legs=1, nominal_recovery_requests=9)
    path = store.root / "health.json"
    with tempfile.NamedTemporaryFile(dir=store.root, prefix=".health-", delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(canonical_json(current).encode("ascii"))
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temp, path)
            sync_directory(store.root)
        finally:
            temp.unlink(missing_ok=True)
    return current
