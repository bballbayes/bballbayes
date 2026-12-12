"""Acquire only the frozen S05R.02 initial CBBD panel, with a private request ledger."""

import argparse
from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from http.client import HTTPException, HTTPSConnection
import json
import os
from pathlib import Path
import shutil
import sqlite3
import ssl
import stat
import tempfile
import time
from urllib.parse import quote, urlencode

from scripts.cbbd_cache import CacheError, CbbdCache, canonical_json, require_private
from scripts.check_cbbd_coverage import API_HOST, MILLISECOND, valid_id
from scripts.s05r_freeze_panel import PANEL, SEASONS, freeze
from scripts.s05r_preflight import (
    PROJECT_ATTEMPT_LIMIT, check_info, check_remaining_header, checked_tier, next_reset,
    open_ledger, other_ledger_attempts, serial_pilot,
)


WORK_PACKAGE = "S05R.02"
PILOT_LIMIT = 110
MIN_REQUEST_INTERVAL = 1.0
SENTINELS = 3
MIB = 1024**2
BODY_LIMIT = 16 * MIB
RAW_LIMIT = 128 * MIB
WORKSPACE_LIMIT = 512 * MIB
METADATA_RESERVE = MIB
PLAYER_BOX = "/games/players"
ROSTER = "/teams/roster"
RECRUITS = "/recruiting/players"
PORTAL = "/recruiting/portal"
BOX_CAP = 1000
RIGHTS_VERSION = "2026-08-12"


class Stop(Exception):
    """A stop reason safe to print without disclosing request or response data."""


class BodyLimit(Stop):
    """A bounded response exceeded the job's transport allowance."""


def utc_now():
    return datetime.now(timezone.utc)


def plan():
    return [
        (endpoint, {"season": season, "team": team})
        for endpoint in (PLAYER_BOX, ROSTER) for season in SEASONS for team in PANEL
    ] + [
        (RECRUITS, {"year": year, "team": team})
        for year in (2017, 2021, 2024) for team in PANEL
    ] + [(PORTAL, {"year": year}) for year in (2021, 2022, 2024, 2025)]


def split_box(params):
    season = params["season"]
    start, mid, end = (
        datetime(year, month, 1, tzinfo=timezone.utc)
        for year, month in ((season - 1, 7), (season, 1), (season, 7))
    )
    return [
        (PLAYER_BOX, dict(params, startDateRange=left.isoformat(timespec="milliseconds"),
                         endDateRange=(right - MILLISECOND).isoformat(timespec="milliseconds")))
        for left, right in ((start, mid), (mid, end))
    ]


def read_private(path):
    require_private(path, stat.S_IFREG)
    if path.stat().st_size > METADATA_RESERVE:
        raise Stop("Private control file exceeds its size limit.")
    return path.read_bytes()


def bound(mapping, field):
    value = mapping.get(field)
    if type(value) is not int or value < 0:
        raise Stop(f"Record a dated, nonnegative upper bound for {field}.")
    return value


