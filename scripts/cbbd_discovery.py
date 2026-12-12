"""Issue the single owner-approved CBBD discovery request from the legacy ledger."""

import argparse
from contextlib import closing
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import stat

from scripts.cbbd_cache import CacheError, canonical_json, require_private
from scripts.check_cbbd_coverage import MILLISECOND, RESULT_CAP, valid_id
from scripts.prospective.contracts import GAME_STATUSES, decode_json, stamp
from scripts.s05r_acquire import RIGHTS_VERSION, Stop, bound, parse_time, read_private, request_data, utc_now
from scripts.s05r_historical import immutable_json, private_workspace
from scripts.s05r_preflight import ACCOUNT_TIERS, PROJECT_ATTEMPT_LIMIT, next_reset, serial_pilot


WORK_PACKAGE = "S07.P03-discovery-2027-2026-12-06"
ENDPOINT = "/games"
SEASON = 2027
START = datetime(2026, 12, 6, tzinfo=timezone.utc)
END = START + timedelta(days=1)
RESET_BUFFER = timedelta(minutes=4)
PARAMS = {
    "season": SEASON,
    "startDateRange": START.isoformat(timespec="milliseconds"),
    "endDateRange": (END - MILLISECOND).isoformat(timespec="milliseconds"),
}
APPROVAL_FIELDS = {
    "authorize", "dashboard_observed_at_utc", "ledger_through_id", "dashboard_remaining_calls",
    "dashboard_total_api_calls", "unrecorded_attempts_upper_bound",
    "outstanding_project_commitments_upper_bound", "outstanding_shared_metered_commitments_upper_bound",
    "other_account_clients_paused", "tier", "terms_effective_date", "additional_cost_usd",
}


def quota(db, approval, now):
    observed = parse_time(approval.get("dashboard_observed_at_utc"))
    if (approval.keys() != APPROVAL_FIELDS or approval["authorize"] != WORK_PACKAGE
            or observed is None or observed.utcoffset() != timedelta(0)
            or observed.date() != now.date() or observed > now
            or approval["other_account_clients_paused"] is not True
            or approval["tier"] != "Tier 6" or approval["terms_effective_date"] != RIGHTS_VERSION
            or bound(approval, "additional_cost_usd") != 0):
        raise Stop("Current UTC dashboard evidence, rights, paused account clients and zero cost are required.")
    limit = ACCOUNT_TIERS[approval["tier"]][1]
    remaining = bound(approval, "dashboard_remaining_calls")
    dashboard_total = bound(approval, "dashboard_total_api_calls")
    if remaining > limit or dashboard_total < limit - remaining:
        raise Stop("The dashboard balance and API call tally are inconsistent.")
    month = now.strftime("%Y-%m")
    latest_id, attempts, unresolved = db.execute(
        "SELECT coalesce(max(id), 0), count(*), count(*) - count(result_json) "
        "FROM requests WHERE quota_month = ?", (month,),
    ).fetchone()
    if not latest_id or unresolved or latest_id != bound(approval, "ledger_through_id"):
        raise Stop("Reconcile the current ledger and all unresolved attempts with the dashboard.")
    prior = db.execute(
        "SELECT id, json_extract(result_json, '$.remaining_bound') FROM requests "
        "WHERE quota_month = ? AND json_type(result_json, '$.remaining_bound') = 'integer' "
        "ORDER BY id DESC LIMIT 1", (month,),
    ).fetchone()
    if prior is None or not 0 <= prior[1] <= limit:
        raise Stop("The ledger has no usable current-month balance bound.")
    last_stamp = db.execute("SELECT started_at_utc FROM requests WHERE id = ?", (latest_id,)).fetchone()[0]
    last_attempt = parse_time(last_stamp)
    if last_attempt is None or last_attempt > observed:
        raise Stop("The dashboard observation must cover the latest ledger attempt.")
    after_bound = db.execute(
        "SELECT count(*) FROM requests WHERE quota_month = ? AND id > ? AND metered = 1",
        (month, prior[0]),
    ).fetchone()[0]
    remaining = min(remaining, prior[1] - after_bound)
    nonledger = bound(approval, "unrecorded_attempts_upper_bound")
    project = bound(approval, "outstanding_project_commitments_upper_bound")
    shared = bound(approval, "outstanding_shared_metered_commitments_upper_bound")
    # Keep the full dashboard tally unless individual overlaps have been established.
    if attempts + dashboard_total + nonledger + project + 1 > PROJECT_ATTEMPT_LIMIT:
        raise Stop("The one-attempt reservation exceeds the project ceiling.")
    if remaining < shared + 1:
        raise Stop("The shared quota does not cover the request and outstanding commitments.")
    reset = next_reset(now)
    if now + RESET_BUFFER >= reset:
        raise Stop("The UTC quota month is too close to reset.")
    return remaining, limit, reset


def division_i_ids(body):
    reference = decode_json(body)
    if not isinstance(reference, dict) or reference.keys() != {str(SEASON)}:
        raise Stop("Membership evidence must contain ending year 2027 only.")
    entry = reference[str(SEASON)]
    if not isinstance(entry, dict) or entry.keys() != {"membership_source", "division_i_team_ids"}:
        raise Stop("Use a reviewed Division I membership source and its CBBD crosswalk.")
    source, ids = entry["membership_source"], entry["division_i_team_ids"]
    if (not isinstance(source, str) or not source.strip() or not isinstance(ids, list)
            or not all(map(valid_id, ids)) or len(set(ids)) != len(ids) or len(ids) < 3):
        raise Stop("The Division I membership evidence is incomplete or invalid.")
    return set(ids)


