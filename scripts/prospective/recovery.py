"""Evidence-bound recovery of the closed 15-leg manual canary."""

from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
import re
import sqlite3
import stat

from scripts.cbbd_cache import canonical_json, require_private
from scripts.prospective.configuration import MAX_CANARY_ATTEMPTS, MAX_CANARY_DURATION, exact_fields, parse_manifest
from scripts.prospective.contracts import INFO, PARTITION, Rejected, Request, decode_json, digest, integer, parse_stamp, stamp
from scripts.prospective.filesystem import private_bytes, private_root
from scripts.prospective.ledger import PACKAGE, RESET_GUARD
from scripts.prospective.queue import manual_canary_slot
from scripts.prospective.store import CaptureStore, Transition, bind_manifest
from scripts.s05r_preflight import next_reset

INCIDENT = "response-contract"
SOURCE_ATTEMPTS = 8
REUSED_CAPTURES = 5
QUARANTINED_LEG = 6


@dataclass(frozen=True)
class RecoveryPlan:
    pin: str
    successor_config: str
    predecessor: str
    original_config: str
    original_authorization: str
    original_begin: datetime
    original_expires: datetime
    validated_at: datetime
    attempts: tuple[int, ...]
    receipt_hashes: tuple[str, ...]
    authorization: str
    begin: datetime
    expires: datetime

    @classmethod
    def read(cls, doc):
        exact_fields(doc, ("configuration_sha256", "predecessor", "original_configuration_sha256",
                           "original_authorization", "original_begin", "original_expires", "validated_at",
                           "attempts", "receipt_sha256", "authorization", "not_before", "expires"))
        hashes = doc["receipt_sha256"]
        attempts = doc["attempts"]
        fixed = (doc["configuration_sha256"], doc["predecessor"], doc["original_configuration_sha256"])
        if (not isinstance(attempts, list) or len(attempts) != SOURCE_ATTEMPTS
                or not all(map(integer, attempts)) or sorted(set(attempts)) != attempts
                or not isinstance(hashes, list) or len(hashes) != REUSED_CAPTURES + 1
                or not all(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value)
                           for value in (*fixed, *hashes))
                or not all(isinstance(doc[key], str) and re.fullmatch(r"[A-Za-z0-9._-]{1,80}", doc[key])
                           for key in ("original_authorization", "authorization"))
                or doc["original_authorization"] == doc["authorization"]):
            raise Rejected("Invalid recovery evidence pin.")
        old_start, old_stop, checked, start, stop = (
            parse_stamp(doc[key]) for key in ("original_begin", "original_expires", "validated_at",
                                             "not_before", "expires")
        )
        month = start.strftime("%Y-%m")
        if (not old_start < old_stop <= checked <= start < stop
                or old_stop - old_start > MAX_CANARY_DURATION or stop - start > MAX_CANARY_DURATION
                or any(value.strftime("%Y-%m") != month for value in (old_start, old_stop, stop))
                or stop >= next_reset(start) - RESET_GUARD):
            raise Rejected("Recovery needs a new bounded window in the original quota month.")
        return cls(digest(doc), *fixed, doc["original_authorization"], old_start, old_stop, checked,
                   tuple(attempts), tuple(hashes), doc["authorization"], start, stop)

    def check_activation(self, approved, config):
        if (approved.recovery_sha256 != self.pin or self.successor_config != config.pin
                or approved.budget.job_limit != MAX_CANARY_ATTEMPTS):
            raise Rejected("Recovery activation disagrees with the reviewed plan.")
        if approved.execution_code_sha256 is None:
            if (approved.identity, approved.begin, approved.permit.expires) != (
                    self.authorization, self.begin, self.expires):
                raise Rejected("Recovery activation disagrees with the reviewed plan.")
            return
        self.check_renewal_window(config, approved.begin, approved.permit.expires)
        if approved.identity in (self.original_authorization, self.authorization):
            raise Rejected("Renewal requires a new authorization identity.")

    def check_renewal_window(self, config, begin, expires):
        month = self.begin.strftime("%Y-%m")
        if (not self.expires <= begin < expires <= config.manifest.stop
                or expires - begin > MAX_CANARY_DURATION
                or any(value.strftime("%Y-%m") != month for value in (begin, expires))
                or expires >= next_reset(begin) - RESET_GUARD):
            raise Rejected("Renewal must follow expiry and fit the original quota month.")


