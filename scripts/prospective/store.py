"""Immutable staged objects, capture receipts and restart-safe evidence indexing."""

from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import timedelta
from hashlib import sha256
import os
import re
import sqlite3
import stat

from scripts.cbbd_cache import canonical_json, require_private
from scripts.prospective.contracts import (
    PARTITION, Game, Rejected, decode_json, digest, parse_stamp, stamp,
)
from scripts.prospective.filesystem import (
    immutable_write, private_bytes, private_directory, private_root, sync_directory,
)
from scripts.prospective.queue import MANUAL_CANARY, SCHEMA as QUEUE_SCHEMA, Queue

QUARANTINE_LIMIT = 32 * 1024**2
NAMESPACES = ("season-2027", "class-2027", "portal-2027")
SCHEMA = """
CREATE TABLE IF NOT EXISTS partition_binding (
    partition TEXT PRIMARY KEY, manifest TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS manifest_history (
    manifest TEXT PRIMARY KEY, previous TEXT REFERENCES manifest_history(manifest),
    document TEXT NOT NULL, approved_at TEXT, approval TEXT
);
CREATE TRIGGER IF NOT EXISTS manifest_history_no_update BEFORE UPDATE ON manifest_history
BEGIN SELECT RAISE(ABORT,'Manifest history is immutable'); END;
CREATE TRIGGER IF NOT EXISTS manifest_history_no_delete BEFORE DELETE ON manifest_history
BEGIN SELECT RAISE(ABORT,'Manifest history is immutable'); END;
CREATE TABLE IF NOT EXISTS captures (
    attempt INTEGER PRIMARY KEY, namespace TEXT NOT NULL, payload TEXT NOT NULL,
    receipt TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS quarantine (
    attempt INTEGER PRIMARY KEY, body BLOB NOT NULL, receipt TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS quarantine_immutable_update BEFORE UPDATE ON quarantine
BEGIN SELECT RAISE(ABORT,'Quarantine receipts are immutable'); END;
CREATE TRIGGER IF NOT EXISTS quarantine_immutable_delete BEFORE DELETE ON quarantine
BEGIN SELECT RAISE(ABORT,'Quarantine receipts are immutable'); END;
CREATE TABLE IF NOT EXISTS observations (
    attempt INTEGER NOT NULL REFERENCES captures(attempt), row_index INTEGER NOT NULL,
    row_key TEXT NOT NULL, revision TEXT NOT NULL, available_by TEXT, event_at TEXT,
    PRIMARY KEY (attempt,row_index)
);
CREATE INDEX IF NOT EXISTS observations_row_key ON observations(attempt,row_key);
CREATE TABLE IF NOT EXISTS games (
    id INTEGER PRIMARY KEY, row_json TEXT NOT NULL, attempt INTEGER NOT NULL REFERENCES captures(attempt),
    first_final TEXT
);
CREATE TRIGGER IF NOT EXISTS captures_immutable_update BEFORE UPDATE ON captures
BEGIN SELECT RAISE(ABORT,'Capture receipts are immutable'); END;
CREATE TRIGGER IF NOT EXISTS captures_immutable_delete BEFORE DELETE ON captures
BEGIN SELECT RAISE(ABORT,'Capture receipts are immutable'); END;
CREATE TRIGGER IF NOT EXISTS observations_immutable_update BEFORE UPDATE ON observations
BEGIN SELECT RAISE(ABORT,'Row observations are immutable'); END;
CREATE TRIGGER IF NOT EXISTS observations_immutable_delete BEFORE DELETE ON observations
BEGIN SELECT RAISE(ABORT,'Row observations are immutable'); END;
"""


@dataclass(frozen=True)
class Transition:
    previous: str
    successor: str
    approved_at: str
    approval: str


