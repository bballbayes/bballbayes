"""Transactional extension of the shared account ledger for offline dispatch."""

from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import timedelta
import sqlite3
import stat

from scripts.cbbd_cache import canonical_json, require_private
from scripts.prospective.contracts import INFO, Rejected, decode_json, integer, parse_stamp, stamp, utc
from scripts.prospective.filesystem import private_root
from scripts.s05r_preflight import PROJECT_ATTEMPT_LIMIT, next_reset, open_ledger, serial_pilot

PACKAGE = "S07.P02"
LEASE_WINDOW = timedelta(hours=24)
RESET_GUARD = timedelta(minutes=4)
SHARED_LIMIT = 500_000

FENCE_TRIGGER = """CREATE TRIGGER IF NOT EXISTS fence_legacy_during_prospective
    BEFORE INSERT ON requests
    WHEN NEW.work_package <> 'S07.P02' AND (SELECT fenced FROM prospective_control WHERE id=1)
    BEGIN SELECT RAISE(ABORT, 'Account dispatch is fenced for prospective reservations'); END"""

MIGRATION = f"""
BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS prospective_ledger_schema (version INTEGER PRIMARY KEY);
INSERT OR IGNORE INTO prospective_ledger_schema VALUES (1);
DROP INDEX IF EXISTS one_initial_status_check;
CREATE UNIQUE INDEX one_initial_status_check ON requests(quota_month, work_package)
    WHERE endpoint = '/info' AND work_package <> 'S07.P02';
CREATE TABLE IF NOT EXISTS prospective_control (
    id INTEGER PRIMARY KEY CHECK (id=1), fenced INTEGER NOT NULL CHECK (fenced IN (0,1)),
    incident TEXT
);
INSERT OR IGNORE INTO prospective_control VALUES (1, 0, NULL);
{FENCE_TRIGGER};
CREATE TABLE IF NOT EXISTS prospective_reservations (
    id INTEGER PRIMARY KEY, month TEXT NOT NULL, manifest TEXT NOT NULL,
    remaining INTEGER NOT NULL CHECK (remaining >= 0),
    metered INTEGER NOT NULL CHECK (metered >= 0 AND metered <= remaining),
    evidence TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS prospective_attempts (
    request_id INTEGER PRIMARY KEY REFERENCES requests(id),
    reservation_id INTEGER NOT NULL REFERENCES prospective_reservations(id),
    slot TEXT NOT NULL, ordinal INTEGER NOT NULL CHECK (ordinal BETWEEN 1 AND 3),
    target TEXT NOT NULL, UNIQUE (slot, ordinal)
);
CREATE TABLE IF NOT EXISTS prospective_balances (
    request_id INTEGER PRIMARY KEY REFERENCES requests(id),
    observed TEXT NOT NULL, remaining INTEGER NOT NULL CHECK (remaining BETWEEN 0 AND 500000)
);
COMMIT;
"""


class LeaseUnavailable(Rejected):
    """No fresh verified account observation supports metered dispatch."""


class QuotaMismatch(Rejected):
    def __init__(self, observed, lower, upper):
        super().__init__("Provider balance is outside the reconciled metering interval.")
        self.evidence = {"observed_remaining": observed, "minimum_remaining": lower, "maximum_remaining": upper}


@dataclass(frozen=True)
class Budget:
    month: str
    nonledger_attempts: int
    outside_project: int
    outside_metered: int
    job_limit: int

    def validate(self, now):
        bounds = (self.nonledger_attempts, self.outside_project, self.outside_metered, self.job_limit)
        if (self.month != utc(now).strftime("%Y-%m") or not all(integer(v, 0) for v in bounds)
                or not 0 < self.job_limit <= PROJECT_ATTEMPT_LIMIT):
            raise Rejected("Current explicit usage and commitment bounds are required.")


@contextmanager
def account_session(directory, *, allow_migration=True):
    """Share the existing flock for the full lifetime of the dispatcher."""
    if not allow_migration and not all((directory / name).is_file() for name in ("requests.sqlite3", "pilot.lock")):
        raise Rejected("A separately approved account ledger cutover is required.")
    directory = private_root(directory)
    with serial_pilot(directory):
        if allow_migration:
            db = open_ledger(directory)
        else:
            path = directory / "requests.sqlite3"
            require_private(path, stat.S_IFREG)
            db = sqlite3.connect(f"{path.as_uri()}?mode=rw", uri=True)
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA synchronous=FULL")
            exists = db.execute(
                "SELECT 1 FROM sqlite_master WHERE name='prospective_ledger_schema'"
            ).fetchone()
            if not exists:
                if not allow_migration:
                    raise Rejected("Apply the separately approved account ledger cutover first.")
                db.executescript(MIGRATION)
            if db.execute("SELECT version FROM prospective_ledger_schema").fetchall() != [(1,)]:
                raise Rejected("Unknown prospective ledger version.")
            yield Ledger(db)
        finally:
            db.close()


