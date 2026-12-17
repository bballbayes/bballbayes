"""Owner-controlled configuration and explicit, expiring activation records."""

from dataclasses import dataclass, fields
from datetime import date, datetime, time, timedelta
from hashlib import sha256
import json
from pathlib import Path
import os
import re
import stat

from scripts.prospective.contracts import (
    CLASS_ROUTES, GAME_ROUTES, INFO, PARTITION, RATINGS, ROSTER, SEASON, UTC, Manifest, Rejected, Request,
    UnavailableGame, decode_json, digest, integer, parse_stamp,
)
from scripts.prospective.dispatcher import Permit
from scripts.prospective.ledger import Budget

MAX_CONFIGURATION_BYTES = 65536
MAX_CANARY_ATTEMPTS = 18
MAX_CANARY_BYTES = 512 * 1024**2
MAX_CANARY_DURATION = timedelta(minutes=45)
CANARY_ROUTES = (INFO, "/games", ROSTER, RATINGS, "/games/teams", "/games/players", *GAME_ROUTES, *CLASS_ROUTES)


def canary_requests(day, games):
    start = datetime.combine(day, time.min, UTC)
    # The provider window is inclusive, so exclude the next UTC midnight.
    stop = start + timedelta(days=1, microseconds=-1)
    return (
        Request("/games", SEASON, start, stop), Request(ROSTER, SEASON), Request(RATINGS, SEASON, day=day),
        Request("/games/teams", SEASON, start, stop), Request("/games/players", SEASON, start, stop),
        *(Request(route, game_id=game[0]) for route in GAME_ROUTES for game in games),
        *(Request(route, SEASON) for route in CLASS_ROUTES),
    )


def read_control(path, *, maximum_bytes=MAX_CONFIGURATION_BYTES):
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
                or info.st_mode & 0o037 or info.st_size > maximum_bytes):
            raise Rejected("Control file must be root-owned with restricted permissions.")
        content = stream.read(maximum_bytes + 1)
    if len(content) > maximum_bytes:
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
    canary_games: tuple[tuple[int, int, int], ...]

    @classmethod
    def from_document(cls, doc):
        exact_fields(doc, ("manifest", "ledger", "state", "approval", "planner_uid", "broker_uid", "canary_uid",
                           "active_start", "active_stop", "canary_requests", "canary_games"))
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
        requests, games = doc["canary_requests"], doc["canary_games"]
        if not isinstance(requests, list) or not isinstance(games, list):
            raise Rejected("Canary requires an ordered request and game list.")
        if games and (len(games) != 2 or any(
                not isinstance(game, list) or len(game) != 3
                or not all(integer(value) and value <= 2147483647 for value in game)
                or game[1] == game[2] for game in games) or games[0][0] == games[1][0]):
            raise Rejected("Canary requires two distinct reviewed game and team identities.")
        typed = tuple(Request.decode(json.dumps(request)) for request in requests)
        if bool(typed) != bool(games) or (typed and (
                typed[0].start is None
                or typed != canary_requests(typed[0].start.date(), games)
                or set(manifest.routes) != set(CANARY_ROUTES))):
            raise Rejected("Canary must pin the exact approved request sequence.")
        for request in typed:
            try:
                request.bind(manifest, lambda _: None)
            except UnavailableGame:
                pass  # Require fresh accepted game evidence immediately before transport.
        return cls(digest(doc), manifest, *paths, *principals, begin, end, typed, tuple(map(tuple, games)))


@dataclass(frozen=True)
class Authorization:
    identity: str
    mode: str
    begin: datetime
    permit: Permit
    budget: Budget
    recovery_sha256: str | None = None
    execution_code_sha256: str | None = None

    @classmethod
    def read(cls, doc, config, mode, now):
        fields_for_mode = ("recovery_sha256",) if mode == "recovery" else ()
        if mode == "recovery" and isinstance(doc, dict) and "execution_code_sha256" in doc:
            fields_for_mode += ("execution_code_sha256",)
        exact_fields(doc, ("authorization", "mode", "not_before", "expires", "configuration_sha256",
                           "enabled", "workspace_bytes", "budget", *fields_for_mode))
        begin, expiry = parse_stamp(doc["not_before"]), parse_stamp(doc["expires"])
        if (mode not in ("shadow", "canary", "recovery") or doc["mode"] != mode or doc["configuration_sha256"] != config.pin
                or not isinstance(doc["authorization"], str)
                or not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", doc["authorization"])
                or not config.manifest.start <= begin <= now < expiry <= config.manifest.stop):
            raise Rejected("No current owner approval for this workstation operation.")
        permit = Permit(config.manifest.sha256, expiry, doc["enabled"], doc["workspace_bytes"])
        permit.check(config.manifest, now)
        budget = Budget(**exact_fields(doc["budget"], (field.name for field in fields(Budget))))
        if mode != "shadow":
            check_canary(config, begin, expiry, permit, budget)
        recovery_sha256 = doc.get("recovery_sha256")
        if mode == "recovery" and (budget.job_limit != MAX_CANARY_ATTEMPTS
                                   or not isinstance(recovery_sha256, str)
                                   or not re.fullmatch(r"[0-9a-f]{64}", recovery_sha256)):
            raise Rejected("Recovery requires a specific evidence pin and cumulative attempt ceiling.")
        execution_code = doc.get("execution_code_sha256")
        if "execution_code_sha256" in fields_for_mode and (
                not isinstance(execution_code, str) or not re.fullmatch(r"[0-9a-f]{64}", execution_code)):
            raise Rejected("Renewal requires a specific execution software fingerprint.")
        return cls(doc["authorization"], mode, begin, permit, budget, recovery_sha256, execution_code)


def check_canary(config, begin, expiry, permit, budget):
    requests = config.requests
    if (not requests or requests[0].start is None or requests != canary_requests(requests[0].start.date(), config.canary_games)
            or expiry - begin > MAX_CANARY_DURATION
            or begin.strftime("%Y-%m") != expiry.strftime("%Y-%m") or budget.month != begin.strftime("%Y-%m")
            or requests[0].stop >= begin
            or type(budget.job_limit) is not int
            or not len(requests) + 2 <= budget.job_limit <= MAX_CANARY_ATTEMPTS
            or permit.workspace_bytes > MAX_CANARY_BYTES or config.manifest.split_depth != 0):
        raise Rejected("The authenticated canary exceeds its finite scope.")


def code_sha256(root):
    files = sorted((root / "scripts" / "prospective").glob("*.py"))
    files.extend(root / path for path in (
        "tools/prospective_worker.py", "tools/historical_acquisition.py", "scripts/cbbd_cache.py", "scripts/check_cbbd_coverage.py",
        "scripts/s05r_preflight.py", "scripts/cbbd_normalization.py",
    ))
    return digest([(str(path.relative_to(root)), sha256(path.read_bytes()).hexdigest()) for path in files])
