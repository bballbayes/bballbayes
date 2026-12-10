"""Prepare and, after explicit owner authorization, capture historical boxes and rosters."""

import argparse
from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import tempfile
import time

from scripts.cbbd_cache import CbbdCache, canonical_json, require_private
from scripts.check_cbbd_coverage import API_ORIGIN, MILLISECOND, RESULT_CAP, CbbdClient, fetch_season, valid_id
from scripts.s05r_acquire import (
    BOX_CAP, PLAYER_BOX, RIGHTS_VERSION, ROSTER, Stop, footprint, parse_time, request_data,
    storage_room, utc_now,
)
from scripts.s05r_preflight import PROJECT_ATTEMPT_LIMIT, check_info, next_reset, open_ledger, serial_pilot
from scripts.s05r_qualify import checked_manifest, load_hashed


YEARS = tuple(range(2017, 2026))
PACKAGE = "S05R.02-historical"
ATTEMPT_LIMIT = 5_000
WORKSPACE_LIMIT = 10 * 1024**3
RAW_LIMIT = WORKSPACE_LIMIT - 512 * 1024**2
PLAN_SCHEMA = "s05r-historical-plan-v1"
STATUS = "/info"


def private_workspace(path, *, create=False):
    root = path.expanduser().resolve()
    for parent in (root, *root.parents):
        marker = parent / ".git"
        if marker.is_file() or (marker / "HEAD").is_file():
            raise Stop("Keep historical data outside Git worktrees.")
    if create:
        root.mkdir(mode=0o700, exist_ok=True)
    require_private(root, stat.S_IFDIR)
    return root


def immutable_json(path, value):
    payload = (canonical_json(value) + "\n").encode()
    digest = sha256(payload).hexdigest()
    if path.exists():
        load_hashed(path, digest)
    else:
        with tempfile.NamedTemporaryFile(dir=path.parent) as output:
            output.write(payload)
            output.flush()
            os.fsync(output.fileno())
            try:
                os.link(output.name, path)
            except FileExistsError:
                load_hashed(path, digest)
    return digest


def pilot_inputs(ledger_dir):
    summary, digest = checked_manifest(ledger_dir, "acquisition")
    result = []
    for row in summary["captures"]:
        endpoint, params = row["endpoint"], row["params"]
        if endpoint not in (PLAYER_BOX, ROSTER):
            continue
        if set(params) != {"season", "team"} or params["season"] not in YEARS:
            raise Stop("Pilot reference is not an approved season/team capture.")
        if row["outcome"] != "accepted" or Path(row["path"]).parent != Path("raw"):
            raise Stop("Pilot reference is not an accepted immutable raw response.")
        data, size = load_hashed(ledger_dir / row["path"], row["sha256"])
        if len(data) != row["rows"] or size != row["decoded_bytes"]:
            raise Stop("Pilot capture disagrees with its private manifest.")
        validate_rows(endpoint, params, {str(item["teamId"]): params["team"] for item in data}, data)
        if endpoint == ROSTER and len(data) == 1:
            row = dict(row, team_id=data[0]["teamId"])
        result.append({key: row[key] for key in (
            "endpoint", "params", "path", "sha256", "rows", "captured_at_utc", "team_id",
        ) if key in row})
    return digest, result