def recovery_slots(config, approved):
    legs = tuple(enumerate((Request(INFO), *config.requests, Request(INFO))))
    if approved.mode == "recovery":
        legs = (legs[0], *legs[QUARANTINED_LEG + 1:])
    return tuple((index, manual_canary_slot(request, config.pin, approved.identity, approved.begin,
                  approved.permit.expires, index, mode=approved.mode)) for index, request in legs)


def check_renewal_history(ledger, config, plan, approved):
    slots = {slot.id for _, slot in recovery_slots(config, approved)}
    month = approved.budget.month
    rows = ledger.db.execute(
        "SELECT r.id,r.started_at_utc,a.slot,p.evidence FROM requests r LEFT JOIN prospective_attempts a "
        "ON a.request_id=r.id LEFT JOIN prospective_reservations p ON p.id=a.reservation_id "
        "WHERE r.quota_month=? AND r.work_package=? AND json_extract(p.evidence,'$.historical_batch') IS NULL",
        (month, PACKAGE),
    ).fetchall()
    if (not set(plan.attempts) <= {row[0] for row in rows} or any(
            slot not in slots or not approved.begin <= parse_stamp(started) < approved.permit.expires
            or decode_json(evidence).get("execution_code_sha256") != approved.execution_code_sha256
            for attempt, started, slot, evidence in rows if attempt not in plan.attempts)):
        raise Rejected("Renewal cannot replace a recovery window that already issued attempts.")



def original_slots(config, plan):
    return tuple(
        manual_canary_slot(request, plan.original_config, plan.original_authorization, plan.original_begin,
                           plan.original_expires, index)
        for index, request in enumerate((Request(INFO), *config.requests, Request(INFO)))
    )


def require_source(ledger, store, config, plan, now, *, execution_expires=None):
    expires = plan.expires if execution_expires is None else execution_expires
    if config.pin != plan.successor_config or len(config.requests) != 13 or not plan.validated_at <= now < expires:
        raise Rejected("Recovery evidence is outside the reviewed configuration or window.")
    row = store.db.execute("SELECT document FROM manifest_history WHERE manifest=?", (plan.predecessor,)).fetchone()
    if row is None:
        raise Rejected("Recovery is missing the original manifest.")
    previous = parse_manifest(decode_json(row[0]))
    old = previous.document()
    if (previous.sha256 != plan.predecessor or previous.code_sha256 == config.manifest.code_sha256
            or (old | {"code_sha256": config.manifest.code_sha256}) != config.manifest.document()):
        raise Rejected("Recovery requires the same contract and scope with corrected software.")

    slots = original_slots(config, plan)
    games = [store.game(game, schedule_attempt=plan.attempts[1]) for game, _, _ in config.canary_games]
    if (len(games) != 2 or any(game is None or (game.game_id, game.home, game.away) != expected
                              for game, expected in zip(games, config.canary_games))):
        raise Rejected("Reused schedule does not confirm both pinned matchups.")

    # The first player-box send failed, so legs 5 and 6 use the last three attempt rows.
    indices = (0, 1, 2, 3, 4, 5, 5, 6)
    month = plan.begin.strftime("%Y-%m")
    for position, (number, index) in enumerate(zip(plan.attempts, indices)):
        ordinal = 2 if position == 6 else 1
        slot = slots[index]
        bound = slot.request.bind(previous, store.game)
        meta = ledger.db.execute(
            "SELECT r.quota_month,r.work_package,r.endpoint,r.params_json,r.metered,r.started_at_utc,"
            "r.result_json,a.slot,a.ordinal,a.target,p.manifest FROM requests r "
            "JOIN prospective_attempts a ON a.request_id=r.id "
            "JOIN prospective_reservations p ON p.id=a.reservation_id WHERE r.id=?", (number,),
        ).fetchone()
        if (meta is None or meta[:5] != (month, PACKAGE, slot.request.route, canonical_json(bound.params),
                                         int(index != 0))
                or meta[7:] != (slot.id, ordinal, bound.target, plan.predecessor)
                or not plan.original_begin <= parse_stamp(meta[5]) < plan.original_expires or meta[6] is None):
            raise Rejected("Original attempt disagrees with the pinned canary slot.")
        result = decode_json(meta[6])
        outcome = result.get("outcome")
        if index == 0:
            balance = ledger.db.execute("SELECT observed,remaining FROM prospective_balances WHERE request_id=?",
                                        (number,)).fetchone()
            if (outcome != "verified" or balance != (result.get("received"), result.get("account", {}).get("remaining_calls"))
                    or not plan.original_begin <= parse_stamp(balance[0]) < plan.original_expires):
                raise Rejected("Original opening account evidence is missing or inconsistent.")
        elif position == 5:
            if outcome not in {"temporary-http", "temporary-transport"}:
                raise Rejected("Original player-box retry does not have a temporary first attempt.")
        else:
            check_reused(store, config, plan, number, index, slot, bound, result)


