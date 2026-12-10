"""Run the authorized S05R.02 account check and record its private attempt."""

import argparse
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
import fcntl
from http.client import HTTPException, HTTPSConnection
import json
import os
from pathlib import Path
import sqlite3
import stat
import time

from scripts.cbbd_cache import CacheError, canonical_json, require_private
from scripts.check_cbbd_coverage import API_HOST


LEDGER_SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY,
    quota_month TEXT NOT NULL,
    work_package TEXT NOT NULL,
    endpoint TEXT NOT NULL,
    params_json TEXT NOT NULL,
    metered INTEGER NOT NULL CHECK (metered IN (0, 1)),
    started_at_utc TEXT NOT NULL,
    result_json TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS one_initial_status_check
    ON requests(quota_month, work_package) WHERE endpoint = '/info';
"""


def open_ledger(directory):
    directory = directory.expanduser().resolve()
    git_markers = [parent / ".git" for parent in (directory, *directory.parents)]
    if any(marker.is_file() or (marker / "HEAD").is_file() for marker in git_markers):
        raise CacheError("Keep the request ledger outside Git worktrees.")
    directory.mkdir(mode=0o700, exist_ok=True)
    require_private(directory, stat.S_IFDIR)
    path = directory / "requests.sqlite3"
    try:
        with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb"):
            pass
    except FileExistsError:
        pass
    require_private(path, stat.S_IFREG)
    database = sqlite3.connect(path)
    try:
        database.executescript(LEDGER_SCHEMA)
    except sqlite3.Error:
        database.close()
        raise
    return database


@contextmanager
def serial_pilot(directory):
    path = directory / "pilot.lock"
    descriptor = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "ab") as lock:
        require_private(path, stat.S_IFREG)
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def checked_account(body, now):
    account = json.loads(body)
    if not isinstance(account, dict):
        raise ValueError
    reset = datetime.fromisoformat(account["resetAt"].replace("Z", "+00:00"))
    expected_reset = (now.replace(day=28) + timedelta(days=4)).replace(
        day=1, hour=0, minute=0, second=0, microsecond=0,
    )
    remaining, used, products = account["remainingCalls"], account["usedCalls"], account["products"]
    if (account["tierName"] != "Free" or account["monthlyLimit"] != 1000
            or account["sharedPool"] is not True or not isinstance(products, list)
            or len(products) != 2 or "cfb" not in products or "cbb" not in products
            or type(remaining) is not int or type(used) is not int
            or not 0 <= remaining <= 1000 or used + remaining != 1000
            or reset != expected_reset):
        raise ValueError
    return {"tier": "Free", "monthly_limit": 1000, "shared_pool": True,
            "used_calls": used, "remaining_calls": remaining, "reset_at_utc": reset.isoformat()}


def check_info(database, key):
    now = datetime.now(timezone.utc)
    with database:
        request = database.execute(
            "INSERT INTO requests(quota_month, work_package, endpoint, params_json, metered, "
            "started_at_utc) VALUES (?, 'S05R.02', '/info', '{}', 0, ?)",
            (now.strftime("%Y-%m"), now.isoformat()),
        ).lastrowid
    started = time.monotonic()
    result = {"outcome": "transport_failure", "status": None, "body_bytes": None}
    try:
        with closing(HTTPSConnection(API_HOST, timeout=20)) as connection:
            connection.request("GET", "/info", headers={
                "Authorization": f"Bearer {key}", "Accept": "application/json",
                "Accept-Encoding": "identity",
            })
            response = connection.getresponse()
            result["status"] = response.status
            remaining = response.getheader("X-CallLimit-Remaining", "")
            if remaining.isascii() and remaining.isdecimal() and len(remaining) <= 4:
                result["remaining_header"] = int(remaining)
            if response.status != 200:
                result["outcome"] = "http_failure"
            else:
                limit = 16 * 1024 * 1024
                body = response.read(limit + 1)
                result["body_bytes"] = len(body)
                result["outcome"] = "unexpected_account_or_schema"
                if len(body) <= limit:
                    result["account"] = checked_account(body, now)
                    result["outcome"] = "verified"
    except (OSError, HTTPException, ValueError, KeyError, AttributeError, RecursionError):
        pass
    result["duration_ms"] = round((time.monotonic() - started) * 1000)
    with database:
        database.execute("UPDATE requests SET result_json = ? WHERE id = ?",
                         (canonical_json(result), request))
    return result["outcome"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger-dir", required=True, type=Path)
    args = parser.parse_args()
    key = os.environ.pop("CBBD_API_KEY", "")
    if not key or any(not 33 <= ord(char) <= 126 for char in key):
        parser.exit(1, "No usable CBBD_API_KEY in this process. No attempt issued.\n")
    try:
        root = args.ledger_dir.expanduser().resolve()
        with closing(open_ledger(root)) as database, serial_pilot(root):
            outcome = check_info(database, key)
    except sqlite3.IntegrityError:
        parser.exit(1, "The quota month already has a reserved S05R.02 /info attempt.\n")
    except (OSError, CacheError, sqlite3.Error):
        parser.exit(1, "Private ledger unavailable or unwritable. Inspect it before resuming.\n")
    print(f"S05R.02 /info outcome: {outcome}. Details are in the private ledger.")
    return 0 if outcome == "verified" else 1


if __name__ == "__main__":
    raise SystemExit(main())
