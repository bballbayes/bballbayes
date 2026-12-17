"""Entrypoint for inactive prospective workstation unit templates."""

import argparse
from datetime import timedelta
from pathlib import Path
import os
import re
import socket
import sqlite3
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.prospective import schemas  # Preload endpoint checks before applying Landlock.
from scripts.cbbd_cache import CacheError, canonical_json
from scripts.prospective.clock import host_clock
from scripts.prospective.configuration import Authorization, Configuration, code_sha256, exact_fields, read_control
from scripts.prospective.contracts import Rejected, parse_stamp
from scripts.prospective.dispatcher import StorageFailure
from scripts.prospective.isolation import (
    authenticate_peer, close_inherited, kernel_filesystem, seal_role, seal_socket_creation,
)
from scripts.prospective.ledger import account_session
from scripts.prospective.recovery import RecoveryPlan, resolve
from scripts.prospective.runtime import run_work
from scripts.prospective.store import Transition, acquisition_store
from scripts.prospective.transport import HttpsTransport, credential

CONTROL = "/etc/bballbayes-prospective/dispatcher.json"
SOCKET = "/run/bballbayes-prospective.sock"
TRANSITION = "/etc/bballbayes-prospective/transition.json"
RECOVERY = "/etc/bballbayes-prospective/recovery.json"
RESOLUTION = "/etc/bballbayes-prospective/recovery-resolution.json"
ACTIONS = {b"T": "shadow", b"C": "canary", b"R": "recovery"}
HOST_FILES = ("/etc/hosts", "/etc/resolv.conf", "/etc/nsswitch.conf", "/etc/gai.conf", "/etc/host.conf")


def read_byte(stream, timeout):
    stream.settimeout(timeout)
    payload = stream.recv(1)
    if len(payload) != 1:
        raise Rejected("Incomplete workstation frame.")
    return payload


def client(action, socket_path=SOCKET):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as stream:
        stream.settimeout(5)
        stream.connect(socket_path)
        # The host system manager binds the listening endpoint as root.
        authenticate_peer(stream, 0)
        seal_role(stream=stream)
        stream.sendall(action)
        return 0 if read_byte(stream, 655) == b"K" else 1


def broker(stream, config_path):
    config = Configuration.from_document(read_control(config_path))
    if os.getuid() != config.broker_uid or os.geteuid() != config.broker_uid:
        raise Rejected("Incorrect workstation dispatcher identity.")
    # Establish one allowed identity before reading any application frame.
    allowed = None
    for principal in (config.planner_uid, config.canary_uid):
        try:
            authenticate_peer(stream, principal)
        except Rejected:
            continue
        allowed = principal
        break
    if allowed is None:
        raise Rejected("Unapproved workstation client.")
    action = read_byte(stream, 3)
    mode = ACTIONS.get(action)
    modes = {"shadow"} if allowed == config.planner_uid else {"canary", "recovery"}
    if mode not in modes:
        raise Rejected("Operation is outside the authenticated peer role.")
    if not (set(config.manifest.routes) - {"/info"}) <= schemas.CHECKS.keys():
        raise Rejected("A reviewed endpoint validation profile is required.")
    def authorization():
        reading = host_clock()
        if not reading.trusted:
            raise Rejected("Host clock is not synchronized within the approved bound.")
        return Authorization.read(read_control(config.approval), config, mode, reading.now)

    activation = authorization()
    expected_code = activation.execution_code_sha256 or config.manifest.code_sha256
    if expected_code != code_sha256(ROOT):
        raise Rejected("Installed software differs from the approved fingerprint.")
    recovery = RecoveryPlan.read(read_control(RECOVERY)) if mode == "recovery" else None
    credential_dir = Path(os.environ.get("CREDENTIALS_DIRECTORY", ""))
    if not credential_dir.is_absolute() or not credential_dir.is_dir():
        raise Rejected("A systemd credential mount is required.")

    def load_key():
        if authorization() != activation:
            raise Rejected("Owner activation changed before credential retrieval.")
        try:
            return credential(credential_dir)
        except OSError:
            raise Rejected("Systemd credential is unavailable.") from None

    transport = HttpsTransport(load_key)
    close_inherited(stream)
    trusted_files = [Path(path).resolve() for path in HOST_FILES if Path(path).is_file()]
    trusted_files.extend((Path(config_path), config.approval))
    kernel_filesystem((credential_dir, Path("/usr/lib")), (config.ledger, config.state), trusted_files)
    with account_session(config.ledger, allow_migration=False) as ledger:
        with acquisition_store(config.state, config.manifest,
                               require_binding=activation.execution_code_sha256 is not None) as store:
            health = run_work(ledger, store, config, authorization, transport, host_clock, time.sleep,
                              recovery=recovery)
    print(canonical_json(health), flush=True)
    stream.sendall(b"K" if health["status"] in {"idle", "tick-complete", "canary-complete"} else b"E")


