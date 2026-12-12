"""Owner-controlled configuration and explicit, expiring activation records."""

from dataclasses import dataclass, fields
from datetime import date, datetime, timedelta
from hashlib import sha256
from pathlib import Path
import os
import re
import stat

from scripts.prospective.contracts import PARTITION, Manifest, Rejected, Request, UnavailableGame, decode_json, digest, parse_stamp
from scripts.prospective.dispatcher import Permit
from scripts.prospective.ledger import Budget

MAX_CONFIGURATION_BYTES = 65536
MAX_CANARY_ATTEMPTS = 18
MAX_CANARY_BYTES = 512 * 1024**2
MAX_CANARY_DURATION = timedelta(minutes=45)


def read_control(path):
    """Owner means root for the provisioned cross-UID workstation roles."""
    path = Path(path)
    if not path.is_absolute() or path.resolve() != path:
        raise Rejected("Control path must be absolute and canonical.")
    if any(parent.stat().st_uid != 0 or parent.stat().st_mode & 0o022 for parent in path.parents):
        raise Rejected("Control path ancestors must be root-owned and non-writable by other identities.")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0
                or info.st_mode & 0o037 or info.st_size > MAX_CONFIGURATION_BYTES):
            raise Rejected("Control file must be root-owned with restricted permissions.")
        content = stream.read(MAX_CONFIGURATION_BYTES + 1)
    if len(content) > MAX_CONFIGURATION_BYTES:
        raise Rejected("Control file exceeds its limit.")
    return decode_json(content)


def exact_fields(value, allowed):
    if not isinstance(value, dict) or set(value) != set(allowed):
        raise Rejected("Invalid configuration fields.")
    return value


def positive_uid(value):
    return type(value) is int and 0 < value < 4294967295


def path_value(value):
    if not isinstance(value, str):
        raise Rejected("Invalid workstation path.")
    path = Path(value)
    if not path.is_absolute() or path.resolve() != path:
        raise Rejected("Workstation path must be absolute and canonical.")
    return path


def parse_manifest(document):
    if not isinstance(document, dict):
        raise Rejected("Invalid acquisition manifest.")
    params = dict(document)
    if params.pop("partition", None) != PARTITION:
        raise Rejected("Wrong acquisition partition.")
    try:
        for field in ("start", "stop"):
            params[field] = parse_stamp(params[field])
        for field in ("routes", "roster_teams", "portal_fields", "portal_team_fields"):
            if field in params:
                if not isinstance(params[field], list):
                    raise Rejected("Invalid manifest list field.")
                params[field] = tuple(params[field])
        for field in ("cycle_start", "cycle_stop"):
            if params.get(field) is not None:
                params[field] = date.fromisoformat(params[field])
        manifest = Manifest(**params)
    except (KeyError, ValueError, TypeError):
        raise Rejected("Invalid acquisition manifest.") from None
    if manifest.schema_version != "cbbd-v1" or manifest.sha256 != digest(document):
        raise Rejected("Production requires a canonical, versioned endpoint contract.")
    return manifest


