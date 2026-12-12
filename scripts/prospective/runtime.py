"""Single-tick and finite manual-canary orchestration for the production broker."""

from scripts.prospective.contracts import INFO, Rejected, Request
from scripts.prospective.dispatcher import Dispatcher
from scripts.prospective.monitoring import last_health, report
from scripts.s05r_preflight import PROJECT_ATTEMPT_LIMIT
from scripts.prospective.queue import RUN_ATTEMPTS, RUN_SECONDS, SCHEDULE, Slot


def run_work(ledger, store, config, authorization, transport, clock, wait):
    approved = authorization()

    def current_permit():
        present = authorization()
        if present != approved:
            raise Rejected("Owner activation changed during the bounded run.")
        return present.permit

    dispatcher = Dispatcher(ledger, store, transport, clock, current_permit, approved.budget)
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
    began = clock().elapsed
    account = dispatcher.probe_slot()
    account_attempts = 0
    if store.queue.disposition(account.id) in {"interrupted", "retries-exhausted", "retry-window-expired"}:
        account = dispatcher.probe_slot(recovery=True)
    if store.queue.disposition(account.id) != "verified":
        dispatcher.add(account)
        if not store.queue.ready(account.id, clock().now):
            return report(store, ledger, clock().now, approved.budget,
                          previous=previous, audited=audit, status="account-waiting", capacity=approved.permit.workspace_bytes)
        reserve = ledger.reserve(approved.budget, clock().now, 1, 0, config.manifest.sha256)
        try:
            account_attempts = int(send_with_pacing(dispatcher, reserve, account, wait, began + RUN_SECONDS))
        finally:
            ledger.release(reserve)
        if store.queue.disposition(account.id) != "verified":
            return report(store, ledger, clock().now, approved.budget,
                          previous=previous, audited=audit, status="account-unverified", capacity=approved.permit.workspace_bytes)
    if approved.mode == "canary":
        status = canary(dispatcher, config, approved, clock, wait, began + RUN_SECONDS)
    else:
        dispatcher.plan_tick(approved.begin, config.active_start, config.active_stop)
        status = shadow(dispatcher, config, approved, clock, wait, began + RUN_SECONDS,
                        RUN_ATTEMPTS - account_attempts)
    return report(store, ledger, clock().now, approved.budget, previous=previous, audited=audit, status=status,
                  capacity=approved.permit.workspace_bytes)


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
    legs = (*config.requests, Request(INFO))
    for index, request in enumerate(legs):
        is_closing_probe = request.route == INFO
        completed = "verified" if is_closing_probe else "captured"
        slot = Slot.create(request, approved.begin, SCHEDULE,
                           series=f"canary-{config.pin}-{approved.identity}-{index}")
        slot = Slot(slot.id, slot.due, approved.permit.expires, slot.priority, request, 0, False)
        disposition = dispatcher.queue.disposition(slot.id)
        if disposition == completed:
            continue
        if disposition is not None or dispatcher.ledger.incident() or clock().elapsed >= deadline - 2:
            return "canary-stopped"
        dispatcher.add(slot)
        reading = clock()
        if not dispatcher.queue.ready(slot.id, reading.now):
            return "canary-waiting"
        if not is_closing_probe and not reserve_capacity(dispatcher.ledger, approved.budget, reading.now):
            return "budget-paused"
        reservation = dispatcher.ledger.reserve(approved.budget, reading.now, 1, int(not is_closing_probe),
                                                config.manifest.sha256)
        try:
            if not send_with_pacing(dispatcher, reservation, slot, wait, deadline):
                return "canary-waiting"
        finally:
            dispatcher.ledger.release(reservation)
        if dispatcher.queue.disposition(slot.id) != completed:
            return "canary-incomplete"
    return "canary-complete"
