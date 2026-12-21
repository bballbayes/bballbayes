"""Read-only raw replay with immutable findings. No model admission or transport."""

from collections import Counter, defaultdict

from scripts.cbbd_cache import canonical_json
from scripts.monthly import JOB, PARTITION, budget_for
from scripts.monthly_scope import HistoricalQuery, add_schedule, classify
from scripts.prospective.contracts import Rejected, decode_json, digest, integer, parse_stamp
from scripts.prospective.filesystem import immutable_write, private_bytes, private_root
from scripts.prospective.historical_plan import DIRECTORY, validate_response
from scripts.prospective.schemas import check_rows


def audit(db, store, games, destination, version):
    root = private_root(destination)
    if root.is_relative_to(store.root) or store.root.is_relative_to(root):
        raise Rejected("Keep validation findings separate from raw storage.")
    counts, groups = Counter(), defaultdict(Counter)
    policies = {}
    rows = db.execute(
        "SELECT q.id,q.endpoint,q.params_json,q.started_at_utc,a.slot,a.target,q.result_json,"
        "json_extract(r.evidence,'$.historical_approval'),json_extract(r.evidence,'$.execution_code_sha256') "
        "FROM requests q JOIN prospective_attempts a ON a.request_id=q.id "
        "JOIN prospective_reservations r ON r.id=a.reservation_id WHERE r.manifest=? ORDER BY q.id", (JOB,))
    for attempt, route, params, started, slot, target, encoded, pin, code in rows:
        if not encoded:
            raise Rejected("An attempt has not finished.")
        result = decode_json(encoded)
        receipt = store.receipt(attempt)
        if (not receipt or digest(receipt) != result.get("receipt_sha256")
                or receipt["result"] != {k: v for k, v in result.items() if k != "receipt_sha256"}
                or (receipt["attempt"], receipt["route"], receipt["params"], receipt["started"],
                    receipt["slot"], receipt["target"], receipt["partition"], receipt["code_sha256"],
                    receipt["policy_sha256"]) !=
                   (attempt, route, decode_json(params), started, slot, target, PARTITION, code, pin)):
            raise Rejected("Monthly receipt and ledger differ.")
        if pin not in policies:
            if not isinstance(pin, str) or len(pin) != 64 or any(c not in "0123456789abcdef" for c in pin):
                raise Rejected("Invalid policy address.")
            policy = decode_json(private_bytes(store.root / "policies" / pin))
            if digest(policy) != pin:
                raise Rejected("Policy failed verification.")
            budget_for(policy, parse_stamp(started))
            policies[pin] = policy
        outcome = result["outcome"]
        group = route
        if "payload_sha256" in receipt:
            query = HistoricalQuery(**receipt["query"])
            if (query.route != route or query.target != target or slot != digest(
                    [JOB, policies[pin]["sweep"], query.season, query.target])):
                raise Rejected("Monthly payload selector mismatch.")
            group = f"{query.season}:{route}"
            body = store.body(receipt["payload_sha256"])
            if len(body) != receipt["bytes"]:
                raise Rejected("Monthly byte count mismatch.")
            document = decode_json(body)
            kind, count = classify(query, document, games)
            if count != result["rows"]:
                raise Rejected("Monthly row count mismatch.")
            if kind == "captured":
                if route == "/games":
                    add_schedule(games, query.season, document)
                try:
                    if route == DIRECTORY:
                        validate_response(query, document, {})
                    elif route == "/teams":
                        if not all(integer(row.get("id")) and isinstance(row.get("school"), str) for row in document):
                            raise Rejected("Invalid team record.")
                    else:
                        check_rows(route, document)
                    outcome = "schema-pass"
                except (ValueError, TypeError, KeyError):
                    outcome = "quarantined"
            else:
                outcome = kind
        elif outcome in ("empty", "captured", "quarantined"):
            raise Rejected("Expected a retained historical body.")
        finding = {"receipt_sha256": digest(receipt), "validator": version,
                   "status": outcome, "model_eligible": False}
        immutable_write(root / digest([digest(receipt), version]), canonical_json(finding).encode())
        counts[outcome] += 1
        groups[group][outcome] += 1
    return {"status": "audited", "counts": counts, "groups": groups, "model_eligible": False}