def budget(dashboard, attestation, now, *, other_attempts):
    if not isinstance(dashboard, dict) or not isinstance(attestation, dict):
        raise Stop("Budget evidence must be JSON objects.")
    snapshot = dashboard.get("snapshot_date_utc", "")
    checked_tier(dashboard.get("tier"), dashboard.get("monthly_limit"))
    if (dashboard.get("quota_month_utc") != now.strftime("%Y-%m")
            or datetime.strptime(snapshot, "%Y-%m-%d").date() > now.date()
            or snapshot[:7] != now.strftime("%Y-%m")):
        raise Stop("Dashboard evidence must identify the active tier and current UTC quota month.")
    recorded = bound(dashboard, "recorded_project_attempts")
    metered = bound(dashboard, "remaining_metered_calls")
    counts = dashboard["recorded_calls_by_endpoint"]
    if (not isinstance(counts, dict) or any(type(value) is not int or value < 0 for value in counts.values())
            or sum(counts.values()) != recorded or metered > dashboard["monthly_limit"]):
        raise Stop("Dashboard attempt counts or metered balance are inconsistent.")
    # A change of tier can change the allocated balance without erasing usage history.

    if (attestation.get("quota_month_utc") != dashboard["quota_month_utc"]
            or attestation.get("dashboard_snapshot_date_utc") != snapshot
            or attestation.get("owner_reviewed_on_utc") != now.date().isoformat()):
        raise Stop("Owner budget and rights evidence must be dated today and reference this dashboard.")
    extra = bound(attestation, "unrecorded_transport_failures_upper_bound")
    extra += bound(attestation, "other_attempts_outside_dashboard_and_request_ledger_upper_bound")
    project = bound(attestation, "outstanding_project_commitments_upper_bound")
    shared = bound(attestation, "outstanding_shared_metered_commitments_upper_bound")
    if recorded + extra + other_attempts + project + PILOT_LIMIT > PROJECT_ATTEMPT_LIMIT:
        raise Stop("The 110-attempt pilot reservation would exceed the project ceiling.")
    if metered < shared + PILOT_LIMIT:
        raise Stop("The dashboard balance cannot cover the pilot and shared commitments.")
    if (attestation.get("terms_effective_date") != RIGHTS_VERSION
            or attestation.get("core_endpoints_confirmed") is not True
            or attestation.get("other_account_clients_paused_during_run") is not True
            or type(attestation.get("additional_spend_usd")) is not int
            or attestation["additional_spend_usd"] != 0):
        raise Stop("Confirm current provider rights, core entitlement, exclusive use and zero incremental job spending.")
    for field in ("attempts_and_commitments_evidence", "licensee", "rights_and_limits_evidence"):
        value = attestation.get(field)
        if not isinstance(value, str) or not value.strip():
            raise Stop(f"Document {field} in the private attestation.")
    return shared, metered, extra


def footprint(directory):
    total = 0
    for path in directory.iterdir():
        mode = path.lstat().st_mode
        if stat.S_ISDIR(mode):
            require_private(path, stat.S_IFDIR)
            total += footprint(path)
        elif stat.S_ISREG(mode):
            require_private(path, stat.S_IFREG)
        else:
            raise Stop("The workspace contains a link or special file.")
        info = path.lstat()
        total += max(info.st_size, info.st_blocks * 512)
    return total


def storage_room(root, raw, *, workspace_limit=None, raw_limit=None):
    workspace_limit = WORKSPACE_LIMIT if workspace_limit is None else workspace_limit
    raw_limit = RAW_LIMIT if raw_limit is None else raw_limit
    total = footprint(root)
    raw_used = footprint(raw)
    free = shutil.disk_usage(root).free
    room = min(raw_limit - raw_used - METADATA_RESERVE, workspace_limit - total - METADATA_RESERVE,
               free - METADATA_RESERVE)
    if room < BODY_LIMIT:
        raise Stop("Insufficient remaining private storage for a bounded response.")
    return total, raw_used


def verify_panel(root, cache_dir):
    pinned = read_private(root / "panel.json")
    digest = sha256(pinned).hexdigest()
    if read_private(root / "panel.sha256").decode("ascii").strip() != digest:
        raise Stop("Frozen panel checksum mismatch.")
    with closing(CbbdCache(cache_dir, offline=True)) as cache:
        actual = freeze(cache)
    if pinned != (canonical_json(actual) + "\n").encode():
        raise Stop("The frozen panel no longer reproduces from the read-only cache.")
    sides = [side for season in actual["seasons"].values() for side in season["panel"].values()]
    if (len(sides), sum(len(side["finals"]) for side in sides),
            sum(len(side["cutoff_slots"]) for side in sides)) != (36, 1194, 54):
        raise Stop("Frozen panel population mismatch.")
    ids = {(int(season), team): side["team_id"]
           for season, record in actual["seasons"].items() for team, side in record["panel"].items()}
    return digest, ids