@dataclass(frozen=True)
class Configuration:
    pin: str
    manifest: Manifest
    ledger: Path
    state: Path
    approval: Path
    planner_uid: int
    broker_uid: int
    canary_uid: int
    active_start: datetime
    active_stop: datetime
    requests: tuple[Request, ...]

    @classmethod
    def from_document(cls, doc):
        exact_fields(doc, ("manifest", "ledger", "state", "approval", "planner_uid", "broker_uid", "canary_uid",
                           "active_start", "active_stop", "canary_requests"))
        principals = tuple(doc[key] for key in ("planner_uid", "broker_uid", "canary_uid"))
        if not all(map(positive_uid, principals)) or len(set(principals)) != 3:
            raise Rejected("Use distinct unprivileged planner, dispatcher and canary roles.")
        manifest = parse_manifest(doc["manifest"])
        paths = tuple(path_value(doc[key]) for key in ("ledger", "state", "approval"))
        if paths[0].is_relative_to(paths[1]) or paths[1].is_relative_to(paths[0]):
            raise Rejected("Ledger and partition state require separate directory roots.")
        if any(paths[2].is_relative_to(path) for path in paths[:2]):
            raise Rejected("Activation may not live in dispatcher-writable state.")
        begin, end = parse_stamp(doc["active_start"]), parse_stamp(doc["active_stop"])
        if not manifest.start <= begin < end <= manifest.stop:
            raise Rejected("Active-season window is outside the approved manifest.")
        requests = doc["canary_requests"]
        if not isinstance(requests, list) or len(requests) > MAX_CANARY_ATTEMPTS - 2:
            raise Rejected("Canary must declare a finite ordered request list.")
        import json
        typed = tuple(Request.decode(json.dumps(request)) for request in requests)
        if len({request.encoded() for request in typed}) != len(typed) or any(
                request.route == "/info" or request.route not in manifest.routes for request in typed):
            raise Rejected("Canary list contains duplicate legs or an unsupported route.")
        for request in typed:
            try:
                request.bind(manifest, lambda _: None)
            except UnavailableGame:
                pass  # Require fresh accepted game evidence immediately before transport.
        return cls(digest(doc), manifest, *paths, *principals, begin, end, typed)


@dataclass(frozen=True)
class Authorization:
    identity: str
    mode: str
    begin: datetime
    permit: Permit
    budget: Budget

    @classmethod
    def read(cls, doc, config, mode, now):
        exact_fields(doc, ("authorization", "mode", "not_before", "expires", "configuration_sha256",
                           "enabled", "workspace_bytes", "budget"))
        begin, expiry = parse_stamp(doc["not_before"]), parse_stamp(doc["expires"])
        if (mode not in ("shadow", "canary") or doc["mode"] != mode or doc["configuration_sha256"] != config.pin
                or not isinstance(doc["authorization"], str)
                or not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", doc["authorization"])
                or not config.manifest.start <= begin <= now < expiry <= config.manifest.stop):
            raise Rejected("No current owner approval for this workstation operation.")
        permit = Permit(config.manifest.sha256, expiry, doc["enabled"], doc["workspace_bytes"])
        permit.check(config.manifest, now)
        budget = Budget(**exact_fields(doc["budget"], (field.name for field in fields(Budget))))
        if mode == "canary":
            check_canary(config, begin, expiry, permit, budget)
        return cls(doc["authorization"], mode, begin, permit, budget)


def check_canary(config, begin, expiry, permit, budget):
    requests = config.requests
    windows = {(request.start, request.stop) for request in requests if request.start is not None}
    game_ids = {request.game_id for request in requests if request.game_id is not None}
    if (not requests or expiry - begin > MAX_CANARY_DURATION
            or begin.strftime("%Y-%m") != expiry.strftime("%Y-%m")
            or type(budget.job_limit) is not int
            or not len(requests) + 2 <= budget.job_limit <= MAX_CANARY_ATTEMPTS
            or permit.workspace_bytes > MAX_CANARY_BYTES or config.manifest.split_depth != 0
            or len(windows) > 1 or any(stop - start > timedelta(days=1) for start, stop in windows)
            or len(game_ids) > 2 or any(request.route == "/recruiting/portal" for request in requests)):
        raise Rejected("The authenticated canary exceeds its finite scope.")


def code_sha256(root):
    files = sorted((root / "scripts" / "prospective").glob("*.py"))
    files.extend(root / path for path in (
        "tools/prospective_worker.py", "scripts/cbbd_cache.py", "scripts/check_cbbd_coverage.py",
        "scripts/s05r_preflight.py",
    ))
    return digest([(str(path.relative_to(root)), sha256(path.read_bytes()).hexdigest()) for path in files])