def freeze_season(cache, client, year):
    start = len(client.captures)
    directory = client.get("/teams", season=year)
    games = fetch_season(client, "/games", year)
    team_boxes = fetch_season(client, "/games/teams", year)
    if any(row.get("season") != year for row in (*games, *team_boxes)):
        raise Stop("Reference response included an unexpected season.")
    finals = {}
    team_names = {}
    for row in directory:
        if valid_id(row.get("id")) and row.get("school"):
            team_names[row["id"]] = row["school"]
    for game in games:
        if game.get("status") != "final" or not valid_id(game.get("id")):
            continue
        existing = finals.setdefault(game["id"], game)
        if existing != game:
            raise Stop("Conflicting frozen schedule finals require review.")
        for side in ("home", "away"):
            team_id = game.get(f"{side}TeamId")
            if valid_id(team_id):
                team_names.setdefault(team_id, game.get(f"{side}Team"))
    aliases = Counter(name.casefold() for name in team_names.values() if isinstance(name, str) and name.strip())
    programs = {str(team_id): name if isinstance(name, str) and aliases[name.casefold()] == 1 else None
                for team_id, name in team_names.items()}
    pins = []
    for capture_id, endpoint, count in client.captures[start:]:
        params, received, digest = cache.connection.execute(
            "SELECT params_json, retrieved_at_utc, payload_sha256 FROM captures "
            "WHERE id=? AND source=? AND endpoint=?", (capture_id, API_ORIGIN, endpoint),
        ).fetchone()
        pins.append({"id": capture_id, "endpoint": endpoint, "params_json": params,
                     "retrieved_at_utc": received, "sha256": digest,
                     "used_for_reference": endpoint == "/teams" or count < RESULT_CAP})
    return {"captures": pins, "programs": programs, "finals": len(finals)}


def draft(workspace, ledger, cache_dir):
    # Access only the approved historical inputs. The owner can reproduce the plan with the same cache.
    with closing(CbbdCache(cache_dir, offline=True)) as cache:
        client = CbbdClient("", cache, offline=True)
        seasons = {str(year): freeze_season(cache, client, year) for year in YEARS}
    pilot_digest, sources = pilot_inputs(ledger)
    plan = {"schema": PLAN_SCHEMA, "seasons": seasons, "pilot_manifest_sha256": pilot_digest,
            "pilot_captures": sources, "attempt_limit": ATTEMPT_LIMIT, "workspace_limit": WORKSPACE_LIMIT}
    path = workspace / "historical-plan.json"
    digest = immutable_json(path, plan)
    immutable_json(workspace / "owner-approval.example.json", {
        "authorize": None, "plan_sha256": digest, "approved_utc_date": None, "quota_month_utc": None,
        "terms_effective_date": RIGHTS_VERSION, "core_endpoints_confirmed": None,
        "other_account_clients_paused": None, "licensee": None, "accounting_evidence": None,
        "additional_cost_usd": 0, "approved_attempts": ATTEMPT_LIMIT, "approved_workspace_bytes": WORKSPACE_LIMIT,
        "dashboard_remaining_metered_calls": None, "nonledger_project_attempts_upper_bound": None,
        "other_project_commitments_upper_bound": None, "other_shared_metered_commitments_upper_bound": None,
    })
    print(f"Frozen private plan SHA-256 {digest}")
    print(f"Planned initial queries: {sum(1 for _ in base_queries())}. Reused pilot captures: {len(sources)}.")
    print("Ending year | Provider final games | Program IDs")
    for year, season in seasons.items():
        print(year, season["finals"], len(season["programs"]), sep=" | ")


def read_plan(workspace):
    path = workspace / "historical-plan.json"
    require_private(path, stat.S_IFREG)
    body = path.read_bytes()
    plan = json.loads(body)
    if (plan.get("schema") != PLAN_SCHEMA or plan.get("attempt_limit") != ATTEMPT_LIMIT
            or plan.get("workspace_limit") != WORKSPACE_LIMIT
            or set(plan.get("seasons", {})) != {str(year) for year in YEARS}):
        raise Stop("Unexpected historical plan scope or resource ceilings.")
    return plan, sha256(body).hexdigest()


def box_query(year, start, stop):
    return PLAYER_BOX, {"season": year, "startDateRange": start.isoformat(timespec="milliseconds"),
                        "endDateRange": (stop - MILLISECOND).isoformat(timespec="milliseconds")}


def base_queries():
    for year in YEARS:
        dates = [datetime(year - (month >= 7), month, day, tzinfo=timezone.utc)
                 for month in (*range(7, 13), *range(1, 7)) for day in (1, 16)]
        dates.append(datetime(year, 7, 1, tzinfo=timezone.utc))
        for start, stop in zip(dates, dates[1:]):
            yield box_query(year, start, stop)
        yield ROSTER, {"season": year}