def response_rows(endpoint, params, ids, body):
    rows = json.loads(body)
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise Stop("Unexpected response envelope.")
    scope = "season" if endpoint in (PLAYER_BOX, ROSTER) else "year"
    # Check the entire scope before inspecting player or team content.
    if any(type(row.get(scope)) is not int or row[scope] != params[scope] for row in rows):
        raise Stop("Response scope mismatch. Body is restricted to the custodian.")
    if endpoint == PLAYER_BOX and (len(rows) > BOX_CAP or
                                   (len(rows) == BOX_CAP and "startDateRange" in params)):
        raise Stop("Unexpected or unresolvable player-box saturation.")
    for row in rows:
        if endpoint in (PLAYER_BOX, ROSTER):
            expected_id = ids[(params["season"], params["team"])]
            if type(row.get("teamId")) is not int or row["teamId"] != expected_id:
                raise Stop("Response team does not match the pinned team ID.")
            if row.get("team") != params["team"] or not isinstance(row.get("players"), list):
                raise Stop("Unexpected team or player-array shape.")
            if any(not isinstance(player, dict) for player in row["players"]):
                raise Stop("Unexpected player-row shape.")
        if endpoint == PLAYER_BOX:
            tip = parse_time(row.get("startDate"))
            if not valid_id(row.get("gameId")) or tip is None:
                raise Stop("Unexpected player-box game identifier or start-date shape.")
            if "startDateRange" in params and not (
                parse_time(params["startDateRange"]) <= tip <= parse_time(params["endDateRange"])
            ):
                raise Stop("Response lies outside the pinned split date range.")
        if endpoint == RECRUITS:
            committed = row.get("committedTo")
            if not isinstance(committed, dict) or committed.get("name") != params["team"]:
                raise Stop("Recruit response does not match its committed team.")
            if committed.get("id") != ids[(params["year"], params["team"])]:
                raise Stop("Recruit response does not match the pinned team ID.")
        if endpoint == PORTAL:
            for side in ("origin", "destination"):
                if side not in row or row[side] is not None and not isinstance(row[side], dict):
                    raise Stop("Unexpected portal team shape.")
    return len(rows)


def parse_time(value):
    if not isinstance(value, str):
        return None
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return stamp if stamp.tzinfo is not None else None


def capture_body(response, path, result, deadline, key):
    length = response.length
    if response.getheader("Content-Encoding", "identity").lower() != "identity":
        raise Stop("Response encoding exceeds the approved contract.")
    if length is not None and length > BODY_LIMIT:
        raise BodyLimit("Response exceeds the approved body limit.")
    if length is not None and length < 0:
        raise Stop("Response length is invalid.")
    count = 0
    result["received_bytes"] = result["decoded_bytes"] = count
    digest = sha256()
    encoded_key = key.encode("ascii")
    tail = b""
    with path.open("xb") as output:
        while count < BODY_LIMIT and response.length != 0:
            if utc_now() >= deadline:
                raise Stop("Response exceeded the bounded capture window.")
            chunk = response.read1(min(64 * 1024, BODY_LIMIT - count))
            if not chunk:
                break
            count += len(chunk)
            result["received_bytes"] = result["decoded_bytes"] = count
            if encoded_key in tail + chunk:
                raise Stop("Response contains credential material. Capture halted.")
            tail = (tail + chunk)[-len(encoded_key):]
            output.write(chunk)
            digest.update(chunk)
        if response.length not in (None, 0):
            raise Stop("Response ended before its declared length.")
        if count == BODY_LIMIT and response.length is None and not response.isclosed():
            raise BodyLimit("Response reached the body limit without a verified end.")
        output.flush()
        os.fsync(output.fileno())
    return digest.hexdigest()


