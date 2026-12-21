"""One-shot offline maintenance for the bodyless Batch 1 failure. No transport."""

from hashlib import sha256
import os
from pathlib import Path
import pwd
import sys

CODE = "76fd3614ead86c9b9eadc34a2f39a689ad9e3579a9e5c61150dd40cdc49e9c14"
INCIDENT = "historical-validation"
ACTION = "resolve-only-493-preserve-possible-charge"


def require(condition):
    if not condition:
        raise ValueError("Recovery evidence or authorization mismatch.")


def check_prefix(db, batch, head, expected_incident):
    ledger = batch.ledger
    ledger.verify_legacy_fence()
    require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
            and db.execute("PRAGMA foreign_key_check").fetchone() is None
            and db.execute("SELECT fenced,incident FROM prospective_control WHERE id=1").fetchone()
            == (1, expected_incident)
            and ledger.transition_ready(expected_incident=expected_incident)
            and db.execute("SELECT 1 FROM requests WHERE result_json IS NULL LIMIT 1").fetchone() is None
            and ledger.latest_id() == 493 and batch.issued() == 5)
    rows = db.execute(
        "SELECT q.id,q.metered,q.quota_month,q.work_package FROM requests q "
        "JOIN prospective_attempts a ON a.request_id=q.id "
        "JOIN prospective_reservations r ON r.id=a.reservation_id "
        "WHERE r.manifest=? AND json_extract(r.evidence,'$.historical_batch')=? ORDER BY q.id",
        (batch.pin, batch.pin),
    ).fetchall()
    month = batch.authorizations[head]["not_before"][:7]
    require(rows == [(i, int(i != 489), month, "S07.P02") for i in range(489, 494)])
    # The failed metered row is already in metered_after. Never add it a second time.
    baseline = db.execute("SELECT max(request_id) FROM prospective_balances WHERE request_id BETWEEN 489 AND 492").fetchone()[0]
    require(baseline is not None and ledger.metered_after(month, baseline) == 493 - baseline)
    return {"prefix_sha256": batch.original_prefix(head), "previous_approval": head,
            "code_sha256": batch.code, "attempts": 5, "captures": 3,
            "charge_upper_bound_493": 1, "remaining_starts": 1995,
            "original_expires": batch.authorizations[head]["expires"]}


def resolve(db, verify, decision):
    """Only the latch changes. The root-owned decision must already be durable."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        require(verify(INCIDENT) == decision)
        before = db.total_changes
        changed = db.execute(
            "UPDATE prospective_control SET incident=NULL WHERE id=1 AND fenced=1 AND incident=?",
            (INCIDENT,),
        )
        require(changed.rowcount == 1 and db.total_changes == before + 1)
        require(verify(None) == decision)
    return decision


def run(h, mode):
    require(os.getuid() == os.geteuid() == pwd.getpwnam("bballbayes-dispatch").pw_uid)
    control = h.CONTROL
    directory = h.DATA / "ledger"
    decision_path = control / "resolution-493.json"
    require(not os.path.lexists(control / "approval.json")
            and not os.path.lexists(control.parent / "approval.json"))
    plan, scope, pin, code, identity = h.installed_plan()
    binding = h.read_control(control / "installation-493.json")
    require(code == CODE and binding["plan_sha256"] == pin and binding["code_sha256"] == CODE
            and binding["helper_sha256"] == sha256(Path(__file__).read_bytes()).hexdigest())
    h.installed_schedule(binding)
    head = h.approval_head()
    old = h.archived_approval(head)
    archived = control / "approvals" / f"{head}.json"
    require(head == binding["previous_approval"] == h.digest([old, h.ORIGINAL_CODE])
            and "previous_approval" not in old and archived.samefile(archived.with_suffix(".started"))
            and (old["max_attempts"], old["workspace_bytes"], old["current_season_reserve"])
            == (2000, 6 * 1024**3, 7224))
    store = h.HistoricalStore(h.DATA / "historical-2017-2025", create=False)
    chain = h.approval_chain(old, plan, h.ORIGINAL_CODE, h.archived_approval)

    def verify(db, incident):
        lock = (directory / "pilot.lock").lstat()
        require((lock.st_dev, lock.st_ino) == identity and h.approval_head() == head
                and not os.path.lexists(control / "approval.json"))
        batch = h.Batch(h.Ledger(db, historical_batch=pin), store, plan, scope, None, None, None,
                        execution_code_sha256=code)
        batch.authorizations = chain
        return check_prefix(db, batch, head, incident) | {
            "schedule_sha256": binding["schedule_sha256"], "installation_sha256": h.digest(binding),
            "action": ACTION, "attempt": 493, "original_incident": INCIDENT,
        }

    if mode != "review":
        from scripts.prospective.contracts import parse_stamp
        reading = h.host_clock()
        require(reading.trusted and reading.now - reading.uncertainty >= parse_stamp(old["expires"]))
    if mode in ("review", "prepare"):
        result = h.review_incident()
        with h.locked_read(directory, identity) as source:
            proof = verify(source, INCIDENT)
        require(all(result[key] == proof[key] for key in result if key != "status"))
        return proof
    decision = h.read_control(decision_path)
    if mode == ACTION:
        require(not os.path.lexists(control / "resolved-493.json"))
        age = reading.now.timestamp() - decision_path.stat().st_mtime
        require(0 <= age <= 300)
        with h.account_session(directory, allow_migration=False) as account:
            return resolve(account.db, lambda incident: verify(account.db, incident), decision)
    require(mode == "ready" and h.read_control(control / "resolved-493.json") == decision)
    with h.locked_read(directory, identity) as source:
        require(verify(source, None) == decision)
    return decision


if __name__ == "__main__":
    sys.path.insert(0, "/opt/bballbayes-historical/app/tools")
    import historical_acquisition as historical

    try:
        require(len(sys.argv) == 2)
        print(historical.canonical_json(run(historical, sys.argv[1])))
    except Exception:
        sys.exit("493 maintenance stopped. Check expiry, evidence, closed approvals, clock and locks.")
