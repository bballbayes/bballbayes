"""Read-only DATA-07 diagnostics by default. Explicit offline disposition for a verified old stop."""

from pathlib import Path
import os
import pwd
import sys

if __name__ == "__main__":
    sys.path.insert(0, "/opt/bballbayes-monthly/app")

from scripts.monthly import JOB, PARTITION, budget_for
from scripts.prospective.clock import host_clock
from scripts.prospective.filesystem import immutable_write
from scripts.prospective.ledger import SHARED_LIMIT, Ledger, account_session
from scripts.prospective.contracts import Rejected, decode_json, digest, integer, parse_stamp
from scripts.prospective.isolation import seal_role
from tools.monthly_acquisition import (
    ACTIVE, CONFIG, LEDGER, RAW, ROLE, HistoricalStore, canonical_json, emit, installed, locked_read, read_control,
)


def inspect_stop(db, store):
    ledger = Ledger(db, historical_batch=JOB)
    row = db.execute(
        "SELECT q.id,q.quota_month,q.endpoint,q.result_json,r.evidence FROM requests q "
        "JOIN prospective_attempts a ON a.request_id=q.id "
        "JOIN prospective_reservations r ON r.id=a.reservation_id "
        "WHERE r.manifest=? ORDER BY q.id DESC LIMIT 1", (JOB,),
    ).fetchone()
    if not row or not row[3]:
        raise Rejected("No completed monthly attempt.")
    attempt, month, route, encoded, reservation = row
    result = decode_json(encoded)
    evidence = decode_json(reservation)
    receipt = store.receipt(attempt)
    if (not receipt or receipt["attempt"] != attempt or receipt["route"] != route
            or receipt["partition"] != PARTITION or receipt["policy_sha256"] != evidence["historical_approval"]
            or receipt["code_sha256"] != evidence["execution_code_sha256"]
            or receipt["result"] | {"receipt_sha256": digest(receipt)} != result):
        raise Rejected("Monthly receipt and ledger differ.")
    if result.get("incident") != "monthly-quota" or result["outcome"] != "stopped":
        raise Rejected("Latest monthly attempt is not a quota stop.")
    prior = db.execute(
        "SELECT b.remaining FROM prospective_balances b JOIN requests q ON q.id=b.request_id "
        "WHERE q.quota_month=? AND q.id<? ORDER BY q.id DESC LIMIT 3", (month, attempt),
    )
    fields = ("http_status", "rate_limit", "retry_after_seconds",
              "minimum_remaining", "maximum_remaining", "observed_remaining")
    return {"attempt": attempt, "route": route, "monthly_attempts": ledger.month_counts(month)[1],
            "quota_latched": ledger.incident() == "monthly-quota", "receipt_verified": True,
            "previous_balances_newest_first": [value for value, in prior],
            "prior_bound": evidence["shared_remaining_bound"],
            "protected_calls": evidence["budget"]["outside_metered"],
            **{key: result.get(key) for key in fields}}


def dispose(db, store, attempt, approval, now, code):
    """Under the account lock, preserve the original result and release only this upward stop."""
    budget = budget_for(approval, now)
    ledger = Ledger(db, historical_batch=JOB)
    ledger.verify_legacy_fence()
    check = inspect_stop(db, store)
    if (not ledger.transition_ready(expected_incident="monthly-quota")
            or ledger.latest_id() != attempt or check["attempt"] != attempt or check["http_status"] != 200
            or check["route"] == "/info" or check["rate_limit"] is not None):
        raise Rejected("The selected attempt is not an isolated monthly balance discrepancy.")
    receipt = store.receipt(attempt)
    result = receipt["result"]
    observed = check["observed_remaining"]
    expected = check["maximum_remaining"]
    slot = digest([JOB, approval["sweep"], receipt["query"]["season"], receipt["target"]])
    history = ledger.attempts(slot)
    if (receipt["policy_sha256"] != digest(approval) or receipt["slot"] != slot
            or receipt["code_sha256"] == code or "payload_sha256" in receipt
            or not history or len(history) >= 3 or history[-1][0] != attempt
            or history[-1][1]["receipt_sha256"] != digest(receipt)
            or result["reason"] != "quota" or receipt["balance"] is not None
            or not integer(observed, 0) or not integer(expected, 0)
            or not expected < observed <= SHARED_LIMIT or check["prior_bound"] != expected + 1
            or check["minimum_remaining"] != expected or expected <= budget.outside_metered
            or ledger.provider_balance_range(budget, parse_stamp(result["received"]), attempt,
                                             successful_metered=True) != (expected, expected)):
        raise Rejected("Cannot reproduce an upward adjustment under the active scope.")
    record = {"action": "retry-upward-adjustment", "attempt": attempt, "receipt_sha256": digest(receipt),
              "code_sha256": code, "balance_adjustment": observed - expected}
    immutable_write(store.root / f"quota-{attempt}.json", canonical_json(record).encode())
    with db:
        if db.execute("UPDATE prospective_control SET incident=NULL WHERE id=1 AND fenced=1 "
                      "AND incident='monthly-quota'").rowcount != 1:
            raise Rejected("Monthly incident or account fence changed.")
    return {"status": "retry-approved", "attempt": attempt, "monthly_attempts": check["monthly_attempts"]}


def main():
    if os.getuid() != pwd.getpwnam(ROLE).pw_uid or os.geteuid() != os.getuid():
        raise Rejected("Expected the provisioned dispatcher.")
    installation, _, identity = installed()
    if len(sys.argv) > 1:
        if len(sys.argv) != 3 or sys.argv[1] != "--dispose" or not sys.argv[2].isdecimal():
            raise Rejected("Expected --dispose and a reviewed attempt ID.")
        clock = host_clock()
        approval = read_control(ACTIVE)
        if (not clock.trusted or approval["seed_sha256"] != installation["seed_sha256"]
                or read_control(CONFIG / (clock.now.strftime("%Y-%m") + ".json")) != approval):
            raise Rejected("Untrusted clock or inactive monthly scope.")
        seal_role((Path("/usr/lib"),), (LEDGER, RAW))
        with account_session(LEDGER, allow_migration=False) as account:
            lock = (LEDGER / "pilot.lock").lstat()
            if identity != (lock.st_dev, lock.st_ino):
                raise Rejected("Account lock changed.")
            emit(dispose(account.db, HistoricalStore(RAW, create=False), int(sys.argv[2]), approval,
                         clock.now, installation["code_sha256"]))
        return
    seal_role((LEDGER, RAW / "receipts", Path("/usr/lib")))
    with locked_read(LEDGER, identity) as db:
        emit(inspect_stop(db, HistoricalStore(RAW, create=False)))


if __name__ == "__main__":
    try:
        main()
    except Rejected as error:
        raise SystemExit(str(error)) from None
