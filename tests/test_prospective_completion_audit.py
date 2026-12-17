"""Clean-process acceptance checks for the dormant recovery audit."""

import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

from scripts.prospective.configuration import Configuration, code_sha256
import test_prospective_recovery as recovery_fixtures


ROOT = Path(__file__).resolve().parents[1]

PROBE = """
import errno
import json
import os
from pathlib import Path
import runpy
import sqlite3
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import patch

repo, root, case, fingerprint = sys.argv[1:]
repo, root = Path(repo), Path(root)
sys.path.insert(0, str(repo))
assert "scripts.prospective.schemas" not in sys.modules


def deny_network(event, _args):
    if event in {"socket.connect", "socket.getaddrinfo"}:
        raise AssertionError("network access from an offline audit test")


sys.addaudithook(deny_network)
from scripts.prospective import configuration, isolation
assert "scripts.prospective.schemas" not in sys.modules

loaded = runpy.run_path(str(repo / "docs/operations/audit_recovery_completion.py"))
main = loaded["main"]
main.__globals__.update(APP=repo, ETC=root / "etc", DATA=root, REVIEWED=fingerprint)
uid = os.getuid() or 813
role = SimpleNamespace(pw_uid=uid, pw_gid=os.getgid(), pw_dir=str(root / "empty-home"), pw_name="fixture")
original_run = subprocess.run
original_stat = Path.stat
original_fstat = os.fstat
original_connect = sqlite3.connect
original_landlock = isolation.kernel_filesystem
dropped = False


def run(argv, *args, **kwargs):
    if argv[0] == "systemctl":
        if "is-enabled" in argv:
            return subprocess.CompletedProcess(argv, 1, "disabled", "")
        elif "show" in argv:
            output = "inactive"
        elif "list-unit-files" in argv:
            if case == "service-denied":
                return subprocess.CompletedProcess(argv, 1, "", "PRIVATE-BUS-DIAGNOSTIC")
            return subprocess.CompletedProcess(argv, 1, "", "")
        else:
            output = ""
        return subprocess.CompletedProcess(argv, 0, output, "")
    assert argv[-1] == "fingerprint"
    assert kwargs.pop("user") == uid
    kwargs.pop("group")
    kwargs.pop("extra_groups")
    return original_run(argv, *args, **kwargs)


def read_control(path):
    return json.loads(path.read_bytes())


def root_archive_stat(path, *args, **kwargs):
    info = original_stat(path, *args, **kwargs)
    if path.name.startswith(".recovery-closed."):
        fields = list(info)
        fields[4] = 0
        return os.stat_result(fields)
    return info


def fixture_fstat(fd):
    info = original_fstat(fd)
    if os.getuid() == 0 and not dropped:
        fields = list(info)
        fields[4] = uid
        return os.stat_result(fields)
    return info


def select_uid(_uid):
    global dropped
    dropped = True


def confine(read_only, writable):
    assert "scripts.prospective.schemas" in sys.modules
    original_landlock(read_only, writable)
    try:
        (root / "outside").read_bytes()
    except PermissionError:
        pass
    else:
        raise AssertionError("Landlock failed to deny a read outside the approved roots")


def connect(database, **kwargs):
    if case == "ledger-denied" and "requests.sqlite3" in database:
        raise PermissionError(errno.EACCES, "PRIVATE-DATABASE-PATH")
    return original_connect(database, **kwargs)


with patch.object(subprocess, "run", run), patch.object(configuration, "read_control", read_control), (
    patch.object(Path, "stat", root_archive_stat)
), patch("pwd.getpwnam", return_value=role), patch.object(os, "fstat", fixture_fstat), (
    patch.object(os, "setgroups")
), patch.object(os, "setgid"), patch.object(os, "setuid", select_uid), (
    patch.object(isolation, "kernel_filesystem", confine)
), patch.object(sqlite3, "connect", connect):
    raise SystemExit(main())
"""


class CompletionAuditTest(unittest.TestCase):
    def test_clean_entrypoint_with_landlock_and_sanitized_failures(self):
        fixture = recovery_fixtures.RecoveryTest()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        root = fixture.root
        etc = root / "etc"
        etc.mkdir()
        uid = os.getuid() or 813
        fixture.document.update(state=str(root / "2027"), approval=str(etc / "approval.json"), broker_uid=uid)
        fixture.old = Configuration.from_document(fixture.document)
        fixture.old_approval = fixture.approval(fixture.old, "original", fixture.original_begin,
                                               fixture.original_expires)
        fingerprint = code_sha256(ROOT)
        fixture.incident_fixture()
        fixture.maintenance()
        fixture.clock.advance(3600)
        approval = fixture.renewal_approval()
        self.assertEqual(fixture.run_broker(fixture.config, approval, plan=fixture.plan)["status"], "canary-complete")
        (etc / "dispatcher.json").write_text(json.dumps(
            fixture.document | {"manifest": fixture.document["manifest"] | {"code_sha256": "c" * 64}}
        ))
        (etc / "recovery.json").write_text(json.dumps(fixture.plan_doc))
        archive = etc / ".recovery-closed.fixture"
        archive.mkdir(mode=0o700)
        (archive / "approval.json").write_text(json.dumps(approval))
        (root / "outside").write_bytes(b"synthetic protected sentinel")
        databases = (root / "ledger/requests.sqlite3", root / "2027/observations.sqlite3")
        originals = [path.read_bytes() for path in databases]

        for case, exit_code, expected in (
            ("ok", 0, ("PASS planner timer disabled globally", "PASS read-only Landlock rules installed",
                       "PASS completion report shared_remaining")),
            ("service-denied", 1, ("FAIL planner timer disabled globally [command exit 1]",
                                   "PASS observation index integrity")),
            ("ledger-denied", 1, ("FAIL ledger immutable open [EACCES]", "SKIP ledger integrity",
                                  "PASS observation index integrity")),
        ):
            with self.subTest(case=case):
                process = subprocess.run(
                    [sys.executable, "-IB", "-c", PROBE, str(ROOT), str(root), case, fingerprint],
                    env={"PATH": os.defpath}, capture_output=True, text=True, timeout=30,
                )
                self.assertEqual(process.returncode, exit_code, process.stdout + process.stderr)
                for line in expected:
                    self.assertIn(line, process.stdout)
                self.assertNotIn("PRIVATE-", process.stdout + process.stderr)
                self.assertNotIn(str(root), process.stdout + process.stderr)
                if not exit_code:
                    self.assertNotIn("FAIL ", process.stdout)
                    self.assertEqual(json.loads(process.stdout.splitlines()[-1])["issued_attempts"], 17)
                else:
                    self.assertFalse(any(line.startswith("{") for line in process.stdout.splitlines()))
        self.assertEqual([path.read_bytes() for path in databases], originals)
