"""DATA-07 historical sweeps. Call only under the shared account lock."""

from collections import Counter, defaultdict
from dataclasses import asdict
from datetime import timedelta
from itertools import chain
import os
import shutil

from scripts.cbbd_cache import canonical_json
from scripts.monthly_scope import ROUTES, add_schedule, attest, classify, remaining_queries, schedules
from scripts.prospective.contracts import (
    MAX_BYTES, Rejected, ScopeViolation, decode_json, digest, integer, parse_stamp, stamp, utc,
)
from scripts.prospective.dispatcher import ATTEMPT_SECONDS, CONCURRENT, MONTHLY, TRANSIENT_STATUS, bounded_body
from scripts.prospective.filesystem import immutable_write, private_bytes, private_directory
from scripts.prospective.historical_engine import HistoricalStore
from scripts.prospective.historical_plan import AccountQuery, CURRENT_FLOOR, HEX, MAX_DEPTH, PARTITION, YEARS
from scripts.prospective.ledger import (
    LEASE_WINDOW, RESET_GUARD, SHARED_LIMIT, Budget, Ledger, LeaseUnavailable,
)
from scripts.prospective.transport import ResponseTooLarge
from scripts.s05r_preflight import checked_account, check_remaining_header, next_reset

MAX_STARTS = 100_000
GIB = 1024**3
CONTRACT = "23e3731659fc0c5031cd28a8532ec8bb5c7856a6cd3e64bcb0707e6f067093eb"
JOB = digest(["DATA-07", PARTITION])
TEMPORARY = {"temporary", "interrupted"}


def stop_summary(result):
    """Report provider signals separately from a failed local balance check."""
    if result.get("reason") != "quota":
        return {"reason": result.get("reason")}
    detail = {"http_status": result.get("http_status")}
    if "rate_limit" in result:
        detail["rate_limit"] = result["rate_limit"]
    if "maximum_remaining" in result:
        return detail | {"reason": "quota-mismatch"}
    if result.get("rate_limit") == MONTHLY:
        return detail | {"reason": "provider-monthly-quota"}
    return detail | {"reason": "unclassified-429" if result.get("http_status") == 429 else "quota"}


def storage_bytes(root):
    with os.scandir(root) as entries:
        return sum(storage_bytes(e.path) if e.is_dir(follow_symlinks=False)
                   else e.stat(follow_symlinks=False).st_size for e in entries)


def policy(now, nonledger, outside_project, outside_metered, *, starts=MAX_STARTS, storage_gib=80,
           reserve=CURRENT_FLOOR, sweep=1, seed_sha256="0" * 64):
    if (not all(integer(v, 0) for v in (nonledger, outside_project, outside_metered))
            or not integer(starts) or starts > MAX_STARTS or not integer(storage_gib)
            or not isinstance(seed_sha256, str) or not HEX.fullmatch(seed_sha256)
            or not integer(reserve, CURRENT_FLOOR) or not integer(sweep)):
        raise Rejected("Invalid monthly allocation.")
    return {"policy": "DATA-07", "seed_sha256": seed_sha256, "month": utc(now).strftime("%Y-%m"), "partition": PARTITION,
            "years": list(YEARS), "routes": list(ROUTES), "contract_sha256": CONTRACT,
            "selectors": "calendar-months,season,class,final-span-days,schedule-bound-events-v1",
            "retention": "private-unqualified", "cadence": "historical-sweep", "sweep": sweep,
            "starts": starts, "storage_gib": storage_gib, "reserve": reserve,
            "nonledger": nonledger, "outside_project": outside_project, "outside_metered": outside_metered}


def budget_for(approval, now):
    fields = ("nonledger", "outside_project", "outside_metered", "starts",
              "storage_gib", "reserve", "sweep", "seed_sha256")
    expected = policy(now, **{k: approval[k] for k in fields})
    if digest(expected) != digest(approval):
        raise Rejected("Monthly authority expired or scope differs.")
    return Budget(approval["month"], approval["nonledger"], approval["outside_project"] + approval["reserve"],
                  approval["outside_metered"] + approval["reserve"], approval["starts"])