def request_data(db, root, raw, endpoint, params, key, ids, remaining, limit, reset, evidence_hash,
                 *, work_package=WORK_PACKAGE, validate=None, workspace_limit=None,
                 raw_limit=None, reset_buffer=timedelta(days=7), split_large=False, approved_date=None):
    now = utc_now()
    if now + reset_buffer >= reset:
        raise Stop("The current UTC quota month is too close to reset for this request.")
    total, raw_used = storage_room(root, raw, workspace_limit=workspace_limit, raw_limit=raw_limit)
    if approved_date is not None:
        now = utc_now()
        if now.date() != approved_date or now + reset_buffer >= reset:
            raise Stop("The dated approval or quota window expired before reservation.")
    with db:
        request_id = db.execute(
            "INSERT INTO requests(quota_month, work_package, endpoint, params_json, metered, "
            "started_at_utc) VALUES (?, ?, ?, ?, 1, ?)",
            (now.strftime("%Y-%m"), work_package, endpoint, canonical_json(params), now.isoformat()),
        ).lastrowid
    target = f"{request_id}.json"
    pending = raw / f"{request_id}.pending"
    result = {"outcome": "transport_failure", "status": None, "received_bytes": 0,
              "decoded_bytes": 0, "remaining_bound": remaining - 1, "reset_utc": reset.isoformat(),
              "workspace_bytes_before": total, "raw_bytes_before": raw_used,
              "started_at_utc": now.isoformat(), "budget_evidence_sha256": evidence_hash}
    started = time.monotonic()
    try:
        query = urlencode(params, quote_via=quote)
        with closing(HTTPSConnection(API_HOST, timeout=20)) as connection:
            connection.request("GET", f"{endpoint}?{query}", headers={
                "Authorization": f"Bearer {key}", "Accept": "application/json",
                "Accept-Encoding": "identity",
            })
            response = connection.getresponse()
            result["status"] = status = response.status
            quota = check_remaining_header(response.getheader("X-CallLimit-Remaining"), limit)
            result["remaining_header"] = quota
            reset_header = response.getheader("X-CallLimit-Reset")
            if reset_header is not None:
                parsed = parse_time(reset_header)
                if parsed is None and reset_header.isascii() and reset_header.isdecimal() and len(reset_header) <= 10:
                    parsed = datetime.fromtimestamp(int(reset_header), timezone.utc)
                if parsed != reset:
                    raise Stop("Provider reset header contradicts the verified UTC reset.")
                result["reset_header_utc"] = parsed.isoformat()
            if quota is not None:
                if quota < remaining - 1:
                    raise Stop("Unexplained shared quota change. Reconcile account usage.")
                result["remaining_bound"] = min(quota, remaining)
            if status != 200:
                result["outcome"] = "transient" if 500 <= status < 600 and quota != 0 else "http_stop"
            else:
                if response.headers.get_content_type() != "application/json":
                    raise Stop("Unexpected CBBD media type.")
                link = response.getheader("Link", "").lower().replace('"', "")
                if "rel=next" in link or response.getheader("Content-Range") is not None:
                    raise Stop("Provider indicated an unapproved partial response.")
                digest = capture_body(response, pending, result, now + timedelta(minutes=3), key)
                body = pending.read_bytes()
                details = {"rows": response_rows(endpoint, params, ids, body)} if validate is None else validate(body)
                os.link(pending, raw / target)
                pending.unlink()
                raw_fd = os.open(raw, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(raw_fd)
                finally:
                    os.close(raw_fd)
                saturated = endpoint == PLAYER_BOX and details["rows"] == BOX_CAP
                result.update({"path": f"raw/{target}", "sha256": digest, **details,
                               "outcome": "saturated" if saturated else "accepted",
                               "captured_at_utc": utc_now().isoformat()})
    except BodyLimit as error:
        result.update(outcome="oversized" if split_large else "policy_stop", reason=str(error))
    except Stop as error:
        result.update(outcome="policy_stop", reason=str(error))
    except (ssl.SSLError, ValueError, RecursionError):
        result.update(outcome="policy_stop", reason="Unexpected TLS or response data format.")
    except (OSError, HTTPException):
        # A partial body is kept private and requires custodian review.
        result["outcome"] = "policy_stop" if pending.exists() or (raw / target).exists() else "transient"
    result["duration_ms"] = round((time.monotonic() - started) * 1000)
    result["workspace_bytes_retained"] = footprint(root)
    result["raw_bytes_retained"] = footprint(raw)
    with db:
        db.execute("UPDATE requests SET result_json = ? WHERE id = ?",
                   (canonical_json(result), request_id))
    return result


def request_history(db, month):
    history = {}
    remaining = None
    attempts = 0
    reset = None
    for quota_month, endpoint, params, result in db.execute(
        "SELECT quota_month, endpoint, params_json, result_json FROM requests "
        "WHERE work_package = ? ORDER BY id", (WORK_PACKAGE,)
    ):
        if quota_month != month or result is None:
            raise Stop("Pilot is in another quota month or has an interrupted attempt requiring review.")
        attempts += 1
        result = json.loads(result)
        outcome = result.get("outcome")
        if endpoint == "/info" and outcome == "verified":
            reset = parse_time(result["account"]["reset_at_utc"])
            remaining = result["account"]["remaining_calls"]
        elif outcome in ("accepted", "saturated", "transient") and remaining is not None:
            remaining = result["remaining_bound"]
            history.setdefault((endpoint, params), []).append(result)
        else:
            raise Stop("A recorded attempt stopped acquisition. Review its private ledger entry.")
    return attempts, remaining, reset, history


def pending_queries(history, root, verified):
    pending = []
    queue = plan()
    known = set()
    for endpoint, params in queue:
        query = endpoint, canonical_json(params)
        known.add(query)
        results = history.get(query, [])
        if results and results[-1]["outcome"] in ("accepted", "saturated"):
            result = results[-1]
            if result["path"] not in verified:
                path = root / result["path"]
                if path.parent != root / "raw":
                    raise Stop("Unexpected cached response path.")
                require_private(path, stat.S_IFREG)
                if path.stat().st_size > BODY_LIMIT or sha256(path.read_bytes()).hexdigest() != result["sha256"]:
                    raise Stop("A cached response is missing or failed its immutable checksum.")
                verified.add(result["path"])
            if result["outcome"] == "saturated":
                if endpoint != PLAYER_BOX or "startDateRange" in params:
                    raise Stop("Saturation cannot be safely split again.")
                queue.extend(split_box(params))
            continue
        if len(results) >= 2:
            raise Stop("The one permitted retry for this exact query is exhausted.")
        pending.append((endpoint, params))
    if not history.keys() <= known:
        raise Stop("Unexpected query in the pilot ledger.")
    return pending


def preserve_evidence(root, dashboard, owner):
    payload = (canonical_json({"dashboard": dashboard, "attestation": owner}) + "\n").encode()
    digest = sha256(payload).hexdigest()
    path = root / f"budget-{digest}.json"
    if path.exists():
        if read_private(path) != payload:
            raise Stop("Stored budget evidence failed its checksum.")
    else:
        with path.open("xb") as output:
            output.write(payload)
            output.flush()
            os.fsync(output.fileno())
    return digest


def run(db, root, key, ids, panel_hash, dashboard, owner, *, execute):
    now = utc_now()
    month = now.strftime("%Y-%m")
    other_attempts = other_ledger_attempts(db, month)
    shared, dashboard_remaining, undocumented = budget(dashboard, owner, now, other_attempts=other_attempts)
    lowest_reconciled_balance = dashboard_remaining - undocumented - other_attempts
    reset_expected = next_reset(now)
    if now + timedelta(days=7) >= reset_expected:
        raise Stop("The current quota month cannot accommodate the seven-day interval.")
    raw = root / "raw"
    raw.mkdir(mode=0o700, exist_ok=True)
    require_private(raw, stat.S_IFDIR)
    if shutil.disk_usage(root).free < WORKSPACE_LIMIT:
        raise Stop("The private workspace requires at least 512 MiB of free disk.")
    storage_room(root, raw)
    count, balance, reset, history = request_history(db, month)
    verified = set()
    queue = pending_queries(history, root, verified)
    if count + len(queue) + SENTINELS + (reset is None) > PILOT_LIMIT:
        raise Stop("The pilot attempt cap cannot accommodate the remaining plan and sentinels.")
    if not execute:
        return len(queue)
    if reset is not None and queue:
        # The single /info reservation cannot be repeated. Require current dashboard evidence on resume.
        observed = bound(owner, "resume_dashboard_remaining_metered_calls")
        if observed < balance:
            raise Stop("Current dashboard balance is below the ledger bound. Reconcile before resuming.")
        if observed > dashboard_remaining:
            raise Stop("Current dashboard balance contradicts the original account snapshot.")
    evidence_hash = preserve_evidence(root, dashboard, owner)
    if reset is None:
        if check_info(db, key) != "verified":
            raise Stop("Authenticated /info failed. Inspect the private ledger.")
        count, balance, reset, history = request_history(db, month)
    if reset != reset_expected or balance is None:
        raise Stop("The authenticated reset or quota is inconsistent.")
    # The initial authenticated balance must pass on every invocation, including resumes.
    info = json.loads(db.execute(
        "SELECT result_json FROM requests WHERE work_package = ? AND endpoint = '/info'",
        (WORK_PACKAGE,),
    ).fetchone()[0])
    account = info["account"]
    limit = account["monthly_limit"]
    if account["tier"] != dashboard["tier"] or limit != dashboard["monthly_limit"]:
        raise Stop("Authenticated tier or advertised limit differs from the dashboard.")
    initial_balance = account["remaining_calls"]
    if (initial_balance < shared + PILOT_LIMIT
            or not lowest_reconciled_balance <= initial_balance <= dashboard_remaining):
        raise Stop("Authenticated balance is outside the approved reconciliation.")
    while queue:
        if count + len(queue) + SENTINELS > PILOT_LIMIT:
            raise Stop("Retries or splits would violate the pilot cap.")
        if balance < shared + (PILOT_LIMIT - count):
            raise Stop("Shared quota cannot cover the remaining pilot reservation.")
        endpoint, params = queue[0]
        prior = history.get((endpoint, canonical_json(params)), [])
        time.sleep(2 if prior else MIN_REQUEST_INTERVAL)
        result = request_data(db, root, raw, endpoint, params, key, ids, balance, limit, reset, evidence_hash)
        if result["outcome"] not in ("accepted", "saturated", "transient"):
            raise Stop("Acquisition halted on a response or transport stop. Review the private ledger.")
        count, balance, _, history = request_history(db, month)
        queue = pending_queries(history, root, verified)
    by_endpoint = Counter()
    captures = []
    for (endpoint, params), results in history.items():
        by_endpoint[endpoint] += len(results)
        result = results[-1]
        captures.append({"endpoint": endpoint, "params": json.loads(params), **result})
    manifest = {
        "schema": "bballbayes-s05r02-acquisition-v1", "panel_sha256": panel_hash,
        "quota_month_utc": month, "total_attempts": count, "data_attempts_by_endpoint": by_endpoint,
        "remaining_quota_bound": balance, "captures": captures, "sentinel_repeats_pending": SENTINELS,
        "empty_responses": sum(record["rows"] == 0 for record in captures),
        "terms_effective_date": RIGHTS_VERSION, "additional_spend_usd": 0,
        "workspace_bytes_before_manifest": footprint(root), "raw_bytes_retained": footprint(raw),
        "peak_observed_workspace_bytes": max(result["workspace_bytes_retained"] for result in captures),
        "budget_evidence_sha256": evidence_hash,
    }
    path = root / "acquisition.json"
    if path.exists():
        previous = json.loads(read_private(path))
        stable_fields = ("schema", "quota_month_utc", "panel_sha256", "total_attempts", "captures")
        if any(previous[field] != manifest[field] for field in stable_fields):
            raise Stop("Existing acquisition manifest contradicts the ledger.")
    else:
        payload = (canonical_json(manifest) + "\n").encode()
        with tempfile.NamedTemporaryFile(dir=root) as output:
            output.write(payload)
            output.flush()
            os.fsync(output.fileno())
            os.link(output.name, path)
    manifest_digest = sha256(read_private(path)).hexdigest()
    checksum = root / "acquisition.sha256"
    if checksum.exists():
        if read_private(checksum).decode().strip() != manifest_digest:
            raise Stop("Existing acquisition manifest checksum does not match.")
    else:
        with checksum.open("x") as output:
            output.write(manifest_digest + "\n")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger-dir", type=Path, required=True)
    parser.add_argument("--cache-dir", type=Path, required=True)
    parser.add_argument("--execute", action="store_true", help="Enable authenticated initial acquisition.")
    args = parser.parse_args()
    os.umask(0o077)
    key = os.environ.pop("CBBD_API_KEY", "")
    if args.execute and (not key or any(not 33 <= ord(char) <= 126 for char in key)):
        parser.exit(1, "No usable CBBD_API_KEY in the terminal environment. No attempt issued.\n")
    root = args.ledger_dir.expanduser().resolve()
    try:
        with closing(open_ledger(root)) as db, serial_pilot(root):
            dashboard = json.loads(read_private(root / "dashboard.json"))
            owner = json.loads(read_private(root / "owner-budget.json"))
            # Avoid inspecting the reference cache until the documented offline gate passes.
            now = utc_now()
            budget(dashboard, owner, now, other_attempts=other_ledger_attempts(db, now.strftime("%Y-%m")))
            panel_hash, ids = verify_panel(root, args.cache_dir)
            pending = run(db, root, key, ids, panel_hash, dashboard, owner, execute=args.execute)
    except Stop as error:
        parser.exit(1, f"S05R.02 stopped. {error}\n")
    except (OSError, CacheError, sqlite3.Error, ValueError, TypeError, KeyError,
            AttributeError, RecursionError):
        parser.exit(1, "S05R.02 stopped on missing or invalid private evidence, lock or storage.\n")
    if args.execute:
        print("Initial acquisition complete. Review the private manifest. Sentinel repeats remain pending.")
    else:
        print(f"Offline gates passed. {pending} initial data queries remain. No requests issued.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
