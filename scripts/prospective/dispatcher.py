"""Bounded offline dispatcher. S07.P02 provides no live transport or launcher."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
import shutil
import stat

from scripts.prospective.contracts import (
    INFO, MAX_BYTES, PARTITION, Rejected, Request, ScopedSchemaViolation, ScopeViolation,
    UnavailableGame, digest, parse_stamp, stamp, utc,
)
from scripts.prospective.ledger import SHARED_LIMIT, QuotaMismatch
from scripts.prospective.queue import ACCOUNT, MANUAL_CANARY, RUN_ATTEMPTS, RUN_SECONDS, Slot
from scripts.s05r_preflight import checked_account, check_remaining_header

CLOCK_LIMIT = timedelta(seconds=2)
PACING_SECONDS = 2
ATTEMPT_SECONDS = 20
TRANSIENT_STATUS = {500, 502, 503, 504}
CONCURRENT = "concurrency"
MONTHLY = "monthly-quota"


@dataclass(frozen=True)
class Permit:
    manifest: str
    expires: datetime
    enabled: bool
    workspace_bytes: int
    partition: str = PARTITION

    def check(self, manifest, now):
        if (self.enabled is not True or self.partition != PARTITION
                or self.manifest != manifest.sha256 or now >= utc(self.expires)
                or type(self.workspace_bytes) is not int or self.workspace_bytes <= 0):
            raise Rejected("An active synthetic permit for this manifest is required.")


@dataclass(frozen=True)
class ClockReading:
    now: datetime
    elapsed: float
    uncertainty: timedelta | None

    @property
    def trusted(self):
        return self.uncertainty is not None and timedelta(0) <= self.uncertainty <= CLOCK_LIMIT


@dataclass(frozen=True)
class FixtureResponse:
    status: int
    chunks: tuple[bytes, ...] = ()
    remaining: str | None = None
    rate_limit: str | None = None
    retry_after_seconds: int = 0
    expected_bytes: int | None = None


def bounded_body(chunks):
    body = bytearray()
    for chunk in chunks:
        if type(chunk) is not bytes or len(chunk) > MAX_BYTES - len(body):
            raise Rejected("Response exceeds the configured byte limit.")
        body.extend(chunk)
    return bytes(body)


def no_hook(_point):
    pass


def storage_room(root, cap):
    metadata = (path.lstat() for path in Path(root).rglob("*"))
    used = sum(info.st_size for info in metadata if stat.S_ISREG(info.st_mode))
    return used + 2 * MAX_BYTES <= cap * 85 // 100 and shutil.disk_usage(root).free >= 5 * 1024**3 + 2 * MAX_BYTES


class StorageFailure(RuntimeError):
    """Preserve the unresolved attempt and staged evidence for review."""


class Dispatcher:
    def __init__(self, ledger, store, fixture_transport, clock, permit, budget, *, hook=no_hook, execution_code_sha256=None):
        self.ledger = ledger
        self.store = store
        self.queue = store.queue
        self.clock = clock
        self.permit = permit
        self.budget = budget
        self.transport = fixture_transport
        self.hook = hook
        self.execution_code_sha256 = execution_code_sha256
        self.last_start = None

    def check(self):
        reading = self.clock()
        stamp(reading.now)
        self.permit().check(self.store.manifest, reading.now)
        if not reading.trusted:
            raise Rejected("The acquisition clock is unverified.")
        self.ledger.guard(reading.now)
        return reading

    def plan_tick(self, activation, active_start, active_stop):
        now = self.check().now
        self.queue.materialize(self.store.manifest, activation, now, active_start, active_stop)
        if active_start <= now < active_stop:
            self.queue.late_watch(self.store.manifest, now)
        self.queue.expire(now)

    def probe_slot(self, *, recovery=False):
        now = self.check().now
        day = now.replace(hour=0, minute=0, second=0, microsecond=0)
        if recovery:
            tick = now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0)
            slot_id = digest(["recovery-account", stamp(tick)])
        else:
            slot_id = digest(["daily-account", stamp(day)])
        return self.queue.slot(slot_id) or Slot(slot_id, now, day + timedelta(days=1), ACCOUNT,
                                                Request(INFO), 0, False)

    def add(self, slot):
        slot.request.bind(self.store.manifest, self.store.game)
        with self.store.db:
            self.queue.insert(slot)

    def pacing_delay(self, reading):
        if self.last_start is not None:
            return PACING_SECONDS - (reading.elapsed - self.last_start)
        prior = self.ledger.latest_start()
        if prior is None:
            return 0
        return PACING_SECONDS - (reading.now - parse_stamp(prior)).total_seconds()

    def run(self, reservation, wait, *, deadline=None):
        """Drain a bounded tranche using only an injected fixture transport and clock."""
        began = self.check().elapsed
        deadline = began + RUN_SECONDS if deadline is None else min(deadline, began + RUN_SECONDS)
        attempts = 0
        while attempts < RUN_ATTEMPTS:
            reading = self.check()
            if reading.elapsed + PACING_SECONDS >= deadline:
                break
            due = self.queue.pending(reading.now, limit=1)
            if not due or not self.ledger.remaining(reservation):
                break
            delay = self.pacing_delay(reading)
            if delay > 0:
                if reading.elapsed + delay >= deadline:
                    break
                wait(delay)
                if self.check().elapsed < reading.elapsed + delay:
                    raise Rejected("Dispatcher pacing clock did not advance.")
                continue
            try:
                self.send(reservation, due[0], deadline=deadline)
            except UnavailableGame:
                with self.store.db:
                    self.queue.finish(due[0].id, "schedule-no-longer-final")
                continue
            attempts += 1
            if self.ledger.incident():
                break
        return attempts

    def send(self, reservation, slot, *, deadline=None):
        stored = self.queue.slot(slot.id)
        if stored != slot or self.queue.disposition(slot.id) is not None:
            raise Rejected("Slot is not pending in the durable queue.")
        bound = slot.request.bind(self.store.manifest, self.store.game)
        started = self.check()
        if not self.queue.ready(slot.id, started.now):
            raise Rejected("The slot is not currently due.")
        permit = self.permit()
        permit.check(self.store.manifest, started.now)
        if slot.request.route != INFO and not storage_room(self.store.root, permit.workspace_bytes):
            raise Rejected("Workspace has insufficient reserved storage headroom.")
        if self.pacing_delay(started) > 0:
            raise Rejected("Dispatcher pacing interval has not elapsed.")
        attempt = self.ledger.start(reservation, slot.id, bound, self.budget, started.now, self.store.manifest.sha256)
        self.hook("reservation")
        try:
            committed = self.check()
        except Rejected:
            result = {"outcome": "stopped-before-send"}
            self.ledger.finish(attempt, result)
            self.apply_result(slot, attempt, result)
            raise
        self.last_start = committed.elapsed
        limit = committed.elapsed + ATTEMPT_SECONDS
        if slot.priority == MANUAL_CANARY:
            limit = min(limit, committed.elapsed + (
                permit.expires - committed.now - committed.uncertainty).total_seconds())
        limit = min(limit, deadline) if deadline is not None else limit
        try:
            if committed.elapsed >= limit:
                raise TimeoutError
            response = self.transport(bound.target, limit)
            if self.clock().elapsed > limit:
                raise TimeoutError
        except (TimeoutError, ConnectionError):
            response = None
        except Rejected:
            result = {"outcome": "transport-policy-denied", "incident": "transport-policy"}
            self.ledger.finish(attempt, result)
            self.apply_result(slot, attempt, result)
            return result
        self.hook("send")
        try:
            result, balance = self.process(attempt, slot, bound, started, committed, response)
        except StorageFailure:
            self.ledger.latch("storage-integrity")
            raise
        except QuotaMismatch as failure:
            result, balance = {"outcome": "quota-reconciliation", "incident": "quota-reconciliation",
                               "reconciliation": failure.evidence}, None
        except ScopeViolation:
            result, balance = {"outcome": "scope-denied", "incident": "response-scope"}, None
        except (Rejected, ValueError, TypeError, KeyError, AttributeError):
            result, balance = {"outcome": "invalid", "incident": "response-contract"}, None
        self.ledger.finish(attempt, result, balance)
        self.hook("disposition")
        self.apply_result(slot, attempt, result)
        self.store.clear_stage(attempt)
        return result

    def process(self, attempt, slot, bound, reserved, started, response):
        if response is None:
            return self.retry_result(attempt, 0, "temporary-transport"), None
        status = response.status
        body = bounded_body(response.chunks) if status == 200 else b""
        expected_bytes = response.expected_bytes
        if status == 200 and expected_bytes is not None and (
                type(expected_bytes) is not int or expected_bytes != len(body)):
            raise Rejected("Response did not match the declared byte count.")
        finished = self.clock()
        if slot.priority == MANUAL_CANARY and (
                not finished.trusted or finished.now + finished.uncertainty >= self.permit().expires):
            raise Rejected("Canary receipt exceeded the trusted approval window.")
        duration = finished.elapsed - started.elapsed
        wall = finished.now - started.now
        if duration < 0 or wall < timedelta(0) or abs(wall.total_seconds() - duration) > CLOCK_LIMIT.total_seconds():
            raise Rejected("Receipt clock changed during transport.")
        if started.now.strftime("%Y-%m") != finished.now.strftime("%Y-%m"):
            raise Rejected("Receipt crossed the UTC quota boundary.")
        received = stamp(finished.now)
        balance = check_remaining_header(response.remaining, SHARED_LIMIT)
        route = bound.request.route
        self.ledger.validate_provider_balance(self.budget, finished.now, attempt, balance,
                                              successful_metered=status == 200 and route != INFO)
        if status in TRANSIENT_STATUS or (status == 429 and response.rate_limit == CONCURRENT):
            result = self.retry_result(attempt, response.retry_after_seconds, "temporary-http", status)
            return result | {"received": received}, balance if finished.trusted and route != INFO else None
        if status != 200:
            code = MONTHLY if status == 429 and response.rate_limit == MONTHLY else "http-stop"
            result = {"outcome": code, "incident": code, "http_status": status}
            if balance is not None and finished.trusted and route != INFO:
                return result | {"received": received}, balance
            return result, None
        if route == INFO:
            account = checked_account(body, finished.now)
            balance = account["remaining_calls"] if balance is None else balance
            if not finished.trusted or account["tier"] != "Tier 6" or account["remaining_calls"] != balance:
                raise Rejected("Account response disagrees with the approved tier or shared balance.")
            reconciliation = self.ledger.validate_provider_balance(self.budget, finished.now, attempt, balance)
            return {"outcome": "verified", "received": received, "http_status": 200,
                    "account": account, "reconciliation": reconciliation}, balance
        if not finished.trusted:
            balance = None
        available = stamp(finished.now + finished.uncertainty) if finished.trusted else None
        receipt = {
            "slot": slot.id, "attempt": attempt, "target": bound.target, "route": route, "method": "GET",
            "params": bound.params, "source": "CBBD", "http_status": 200, "remaining_header": balance,
            "expected_bytes": expected_bytes,
            "manifest": self.store.manifest.sha256, "contract_sha256": self.store.manifest.contract_sha256,
            "code_sha256": self.store.manifest.code_sha256, "policy": self.store.manifest.policy,
            "partition": PARTITION, "namespace": bound.namespace,
            "started": stamp(reserved.now), "transport_started": stamp(started.now), "received": received,
            "duration_ms": round(duration * 1000), "available_by": available,
            "start_uncertainty_ms": round(started.uncertainty.total_seconds() * 1000),
            "receipt_uncertainty_ms": None if finished.uncertainty is None else
            round(finished.uncertainty.total_seconds() * 1000),
        }
        if self.execution_code_sha256 is not None:
            receipt["execution_code_sha256"] = self.execution_code_sha256
        try:
            rows, saturated = bound.validate(body, self.store.game)
        except ScopedSchemaViolation:
            try:
                quarantined = self.store.quarantine(attempt, receipt, body)
            except (OSError, ValueError) as failure:
                raise StorageFailure("Unable to persist bounded quarantine evidence.") from failure
            if quarantined is not None:
                return self.quarantine_result(quarantined), balance
            return {"outcome": "invalid", "incident": "quarantine-cap"}, balance
        receipt.update(rows=len(rows), saturated=saturated, status="empty" if not rows else "validated")
        try:
            receipt = self.store.stage(attempt, receipt, body, self.hook)
            self.store.finalize(attempt, receipt, bound, self.clock().now, self.hook)
        except (OSError, ValueError) as failure:
            raise StorageFailure("Capture could not be indexed safely.") from failure
        return self.capture_result(receipt), balance

    def retry_result(self, attempt, after, code, http_status=None):
        ordinal = self.ledger.db.execute(
            "SELECT ordinal FROM prospective_attempts WHERE request_id=?", (attempt,),
        ).fetchone()[0]
        retry_after = after if type(after) is int and after >= 0 else 0
        seconds = max(retry_after, (60 if ordinal == 1 else 300) + attempt % 11)
        at = self.clock().now + timedelta(seconds=min(seconds, 8 * 86400))
        return {"outcome": code, "retry_at": stamp(at), "ordinal": ordinal, "http_status": http_status}

    @staticmethod
    def capture_result(receipt):
        return {
            "outcome": "saturated" if receipt["saturated"] else "captured",
            "received": receipt["received"], "payload_sha256": receipt["payload_sha256"],
            "bytes": receipt["bytes"], "rows": receipt["rows"], "http_status": receipt["http_status"],
        }

    @staticmethod
    def quarantine_result(receipt):
        return {"outcome": "quarantined", "incident": "response-contract", "received": receipt["received"],
                "payload_sha256": receipt["payload_sha256"], "http_status": receipt["http_status"]}

    def apply_result(self, slot, attempt, result):
        with self.store.db:
            if self.queue.disposition(slot.id) is not None:
                return
            if result["outcome"] == "saturated":
                self.queue.split(slot, parse_stamp(result["received"]), self.store.manifest.split_depth)
            elif "retry_at" in result and result["ordinal"] < 3:
                self.queue.retry(slot, parse_stamp(result["retry_at"]))
            else:
                disposition = "retries-exhausted" if "retry_at" in result else result["outcome"]
                self.queue.finish(slot.id, disposition, attempt if disposition == "captured" else None)

    def recover(self, *, audit=True):
        """Reconcile durable stages and dispositions before allowing further sends."""
        for attempt, slot_id, target, started, manifest in self.ledger.unresolved():
            if manifest != self.store.manifest.sha256:
                raise Rejected("Unresolved attempt requires its original manifest.")
            slot = self.queue.slot(slot_id)
            if slot is None:
                self.ledger.latch("missing-due-slot")
                raise Rejected("Unresolved attempt lacks its durable slot.")
            receipt = self.store.staged_receipt(attempt) or self.store.receipt(attempt)
            quarantined = self.store.quarantined(attempt)
            if quarantined is not None:
                if (quarantined["target"], quarantined["started"], quarantined["slot"]) != (target, started, slot_id):
                    self.ledger.latch("invalid-quarantine")
                    raise Rejected("Quarantined response disagrees with its attempt.")
                result, balance = self.quarantine_result(quarantined), quarantined["remaining_header"]
            elif receipt is None:
                result, balance = {"outcome": "interrupted"}, None
            else:
                try:
                    if (receipt["target"], receipt["started"], receipt["slot"], receipt["attempt"],
                            receipt["manifest"]) != (target, started, slot_id, attempt, manifest):
                        raise Rejected("Recovery receipt disagrees with the reserved send.")
                    bound = slot.request.bind(self.store.manifest, self.store.game)
                    self.store.finalize(attempt, receipt, bound, self.clock().now, no_hook)
                    result, balance = self.capture_result(receipt), receipt["remaining_header"]
                except (OSError, ValueError):
                    self.ledger.latch("invalid-stage")
                    raise
            self.ledger.finish(attempt, result, balance)
            self.apply_result(slot, attempt, result)
            self.store.clear_stage(attempt)

        pending = self.store.db.execute("SELECT id FROM due_slots WHERE disposition IS NULL").fetchall()
        for (slot_id,) in pending:
            history = self.ledger.attempts(slot_id)
            if history:
                attempt, result = history[-1]
                self.apply_result(self.queue.slot(slot_id), attempt, result)
        # A crash after the index and ledger commit can leave completed stage files.
        for path in (self.store.root / "stage").iterdir():
            identifier = path.stem
            if identifier.isdecimal():
                attempt = int(identifier)
                if self.ledger.db.execute(
                    "SELECT 1 FROM requests WHERE id=? AND result_json IS NOT NULL", (attempt,),
                ).fetchone():
                    self.store.clear_stage(attempt)
        for (reservation,) in self.ledger.reservations_with_capacity(self.store.manifest.sha256):
            self.ledger.release(reservation)
        try:
            if audit:
                self.store.verify(self.ledger)
        except (OSError, ValueError):
            self.ledger.latch("restore-integrity")
            raise