class SweepLedger(Ledger):
    """Use one snapshot per exclusive lock tenure, avoiding full monthly scans per send."""

    def snapshot(self, budget, now):
        self.counts = super().month_counts(budget.month)
        self.capacity = super().reserved(budget.month)
        # Expiry requires a new /info, but never resets the month's debits.
        self.balance, _ = self.provider_balance_range(budget, now, self.latest_id() + 1)
        self.expires = None
        anchor = self.db.execute(
            "SELECT b.observed FROM prospective_balances b JOIN requests q ON q.id=b.request_id "
            "WHERE q.quota_month=? AND q.endpoint='/info' AND json_extract(q.result_json,'$.outcome')='verified' "
            "ORDER BY b.request_id DESC LIMIT 1", (budget.month,),
        ).fetchone()
        if anchor and parse_stamp(anchor[0]) <= now < parse_stamp(anchor[0]) + LEASE_WINDOW:
            self.expires = parse_stamp(anchor[0]) + LEASE_WINDOW

    def month_counts(self, month):
        return self.counts

    def reserved(self, month):
        return self.capacity

    def needs_probe(self, now):
        return self.expires is None or now >= self.expires

    def shared_remaining(self, budget, now):
        if self.needs_probe(now):
            raise LeaseUnavailable("Refresh the shared balance.")
        return self.balance

    def issue(self, query, slot, budget, now, code, authorization):
        metered = int(query.route != "/info")
        reservation = self.reserve(budget, now, 1, metered, JOB, execution_code_sha256=code,
                                   historical_approval=authorization)
        self.capacity = self.capacity[0] + 1, self.capacity[1] + metered
        attempt = self.start(reservation, slot, query, budget, now, JOB)
        self.capacity = self.capacity[0] - 1, self.capacity[1] - metered
        self.counts = self.counts[0] + 1, self.counts[1] + 1
        if metered:
            self.balance -= 1
        return attempt


