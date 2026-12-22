"""Inspect the latest DATA-07 stop with the installed code, without starting a sender."""

from pathlib import Path
import os
import pwd
import sys

if __name__ == "__main__":
    sys.path.insert(0, "/opt/bballbayes-monthly/app")

from scripts.monthly import JOB, PARTITION
from scripts.prospective.ledger import Ledger
from scripts.prospective.contracts import Rejected, decode_json, digest
from scripts.prospective.isolation import seal_role
from tools.monthly_acquisition import LEDGER, RAW, ROLE, HistoricalStore, emit, installed, locked_read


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


def main():
    if os.getuid() != pwd.getpwnam(ROLE).pw_uid or os.geteuid() != os.getuid():
        raise Rejected("Expected the provisioned dispatcher.")
    _, _, identity = installed()
    seal_role((LEDGER, RAW / "receipts", Path("/usr/lib")))
    with locked_read(LEDGER, identity) as db:
        emit(inspect_stop(db, HistoricalStore(RAW, create=False)))


if __name__ == "__main__":
    main()
