"""Publish immutable Parquet analytical generations from reconciled receipts."""

from hashlib import sha256
import os
from pathlib import Path
import shutil
import tempfile

from scripts.cbbd_cache import canonical_json
from scripts.prospective.configuration import parse_manifest
from scripts.prospective.contracts import PARTITION as CURRENT_PARTITION
from scripts.prospective.contracts import SEASON, Rejected, decode_json, digest
from scripts.prospective.filesystem import immutable_write, private_bytes, private_root, sync_directory
from scripts.prospective.historical_plan import DIRECTORY, PARTITION, validate_response
from scripts.prospective.store import CaptureStore, row_identity


def records(batch):
    """Yield scope-checked receipt/row pairs. Historical availability stays unknown."""
    for parent in batch.queries:
        for query, receipt in batch.leaf_captures(parent):
            body = batch.store.body(receipt["payload_sha256"])
            document = decode_json(body)
            rows, saturated = validate_response(query, document, batch.scope)
            if saturated or len(rows) != receipt["result"]["rows"]:
                raise Rejected("Historical receipt cannot be reproduced from its payload.")
            if query.route == DIRECTORY:
                if receipt["result"].get("conference_rows", len(document["conferences"])) != len(document["conferences"]):
                    raise Rejected("Historical directory conference count differs from its receipt.")
                rows = ([row | {"directory_record_type": "team"} for row in rows]
                        + [row | {"directory_record_type": "conference"} for row in document["conferences"]])
            yield query, receipt, rows


def file_hash(path):
    checksum = sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            checksum.update(block)
    return checksum.hexdigest()


def verify_generation(root, manifest):
    private_root(root, create=False)
    if decode_json(private_bytes(root / "manifest.json")) != manifest:
        raise Rejected("Published Parquet generation has a conflicting manifest.")
    if {path.name for path in root.iterdir()} != {"manifest.json", *(f"{name}.parquet" for name in manifest["files"])}:
        raise Rejected("Unexpected file in a published Parquet generation.")
    for table, evidence in manifest["files"].items():
        path = root / f"{table}.parquet"
        if path.is_symlink() or path.stat().st_size != evidence["bytes"] or file_hash(path) != evidence["sha256"]:
            raise Rejected("Published Parquet generation has a conflicting file.")


def prospective_records(store, ledger):
    store.verify(ledger)
    for attempt, namespace, payload, data in store.db.execute("SELECT * FROM captures ORDER BY attempt"):
        original = decode_json(data)
        if original["partition"] != CURRENT_PARTITION:
            raise Rejected("Prospective warehouse source is outside the current-season partition.")
        if original["saturated"]:
            continue
        document, = store.db.execute("SELECT document FROM manifest_history WHERE manifest=?",
                                     (original["manifest"],)).fetchone()
        manifest = parse_manifest(decode_json(document))
        slot = store.queue.slot(original["slot"])
        if slot is None:
            raise Rejected("Prospective warehouse source has no reviewed request slot.")
        bound = slot.request.bind(manifest, store.game)
        if (bound.target != original["target"] or bound.namespace != namespace
                or bound.request.route != original["route"] or original["attempt"] != attempt):
            raise Rejected("Prospective warehouse receipt differs from its approved request.")
        body = private_bytes(store.object_path(namespace, payload))
        if sha256(body).hexdigest() != payload:
            raise Rejected("Prospective warehouse payload changed after verification.")
        rows, saturated = bound.validate(body, store.game)
        if saturated or len(rows) != original["rows"]:
            raise Rejected("Prospective warehouse could not reproduce the accepted capture.")
        yield SEASON, original["route"], original, original["received"], original["available_by"], rows


def publish(batch, destination):
    entries = ((query.season, query.route, receipt, receipt["observed_at"], None, rows)
               for query, receipt, rows in records(batch))
    return publish_rows(entries, destination, batch.store.root, PARTITION, batch.pin)