def bind_manifest(store, transition, ledger, *, expected_incident=None):
    db, manifest = store.db, store.manifest
    expected = manifest.sha256
    row = db.execute("SELECT manifest FROM partition_binding WHERE partition=?", (PARTITION,)).fetchone()
    document = canonical_json(manifest.document())
    if row is None or row == (expected,):
        if transition is not None:
            raise Rejected("Manifest transition must start from the active predecessor.")
        with db:
            db.execute("INSERT OR IGNORE INTO partition_binding VALUES (?,?)", (PARTITION, expected))
            db.execute("INSERT OR IGNORE INTO manifest_history VALUES (?,?,?,NULL,NULL)", (expected, None, document))
        return
    if (transition is None or ledger is None or transition.previous != row[0]
            or transition.successor != expected
            or not re.fullmatch(r"[a-zA-Z0-9._-]{1,80}", transition.approval)
            or not ledger.transition_ready(expected_incident=expected_incident)):
        raise Rejected("Store is bound to a different manifest. A quiescent, approved transition is required.")
    parse_stamp(transition.approved_at)
    if not store.known_manifest(transition.previous):
        raise Rejected("Register and verify the exact predecessor before transition.")
    store.verify(ledger)
    with db:
        db.execute("INSERT INTO manifest_history VALUES (?,?,?,?,?)",
                   (expected, transition.previous, document, transition.approved_at, transition.approval))
        db.execute("UPDATE due_slots SET disposition='superseded-manifest' WHERE disposition IS NULL")
        db.execute("UPDATE partition_binding SET manifest=? WHERE partition=?", (expected, PARTITION))


@contextmanager
def acquisition_store(root, manifest, *, transition=None, ledger=None, require_binding=False):
    if require_binding:
        path = root / "observations.sqlite3"
        require_private(path, stat.S_IFREG)
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            binding = db.execute("SELECT manifest FROM partition_binding WHERE partition=?", (PARTITION,)).fetchone()
            if binding != (manifest.sha256,) or not CaptureStore(root, db, manifest).known_manifest(manifest.sha256):
                raise Rejected("Renewal requires the existing resolved successor binding.")
    root = private_root(root)
    stage = root / "stage"
    private_directory(stage)
    for name in NAMESPACES:
        private_directory(root / name)
    index = root / "observations.sqlite3"
    try:
        os.close(os.open(index, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600))
    except FileExistsError:
        pass
    require_private(index, stat.S_IFREG)
    db = sqlite3.connect(index)
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        db.executescript(QUEUE_SCHEMA + SCHEMA)
        store = CaptureStore(root, db, manifest)
        bind_manifest(store, transition, ledger)
        yield store
    finally:
        db.close()