def validate_schedule(body, members, matchups):
    rows = decode_json(body)
    if not isinstance(rows, list) or len(rows) >= RESULT_CAP:
        raise Stop("Unexpected or saturated schedule response.")
    if any(not isinstance(row, dict) or type(row.get("season")) is not int
           or row["season"] != SEASON for row in rows):
        raise Stop("Unexpected schedule season. The response was not promoted.")
    tips = [parse_time(row.get("startDate")) for row in rows]
    if any(tip is None or not START <= tip < END for tip in tips):
        raise Stop("Schedule response falls outside the approved UTC day.")
    game_ids = set()
    candidates = []
    for row, tip in zip(rows, tips):
        game_id, home_id, away_id = (row.get(field) for field in ("id", "homeTeamId", "awayTeamId"))
        status, time_tbd = row.get("status"), row.get("startTimeTbd")
        if (not valid_id(game_id) or game_id in game_ids
                or not isinstance(status, str) or status not in GAME_STATUSES
                or type(time_tbd) is not bool):
            raise Stop("Unexpected schedule identifier, status or start-time flag.")
        game_ids.add(game_id)
        if (status != "final" or time_tbd or not valid_id(home_id) or not valid_id(away_id)
                or home_id == away_id or not {home_id, away_id} <= members):
            continue
        home, away = row.get("homeTeam"), row.get("awayTeam")
        if any(not isinstance(name, str) or not name.strip() or not name.isprintable()
               for name in (home, away)):
            raise Stop("A qualifying final is missing a printable team name.")
        candidates.append({
            "game_id": game_id, "home_team_id": home_id, "home_team": home,
            "away_team_id": away_id, "away_team": away,
            "start_time_utc": stamp(tip.astimezone(timezone.utc)),
        })
    matchups.extend(sorted(candidates, key=lambda game: (game["start_time_utc"], game["game_id"]))[:2])
    return {"rows": len(rows)}


def run(ledger_dir, key):
    root = private_workspace(ledger_dir)
    ledger = root / "requests.sqlite3"
    require_private(ledger, stat.S_IFREG)
    require_private(root / "pilot.lock", stat.S_IFREG)
    with serial_pilot(root), closing(sqlite3.connect(f"{ledger.as_uri()}?mode=rw", uri=True)) as db:
        db.execute("PRAGMA synchronous=FULL")
        if db.execute("SELECT 1 FROM sqlite_master WHERE name = 'prospective_ledger_schema'").fetchone():
            raise Stop("The discovery runner requires the existing legacy ledger.")
        if db.execute(
            "SELECT 1 FROM requests WHERE work_package = ? OR (endpoint = ? AND params_json = ?) LIMIT 1",
            (WORK_PACKAGE, ENDPOINT, canonical_json(PARAMS)),
        ).fetchone():
            raise Stop("The discovery attempt is already reserved. Review its private ledger disposition.")
        workspace = root / "discovery-2027-2026-12-06"
        require_private(workspace, stat.S_IFDIR)
        approval = decode_json(read_private(workspace / "approval.json"))
        if not isinstance(approval, dict):
            raise Stop("Invalid private discovery approval.")
        now = utc_now()
        remaining, limit, reset = quota(db, approval, now)
        membership = read_private(workspace / "membership.json")
        members = division_i_ids(membership)
        evidence = {"approval": approval, "membership_sha256": sha256(membership).hexdigest()}
        evidence_name = sha256((canonical_json(evidence) + "\n").encode()).hexdigest()
        evidence_hash = immutable_json(workspace / f"budget-{evidence_name}.json", evidence)
        raw = workspace / "raw"
        raw.mkdir(mode=0o700, exist_ok=True)
        require_private(raw, stat.S_IFDIR)
        matchups = []
        result = request_data(
            db, workspace, raw, ENDPOINT, PARAMS, key, {}, remaining, limit, reset, evidence_hash,
            work_package=WORK_PACKAGE, reset_buffer=RESET_BUFFER,
            validate=lambda body: validate_schedule(body, members, matchups),
            approved_date=now.date(),
        )
        if result["outcome"] != "accepted":
            raise Stop("The sole attempt stopped. Review its private ledger disposition.")
        if len(matchups) < 2:
            raise Stop("The private capture contains fewer than two finals with confirmed Division I teams.")
        return matchups


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.parse_args()
    key = os.environ.pop("CBBD_API_KEY", "")
    if not key or any(not 33 <= ord(char) <= 126 for char in key):
        parser.exit(1, "No usable CBBD_API_KEY in this process. No attempt issued.\n")
    os.umask(0o077)
    ledger_dir = Path.home() / ".local/share/bballbayes/experiments/s05r02-request-ledger"
    try:
        matchups = run(ledger_dir, key)
    except Stop as error:
        parser.exit(1, f"Discovery stopped. {error}\n")
    except (OSError, CacheError, sqlite3.Error, ValueError, TypeError, KeyError, RecursionError):
        parser.exit(1, "Discovery stopped on private evidence, account lock, ledger or storage.\n")
    print(json.dumps(matchups, indent=2))


if __name__ == "__main__":
    main()