def split_window(params):
    start = parse_time(params["startDateRange"])
    end = parse_time(params["endDateRange"]) + MILLISECOND
    midpoint = start + MILLISECOND * ((end - start) // MILLISECOND // 2)
    if midpoint <= start:
        raise Stop("A one-millisecond window still exceeds the provider or body cap.")
    return [box_query(params["season"], start, midpoint), box_query(params["season"], midpoint, end)]


def validate_rows(endpoint, params, programs, rows):
    year = params["season"]
    if (year not in YEARS or not isinstance(rows, list)
            or any(not isinstance(row, dict) or type(row.get("season")) is not int
                   or row["season"] != year for row in rows)):
        raise Stop("Unexpected response scope. Leave the body private for custodian review.")
    requested_team = params.get("team")
    team_ids = set()
    for row in rows:
        team_id = row.get("teamId")
        players = row.get("players")
        if not valid_id(team_id) or not isinstance(players, list) or any(not isinstance(p, dict) for p in players):
            raise Stop("Unexpected historical team or player envelope.")
        if requested_team is not None and (
            programs.get(str(team_id)) != requested_team or row.get("team") != requested_team
        ):
            raise Stop("Response team differs from the reviewed requested team.")
        if endpoint == PLAYER_BOX:
            if not valid_id(row.get("gameId")):
                raise Stop("Invalid historical player-box game ID.")
            if "startDateRange" in params:
                tip = parse_time(row.get("startDate"))
                if tip is None or not parse_time(params["startDateRange"]) <= tip <= parse_time(params["endDateRange"]):
                    raise Stop("Historical player box falls outside its approved date window.")
        team_ids.add(team_id)
    if endpoint == PLAYER_BOX and len(rows) > BOX_CAP:
        raise Stop("Unexpected player-box provider cap.")
    return {"rows": len(rows), **({"returned_team_ids": sorted(team_ids)} if endpoint == ROSTER else {})}


def query_key(endpoint, params):
    return endpoint, canonical_json(params)


def read_attempts(db):
    rows = db.execute(
        "SELECT id, quota_month, endpoint, params_json, result_json FROM requests "
        "WHERE work_package=? ORDER BY id", (PACKAGE,),
    ).fetchall()
    history = {}
    for number, month, endpoint, params, metadata in rows:
        if metadata is None:
            raise Stop(f"Attempt {number} was interrupted. Review and mark it before resuming.")
        result = json.loads(metadata)
        if result["outcome"] not in ("accepted", "verified", "transient", "interrupted", "oversized", "saturated"):
            raise Stop(f"Attempt {number} requires custodian review before resuming.")
        history.setdefault((endpoint, params), []).append(result | {"id": number, "month": month})
    return history, len(rows)


def pending_queries(plan, history):
    tasks = list(base_queries())
    seen = set()
    pending = []
    pilot_rosters = {(row["params"]["season"], row["team_id"]) for row in plan["pilot_captures"]
                     if row["endpoint"] == ROSTER and "team_id" in row}
    for endpoint, params in tasks:
        identity = query_key(endpoint, params)
        if identity in seen:
            raise Stop("Duplicate historical query in the frozen plan.")
        seen.add(identity)
        accepted = history.get(identity, [])
        last = accepted[-1] if accepted else None
        if last is None or last["outcome"] in ("transient", "interrupted"):
            if len(accepted) >= 2:
                raise Stop("The single retry permitted for a query has been spent.")
            pending.append((endpoint, params))
            continue
        if endpoint == PLAYER_BOX and last["outcome"] in ("saturated", "oversized"):
            tasks.extend(split_window(params))
        elif endpoint == ROSTER and "team" not in params:
            year = params["season"]
            covered = set(last.get("returned_team_ids", ()))
            covered.update(team for season, team in pilot_rosters if season == year)
            programs = plan["seasons"][str(year)]["programs"]
            tasks.extend((ROSTER, {"season": year, "team": name})
                         for team, name in sorted(programs.items(), key=lambda pair: int(pair[0]))
                         if name is not None and int(team) not in covered)
        elif last["outcome"] != "accepted":
            raise Stop("A targeted roster response could not be recovered safely.")
    if set(history) - seen - {(STATUS, "{}")}:
        raise Stop("Ledger contains a query outside the frozen historical plan.")
    return pending


def verify_artifacts(workspace, history):
    for evidence in history.values():
        for row in evidence:
            if row["outcome"] in ("accepted", "saturated"):
                if row["path"] != f"raw/{row['id']}.json":
                    raise Stop("Accepted historical response has an unexpected path.")
                load_hashed(workspace / row["path"], row["sha256"])


def verify_reference_pins(cache_dir, plan):
    with closing(CbbdCache(cache_dir, offline=True)) as cache:
        for year, season in plan["seasons"].items():
            for pin in season["captures"]:
                if (json.loads(pin["params_json"]).get("season") != int(year)
                        or pin["endpoint"] not in ("/teams", "/games", "/games/teams")):
                    raise Stop("Frozen reference pin is outside the historical job.")
                raw = cache.connection.execute(
                    "SELECT c.params_json,c.retrieved_at_utc,c.payload_sha256,p.body "
                    "FROM captures c JOIN payloads p ON p.sha256=c.payload_sha256 "
                    "WHERE c.id=? AND c.endpoint=? AND c.source=? AND c.method='GET'",
                    (pin["id"], pin["endpoint"], API_ORIGIN),
                ).fetchone()
                if (raw is None or raw[:3] != (pin["params_json"], pin["retrieved_at_utc"], pin["sha256"])
                        or sha256(raw[3]).hexdigest() != pin["sha256"]):
                    raise Stop("A frozen historical reference could not be verified.")


def authorize(path, digest, now):
    require_private(path, stat.S_IFREG)
    owner = json.loads(path.read_bytes())
    if (owner.get("authorize") != "execute historical player-box and roster acquisition"
            or owner.get("plan_sha256") != digest
            or owner.get("approved_utc_date") != now.date().isoformat()
            or owner.get("quota_month_utc") != now.strftime("%Y-%m")
            or owner.get("terms_effective_date") != RIGHTS_VERSION
            or owner.get("core_endpoints_confirmed") is not True
            or owner.get("other_account_clients_paused") is not True
            or not isinstance(owner.get("licensee"), str) or not owner["licensee"].strip()
            or not isinstance(owner.get("accounting_evidence"), str) or not owner["accounting_evidence"].strip()
            or type(owner.get("additional_cost_usd")) is not int or owner["additional_cost_usd"] != 0):
        raise Stop("Dated owner execution approval and budget evidence for this exact plan are required.")
    amounts = ("approved_attempts", "approved_workspace_bytes", "dashboard_remaining_metered_calls",
               "nonledger_project_attempts_upper_bound", "other_project_commitments_upper_bound",
               "other_shared_metered_commitments_upper_bound")
    expected = set(amounts) | {
        "authorize", "plan_sha256", "approved_utc_date", "quota_month_utc", "terms_effective_date",
        "core_endpoints_confirmed", "other_account_clients_paused", "licensee", "accounting_evidence",
        "additional_cost_usd",
    }
    if set(owner) != expected:
        raise Stop("Unexpected owner-approval keys. Keep credentials out of evidence files.")
    if any(type(owner.get(field)) is not int or owner[field] < 0 for field in amounts):
        raise Stop("Approval must state nonnegative integer caps, balances and commitments.")
    if not (0 < owner["approved_attempts"] <= ATTEMPT_LIMIT
            and 0 < owner["approved_workspace_bytes"] <= WORKSPACE_LIMIT
            and owner["dashboard_remaining_metered_calls"] <= 500_000):
        raise Stop("Approval exceeds the proposed job limits or advertised shared allowance.")
    return owner


def gate(db, now, owner, count, pending, status_due):
    reserved = owner["approved_attempts"] - count
    if reserved < len(pending) + status_due:
        raise Stop("Remaining planned work exceeds the approved job attempt allowance.")
    project_month = db.execute("SELECT COUNT(*) FROM requests WHERE quota_month=?",
                               (now.strftime("%Y-%m"),)).fetchone()[0]
    if (project_month + owner["nonledger_project_attempts_upper_bound"]
            + owner["other_project_commitments_upper_bound"] + reserved > PROJECT_ATTEMPT_LIMIT):
        raise Stop("Remaining job reservation exceeds the project attempt allowance.")
    if owner["dashboard_remaining_metered_calls"] < reserved + owner["other_shared_metered_commitments_upper_bound"]:
        raise Stop("Shared dashboard balance cannot cover the reservation and commitments.")


def bind_job(db, digest):
    with db:
        db.execute("CREATE TABLE IF NOT EXISTS acquisition_plan_binding "
                   "(work_package TEXT PRIMARY KEY, plan_sha256 TEXT NOT NULL)")
        db.execute("INSERT OR IGNORE INTO acquisition_plan_binding VALUES(?,?)", (PACKAGE, digest))
        if db.execute("SELECT plan_sha256 FROM acquisition_plan_binding WHERE work_package=?",
                      (PACKAGE,)).fetchone() != (digest,):
            raise Stop("Ledger is already bound to a different historical plan.")


def run(db, workspace, ledger_dir, plan, digest, owner, key):
    if not key or any(not 33 <= ord(char) <= 126 for char in key):
        raise Stop("No usable CBBD_API_KEY in this process.")
    pilot_digest, sources = pilot_inputs(ledger_dir)
    if pilot_digest != plan["pilot_manifest_sha256"] or sources != plan["pilot_captures"]:
        raise Stop("Frozen pilot evidence changed.")
    bind_job(db, digest)
    history, count = read_attempts(db)
    pending = pending_queries(plan, history)
    verify_artifacts(workspace, history)
    now = utc_now()
    month = now.strftime("%Y-%m")
    if owner["approved_utc_date"] != now.date().isoformat() or owner["quota_month_utc"] != month:
        raise Stop("Refresh the owner approval after UTC date or quota-month rollover.")
    if not pending:
        print("All queries complete. No requests issued.")
        return
    statuses = [row for row in history.get((STATUS, "{}"), ()) if row["month"] == month]
    gate(db, now, owner, count, pending, not statuses)
    workspace_cap = owner["approved_workspace_bytes"]
    if shutil.disk_usage(workspace).free < max(0, workspace_cap - footprint(workspace)):
        raise Stop("Private filesystem cannot accommodate the approved workspace.")
    raw = workspace / "raw"
    raw.mkdir(mode=0o700, exist_ok=True)
    require_private(raw, stat.S_IFDIR)
    raw_cap = min(RAW_LIMIT, workspace_cap)
    storage_room(workspace, raw, workspace_limit=workspace_cap, raw_limit=raw_cap)
    evidence = canonical_json(owner) + "\n"
    if key in evidence:
        raise Stop("Remove credential material from the approval evidence.")
    evidence_hash = sha256(evidence.encode()).hexdigest()
    immutable_json(workspace / f"approval-{evidence_hash}.json", owner)
    if not statuses:
        if check_info(db, key, work_package=PACKAGE) != "verified":
            raise Stop("Historical account preflight failed. Inspect the private ledger.")
        history, count = read_attempts(db)
        statuses = [row for row in history[(STATUS, "{}")] if row["month"] == month]
    account = statuses[-1]["account"]
    reset = parse_time(account["reset_at_utc"])
    if account["tier"] != "Tier 6" or reset != next_reset(now):
        raise Stop("Historical job requires verified Tier 6 and current UTC reset.")
    data_in_month = [row for (endpoint, _), rows in history.items() if endpoint != STATUS
                     for row in rows if row["month"] == month and row["id"] > statuses[-1]["id"]]
    bounds = [row["remaining_bound"] for row in data_in_month if "remaining_bound" in row]
    # Every reservation after the account check may have been charged, even an interrupted one.
    remaining_after_reservations = account["remaining_calls"] - len(data_in_month)
    balance = min(owner["dashboard_remaining_metered_calls"], remaining_after_reservations, *bounds)
    while pending:
        if utc_now().date() != now.date():
            raise Stop("The UTC approval date rolled over. Refresh the owner evidence to resume.")
        if count + len(pending) > owner["approved_attempts"]:
            raise Stop("Expanded split/fallback plan exceeds the remaining job allowance.")
        if balance < owner["approved_attempts"] - count + owner["other_shared_metered_commitments_upper_bound"]:
            raise Stop("Verified shared balance fell below the remaining reservation.")
        endpoint, params = pending[0]
        programs = plan["seasons"][str(params["season"])]["programs"]
        time.sleep(2 if history.get(query_key(endpoint, params)) else 1)
        if utc_now().date() != now.date():
            raise Stop("The UTC approval date rolled over. Refresh the owner evidence to resume.")
        result = request_data(
            db, workspace, raw, endpoint, params, key, None, balance, account["monthly_limit"], reset,
            evidence_hash, work_package=PACKAGE, workspace_limit=workspace_cap,
            raw_limit=raw_cap, reset_buffer=timedelta(minutes=4),
            split_large=endpoint == PLAYER_BOX or "team" not in params,
            validate=lambda body: validate_rows(endpoint, params, programs, json.loads(body)),
        )
        if result["outcome"] not in ("accepted", "saturated", "oversized", "transient"):
            raise Stop("Historical transport stopped. Inspect the private ledger.")
        balance = result["remaining_bound"]
        history, count = read_attempts(db)
        pending = pending_queries(plan, history)
    print("Historical captures complete. Run the separate offline audit before drawing conclusions.")


def mark_interrupted(db, digest, request_id):
    bind_job(db, digest)
    row = db.execute(
        "SELECT endpoint, params_json FROM requests WHERE id=? AND work_package=? "
        "AND result_json IS NULL AND metered=1", (request_id, PACKAGE),
    ).fetchone()
    if row is None or json.loads(row[1]).get("season") not in YEARS:
        raise Stop("Only a reserved, interrupted historical data attempt can be marked.")
    with db:
        db.execute("UPDATE requests SET result_json=? WHERE id=? AND result_json IS NULL",
                   (canonical_json({"outcome": "interrupted", "owner_reviewed_at_utc": utc_now().isoformat()}),
                    request_id))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "execute", "mark-interrupted"))
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--ledger-dir", type=Path, required=True)
    parser.add_argument("--cache-dir", type=Path)
    parser.add_argument("--approval", type=Path)
    parser.add_argument("--request-id", type=int)
    args = parser.parse_args()
    os.umask(0o077)
    key = os.environ.pop("CBBD_API_KEY", "")
    try:
        workspace = private_workspace(args.workspace, create=args.action == "prepare")
        ledger = private_workspace(args.ledger_dir)
        if workspace == ledger or workspace.is_relative_to(ledger) or ledger.is_relative_to(workspace):
            raise Stop("Use a historical workspace separate from the shared request ledger.")
        if args.action == "prepare":
            if args.cache_dir is None:
                parser.error("Provide --cache-dir for the offline plan.")
            draft(workspace, ledger, args.cache_dir)
            return
        plan, digest = read_plan(workspace)
        if args.action == "execute":
            if args.approval is None or args.approval.parent.resolve() != workspace:
                raise Stop("Provide the owner approval file from the private historical workspace.")
            if args.cache_dir is None:
                parser.error("Provide --cache-dir to verify the frozen reference pins.")
            owner = authorize(args.approval, digest, utc_now())
            verify_reference_pins(args.cache_dir, plan)
            operation = lambda db: run(db, workspace, ledger, plan, digest, owner, key)
        else:
            if args.request_id is None:
                parser.error("Provide the explicitly reviewed request ID.")
            operation = lambda db: mark_interrupted(db, digest, args.request_id)
        with serial_pilot(ledger), closing(open_ledger(ledger)) as db:
            operation(db)
    except (Stop, OSError, ValueError, KeyError, TypeError, sqlite3.Error) as error:
        # Files and provider content stay private. Only explicitly curated stop messages are emitted.
        message = str(error) if isinstance(error, Stop) else "Private historical input, ledger or storage failed validation."
        parser.exit(1, f"Historical job stopped. {message}\n")


if __name__ == "__main__":
    main()