def publish_current(store_root, db, ledger, destination):
    pin, = db.execute("SELECT manifest FROM partition_binding WHERE partition=?", (CURRENT_PARTITION,)).fetchone()
    store = CaptureStore(store_root, db, None)
    if not store.known_manifest(pin):
        raise Rejected("Prospective warehouse is missing its binding evidence.")
    return publish_rows(prospective_records(store, ledger), destination, store_root, CURRENT_PARTITION, pin)


def publish_rows(entries, destination, raw_root, partition, pin):
    try:
        import duckdb
    except ImportError:
        raise Rejected("Parquet publication requires the optional DuckDB package.") from None
    root = private_root(destination)
    if root.is_relative_to(raw_root) or raw_root.is_relative_to(root):
        raise Rejected("Keep analytical generations separate from raw capture objects.")
    with tempfile.TemporaryDirectory(prefix=".warehouse-", dir=root) as staging:
        stage = Path(staging)
        spill = stage / "spill"
        warehouse = duckdb.connect(":memory:", config={"temp_directory": str(spill)})
        try:
            warehouse.execute("BEGIN TRANSACTION")
            warehouse.execute("""CREATE TABLE receipts (
                attempt BIGINT, partition_name VARCHAR, season SMALLINT, endpoint VARCHAR,
                observed_at TIMESTAMPTZ, available_by TIMESTAMPTZ, payload_sha256 VARCHAR,
                receipt JSON)""")
            warehouse.execute("""CREATE TABLE observations (
                attempt BIGINT, season SMALLINT, endpoint VARCHAR, ordinal BIGINT,
                natural_key VARCHAR, row_sha256 VARCHAR, observed_at TIMESTAMPTZ, available_by TIMESTAMPTZ)""")
            warehouse.execute("CREATE TABLE row_versions (row_sha256 VARCHAR PRIMARY KEY, body JSON)")
            for season, endpoint, receipt, observed, available, rows in entries:
                prefix = (receipt["attempt"], season, endpoint)
                warehouse.execute("INSERT INTO receipts VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                                  (receipt["attempt"], partition, season, endpoint, observed,
                                   available, receipt["payload_sha256"], canonical_json(receipt)))
                if rows:
                    versions = [(digest(row), canonical_json(row)) for row in rows]
                    warehouse.executemany("INSERT OR IGNORE INTO row_versions VALUES (?, ?)", versions)
                    warehouse.executemany("INSERT INTO observations VALUES (?, ?, ?, ?, ?, ?, ?, ?)", [
                        (*prefix, ordinal, (canonical_json([row["directory_record_type"], row["id"]]) if endpoint == DIRECTORY
                                           else row_identity(endpoint, receipt["target"], row)),
                         version, observed, available)
                        for ordinal, (row, (version, _)) in enumerate(zip(rows, versions, strict=True))
                    ])
            warehouse.execute("COMMIT")
            files = {}
            for table in ("receipts", "observations", "row_versions"):
                path = stage / f"{table}.parquet"
                quoted = str(path).replace("'", "''")
                order = {"receipts": "attempt", "observations": "attempt, ordinal", "row_versions": "row_sha256"}[table]
                warehouse.execute(f"COPY (SELECT * FROM {table} ORDER BY {order}) TO '{quoted}' (FORMAT PARQUET, COMPRESSION ZSTD)")
                files[table] = {"sha256": file_hash(path), "bytes": path.stat().st_size,
                                "rows": warehouse.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]}
        finally:
            warehouse.close()
        if spill.exists():
            shutil.rmtree(spill)
        manifest = {"version": 2, "partition": partition, "source_pin": pin, "files": files}
        pin = digest(manifest)
        generation = root / pin
        if generation.exists():
            verify_generation(generation, manifest)
        else:
            for table in files:
                (stage / f"{table}.parquet").chmod(0o400)
            immutable_write(stage / "manifest.json", canonical_json(manifest).encode())
            # Parquet payloads and manifest are closed before the generation is published.
            for table in files:
                with (stage / f"{table}.parquet").open("rb") as stream:
                    os.fsync(stream.fileno())
            sync_directory(stage)
            try:
                stage.rename(generation)
            except OSError:
                if not generation.exists():
                    raise
                verify_generation(generation, manifest)
            sync_directory(root)
        return manifest