def check_reused(store, config, plan, number, index, slot, original, result):
    quarantined = index == QUARANTINED_LEG
    if quarantined:
        original_row = store.db.execute("SELECT receipt,body FROM quarantine WHERE attempt=?", (number,)).fetchone()
    else:
        original_row = store.db.execute("SELECT receipt,NULL FROM captures WHERE attempt=?", (number,)).fetchone()
    expected = "quarantined" if quarantined else "captured"
    if (original_row is None or result.get("outcome") != expected or result.get("http_status") != 200
            or (quarantined and result.get("incident") != INCIDENT)
            or sha256(original_row[0].encode()).hexdigest() != plan.receipt_hashes[index - 1]):
        raise Rejected("Required original receipt or disposition does not match the recovery pin.")
    receipt = decode_json(original_row[0])
    if ((receipt.get("attempt"), receipt.get("slot"), receipt.get("target"), receipt.get("route"),
         receipt.get("params"), receipt.get("namespace"), receipt.get("manifest"), receipt.get("partition"),
         receipt.get("http_status"), receipt.get("method"))
            != (number, slot.id, original.target, slot.request.route, original.params, original.namespace,
                plan.predecessor, PARTITION, 200, "GET")
            or not store.receipt_manifest(receipt)
            or receipt.get("received") != result.get("received")
            or receipt.get("payload_sha256") != result.get("payload_sha256")
            or not plan.original_begin <= parse_stamp(receipt["received"]) < plan.original_expires
            or (quarantined and (receipt.get("status") != "quarantined" or receipt.get("available_by") is not None))
            or (not quarantined and (receipt.get("saturated") or receipt.get("available_by") is None))):
        raise Rejected("Original receipt disagrees with the approved request or disposition.")
    body = original_row[1] if quarantined else private_bytes(
        store.object_path(original.namespace, receipt["payload_sha256"])
    )
    if len(body) != receipt["bytes"] or sha256(body).hexdigest() != receipt["payload_sha256"]:
        raise Rejected("Original response bytes disagree with their receipt.")
    bound = slot.request.bind(config.manifest, store.game)
    rows, saturated = bound.validate(body, store.game)
    if saturated or (not quarantined and receipt["rows"] != len(rows)):
        raise Rejected("Carried-forward response is incomplete.")