class CaptureStore:
    def __init__(self, root, db, manifest):
        self.root = root
        self.db = db
        self.queue = Queue(db)
        self.manifest = manifest

    def receipt_manifest(self, receipt):
        key = receipt["manifest"]
        row = self.db.execute("SELECT document FROM manifest_history WHERE manifest=?", (key,)).fetchone()
        if row is None:
            return False
        manifest = decode_json(row[0])
        return digest(manifest) == key and all(
            receipt.get(field) == manifest[field] for field in ("contract_sha256", "code_sha256", "policy")
        )

    def known_manifest(self, identifier):
        row = self.db.execute("SELECT document FROM manifest_history WHERE manifest=?", (identifier,)).fetchone()
        return row is not None and digest(decode_json(row[0])) == identifier

    def game(self, game_id, *, schedule_attempt=None):
        record = self.db.execute(
            "SELECT g.row_json,c.receipt,o.revision,o.available_by,g.attempt FROM games g "
            "JOIN captures c ON c.attempt=g.attempt JOIN observations o ON o.attempt=g.attempt "
            "WHERE g.id=? AND o.row_key=?", (game_id, canonical_json([game_id])),
        ).fetchone()
        if record is None or (schedule_attempt is not None and record[4] != schedule_attempt):
            return None
        row, receipt = map(decode_json, record[:2])
        game = Game.from_row(row)
        if (receipt["route"] != "/games" or not self.receipt_manifest(receipt)
                or receipt["saturated"] or record[2] != digest(row) or record[3] is None
                or game.game_id != game_id):
            raise Rejected("Game index lacks a matching trusted schedule observation.")
        return game

    def quarantine(self, attempt, receipt, body):
        used = self.db.execute("SELECT COALESCE(sum(length(body)),0) FROM quarantine").fetchone()[0]
        if used + len(body) > QUARANTINE_LIMIT:
            return None
        receipt = receipt | {"payload_sha256": sha256(body).hexdigest(), "bytes": len(body),
                             "available_by": None, "status": "quarantined"}
        with self.db:
            self.db.execute("INSERT INTO quarantine VALUES (?,?,?)",
                            (attempt, body, canonical_json(receipt)))
        return receipt

    def quarantined(self, attempt):
        row = self.db.execute("SELECT body,receipt FROM quarantine WHERE attempt=?", (attempt,)).fetchone()
        if row is None:
            return None
        body, serialized = row
        receipt = decode_json(serialized)
        if (sha256(body).hexdigest() != receipt["payload_sha256"] or len(body) != receipt["bytes"]
                or receipt["available_by"] is not None or not self.receipt_manifest(receipt)):
            raise Rejected("Quarantine failed integrity verification.")
        return receipt

    def stage(self, attempt, receipt, body, hook):
        receipt = receipt | {"payload_sha256": sha256(body).hexdigest(), "bytes": len(body)}
        immutable_write(self.root / "stage" / f"{attempt}.body", body)
        hook("body")
        immutable_write(self.root / "stage" / f"{attempt}.json", canonical_json(receipt).encode("ascii"))
        hook("receipt")
        return receipt

    def staged_receipt(self, attempt):
        path = self.root / "stage" / f"{attempt}.json"
        try:
            return decode_json(private_bytes(path))
        except FileNotFoundError:
            return None

    def receipt(self, attempt):
        row = self.db.execute("SELECT receipt FROM captures WHERE attempt=?", (attempt,)).fetchone()
        return decode_json(row[0]) if row else None

    def clear_stage(self, attempt):
        for suffix in ("json", "body"):
            (self.root / "stage" / f"{attempt}.{suffix}").unlink(missing_ok=True)
        sync_directory(self.root / "stage")

    def object_path(self, namespace, payload):
        if namespace not in NAMESPACES or not re.fullmatch("[a-f0-9]{64}", payload):
            raise Rejected("Invalid object address.")
        return self.root / namespace / payload

    def finalize(self, attempt, receipt, bound, now, hook):
        if self.receipt(attempt) is not None:
            stored = self.receipt(attempt)
            if any(stored[key] != value for key, value in receipt.items()):
                raise Rejected("Staged receipt disagrees with the immutable index.")
            indexed = private_bytes(self.object_path(stored["namespace"], stored["payload_sha256"]))
            if sha256(indexed).hexdigest() != stored["payload_sha256"] or len(indexed) != stored["bytes"]:
                raise Rejected("Indexed raw object failed recovery verification.")
            return stored
        body = private_bytes(self.root / "stage" / f"{attempt}.body")
        payload = receipt["payload_sha256"]
        if (sha256(body).hexdigest() != payload or len(body) != receipt["bytes"]
                or receipt["namespace"] != bound.namespace or receipt["target"] != bound.target):
            raise Rejected("Staged body or request evidence failed verification.")
        rows, saturated = bound.validate(body, self.game)
        if saturated != receipt["saturated"] or len(rows) != receipt["rows"]:
            raise Rejected("Staged response shape disagrees with the receipt.")
        immutable_write(self.object_path(bound.namespace, payload), body)
        hook("promotion")
        if now < parse_stamp(receipt["received"]):
            raise Rejected("Ingestion clock predates receipt.")
        complete = receipt | {"ingested": stamp(now)}
        with self.db:
            self.db.execute(
                "INSERT INTO captures VALUES (?,?,?,?)", (attempt, bound.namespace, payload, canonical_json(complete)),
            )
            available = None if saturated else receipt["available_by"]
            self.db.executemany("INSERT INTO observations VALUES (?,?,?,?,?,?)", (
                (attempt, *row_observation(receipt, index, row, available))
                for index, row in enumerate(rows)
            ))
            if bound.request.route == "/games" and not saturated:
                manual = self.queue.slot(receipt["slot"]).priority == MANUAL_CANARY
                for row in rows:
                    self.index_game(row, attempt, parse_stamp(receipt["received"]), available is not None,
                                    followups=not manual)
        hook("index")
        return complete

    def index_game(self, row, attempt, observed, trusted, *, followups):
        game = Game.from_row(row)
        prior = self.db.execute("SELECT row_json,first_final FROM games WHERE id=?", (game.game_id,)).fetchone()
        if not trusted:
            return
        first_final = prior[1] if prior and game.status == "final" else None
        if game.status == "final" and first_final is None:
            first_final = stamp(observed)
            if followups and prior is not None and Game.from_row(decode_json(prior[0])).status != "final":
                self.queue.game_followups(self.manifest, game, observed)
        self.db.execute(
            "INSERT INTO games VALUES (?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
            "row_json=excluded.row_json,attempt=excluded.attempt,first_final=excluded.first_final",
            (game.game_id, canonical_json(row), attempt, first_final),
        )

    def verify(self, ledger):
        """Reconcile object hashes, receipts, row versions and their ledger references."""
        if self.db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise Rejected("Observation index failed integrity check.")
        if self.db.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise Rejected("Observation index has invalid references.")
        if any((self.root / "stage").iterdir()):
            raise Rejected("The staging area has unreconciled files.")
        expected_objects = {name: set() for name in NAMESPACES}
        expected_attempts = set()
        for attempt, namespace, payload, serialized in self.db.execute("SELECT * FROM captures"):
            receipt = decode_json(serialized)
            body = private_bytes(self.object_path(namespace, payload))
            if (sha256(body).hexdigest() != payload or receipt["payload_sha256"] != payload
                    or len(body) != receipt["bytes"] or namespace != receipt["namespace"]
                    or not self.receipt_manifest(receipt)):
                raise Rejected("Capture receipt or raw object failed integrity check.")
            history = ledger.attempts(receipt["slot"])
            recorded = next((result for request_id, result in history if request_id == attempt), None)
            if (recorded is None or recorded.get("payload_sha256") != payload
                    or recorded.get("received") != receipt["received"]
                    or recorded.get("outcome") not in {"captured", "saturated"}):
                raise Rejected("Capture receipt has no matching completed attempt.")
            expected_objects[namespace].add(payload)
            expected_attempts.add(attempt)
            raw_rows = decode_json(body)
            available = None if receipt["saturated"] else receipt["available_by"]
            expected = [row_observation(receipt, i, row, available) for i, row in enumerate(raw_rows)]
            actual = self.db.execute(
                "SELECT row_index,row_key,revision,available_by,event_at FROM observations "
                "WHERE attempt=? ORDER BY row_index",
                (attempt,),
            ).fetchall()
            if expected != actual or len(actual) != receipt["rows"]:
                raise Rejected("Observation versions do not match the raw object.")
        ledger_captures = {
            attempt for attempt, result, manifest in ledger.db.execute(
                "SELECT r.id,r.result_json,p.manifest FROM requests r JOIN prospective_attempts a ON a.request_id=r.id "
                "JOIN prospective_reservations p ON p.id=a.reservation_id",

            )
            if result is not None and self.known_manifest(manifest)
            and decode_json(result).get("outcome") in {"captured", "saturated"}
        }
        if expected_attempts != ledger_captures:
            raise Rejected("Ledger names a capture missing from the observation index.")
        if any({path.name for path in (self.root / name).iterdir()} != expected
               for name, expected in expected_objects.items()):
            raise Rejected("Orphaned or missing raw objects require review.")
        for (attempt,) in self.db.execute("SELECT attempt FROM quarantine"):
            receipt = self.quarantined(attempt)
            history = ledger.attempts(receipt["slot"])
            recorded = next((result for request_id, result in history if request_id == attempt), None)
            if (recorded is None or recorded.get("outcome") != "quarantined"
                    or recorded.get("payload_sha256") != receipt["payload_sha256"]):
                raise Rejected("Quarantined response lacks a matching ledger disposition.")
        return len(expected_attempts)


def row_observation(receipt, index, row, available):
    route = receipt["route"]
    target = receipt["target"]
    time_field = "startDate" if route in ("/games", "/games/teams", "/games/players") else "wallclock"
    raw = row.get(time_field)
    try:
        event = stamp(parse_stamp(raw)) if raw is not None else None
    except ValueError:
        event = None
    return index, row_identity(route, target, row), digest(row), available, event


def row_identity(route, target, row):
    fields = {
        "/games": ("id",), "/games/teams": ("gameId", "teamId"), "/games/players": ("gameId", "teamId"),
        "/teams/roster": ("teamId", "season"), "/ratings/history": ("teamId", "date", "series"),
        "/plays/game": ("id", "gameId"), "/substitutions/game": ("gameId", "teamId", "athleteId"),
        "/lineups/game": ("teamId", "idHash"), "/recruiting/players": ("id", "year"),
        "/recruiting/teams": ("teamId", "year"), "/recruiting/portal": ("id", "year"),
    }[route]
    values = [row.get(field) for field in fields]
    if route == "/lineups/game":
        values.insert(0, int(target.rsplit("/", 1)[1]))
    return canonical_json(values if all(value is not None for value in values) else ["unresolved", digest(row)])
