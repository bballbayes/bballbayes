"""Private, versioned storage for CBBD responses and record observations."""

from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import stat


RECORD_KEYS = {
    "/teams": ("id",),
    "/games": ("id",),
    "/games/teams": ("gameId", "teamId"),
}
SCHEMA_VERSION = 1
SCHEMA = """
    BEGIN IMMEDIATE;
    CREATE TABLE IF NOT EXISTS payloads (
        sha256 TEXT PRIMARY KEY,
        body BLOB NOT NULL
    );
    CREATE TABLE IF NOT EXISTS captures (
        id INTEGER PRIMARY KEY,
        source TEXT NOT NULL,
        method TEXT NOT NULL,
        endpoint TEXT NOT NULL,
        params_json TEXT NOT NULL,
        retrieved_at_utc TEXT NOT NULL,
        payload_sha256 TEXT NOT NULL REFERENCES payloads(sha256),
        row_count INTEGER NOT NULL
    );
    CREATE INDEX IF NOT EXISTS captures_request
        ON captures(source, method, endpoint, params_json, retrieved_at_utc DESC, id DESC);
    CREATE TABLE IF NOT EXISTS record_observations (
        capture_id INTEGER NOT NULL REFERENCES captures(id),
        row_index INTEGER NOT NULL,
        record_key_json TEXT,
        record_sha256 TEXT NOT NULL,
        PRIMARY KEY (capture_id, row_index)
    );
"""


class CacheError(Exception):
    """A cache failure with a user-facing message."""


def canonical_json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def record_key(row, fields):
    ids = [row.get(field) for field in fields]
    return canonical_json(ids) if all(type(value) is int and value > 0 for value in ids) else None


def require_private(path, expected_type):
    info = path.lstat()
    if (stat.S_IFMT(info.st_mode) != expected_type or info.st_uid != os.getuid()
            or info.st_mode & 0o077):
        raise CacheError("The cache directory and database must be private and owned by your user.")


class CbbdCache:
    def __init__(self, directory, offline=False):
        directory = directory.expanduser().resolve()
        project = Path(__file__).resolve().parents[1]
        git_markers = [parent / ".git" for parent in (directory, *directory.parents)]
        if directory.is_relative_to(project) or any(
            marker.is_file() or (marker / "HEAD").is_file() for marker in git_markers
        ):
            raise CacheError("Choose a CBBD cache directory outside Git worktrees.")
        self.path = directory / "responses.sqlite3"
        if not offline:
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        require_private(directory, stat.S_IFDIR)
        if not offline:
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            except FileExistsError:
                pass
            else:
                os.close(fd)
        require_private(self.path, stat.S_IFREG)
        mode = "ro" if offline else "rw"
        self.connection = sqlite3.connect(f"{self.path.as_uri()}?mode={mode}", uri=True, timeout=30)
        try:
            self.connection.execute("PRAGMA foreign_keys = ON")
            version = self.connection.execute("PRAGMA user_version").fetchone()[0]
            if not version and not offline:
                self.connection.executescript(
                    SCHEMA + f"PRAGMA user_version = {SCHEMA_VERSION}; COMMIT;"
                )
            elif version != SCHEMA_VERSION:
                raise CacheError("Unsupported CBBD cache schema version.")
        except (sqlite3.Error, CacheError):
            self.connection.close()
            raise

    def close(self):
        self.connection.close()

    def has_captures(self):
        return self.connection.execute("SELECT 1 FROM captures LIMIT 1").fetchone() is not None

    def lookup(self, source, endpoint, params):
        capture = self.connection.execute(
            """
            SELECT captures.id, payloads.sha256, payloads.body
            FROM captures JOIN payloads ON payloads.sha256 = captures.payload_sha256
            WHERE source = ? AND method = 'GET' AND endpoint = ? AND params_json = ?
            ORDER BY retrieved_at_utc DESC, captures.id DESC
            LIMIT 1
            """,
            (source, endpoint, canonical_json(params)),
        ).fetchone()
        if capture is None:
            return None
        capture_id, digest, body = capture
        if sha256(body).hexdigest() != digest:
            raise CacheError(f"CBBD cache payload failed SHA-256 verification for capture {capture_id}.")
        return capture_id, body

    def store(self, source, endpoint, params, retrieved_at, body, rows):
        digest = sha256(body).hexdigest()
        fields = RECORD_KEYS[endpoint]
        with self.connection:
            self.connection.execute(
                "INSERT INTO payloads VALUES (?, ?) ON CONFLICT(sha256) DO NOTHING",
                (digest, body),
            )
            cursor = self.connection.execute(
                """
                INSERT INTO captures
                    (source, method, endpoint, params_json, retrieved_at_utc, payload_sha256, row_count)
                VALUES (?, 'GET', ?, ?, ?, ?, ?)
                """,
                (source, endpoint, canonical_json(params), retrieved_at, digest, len(rows)),
            )
            capture_id = cursor.lastrowid
            self.connection.executemany(
                "INSERT INTO record_observations VALUES (?, ?, ?, ?)",
                (
                    (capture_id, index, record_key(row, fields),
                     sha256(canonical_json(row).encode("ascii")).hexdigest())
                    for index, row in enumerate(rows)
                ),
            )
        return capture_id