def check_resolution(ledger, config, plan):
    table = ledger.db.execute("SELECT 1 FROM sqlite_master WHERE name='prospective_recovery_resolutions'").fetchone()
    row = ledger.db.execute(
        "SELECT successor,evidence FROM prospective_recovery_resolutions WHERE plan=?", (plan.pin,),
    ).fetchone() if table else None
    if row is None or row[0] != config.manifest.sha256:
        raise Rejected("Recovery requires its recorded incident resolution.")
    evidence = decode_json(row[1])
    if (evidence.get("incident") != INCIDENT or evidence.get("predecessor") != plan.predecessor
            or evidence.get("configuration_sha256") != config.pin
            or evidence.get("attempts") != list(plan.attempts)
            or evidence.get("receipt_sha256") != list(plan.receipt_hashes)
            or evidence.get("validated_at") != stamp(plan.validated_at)):
        raise Rejected("Recorded resolution disagrees with the approved evidence.")


def resolve(ledger, config, plan, maintenance_id, now):
    """Offline owner maintenance under the already-held operational account lock."""
    month = plan.begin.strftime("%Y-%m")
    if (ledger.db.execute("SELECT fenced,incident FROM prospective_control WHERE id=1").fetchone() != (1, INCIDENT)
            or not ledger.transition_ready(expected_incident=INCIDENT)
            or ledger.db.execute("SELECT 1 FROM requests WHERE result_json IS NULL LIMIT 1").fetchone()
            or ledger.month_counts(month)[1] != SOURCE_ATTEMPTS):
        raise Rejected("Account is not quiescent with the expected canary incident.")
    if (ledger.db.execute("PRAGMA quick_check").fetchall() != [("ok",)]
            or ledger.db.execute("PRAGMA foreign_key_check").fetchone() is not None):
        raise Rejected("Shared ledger failed integrity verification.")
    root = private_root(config.state)
    index = root / "observations.sqlite3"
    require_private(index, stat.S_IFREG)
    with closing(sqlite3.connect(index.as_uri() + "?mode=rw", uri=True)) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        store = CaptureStore(root, db, config.manifest)
        require_source(ledger, store, config, plan, now)
        # Move the manifest first. A crash before clearing the incident leaves dispatch closed.
        active = db.execute("SELECT manifest FROM partition_binding WHERE partition=?", (PARTITION,)).fetchone()
        if active == (plan.predecessor,):
            bind_manifest(store, Transition(plan.predecessor, config.manifest.sha256, stamp(now), maintenance_id),
                          ledger, expected_incident=INCIDENT)
        elif (active != (config.manifest.sha256,) or db.execute(
                "SELECT previous,approval FROM manifest_history WHERE manifest=?", active,
        ).fetchone() != (plan.predecessor, maintenance_id)):
            raise Rejected("Unexpected recovery manifest succession.")
        else:
            store.verify(ledger)
    evidence = {"incident": INCIDENT, "attempts": plan.attempts, "receipt_sha256": plan.receipt_hashes,
                "predecessor": plan.predecessor, "configuration_sha256": config.pin,
                "validated_at": stamp(plan.validated_at), "resolved_at": stamp(now), "approval": maintenance_id}
    with ledger.db:
        ledger.db.execute("BEGIN IMMEDIATE")
        ledger.db.execute("CREATE TABLE IF NOT EXISTS prospective_recovery_resolutions "
                          "(plan TEXT PRIMARY KEY, successor TEXT NOT NULL, evidence TEXT NOT NULL)")
        for action in ("UPDATE", "DELETE"):
            ledger.db.execute(f"CREATE TRIGGER IF NOT EXISTS recovery_resolution_no_{action.lower()} "
                              f"BEFORE {action} ON prospective_recovery_resolutions "
                              "BEGIN SELECT RAISE(ABORT,'Recovery resolutions are immutable'); END")
        ledger.db.execute("INSERT INTO prospective_recovery_resolutions VALUES (?,?,?)",
                          (plan.pin, config.manifest.sha256, canonical_json(evidence)))
        if ledger.db.execute("UPDATE prospective_control SET incident=NULL WHERE id=1 AND fenced=1 AND incident=?",
                             (INCIDENT,)).rowcount != 1:
            raise Rejected("Incident changed before resolution.")
