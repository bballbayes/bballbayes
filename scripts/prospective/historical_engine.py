"""Ledger-owned historical dispatch, with immutable local checkpoints."""

from collections import Counter
from dataclasses import asdict
from datetime import timedelta
from hashlib import sha256

from scripts.cbbd_cache import canonical_json
from scripts.prospective.configuration import exact_fields
from scripts.prospective.contracts import Rejected, decode_json, digest, integer, parse_stamp, stamp
from scripts.prospective.dispatcher import ATTEMPT_SECONDS, CONCURRENT, TRANSIENT_STATUS, bounded_body, storage_room
from scripts.prospective.filesystem import immutable_write, private_bytes, private_directory, private_root
from scripts.prospective.historical_plan import (
    AccountQuery, CURRENT_FLOOR, DIRECTORY, HEX, MAX_ATTEMPTS, MAX_DEPTH, PARTITION, ROSTER, WORKSPACE_BYTES, Query, read_plan,
    validate_response,
)
from scripts.prospective.ledger import Budget, LeaseUnavailable, QuotaMismatch, SHARED_LIMIT
from scripts.prospective.transport import ResponseTooLarge
from scripts.s05r_preflight import checked_account, check_remaining_header

RETRY = {"temporary-http", "temporary-transport"}
DONE = {"captured", "split", "verified"}


def approval_budget(approval, plan, now):
    fields = ("plan_sha256", "not_before", "expires", "enabled", "additional_cost_usd",
              "max_attempts", "workspace_bytes", "current_season_reserve", "budget")
    if isinstance(approval, dict) and "previous_approval" in approval:
        fields += ("previous_approval",)
        if not isinstance(approval["previous_approval"], str) or not HEX.fullmatch(approval["previous_approval"]):
            raise Rejected("Invalid archived historical approval pin.")
    exact_fields(approval, fields)
    start, stop = (parse_stamp(approval[k]) for k in ("not_before", "expires"))
    if (approval["plan_sha256"] != digest(plan) or approval["enabled"] is not True
            or type(approval["additional_cost_usd"]) is not int or approval["additional_cost_usd"] != 0
            or not start <= now < stop or stop - start > timedelta(hours=6) or start.strftime("%Y-%m") != stop.strftime("%Y-%m")
            or not integer(approval["max_attempts"]) or approval["max_attempts"] > MAX_ATTEMPTS
            or not integer(approval["workspace_bytes"]) or approval["workspace_bytes"] > WORKSPACE_BYTES
            or not integer(approval["current_season_reserve"], CURRENT_FLOOR)):
        raise Rejected("No active bounded historical approval.")
    counts = exact_fields(approval["budget"], ("nonledger_attempts", "outside_project", "outside_metered"))
    if not all(integer(count, 0) for count in counts.values()):
        raise Rejected("Historical quota commitments must be explicit upper bounds.")
    floor = approval["current_season_reserve"]
    budget = Budget(now.strftime("%Y-%m"), counts["nonledger_attempts"],
                    counts["outside_project"] + floor, counts["outside_metered"] + floor,
                    approval["max_attempts"])
    budget.validate(now)
    return budget, stop


def approval_chain(approval, plan, code, archive):
    chain = {}
    while True:
        pin = digest([approval, code])
        if pin in chain or len(chain) >= 32:
            raise Rejected("Historical approval succession exceeds its bound.")
        start = parse_stamp(approval["not_before"])
        approval_budget(approval, plan, start)
        chain[pin] = approval
        previous_pin = approval.get("previous_approval")
        if previous_pin is None:
            return chain
        previous = archive(previous_pin)
        if (not previous or digest([previous, code]) != previous_pin
                or parse_stamp(previous["expires"]) > start
                or any(previous[key] != approval[key] for key in
                       ("max_attempts", "workspace_bytes", "current_season_reserve", "additional_cost_usd"))
                or (parse_stamp(previous["not_before"]).strftime("%Y-%m") == start.strftime("%Y-%m")
                    and any(approval["budget"][key] < bound for key, bound in previous["budget"].items()))):
            raise Rejected("Historical renewal must follow expiry and preserve the original limits.")
        approval = previous


