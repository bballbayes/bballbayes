"""Single-tick and finite manual-canary orchestration for the production broker."""

from scripts.prospective.configuration import check_canary
from scripts.prospective.contracts import INFO, Rejected, parse_stamp
from scripts.prospective.dispatcher import Dispatcher
from scripts.prospective.monitoring import last_health, report
from scripts.s05r_preflight import PROJECT_ATTEMPT_LIMIT
from scripts.prospective.queue import RUN_ATTEMPTS, RUN_SECONDS
from scripts.prospective.recovery import check_renewal_history, check_resolution, recovery_slots, require_source


def run_work(ledger, store, config, authorization, transport, clock, wait, *, recovery=None):
    approved = authorization()
    if approved.mode != "shadow":
        check_canary(config, approved.begin, approved.permit.expires, approved.permit, approved.budget)

    if approved.mode == "recovery":
        if recovery is None:
            raise Rejected("Recovery requires an owner-pinned evidence plan.")
        recovery.check_activation(approved, config)
        check_resolution(ledger, config, recovery)
        if approved.execution_code_sha256 is not None:
            ledger.guard(clock().now)
            check_renewal_history(ledger, config, recovery, approved)

    def current_permit():
        present = authorization()
        if present != approved:
            raise Rejected("Owner activation changed during the bounded run.")
        return present.permit

    dispatcher = Dispatcher(ledger, store, transport, clock, current_permit, approved.budget,
                            execution_code_sha256=approved.execution_code_sha256)
    if not clock().trusted:
        raise Rejected("A verified host clock is required for dispatch.")
    previous = last_health(store.root)
    today = clock().now.date().isoformat()
    audit = (previous or {}).get("last_audit") is None or previous["last_audit"][:10] != today
    ledger.fence()
    dispatcher.recover(audit=audit)
    if ledger.incident():
        return report(store, ledger, clock().now, approved.budget,
                      previous=previous, audited=audit, status="incident", capacity=approved.permit.workspace_bytes)
    reading = dispatcher.check()
    deadline = reading.elapsed + RUN_SECONDS
    if approved.mode != "shadow":
        deadline = min(deadline, reading.elapsed + (
            approved.permit.expires - reading.now - reading.uncertainty).total_seconds())
        if approved.mode == "recovery":
            require_source(ledger, store, config, recovery, reading.now, execution_expires=approved.permit.expires)
        status = canary(dispatcher, config, approved, clock, wait, deadline)
    else:
        status = shadow_tick(dispatcher, config, approved, clock, wait, deadline)
    return report(store, ledger, clock().now, approved.budget, previous=previous, audited=audit, status=status,
                  capacity=approved.permit.workspace_bytes,
                  recovery=approved.mode == "recovery")


def shadow_tick(dispatcher, config, approved, clock, wait, deadline):
    ledger = dispatcher.ledger
    store = dispatcher.store
    account = dispatcher.probe_slot()
    account_attempts = 0
    if store.queue.disposition(account.id) in {"interrupted", "retries-exhausted", "retry-window-expired"}:
        account = dispatcher.probe_slot(recovery=True)
    if store.queue.disposition(account.id) != "verified":
        dispatcher.add(account)
        if not store.queue.ready(account.id, clock().now):
            return "account-waiting"
        reserve = ledger.reserve(approved.budget, clock().now, 1, 0, config.manifest.sha256)
        try:
            account_attempts = int(send_with_pacing(dispatcher, reserve, account, wait, deadline))
        finally:
            ledger.release(reserve)
        if store.queue.disposition(account.id) != "verified":
            return "account-unverified"
    dispatcher.plan_tick(approved.begin, config.active_start, config.active_stop)
    return shadow(dispatcher, config, approved, clock, wait, deadline, RUN_ATTEMPTS - account_attempts)


def send_with_pacing(dispatcher, reservation, slot, wait, deadline):
    reading = dispatcher.check()
    delay = dispatcher.pacing_delay(reading)
    if delay > 0:
        if reading.elapsed + delay >= deadline:
            return False
        wait(delay)
    dispatcher.send(reservation, slot, deadline=deadline)
    return True


def reserve_capacity(ledger, budget, now):
    issued, job = ledger.month_counts(budget.month)
    reserved, metered = ledger.reserved(budget.month)
    shared = ledger.shared_remaining(budget, now) - metered - budget.outside_metered
    project = PROJECT_ATTEMPT_LIMIT - issued - reserved - budget.outside_project - budget.nonledger_attempts
    return max(0, min(shared, project, budget.job_limit - job - reserved, RUN_ATTEMPTS))


def shadow(dispatcher, config, approved, clock, wait, deadline, remaining):
    now = clock().now
    if not dispatcher.queue.pending(now, limit=1):
        return "idle"
    budget = approved.budget
    capacity = min(remaining, reserve_capacity(dispatcher.ledger, budget, now))
    if not capacity:
        return "budget-paused"
    reservation = dispatcher.ledger.reserve(budget, now, capacity, capacity, config.manifest.sha256)
    try:
        dispatcher.run(reservation, wait, deadline=deadline)
    finally:
        dispatcher.ledger.release(reservation)
    return "incident" if dispatcher.ledger.incident() else "tick-complete"


def canary(dispatcher, config, approved, clock, wait, deadline):
    """Only the frozen, ordered explicit legs, with no scheduling or expansion."""
    legs = recovery_slots(config, approved)
    for position, (index, slot) in enumerate(legs):
        is_probe = slot.request.route == INFO
        completed = "verified" if is_probe else "captured"
        disposition = dispatcher.queue.disposition(slot.id)
        if disposition != completed:
            if disposition is not None or dispatcher.ledger.incident() or clock().elapsed >= deadline - 2:
                return "canary-stopped"
            dispatcher.add(slot)
            reading = clock()
            if not dispatcher.queue.ready(slot.id, reading.now):
                return "canary-waiting"
            _, issued = dispatcher.ledger.month_counts(approved.budget.month)
            reserved, _ = dispatcher.ledger.reserved(approved.budget.month)
            if (issued + reserved + len(legs) - position > approved.budget.job_limit
                    or (not is_probe and not reserve_capacity(dispatcher.ledger, approved.budget, reading.now))):
                return "budget-paused"
            reservation = dispatcher.ledger.reserve(approved.budget, reading.now, 1, int(not is_probe),
                                                    config.manifest.sha256, execution_code_sha256=approved.execution_code_sha256)
            try:
                if not send_with_pacing(dispatcher, reservation, slot, wait, deadline):
                    return "canary-waiting"
            finally:
                dispatcher.ledger.release(reservation)
            if dispatcher.queue.disposition(slot.id) != completed:
                return "canary-incomplete"
        history = dispatcher.ledger.attempts(slot.id)
        if not history or history[-1][1] is None:
            raise Rejected("Canary disposition lacks a completed ledger attempt.")
        attempt, result = history[-1]
        if is_probe:
            observed = dispatcher.ledger.db.execute(
                "SELECT observed FROM prospective_balances WHERE request_id=?", (attempt,),
            ).fetchone()
            if (result["outcome"] != "verified" or observed != (result["received"],)
                    or not approved.begin <= parse_stamp(observed[0]) <= clock().now
                    or parse_stamp(observed[0]) >= approved.permit.expires):
                raise Rejected("Canary requires its own verified account evidence within the approval.")
        if index == 1:
            for game_id, home, away in config.canary_games:
                game = dispatcher.store.game(game_id, schedule_attempt=attempt)
                if game is None or game.status != "final" or (game.home, game.away) != (home, away):
                    return "canary-schedule-mismatch"
    return "canary-complete"