def transition_store(config_path, approval_path):
    config = Configuration.from_document(read_control(config_path))
    approval = exact_fields(read_control(approval_path), (
        "previous", "successor", "approved_at", "approval", "configuration_sha256",
    ))
    clock = host_clock()
    if (os.getuid() != config.broker_uid or os.geteuid() != config.broker_uid
            or config.manifest.code_sha256 != code_sha256(ROOT)
            or approval["configuration_sha256"] != config.pin or not clock.trusted
            or not timedelta(0) <= clock.now - parse_stamp(approval["approved_at"]) <= timedelta(minutes=45)):
        raise Rejected("No verified quiescent manifest transition approval.")
    transition = Transition(*(approval[key] for key in ("previous", "successor", "approved_at", "approval")))
    close_inherited()
    kernel_filesystem((Path("/usr/lib"),), (config.ledger, config.state))
    with account_session(config.ledger, allow_migration=False) as ledger:
        with acquisition_store(config.state, config.manifest, transition=transition, ledger=ledger):
            pass


def resolve_recovery(config_path, plan_path, resolution_path):
    config = Configuration.from_document(read_control(config_path))
    plan = RecoveryPlan.read(read_control(plan_path))
    approval = exact_fields(read_control(resolution_path),
                            ("configuration_sha256", "recovery_sha256", "approved_at", "authorization"))
    reading = host_clock()
    if (os.getuid() != config.broker_uid or os.geteuid() != config.broker_uid
            or config.manifest.code_sha256 != code_sha256(ROOT) or not reading.trusted
            or approval["configuration_sha256"] != config.pin or approval["recovery_sha256"] != plan.pin
            or not isinstance(approval["authorization"], str)
            or not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", approval["authorization"])
            or approval["authorization"] == plan.authorization
            or not timedelta(0) <= reading.now - parse_stamp(approval["approved_at"]) <= timedelta(minutes=45)):
        raise Rejected("No verified recovery maintenance approval.")
    close_inherited()
    seal_socket_creation()
    with account_session(config.ledger, allow_migration=False) as ledger:
        if os.path.lexists(config.approval) or os.path.lexists(SOCKET):
            raise Rejected("Close activation and stop the socket before recovery maintenance.")
        kernel_filesystem((Path("/usr/lib"),), (config.ledger, config.state))
        resolve(ledger, config, plan, approval["authorization"], reading.now)
    print("Recovery manifest and incident resolution recorded.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("tick", "canary", "recovery", "broker", "fingerprint", "transition", "resolve-recovery"))
    args = parser.parse_args()
    try:
        if args.action == "fingerprint":
            print(code_sha256(ROOT))
            return 0
        if args.action == "transition":
            transition_store(CONTROL, TRANSITION)
            return 0
        if args.action == "resolve-recovery":
            resolve_recovery(CONTROL, RECOVERY, RESOLUTION)
            return 0
        if args.action == "broker":
            with socket.socket(fileno=os.dup(0)) as stream:
                broker(stream, CONTROL)
            return 0
        return client({"tick": b"T", "canary": b"C", "recovery": b"R"}[args.action])
    except (OSError, ValueError, TypeError, KeyError, CacheError, StorageFailure, sqlite3.Error):
        print("Prospective workstation operation stopped before further dispatch.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
