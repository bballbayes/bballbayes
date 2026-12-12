"""Offline Linux isolation, unattended scheduling and peak queue capacity."""

from datetime import timedelta
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts.prospective.contracts import Rejected, Request
from scripts.prospective.isolation import MAX_FRAME, read_request
from scripts.prospective.queue import CORRECTION, INITIAL, RUN_ATTEMPTS, RUN_SECONDS, Slot, TICK
from test_prospective_acquisition import MANIFEST, NOW, QUERY, FakeClock, info, reply, scenario

ROOT = Path(__file__).resolve().parents[1]


class OperationsTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_landlock_seccomp_and_clean_fds_under_unattended_child(self):
        for name in ("planner", "dispatcher", "protected", "secrets"):
            (self.root / name).mkdir(mode=0o700)
            (self.root / name / "sentinel").write_text("synthetic " + name)
        (self.root / "planner" / "alias").symlink_to(self.root / "protected" / "sentinel")
        fd = os.open(self.root / "protected" / "sentinel", os.O_RDONLY)
        self.addCleanup(os.close, fd)
        environment = {"PYTHONPATH": str(ROOT / "tools" / "offline"), "PYTHONNOUSERSITE": "1",
                       "PYTHONDONTWRITEBYTECODE": "1"}
        for role in ("planner", "dispatcher"):
            with self.subTest(role=role):
                process = subprocess.run(
                    [sys.executable, "-c", KERNEL_PROBE, str(ROOT), str(self.root), role, str(fd)],
                    cwd=self.root, env=environment, pass_fds=(fd,), stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True, check=False,
                )
                self.assertEqual(process.returncode, 0, process.stderr.decode())
                self.assertEqual(process.stdout.decode().strip(), f"{role}: kernel denials verified")

    def test_local_frames_check_peer_identity_and_bound_length(self):
        writer, reader = socket.socketpair()
        with writer, reader:
            body = QUERY.encoded().encode("ascii")
            os.write(writer.fileno(), struct.pack("!I", len(body)) + body)
            try:
                reader.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
            except PermissionError:
                with self.assertRaisesRegex(Rejected, "OS did not disclose"):
                    read_request(reader, os.getuid())
            with patch.object(socket.socket, "getsockopt", return_value=struct.pack("3i", 99, os.getuid(), 99)):
                with self.assertRaisesRegex(Rejected, "not the permitted"):
                    read_request(reader, os.getuid() + 1)
                self.assertEqual(read_request(reader, os.getuid()), QUERY)
                os.write(writer.fileno(), struct.pack("!I", MAX_FRAME + 1))
                with self.assertRaisesRegex(Rejected, "request length"):
                    read_request(reader, os.getuid())
                invalid = b'{"route":"/games","selector":2027,"credential":"synthetic"}'
                os.write(writer.fileno(), struct.pack("!I", len(invalid)) + invalid)
                with self.assertRaisesRegex(Rejected, "Unexpected request arguments"):
                    read_request(reader, os.getuid())

    def test_two_day_unattended_restart_records_gaps_and_never_replays_a_completed_slot(self):
        disabled_start = NOW
        wake = NOW + timedelta(days=2)
        clock = FakeClock()
        with scenario(self.root, clock=clock) as case:
            case.bootstrap()
            case.dispatcher.plan_tick(disabled_start, MANIFEST.start, MANIFEST.stop)
            current = case.store.queue.pending(clock.now)[0]
            case.response = reply([])
            case.dispatcher.send(case.reserve(1, 1), current)
            case.dispatcher.plan_tick(disabled_start, MANIFEST.start, MANIFEST.stop)
            self.assertEqual(case.store.queue.disposition(current.id), "captured")
            self.assertEqual(case.store.verify(case.ledger), 1)

        with scenario(self.root, clock=FakeClock(wake)) as case:
            case.dispatcher.recover()
            case.dispatcher.plan_tick(disabled_start, MANIFEST.start, MANIFEST.stop)
            query = "SELECT due,disposition FROM due_slots WHERE priority=0 AND query LIKE '%/games%' ORDER BY due"
            slots = case.store.db.execute(query).fetchall()
            self.assertEqual(len(slots), 25)
            self.assertEqual(sum(state == "missed" for _, state in slots), 23)
            self.assertEqual(sum(state == "captured" for _, state in slots), 1)
            self.assertEqual(sum(state is None for _, state in slots), 1)
            self.assertEqual(case.store.queue.pending(wake)[0].due, wake)
            case.dispatcher.plan_tick(disabled_start, MANIFEST.start, MANIFEST.stop)
            self.assertEqual(case.store.db.execute(query).fetchall(), slots)
            self.assertEqual(case.store.verify(case.ledger), 1)
            self.assertEqual(case.transport_calls, [])

    def test_coalesces_recent_postgame_gaps_without_pre_activation_reconstruction(self):
        with scenario(self.root) as case:
            request = Request("/plays/game", game_id=123)
            old = Slot.create(request, NOW - timedelta(days=8), INITIAL, series="outside", durable=True)
            misses = [Slot.create(request, NOW - timedelta(days=i), INITIAL, series=str(i), durable=True)
                      for i in (1, 2, 3)]
            with case.store.db:
                for slot in [old, *misses]:
                    case.store.queue.insert(slot)
            case.store.queue.expire(NOW)
            case.store.queue.expire(NOW + timedelta(days=2))
            links = case.store.db.execute("SELECT missed,recovery FROM recovery_links").fetchall()
            self.assertEqual({source for source, _ in links}, {slot.id for slot in misses})
            self.assertEqual(len({target for _, target in links}), 1)
            self.assertEqual(case.store.queue.disposition(old.id), "missed")
            self.assertEqual(case.store.verify(case.ledger), 0)

    def test_peak_day_real_queue_orders_2160_game_requests_and_all_priority_slots(self):
        start = NOW.replace(hour=0)
        with scenario(self.root) as case:
            queue = case.store.queue
            queue.materialize(MANIFEST, start, start + timedelta(hours=23, minutes=45),
                              MANIFEST.start, MANIFEST.stop)
            routes = ("/plays/game", "/substitutions/game", "/lineups/game")
            waves = (4, 12, 18)
            games = 240
            with case.store.db:
                for wave in waves:
                    for game_id in range(1, games + 1):
                        dependency = None
                        for route in routes:
                            slot = Slot.create(Request(route, game_id=game_id), start + timedelta(hours=wave),
                                               INITIAL if wave == waves[0] else CORRECTION,
                                               series=f"wave-{wave}", durable=True)
                            queue.insert(slot, dependency)
                            dependency = slot.id
            seen = []
            for tick in range(96):
                now = start + tick * TICK
                queue.expire(now)
                with case.store.db:
                    for strike in range(min(RUN_ATTEMPTS, RUN_SECONDS // 4)):
                        available = queue.pending(now + timedelta(seconds=4 * strike), limit=1)
                        if not available:
                            break
                        slot = available[0]
                        queue.finish(slot.id, "mock-processed")
                        seen.append((slot.priority, slot.request.route, tick, strike))
            self.assertEqual(sum(route in routes for _, route, _, _ in seen), 2160)
            self.assertEqual(sum(route == "/games" for _, route, _, _ in seen), 12)
            self.assertEqual(sum(route in {"/teams/roster", "/ratings/history"} for _, route, _, _ in seen), 3)
            self.assertEqual(case.store.db.execute("SELECT count(*) FROM due_slots WHERE disposition='missed'")
                             .fetchone()[0], 0)
            self.assertTrue(all(strike == 0 for _, route, _, strike in seen if route == "/games"))
            shared_tick = [route for _, route, tick, _ in seen if tick == 18 * 4]
            self.assertEqual(shared_tick[:2], ["/games", "/ratings/history"])
            self.assertLess(max(strike for _, _, _, strike in seen), RUN_ATTEMPTS)
            self.assertEqual(case.transport_calls, [])

    def test_account_probe_precedes_ready_metered_work(self):
        with scenario(self.root) as case:
            case.ledger.fence()
            case.dispatcher.plan_tick(NOW, MANIFEST.start, MANIFEST.stop)
            probe = case.dispatcher.probe_slot()
            case.dispatcher.add(probe)
            case.response = info()
            self.assertEqual(case.dispatcher.run(case.reserve(1, 0), case.clock.advance), 1)
            self.assertEqual(case.transport_calls, ["/info"])
            self.assertEqual(case.store.queue.disposition(probe.id), "verified")
            self.assertEqual(case.store.queue.pending(case.clock.now)[0].request.route, "/games")

    def test_dispatch_batches_respect_attempt_and_elapsed_limits(self):
        with scenario(self.root) as case:
            case.bootstrap()
            for index in range(RUN_ATTEMPTS + 7):
                case.fresh_slot(series=str(index))
            case.response = reply([])
            total = case.reserve(RUN_ATTEMPTS + 7, RUN_ATTEMPTS + 7)
            self.assertEqual(case.dispatcher.run(total, case.clock.advance), RUN_ATTEMPTS)
            self.assertEqual(case.ledger.remaining(total), 7)
            self.assertEqual(case.dispatcher.run(total, case.clock.advance), 7)
            self.assertEqual(case.store.verify(case.ledger), RUN_ATTEMPTS + 7)
            # Clock-only fixture uses the remaining monotonic deadline of each send.
            for index in range(40):
                case.fresh_slot(series=f"slow-{index}")
            def slow(_target, deadline):
                case.clock.advance(deadline - case.clock.elapsed)
                raise TimeoutError
            case.dispatcher.transport = slow
            elapsed = case.clock.elapsed
            tranche = case.reserve(40, 40)
            self.assertEqual(case.dispatcher.run(tranche, case.clock.advance), 30)
            self.assertEqual(case.clock.elapsed - elapsed, RUN_SECONDS)
            self.assertEqual(case.ledger.remaining(tranche), 10)


KERNEL_PROBE = """
import errno
import os
from pathlib import Path
import socket
import sys
root, fixtures, role, fd = sys.argv[1:]
sys.path.insert(0, root)
from scripts.prospective.isolation import seal_role
fixtures = Path(fixtures)
# Keep the bytes readable by the launching UID so the denial demonstrates kernel role policy.
assert (fixtures / role / 'sentinel').is_file()
seal_role(writable=(fixtures / role,))
assert (fixtures / role / 'sentinel').read_text() == 'synthetic ' + role
peer = 'dispatcher' if role == 'planner' else 'planner'
for path in (fixtures / 'protected' / 'sentinel', fixtures / 'secrets' / 'sentinel',
             fixtures / peer / 'sentinel', fixtures / 'planner' / 'alias'):
    try:
        path.open('rb').close()
    except PermissionError:
        pass
    else:
        raise AssertionError('cross-role file opened')
try:
    os.fstat(int(fd))
except OSError as failure:
    assert failure.errno == errno.EBADF
else:
    raise AssertionError('inherited descriptor stayed open')
for family in (socket.AF_INET, socket.AF_INET6, socket.AF_UNIX):
    try:
        socket.socket(family)
    except PermissionError:
        pass
    else:
        raise AssertionError('socket creation allowed')
print(role + ': kernel denials verified')
"""