class HistoricalStore:
    """Keep versioned attempt receipts and share bytes only inside this partition."""

    def __init__(self, root, *, create=True):
        self.root = private_root(root, create=create)
        for name in ("objects", "receipts"):
            if create:
                private_directory(self.root / name)
            else:
                private_root(self.root / name, create=False)

    def receipt_path(self, attempt):
        return self.root / "receipts" / f"{attempt}.json"

    def receipt(self, attempt):
        try:
            return decode_json(private_bytes(self.receipt_path(attempt)))
        except FileNotFoundError:
            return None

    def body(self, pin):
        if not isinstance(pin, str) or len(pin) != 64 or any(c not in "0123456789abcdef" for c in pin):
            raise Rejected("Invalid historical object address.")
        body = private_bytes(self.root / "objects" / pin)
        if sha256(body).hexdigest() != pin:
            raise Rejected("Historical payload hash did not verify.")
        return body

    def persist(self, attempt, evidence, body=None):
        if body is not None:
            pin = sha256(body).hexdigest()
            immutable_write(self.root / "objects" / pin, body)
            evidence = evidence | {"payload_sha256": pin, "bytes": len(body)}
        immutable_write(self.receipt_path(attempt), canonical_json(evidence).encode())
        return evidence


class Batch:
    def __init__(self, ledger, store, plan, scope, approval, clock, transport, *,
                 execution_code_sha256=None, archive=lambda _: None):
        self.archive = archive
        self.queries, self.sentinels = read_plan(plan)
        if digest(scope) != plan["scope_sha256"]:
            raise Rejected("Historical inventory does not match its frozen pin.")
        self.plan = plan
        self.pin = digest(plan)
        if ledger.historical_batch != self.pin:
            raise Rejected("Historical batch must be attributed in the shared ledger.")
        self.ledger, self.store, self.scope = ledger, store, scope
        self.clock, self.approval, self.transport = clock, approval, transport
        self.code = execution_code_sha256
        self.contract = plan["contract_sha256"]

    def check(self):
        reading = self.clock()
        if not reading.trusted:
            raise Rejected("Historical acquisition requires trusted UTC.")
        approved = self.approval()
        if approved != self.control:
            raise Rejected("Historical approval changed within the dispatch tranche.")
        budget, _ = approval_budget(approved, self.plan, reading.now)
        self.ledger.guard(reading.now)
        return reading, budget

    def slot(self, query, label="data"):
        if isinstance(query, AccountQuery):
            return digest([self.pin, label])
        return digest([self.pin, label, asdict(query)])

    def recover(self):
        for attempt, slot, target, started, batch in self.ledger.unresolved():
            if batch != self.pin:
                raise Rejected("Another acquisition has an unresolved request.")
            receipt = self.store.receipt(attempt)
            if (not receipt or (receipt["batch"], receipt["slot"], receipt["target"], receipt["started"])
                    != (batch, slot, target, started)):
                raise Rejected("An ambiguous historical attempt requires ledger reconciliation.")
            self.verify_staged(attempt, receipt)
            self.finish(attempt, receipt)
        for (reservation,) in self.ledger.reservations_with_capacity(self.pin):
            self.ledger.release(reservation)

    def verify_staged(self, attempt, receipt):
        result = receipt["result"]
        ledger_route, encoded = self.ledger.db.execute(
            "SELECT endpoint,params_json FROM requests WHERE id=?", (attempt,),
        ).fetchone()
        if (receipt["attempt"] != attempt or receipt["partition"] != PARTITION
                or receipt["contract_sha256"] != self.contract
                or receipt["execution_code_sha256"] != self.code
                or receipt["route"] != ledger_route or receipt["params"] != decode_json(encoded)):
            raise Rejected("Unresolved receipt has inconsistent acquisition provenance.")
        if ledger_route != "/info":
            query = Query(**receipt["query"])
            if query.target != receipt["target"] or self.slot(query) != receipt["slot"]:
                raise Rejected("Unresolved receipt does not match its development query.")
        if "payload_sha256" in receipt:
            if ledger_route == "/info":
                raise Rejected("An account observation must have no retained raw body.")
            body = self.store.body(receipt["payload_sha256"])
            rows, saturated = validate_response(query, decode_json(body), self.scope)
            if (result.get("payload_sha256") != receipt["payload_sha256"] or len(body) != receipt["bytes"]
                    or len(rows) != result["rows"] or saturated != (result["outcome"] != "captured")):
                raise Rejected("Unresolved historical payload does not reproduce the receipt.")
        elif result["outcome"] == "captured":
            raise Rejected("Unresolved historical capture has no durable payload.")
        pin, = self.ledger.db.execute(
            "SELECT json_extract(r.evidence,'$.historical_approval') FROM prospective_attempts a "
            "JOIN prospective_reservations r ON r.id=a.reservation_id WHERE a.request_id=?", (attempt,),
        ).fetchone()
        approval = self.authorizations[pin]
        approval_budget(approval, self.plan, parse_stamp(receipt["started"]))
        if receipt["balance"] is not None:
            observed = parse_stamp(result["received"])
            budget, _ = approval_budget(approval, self.plan, observed)
            proof = self.ledger.validate_provider_balance(
                budget, observed, attempt, receipt["balance"],
                successful_metered=ledger_route != "/info" and result.get("http_status") == 200,
            )
            if "reconciliation" in result and result["reconciliation"] != proof:
                raise Rejected("Historical quota proof does not reproduce the recorded receipt.")

    def finish(self, attempt, receipt):
        result = receipt["result"] | {"receipt_sha256": digest(receipt)}
        self.ledger.finish(attempt, result, receipt["balance"])

    def issued(self):
        return self.ledger.db.execute(
            "SELECT COUNT(*) FROM prospective_attempts a JOIN prospective_reservations r "
            "ON r.id=a.reservation_id WHERE json_extract(r.evidence,'$.historical_batch')=?", (self.pin,),
        ).fetchone()[0]

    def request(self, query, slot, deadline, depth):
        reading, budget = self.check()
        used = self.issued()
        if used - self.tranche_start >= 120:
            return "tranche-paused"
        if used >= self.control["max_attempts"]:
            return "budget-paused"
        if reading.elapsed >= deadline:
            return "tranche-paused"
        if not storage_room(self.store.root, self.control["workspace_bytes"]):
            return "capacity-paused"
        latest = self.ledger.latest_start()
        if latest is not None and reading.now - parse_stamp(latest) < timedelta(seconds=2):
            return "pacing"
        if query.route != "/info" and not self.lease_is_fresh(reading, budget):
            return "lease-refresh-required"
        reservation = self.ledger.reserve(budget, reading.now, 1, int(query.route != "/info"), self.pin,
                                          execution_code_sha256=self.code, historical_approval=self.authorization_pin)
        try:
            attempt = self.ledger.start(reservation, slot, query, budget, reading.now, self.pin)
            try:
                current, _ = self.check()
            except Rejected:
                self.ledger.finish(attempt, {"outcome": "stopped-before-send"})
                raise
            response = None
            limit = min(deadline, current.elapsed + ATTEMPT_SECONDS,
                        current.elapsed + (parse_stamp(self.control["expires"]) - current.now
                                           - current.uncertainty).total_seconds())
            try:
                if current.elapsed >= limit:
                    self.ledger.finish(attempt, {"outcome": "stopped-before-send"})
                    return "capacity-paused"
                response = self.transport(query.target, limit)
            except ResponseTooLarge:
                result, balance, body = self.split_result(query, depth), None, None
            except (ConnectionError, TimeoutError):
                result, balance, body = {"outcome": "temporary-transport"}, None, None
            except Rejected:
                result, balance, body = {"outcome": "transport-denied", "incident": "historical-transport"}, None, None
            else:
                finished = self.clock()
                try:
                    if finished.elapsed > limit:
                        raise Rejected("Historical response arrived outside the trusted transport window.")
                    result, balance, body = self.process(query, response, attempt, budget, finished, depth)
                except QuotaMismatch as error:
                    result, balance, body = ({"outcome": "quota-mismatch", "incident": "historical-quota"} |
                                             error.evidence), None, None
                except (ValueError, KeyError, TypeError):
                    result, balance, body = {"outcome": "validation-failed", "incident": "historical-validation"}, None, None
            if result["outcome"] in RETRY:
                ordinal = len(self.ledger.attempts(slot))
                delay = max(2**ordinal * 15, getattr(response, "retry_after_seconds", 0))
                result["retry_at"] = stamp(self.clock().now + timedelta(seconds=delay))
            receipt = {
                "partition": PARTITION, "batch": self.pin, "slot": slot, "attempt": attempt,
                "route": query.route, "params": query.params, "target": query.target,
                "query": None if isinstance(query, AccountQuery) else asdict(query),
                "started": stamp(reading.now), "observed_at": stamp(self.clock().now),
                "contract_sha256": self.contract, "execution_code_sha256": self.code,
                "result": result, "balance": balance,
            }
            self.finish(attempt, self.store.persist(attempt, receipt, body))
            return result["outcome"]
        finally:
            self.ledger.release(reservation)

    @staticmethod
    def split_result(query, depth):
        if isinstance(query, AccountQuery) or depth >= MAX_DEPTH:
            return {"outcome": "saturated", "incident": "historical-cap"}
        try:
            query.split()
        except Rejected:
            return {"outcome": "saturated", "incident": "historical-cap"}
        return {"outcome": "split"}

    def process(self, query, response, attempt, budget, finished, depth):
        if not finished.trusted:
            raise Rejected("Historical receipt clock did not verify.")
        received = stamp(finished.now)
        balance = check_remaining_header(response.remaining, SHARED_LIMIT)
        status = response.status
        if status in TRANSIENT_STATUS or (status == 429 and response.rate_limit == CONCURRENT):
            self.ledger.validate_provider_balance(budget, finished.now, attempt, balance)
            return {"outcome": "temporary-http", "received": received, "http_status": status}, (
                balance if query.route != "/info" else None), None
        if status != 200:
            return {"outcome": "http-stop", "incident": "historical-http", "http_status": status}, None, None
        body = bounded_body(response.chunks)
        if response.expected_bytes is not None and response.expected_bytes != len(body):
            raise Rejected("Historical response size differs from the transport length.")
        if isinstance(query, AccountQuery):
            account = checked_account(body, finished.now)
            if account["tier"] != "Tier 6" or balance not in (None, account["remaining_calls"]):
                raise Rejected("Account probe does not match the approved Tier 6 pool.")
            balance = account["remaining_calls"]
            proof = self.ledger.validate_provider_balance(budget, finished.now, attempt, balance)
            return {"outcome": "verified", "received": received, "account": account,
                    "reconciliation": proof, "http_status": 200}, balance, None
        proof = self.ledger.validate_provider_balance(budget, finished.now, attempt, balance, successful_metered=True)
        document = decode_json(body)
        rows, saturated = validate_response(query, document, self.scope)
        metadata = {"conference_rows": len(document["conferences"])} if query.route == DIRECTORY else {}
        disposition = self.split_result(query, depth) if saturated else {"outcome": "captured"}
        return disposition | metadata | {"rows": len(rows), "received": received, "http_status": 200,
                              "payload_sha256": sha256(body).hexdigest(), "reconciliation": proof,
                              "matched_gaps": self.match_gaps(query, rows) if not saturated else []}, balance, body

    def match_gaps(self, query, rows):
        entry = self.scope["season_inventory"][str(query.season)]
        if query.route == ROSTER:
            target = set(entry["missing_or_empty_roster_program_ids"])
            return sorted({r["teamId"] for r in rows if r["players"] and r["teamId"] in target})
        if query.route not in ("/games/teams", "/games/players"):
            return []
        fields = ("missing_team_box_sides",) if query.route == "/games/teams" else (
            "missing_player_box_sides", "empty_player_box_sides")
        target = {tuple(side) for field in fields for side in entry[field]}
        return sorted({(r["gameId"], r["teamId"]) for r in rows
                       if (r["gameId"], r["teamId"]) in target
                       and (query.route == "/games/teams" or r["players"])})

    def step(self, query, deadline, *, depth=0, label="data"):
        now, _ = self.check()
        slot = self.slot(query, label)
        history = self.ledger.attempts(slot)
        last = history[-1][1] if history else None
        if last is None and history:
            raise Rejected("Historical request transaction is incomplete.")
        if last and last["outcome"] == "split":
            left, right = query.split()
            status = self.step(left, deadline, depth=depth+1)
            return self.step(right, deadline, depth=depth+1) if status == "captured" else status
        if last and last["outcome"] in DONE:
            return last["outcome"]
        if last and last["outcome"] not in RETRY:
            return "blocked"
        if last and len(history) >= 3:
            return "retry-exhausted"
        if last and now.now < parse_stamp(last["retry_at"]):
            return "waiting"
        return self.request(query, slot, deadline, depth)

    def leaf_captures(self, query):
        history = self.ledger.attempts(self.slot(query))
        if history and history[-1][1]:
            attempt, result = history[-1]
            if result["outcome"] == "split":
                for child in query.split():
                    yield from self.leaf_captures(child)
            elif result["outcome"] == "captured":
                receipt = self.store.receipt(attempt)
                if (not receipt or digest(receipt) != result.get("receipt_sha256")
                        or receipt["batch"] != self.pin or receipt["attempt"] != attempt
                        or receipt["target"] != query.target or receipt["slot"] != self.slot(query)
                        or receipt["query"] != asdict(query) or receipt["params"] != query.params
                        or receipt["route"] != query.route or receipt["contract_sha256"] != self.contract
                        or receipt["payload_sha256"] != result.get("payload_sha256")):
                    raise Rejected("Historical checkpoint and shared attempt disagree.")
                yield query, receipt

    def leaf_receipts(self, query):
        for _, receipt in self.leaf_captures(query):
            yield receipt

    def lease_is_fresh(self, reading, budget):
        try:
            self.ledger.shared_remaining(budget, reading.now)
        except LeaseUnavailable:
            return False
        return True

    def lease_anchor(self, month):
        return self.ledger.db.execute(
            "SELECT b.request_id,b.observed FROM prospective_balances b JOIN requests r ON r.id=b.request_id "
            "WHERE r.quota_month=? AND r.endpoint='/info' AND json_extract(r.result_json,'$.outcome')='verified' "
            "ORDER BY b.request_id DESC LIMIT 1", (month,),
        ).fetchone()

    def refresh(self, deadline, wait):
        reading, budget = self.check()
        if self.lease_is_fresh(reading, budget):
            return "verified"
        anchor = self.lease_anchor(budget.month)
        label = f"refresh-{budget.month}-{anchor[0] if anchor else 0}"
        return self.paced_step(AccountQuery(), deadline, wait, label=label)

    def paced_step(self, query, deadline, wait, *, label="data"):
        while True:
            result = self.step(query, deadline, label=label)
            if result == "lease-refresh-required":
                refreshed = self.refresh(deadline, wait)
                if refreshed != "verified":
                    return refreshed
                continue
            if result not in {"pacing", "split", "waiting", *RETRY}:
                return result
            reading = self.clock()
            if reading.elapsed + 2 >= deadline:
                return "tranche-paused"
            wait(2)

    def run(self, wait, seconds=600):
        self.control = self.approval()
        self.authorization_pin = digest([self.control, self.code])
        start, _ = self.check()
        self.ledger.verify_legacy_fence()
        previously_approved = self.ledger.db.execute(
            "SELECT DISTINCT json_extract(evidence,'$.historical_approval') FROM prospective_reservations "
            "WHERE json_extract(evidence,'$.historical_batch')=?", (self.pin,),
        ).fetchall()
        self.authorizations = approval_chain(self.control, self.plan, self.code, self.archive)
        if any(pin not in self.authorizations for (pin,) in previously_approved):
            raise Rejected("The original bounded historical approval chain must cover every tranche.")
        self.recover()
        self.tranche_start = self.issued()
        deadline = min(start.elapsed + seconds, start.elapsed + 600,
                       start.elapsed + (parse_stamp(self.control["expires"]) - start.now - start.uncertainty).total_seconds())
        closing = self.ledger.attempts(self.slot(AccountQuery(), "closing"))
        if closing and closing[-1][1]["outcome"] == "verified":
            return self.progress("complete")
        first = self.paced_step(AccountQuery(), deadline, wait, label="opening")
        if first != "verified":
            return self.progress(first)
        for index in (*self.sentinels, *(i for i in range(len(self.queries)) if i not in self.sentinels)):
            query = self.queries[index]
            status = self.paced_step(query, deadline, wait)
            if status != "captured":
                return self.progress(status)
            if index in self.sentinels and not any(r["result"]["rows"] for r in self.leaf_receipts(query)):
                return self.progress("sentinel-empty")
        status = self.paced_step(AccountQuery(), deadline, wait, label="closing")
        return self.progress("complete" if status == "verified" else status)

    def fully_captured(self, query):
        history = self.ledger.attempts(self.slot(query))
        if not history or not history[-1][1]:
            return False
        outcome = history[-1][1]["outcome"]
        if outcome == "split":
            return all(self.fully_captured(child) for child in query.split())
        return outcome == "captured"

    def progress(self, status="offline-summary"):
        counts = Counter()
        conferences = 0
        missing = Counter()
        matched = set()
        planned = Counter()
        complete = Counter()
        for query in self.queries:
            key = f"{query.season}:{query.route}"
            planned[key] += 1
            receipts = list(self.leaf_receipts(query))
            if self.fully_captured(query):
                complete[key] += 1
            else:
                missing[query.route] += 1
            for receipt in receipts:
                counts[query.route] += receipt["result"]["rows"]
                conferences += receipt["result"].get("conference_rows", 0)
                for key in receipt["result"].get("matched_gaps", []):
                    matched.add((query.season, query.route, canonical_json(key)))
        return {"status": status, "attempts": self.issued(), "nominal_queries": len(self.queries),
                "sentinels": len(self.sentinels), "captured_rows": dict(counts), "directory_conferences": conferences,
                "queries_without_complete_capture": dict(missing), "observed_gap_keys": len(matched),
                "season_coverage": {key: {"complete": complete[key], "planned": amount}
                                    for key, amount in sorted(planned.items())}}

    def audit(self, approval, archive):
        from scripts.prospective.historical_warehouse import records

        self.ledger.verify_legacy_fence()
        self.authorizations = approval_chain(approval, self.plan, self.code, archive)
        if self.ledger.incident() or self.ledger.unresolved() or self.ledger.reservations_with_capacity(self.pin):
            raise Rejected("The shared ledger has an incident or unreconciled work.")
        if self.ledger.db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise Rejected("The shared ledger failed its integrity check.")
        rows = self.ledger.db.execute(
            "SELECT q.id,q.started_at_utc,q.endpoint,q.result_json,a.slot,a.target,r.evidence "
            "FROM requests q JOIN prospective_attempts a ON a.request_id=q.id "
            "JOIN prospective_reservations r ON r.id=a.reservation_id "
            "WHERE json_extract(r.evidence,'$.historical_batch')=? ORDER BY q.id", (self.pin,),
        )
        dispositions = Counter()
        for attempt, started, route, serialized, slot, target, evidence_json in rows:
            result, evidence = decode_json(serialized), decode_json(evidence_json)
            pin = evidence.get("historical_approval")
            if pin not in self.authorizations or evidence.get("execution_code_sha256") != self.code:
                raise Rejected("Historical attempt is missing admitted authorization or software evidence.")
            approval_budget(self.authorizations[pin], self.plan, parse_stamp(started))
            dispositions[result["outcome"]] += 1
            receipt = self.store.receipt(attempt)
            if result["outcome"] == "stopped-before-send" and receipt is None:
                continue
            if (not receipt or digest(receipt) != result.get("receipt_sha256")
                    or (receipt["batch"], receipt["slot"], receipt["target"], receipt["started"])
                    != (self.pin, slot, target, started)):
                raise Rejected("Historical audit found missing or mismatched receipt evidence.")
            self.verify_staged(attempt, receipt)
            recorded = self.ledger.db.execute(
                "SELECT observed,remaining FROM prospective_balances WHERE request_id=?", (attempt,),
            ).fetchone()
            if receipt["balance"] is None:
                expected = None
            else:
                expected = receipt["result"]["received"], receipt["balance"]
            if recorded != expected or (route == "/info" and result["outcome"] == "verified" and expected is None):
                raise Rejected("Historical audit found inconsistent quota evidence.")
        attempts = self.issued()
        if attempts > approval["max_attempts"] or sum(dispositions.values()) != attempts:
            raise Rejected("Historical cumulative attempt ceiling failed verification.")
        probe_ids = []
        for label in ("opening", "closing"):
            probes = self.ledger.attempts(self.slot(AccountQuery(), label))
            if not probes or probes[-1][1]["outcome"] != "verified":
                raise Rejected("Historical batch is incomplete or lacks opening and closing quota evidence.")
            probe_ids.append(probes[-1][0])
        for _, receipt, _ in records(self):
            if not probe_ids[0] < receipt["attempt"] < probe_ids[1]:
                raise Rejected("Historical capture falls outside the reconciled quota observations.")
        summary = self.progress()
        if summary["queries_without_complete_capture"] or any(
                not any(r["result"]["rows"] for r in self.leaf_receipts(self.queries[index]))
                for index in self.sentinels):
            raise Rejected("Historical audit found incomplete coverage or sentinel evidence.")
        return summary | {"status": "audit-pass", "dispositions": dict(dispositions)}