class Ledger:
    def __init__(self, db, *, historical_batch=None):
        self.db = db
        self.historical_batch = historical_batch

    def fence(self):
        with self.db:
            self.db.execute("UPDATE prospective_control SET fenced=1 WHERE id=1")

    def unfence(self):
        if (self.db.execute("SELECT 1 FROM prospective_reservations WHERE remaining>0").fetchone()
                or self.unresolved() or self.incident()):
            raise Rejected("Review reservations and unresolved attempts before lifting the fence.")
        with self.db:
            self.db.execute("UPDATE prospective_control SET fenced=0 WHERE id=1")

    def incident(self):
        return self.db.execute("SELECT incident FROM prospective_control WHERE id=1").fetchone()[0]

    def latch(self, code):
        with self.db:
            self.db.execute("UPDATE prospective_control SET incident=COALESCE(incident, ?) WHERE id=1", (code,))

    def verify_legacy_fence(self):
        row = self.db.execute(
            "SELECT sql FROM sqlite_master WHERE type='trigger' AND name='fence_legacy_during_prospective'"
        ).fetchone()
        expected = FENCE_TRIGGER.replace("IF NOT EXISTS ", "", 1)
        if row is None or row[0].split() != expected.split():
            raise Rejected("Original legacy dispatcher trigger failed verification.")

    def guard(self, now):
        if self.db.execute("SELECT fenced FROM prospective_control WHERE id=1").fetchone() != (1,):
            raise Rejected("Prospective dispatch requires an exclusive account fence.")
        if self.incident():
            raise Rejected("Account dispatch has a latched incident.")
        if next_reset(utc(now)) - now <= RESET_GUARD:
            raise Rejected("Dispatch is inside the UTC reset guard.")

    def month_counts(self, month):
        return self.db.execute(
            "SELECT COUNT(*), COALESCE(SUM(r.work_package=? AND "
            "json_extract(p.evidence,'$.historical_batch') IS ?), 0) "
            "FROM requests r LEFT JOIN prospective_attempts a ON a.request_id=r.id "
            "LEFT JOIN prospective_reservations p ON p.id=a.reservation_id WHERE r.quota_month=?",
            (PACKAGE, self.historical_batch, month),
        ).fetchone()

    def reserved(self, month):
        return self.db.execute(
            "SELECT COALESCE(SUM(remaining),0), COALESCE(SUM(metered),0) "
            "FROM prospective_reservations WHERE month=?", (month,),
        ).fetchone()

    def latest_id(self):
        return self.db.execute("SELECT COALESCE(MAX(id),0) FROM requests").fetchone()[0]

    def metered_after(self, month, request_id):
        return self.db.execute(
            "SELECT COUNT(*) FROM requests WHERE quota_month=? AND metered=1 AND id>?",
            (month, request_id),
        ).fetchone()[0]

    def shared_remaining(self, budget, now):
        rows = self.db.execute(
            "SELECT b.request_id,b.observed,b.remaining,r.endpoint,r.result_json FROM prospective_balances b "
            "JOIN requests r ON r.id=b.request_id WHERE r.quota_month=? AND "
            "(r.endpoint<>? OR json_extract(r.result_json,'$.outcome')='verified') ORDER BY b.request_id DESC",
            (budget.month, INFO),
        )
        fresh = [(key, value, route, decode_json(result).get("outcome"))
                 for key, observed, value, route, result in rows
                 if timedelta(0) <= now - parse_stamp(observed) <= LEASE_WINDOW]
        if not any(route == INFO and outcome == "verified" for _, _, route, outcome in fresh):
            raise LeaseUnavailable("A fresh verified shared balance is required.")
        key, balance, _, _ = fresh[0]
        return max(0, balance - self.metered_after(budget.month, key))

    def check_budget(self, budget, now, attempts, metered):
        self.guard(now)
        budget.validate(now)
        issued, job_issued = self.month_counts(budget.month)
        reserved, reserved_metered = self.reserved(budget.month)
        if (issued + reserved + attempts + budget.outside_project + budget.nonledger_attempts
                > PROJECT_ATTEMPT_LIMIT or job_issued + reserved + attempts > budget.job_limit):
            raise Rejected("Reservation exceeds an attempt ceiling.")
        remaining_bound = self.shared_remaining(budget, now) if metered or reserved_metered else None
        if remaining_bound is not None and remaining_bound < reserved_metered + metered + budget.outside_metered:
            raise Rejected("Reservation exceeds the verified shared balance.")
        return {
            "recorded_at": stamp(now), "budget": asdict(budget), "project_issued": issued,
            "job_issued": job_issued, "project_reserved": reserved,
            "metered_reserved": reserved_metered, "shared_remaining_bound": remaining_bound,
        }

    def reserve(self, budget, now, attempts, metered, manifest, *, execution_code_sha256=None,
                historical_approval=None):
        if not integer(attempts) or not integer(metered, 0) or metered > attempts:
            raise Rejected("Invalid reservation sizes.")
        evidence = self.check_budget(budget, now, attempts, metered)
        evidence.update(attempts_granted=attempts, metered_granted=metered)
        if self.historical_batch is not None:
            if manifest != self.historical_batch or historical_approval is None:
                raise Rejected("Historical reservation requires the frozen batch and approval.")
            evidence.update(historical_batch=self.historical_batch, historical_approval=historical_approval)
        if execution_code_sha256 is not None:
            evidence["execution_code_sha256"] = execution_code_sha256
        with self.db:
            return self.db.execute(
                "INSERT INTO prospective_reservations(month,manifest,remaining,metered,evidence) VALUES (?,?,?,?,?)",
                (budget.month, manifest, attempts, metered, canonical_json(evidence)),
            ).lastrowid

    def remaining(self, reservation):
        row = self.db.execute("SELECT remaining FROM prospective_reservations WHERE id=?", (reservation,)).fetchone()
        return row[0] if row else 0

    def release(self, reservation):
        # Issued rows are never released, even if their disposition is unknown.
        with self.db:
            self.db.execute(
                "UPDATE prospective_reservations SET remaining=0,metered=0 WHERE id=?", (reservation,),
            )

    def start(self, reservation, slot, bound, budget, now, manifest):
        self.check_budget(budget, now, 0, 0)
        route = bound.request.route
        metered = int(route != INFO)
        row = self.db.execute(
            "SELECT month,manifest,remaining,metered FROM prospective_reservations WHERE id=?", (reservation,),
        ).fetchone()
        if (row is None or row[:2] != (budget.month, manifest) or row[3] < metered
                or row[2] - row[3] < 1 - metered):
            raise Rejected("Reservation is exhausted or belongs to a different manifest or month.")
        history = self.attempts(slot)
        if history and history[-1][1] is None:
            raise Rejected("An unresolved send requires recovery before any retry.")
        ordinal = len(history) + 1
        if ordinal > 3:
            raise Rejected("Logical request retry cap reached.")
        with self.db:
            self.db.execute(
                "UPDATE prospective_reservations SET remaining=remaining-1,metered=metered-? WHERE id=?",
                (metered, reservation),
            )
            attempt_id = self.db.execute(
                "INSERT INTO requests(quota_month,work_package,endpoint,params_json,metered,started_at_utc) "
                "VALUES (?,?,?,?,?,?)",
                (budget.month, PACKAGE, route, canonical_json(bound.params), metered, stamp(now)),
            ).lastrowid
            self.db.execute("INSERT INTO prospective_attempts VALUES (?,?,?,?,?)",
                            (attempt_id, reservation, slot, ordinal, bound.target))
        return attempt_id

    def legacy_balance(self, month, attempt, reset):
        rows = self.db.execute(
            "SELECT id,endpoint,result_json FROM requests "
            "WHERE quota_month=? AND id<? AND work_package<>? AND result_json IS NOT NULL ORDER BY id DESC",
            (month, attempt, PACKAGE),
        )
        for key, route, serialized in rows:
            result = decode_json(serialized)
            if route == INFO and result.get("outcome") == "verified":
                account = result.get("account", {})
                if (account.get("tier") == "Tier 6" and account.get("monthly_limit") == SHARED_LIMIT
                        and account.get("shared_pool") is True
                        and account.get("reset_at_utc") == reset.isoformat()
                        and integer(account.get("remaining_calls"), 0)
                        and account["remaining_calls"] <= SHARED_LIMIT):
                    return key, account["remaining_calls"]
            if (route != INFO and result.get("status") == 200
                    and result.get("outcome") in {"accepted", "saturated"}
                    and result.get("reset_utc") == reset.isoformat()
                    and integer(result.get("remaining_header"), 0)
                    and result["remaining_header"] <= SHARED_LIMIT):
                return key, result["remaining_header"]
        return None

    def provider_balance_range(self, budget, now, attempt, *, successful_metered=False):
        baseline = self.db.execute(
            "SELECT b.request_id,b.remaining FROM prospective_balances b JOIN requests r ON r.id=b.request_id "
            "WHERE r.quota_month=? AND b.request_id<? AND "
            "(r.endpoint<>? OR json_extract(r.result_json,'$.outcome')='verified') "
            "ORDER BY b.request_id DESC LIMIT 1",
            (budget.month, attempt, INFO),
        ).fetchone()
        if baseline is None:
            baseline = self.legacy_balance(budget.month, attempt, next_reset(utc(now)))
        # At a fresh reset with no observed balance, use the monthly allowance and
        # bound unrecorded charges independently of the known metered attempts.
        cursor, balance = baseline or (0, SHARED_LIMIT)
        minimum_charge = int(successful_metered)
        maximum_charge = 0 if baseline else budget.nonledger_attempts
        for key, serialized in self.db.execute(
            "SELECT id,result_json FROM requests WHERE quota_month=? AND metered=1 AND id>? AND id<=?",
            (budget.month, cursor, attempt),
        ):
            outcome = decode_json(serialized) if serialized is not None else {}
            if outcome.get("outcome") == "stopped-before-send":
                continue
            maximum_charge += 1
            if key != attempt and outcome.get("http_status", outcome.get("status")) == 200:
                minimum_charge += 1
        return max(0, balance - maximum_charge), balance - minimum_charge

    def validate_provider_balance(self, budget, now, attempt, balance, *, successful_metered=False):
        if balance is not None:
            low, high = self.provider_balance_range(budget, now, attempt, successful_metered=successful_metered)
            if not low <= balance <= high:
                raise QuotaMismatch(balance, low, high)
            return {"minimum_remaining": low, "maximum_remaining": high}

    def transition_ready(self, *, expected_incident=None):
        return (not self.unresolved() and self.incident() == expected_incident and self.db.execute(
            "SELECT 1 FROM prospective_reservations WHERE remaining>0 LIMIT 1",
        ).fetchone() is None)

    def finish(self, attempt_id, result, balance=None):
        with self.db:
            updated = self.db.execute(
                "UPDATE requests SET result_json=? WHERE id=? AND work_package=? AND result_json IS NULL",
                (canonical_json(result), attempt_id, PACKAGE),
            )
            if updated.rowcount != 1:
                raise Rejected("Attempt is not awaiting a disposition.")
            if result.get("incident"):
                self.db.execute("UPDATE prospective_control SET incident=COALESCE(incident, ?) WHERE id=1",
                                (result["incident"],))
            if balance is not None:
                self.db.execute("INSERT INTO prospective_balances VALUES (?,?,?)",
                                (attempt_id, result["received"], balance))

    def attempts(self, slot):
        return [(key, decode_json(result) if result is not None else None)
                for key, result in self.db.execute(
                    "SELECT a.request_id,r.result_json FROM prospective_attempts a JOIN requests r "
                    "ON r.id=a.request_id WHERE a.slot=? ORDER BY a.ordinal", (slot,),
                )]

    def unresolved(self):
        return self.db.execute(
            "SELECT a.request_id,a.slot,a.target,r.started_at_utc,p.manifest "
            "FROM prospective_attempts a JOIN requests r ON r.id=a.request_id "
            "JOIN prospective_reservations p ON p.id=a.reservation_id "
            "WHERE r.result_json IS NULL ORDER BY a.request_id"
        ).fetchall()

    def reservations_with_capacity(self, manifest):
        return self.db.execute(
            "SELECT id FROM prospective_reservations WHERE remaining>0 AND manifest=?", (manifest,),
        ).fetchall()

    def latest_start(self):
        row = self.db.execute("SELECT started_at_utc FROM requests ORDER BY id DESC LIMIT 1").fetchone()
        return row[0] if row else None