class Downloader:
    def __init__(self, db, root, approval, clock, transport, *, games=None, code="fixture",
                 active=lambda: True, progress=lambda summary: None):
        self.ledger = SweepLedger(db, historical_batch=JOB)
        self.clock, self.transport, self.active, self.progress = clock, transport, active, progress
        self.approval, self.code = approval, code
        self.pin = digest(approval)
        self.budget = budget_for(approval, clock().now)
        self.check()
        self.games = dict(games or {})
        self.store = HistoricalStore(root)
        self.archive = self.store.root / "policies"
        private_directory(self.archive)
        immutable_write(self.archive / self.pin, canonical_json(approval).encode())

    def check(self):
        reading = self.clock()
        if (not reading.trusted or not self.active() or digest(self.approval) != self.pin
                or (reading.now - reading.uncertainty).strftime("%Y-%m") != self.budget.month):
            raise Rejected("Untrusted clock or inactive authorization.")
        budget_for(self.approval, reading.now)
        self.ledger.guard(reading.now)
        return reading

    def slot(self, query):
        if isinstance(query, AccountQuery):
            return digest([JOB, "probe", self.budget.month, self.anchor])
        return digest([JOB, self.approval["sweep"], query.season, query.target])

    def finish(self, receipt):
        result = receipt["result"] | {"receipt_sha256": digest(receipt)}
        self.ledger.finish(receipt["attempt"], result, receipt["balance"])
        return result

    def recover(self):
        for attempt, slot, target, started, job in self.ledger.unresolved():
            if job != JOB:
                raise Rejected("Unresolved work belongs to another collector.")
            route, params, evidence = self.ledger.db.execute(
                "SELECT q.endpoint,q.params_json,r.evidence FROM requests q JOIN prospective_attempts a "
                "ON q.id=a.request_id JOIN prospective_reservations r ON a.reservation_id=r.id WHERE q.id=?",
                (attempt,),
            ).fetchone()
            evidence = decode_json(evidence)
            pin = evidence["historical_approval"]
            if not isinstance(pin, str) or not HEX.fullmatch(pin):
                raise Rejected("Invalid approval address.")
            previous = decode_json(private_bytes(self.archive / pin))
            if digest(previous) != pin or evidence["historical_batch"] != JOB:
                raise Rejected("Interrupted authorization differs.")
            budget = budget_for(previous, parse_stamp(started))
            fields = {"partition": PARTITION, "attempt": attempt, "slot": slot, "route": route,
                      "params": decode_json(params), "target": target, "started": started,
                      "policy_sha256": pin, "code_sha256": evidence["execution_code_sha256"]}
            receipt = self.store.receipt(attempt)
            if receipt is None:
                receipt = self.store.persist(attempt, fields | {
                    "result": {"outcome": "interrupted", "retry_at": stamp(self.clock().now + timedelta(seconds=30))},
                    "balance": None, "available_by": None})
            elif any(receipt.get(k) != v for k, v in fields.items()):
                raise Rejected("Interrupted receipt provenance differs.")
            result = receipt["result"]
            if result["outcome"] in ("captured", "empty", "quarantined") or "payload_sha256" in receipt:
                if route == "/info" or len(self.store.body(receipt["payload_sha256"])) != receipt["bytes"]:
                    raise Rejected("Invalid interrupted body.")
            if receipt["balance"] is not None:
                predicted, _ = self.ledger.provider_balance_range(budget, parse_stamp(result["received"]), attempt)
                observed = result.get("observed_remaining", receipt["balance"])
                if (not integer(observed, 0) or observed > SHARED_LIMIT
                        or receipt["balance"] != min(predicted, observed)
                        or result.get("balance_adjustment", 0) != observed - predicted):
                    raise Rejected("Interrupted balance evidence differs.")
            self.finish(receipt)
        for (reservation,) in self.ledger.reservations_with_capacity(JOB):
            self.ledger.release(reservation)

    def process(self, query, response, now):
        status = response.status
        balance = check_remaining_header(response.remaining, SHARED_LIMIT)
        result = {"received": stamp(now), "http_status": status}
        account = isinstance(query, AccountQuery)
        if status == 200:
            body = bounded_body(response.chunks)
            if response.expected_bytes is not None and response.expected_bytes != len(body):
                raise ConnectionError("Incomplete body.")
            if account:
                details = checked_account(body, now)
                if details["tier"] != "Tier 6":
                    raise Rejected("Invalid account response.")
                result["account"] = details
                if balance is not None and balance != details["remaining_calls"]:
                    result["remaining_header"] = balance
                balance = min(details["remaining_calls"], balance if balance is not None else SHARED_LIMIT)
        if balance is not None:
            # issue() already charged this start. Never credit a late or higher
            # reading, including on lease refresh. Keep the observation verbatim.
            result["observed_remaining"] = balance
            if balance != self.ledger.balance:
                result["balance_adjustment"] = balance - self.ledger.balance
            balance = min(balance, self.ledger.balance)
        if status in TRANSIENT_STATUS or (status == 429 and response.rate_limit == CONCURRENT):
            return result | {"outcome": "temporary"}, None if account else balance, None
        if status != 200:
            if not account and status in (400, 404, 410, 422):
                return result | {"outcome": "failed", "reason": "request"}, balance, None
            reason = "credential" if status in (401, 403) else "quota" if status == 429 else "http"
            return result | {"outcome": "stopped", "reason": reason}, None, None
        if account:
            return result | {"outcome": "verified"}, balance, None
        if not body:
            return result | {"outcome": "failed", "reason": "zero-bytes"}, balance, None
        try:
            document = decode_json(body)
        except Rejected:
            return result | {"outcome": "failed", "reason": "invalid-json"}, balance, None
        outcome, count = classify(query, document, self.games)
        if outcome == "quarantined":
            result["reason"] = "unexpected-shape"
        return result | {"outcome": outcome, "rows": count}, balance, body

    def request(self, query, slot, ordinal, depth):
        reading = self.check()
        margin = RESET_GUARD + reading.uncertainty + timedelta(seconds=ATTEMPT_SECONDS)
        if next_reset(reading.now) - reading.now <= margin:
            return {"outcome": "allocation-paused", "reason": "reset"}
        if self.ledger.counts[1] >= self.budget.job_limit:
            return {"outcome": "allocation-paused"}
        if (self.used + 2 * MAX_BYTES > self.approval["storage_gib"] * GIB
                or shutil.disk_usage(self.store.root).free < 5 * GIB + 2 * MAX_BYTES):
            return {"outcome": "storage-paused"}
        attempt = self.ledger.issue(query, slot, self.budget, reading.now, self.code, self.pin)
        self.last_start = reading.now
        response = body = balance = None
        try:
            current = self.check()
            response = self.transport(query.target, current.elapsed + ATTEMPT_SECONDS)
            finished = self.clock()
            if not finished.trusted or finished.now < current.now - current.uncertainty:
                raise Rejected("Invalid response time.")
            if finished.elapsed - current.elapsed > ATTEMPT_SECONDS:
                raise TimeoutError
            result, balance, body = self.process(query, response, finished.now)
        except ResponseTooLarge:
            result = {"outcome": "split", "reason": "too-large"}
        except (ConnectionError, TimeoutError):
            result = {"outcome": "temporary", "reason": "transport"}
        except ScopeViolation:
            result = {"outcome": "stopped", "reason": "partition"}
        except (ValueError, KeyError, AttributeError, TypeError, OverflowError, RecursionError):
            result = {"outcome": "stopped", "reason": "untrusted-response"}
        if response is not None:
            result.setdefault("http_status", response.status)
            result.setdefault("received", stamp(finished.now))
            if response.status == 429:
                result["rate_limit"] = (response.rate_limit if response.rate_limit in (MONTHLY, CONCURRENT)
                                        else "unclassified")
                result["retry_after_seconds"] = response.retry_after_seconds
        if result["outcome"] == "split":
            try:
                if depth >= MAX_DEPTH:
                    raise Rejected("Depth limit.")
                query.split()
            except (Rejected, AttributeError):
                result.update(outcome="failed", reason="unsplittable")
        if result["outcome"] == "temporary":
            delay = max(15 * 2**ordinal, getattr(response, "retry_after_seconds", 0))
            result["retry_at"] = stamp(self.clock().now + timedelta(seconds=delay))
            if ordinal == 3:
                result.update(outcome="failed", reason="retry-exhausted")
        if isinstance(query, AccountQuery) and result["outcome"] == "failed":
            result.update(outcome="stopped", reason="account")
        if result["outcome"] == "stopped":
            result["incident"] = "monthly-" + result["reason"]
        receipt = {"attempt": attempt, "partition": PARTITION, "slot": slot, "target": query.target,
                   "route": query.route, "params": query.params, "query": asdict(query),
                   "policy_sha256": self.pin, "code_sha256": self.code, "source": "CBBD",
                   "started": stamp(reading.now), "recorded": stamp(self.clock().now),
                   "available_by": None, "balance": balance, "result": result}
        receipt = self.store.persist(attempt, receipt, body)
        self.used += len(body or b"") + len(canonical_json(receipt))
        if balance is not None:
            self.ledger.balance = balance
            if result["outcome"] == "verified":
                self.anchor = attempt
                self.ledger.expires = parse_stamp(result["received"]) + LEASE_WINDOW
        return self.finish(receipt)

    def resolved(self, entry):
        attempt, result = entry
        try:
            record = decode_json(private_bytes(self.store.root / f"quota-{attempt}.json"))
        except FileNotFoundError:
            return False
        return (result.get("http_status") == 200 and record["action"] == "retry-upward-adjustment"
                and record["attempt"] == attempt and record["receipt_sha256"] == result["receipt_sha256"]
                and digest(self.store.receipt(attempt)) == record["receipt_sha256"])

    def step(self, query, wait, depth=0):
        account = isinstance(query, AccountQuery)
        if not account:
            attest(query, self.games)
        slot = self.slot(query)
        history = self.ledger.attempts(slot)
        while True:
            last = history[-1][1] if history else None
            if last and last["outcome"] not in TEMPORARY:
                if last.get("incident") != "monthly-quota" or not self.resolved(history[-1]):
                    return last
                last = None  # The old stop remains charged. Retry in the same slot.
            if len(history) >= 3:
                return {"outcome": "stopped" if account else "failed", "reason": "retry-exhausted"}
            if self.sent >= self.limit or self.clock().elapsed >= self.deadline:
                return {"outcome": "checkpoint"}
            now = self.check().now
            if not account and self.ledger.needs_probe(now):
                probe = self.step(AccountQuery(), wait)
                if probe["outcome"] != "verified":
                    return probe
                continue
            ready = max(self.last_start + timedelta(seconds=2), parse_stamp(last["retry_at"]) if last else now)
            if ready > now:
                wait(min(60, (ready-now).total_seconds()))
                continue
            result = self.request(query, slot, len(history)+1, depth)
            if result["outcome"] in ("storage-paused", "allocation-paused"):
                return result
            self.sent += 1
            if result["outcome"] != "temporary":
                return result
            history = self.ledger.attempts(slot)

    def run(self, queries, wait, *, limit=120):
        self.ledger.verify_legacy_fence()
        self.check()
        self.recover()
        reading = self.check()
        self.ledger.snapshot(self.budget, reading.now)
        self.sent, self.limit = 0, limit
        self.deadline = reading.elapsed + 570
        self.used = storage_bytes(self.store.root)
        latest = self.ledger.latest_start()
        self.last_start = parse_stamp(latest) if latest else reading.now - timedelta(seconds=2)
        if self.last_start > reading.now + reading.uncertainty:
            raise Rejected("Account clock moved backwards.")
        self.anchor = self.ledger.db.execute(
            "SELECT COALESCE(max(b.request_id),0) FROM prospective_balances b JOIN requests q ON q.id=b.request_id "
            "WHERE q.quota_month=? AND q.endpoint='/info'", (self.budget.month,),
        ).fetchone()[0]
        counts, groups, streak = Counter(), defaultdict(Counter), Counter()
        failures = 0
        status = "complete"
        detail = {"reason": None}

        def summary(current=None):
            return {"status": current or status, "attempts": self.ledger.counts[1], "limit": self.budget.job_limit,
                    "pending": sum(g["pending"] for g in groups.values()),
                    "counts": dict(counts), "groups": {key: dict(value) for key, value in groups.items()}, **detail}

        def visit(query, depth=0):
            nonlocal status, failures, detail
            group = groups[f"{query.season}:{query.route}"]
            group["pending"] -= 1
            before = self.sent
            if streak[query.route] >= 3:
                outcome = "blocked"
            else:
                result = self.step(query, wait, depth)
                outcome = result["outcome"]
                if outcome in ("checkpoint", "storage-paused", "allocation-paused", "stopped"):
                    group["pending"] += 1
                    detail = stop_summary(result)
                    status = outcome
                    return
                if outcome == "split":
                    group["split"] += 1
                    group["scheduled"] += 2
                    group["pending"] += 2
                    for child in query.split():
                        visit(child, depth+1)
                        if status != "complete":
                            break
                    return
                if query.route == "/games" and outcome == "captured":
                    self.extend_schedule(query, result)
                if outcome == "failed":
                    streak[query.route] += 1
                    failures += 1
                else:
                    streak[query.route] = failures = 0
                if failures >= 5:
                    status = "systemic-stop"
            group[outcome] += 1
            counts[outcome] += 1
            if self.sent != before and self.sent % 25 == 0:
                self.progress(summary("running"))

        def plan(items):
            for query in items:
                group = groups[f"{query.season}:{query.route}"]
                group["scheduled"] += 1
                group["pending"] += 1

        if queries is None:
            plan(chain(schedules(), remaining_queries(self.games)))
            for query in schedules():
                visit(query)
                if status != "complete":
                    return summary()
            # Fresh schedule evidence can extend daily windows and add finals.
            groups = defaultdict(Counter, {k: v for k, v in groups.items() if k.endswith(":/games")})
            plan(remaining_queries(self.games))
            queries = remaining_queries(self.games)
        else:
            queries = tuple(queries)
            plan(queries)
        for query in queries:
            visit(query)
            if status != "complete":
                break
        return summary()

    def extend_schedule(self, query, result):
        attempt, _ = self.ledger.attempts(self.slot(query))[-1]
        receipt = self.store.receipt(attempt)
        if not receipt or digest(receipt) != result["receipt_sha256"] or receipt["target"] != query.target:
            raise Rejected("Schedule receipt mismatch.")
        document = decode_json(self.store.body(receipt["payload_sha256"]))
        if classify(query, document, self.games)[0] != "captured":
            raise Rejected("Invalid schedule replay.")
        add_schedule(self.games, query.season, document)
