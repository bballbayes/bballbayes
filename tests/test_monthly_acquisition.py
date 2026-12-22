"""DATA-07 exercises only disposable ledgers and fixture responses."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import textwrap
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts.monthly import Downloader, policy
from scripts.monthly_scope import HistoricalQuery, classify, load_seed, schedules
from scripts.monthly_validation import audit
from scripts.prospective.contracts import Rejected, ScopeViolation, decode_json, parse_stamp
from scripts.prospective.dispatcher import FixtureResponse
from scripts.prospective.historical_plan import Query, day_window
from scripts.prospective.ledger import account_session
from test_prospective_acquisition import FakeClock, game, info, reply
from tools import monthly_acquisition as cli
from tools.monthly_quota import inspect_stop


class MonthlyTest(unittest.TestCase):
    def test_empty_ratings_continues_and_restart_skips_both(self):
        queries = [Query("/ratings/history", 2017, f"2017-01-0{i}") for i in (2, 3)]
        rating = {"date": queries[1].start, "season": 2017, "teamId": 1, "series": "published",
                  "games": 2, "offensiveRating": None, "defensiveRating": None,
                  "netRating": None, "srs": None}
        clock = FakeClock()
        calls = []
        answers = iter([info(), reply([]), reply([rating])])

        def transport(target, deadline):
            calls.append(target)
            return next(answers)

        with tempfile.TemporaryDirectory() as root, account_session(Path(root)/"ledger") as ledger:
            ledger.fence()
            approval = policy(clock.now, 0, 0, 0)
            for _ in range(2):
                job = Downloader(ledger.db, Path(root)/"raw", approval, clock, transport)
                report = job.run(queries, clock.advance)
                self.assertEqual(report["status"], "complete")
                self.assertEqual(report["counts"], {"empty": 1, "captured": 1})
                self.assertEqual(report["attempts"], 3)
                self.assertEqual(job.store.body(job.store.receipt(2)["payload_sha256"]), b"[]")
            self.assertEqual(calls, ["/info", *(query.target for query in queries)])
            self.assertIsNone(ledger.incident())


class SweepTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        session = account_session(self.root / "ledger")
        self.ledger = session.__enter__()
        self.addCleanup(session.__exit__, None, None, None)
        self.ledger.fence()
        self.clock = FakeClock()
        self.queries = [Query("/ratings/history", 2017, f"2017-01-0{i}") for i in range(1, 7)]
        self.calls = []
        self.approval = policy(self.clock.now, 0, 0, 0)

    def job(self, *responses, **kwargs):
        feed = iter(responses)

        def transport(target, deadline):
            self.calls.append(target)
            answer = next(feed)
            if isinstance(answer, Exception):
                raise answer
            return answer

        return Downloader(self.ledger.db, self.root / "raw", self.approval, self.clock, transport, **kwargs)

    def test_retry_after_exhaustion_checkpoint_and_duplicate_sweep(self):
        first = self.job(info(), TimeoutError(), FixtureResponse(429, rate_limit="concurrency",
                                                               retry_after_seconds=90))
        report = first.run(self.queries[:2], self.clock.advance, limit=3)
        self.assertEqual(report["status"], "checkpoint")
        self.assertEqual(report["groups"]["2017:/ratings/history"]["pending"], 2)
        second = self.job(FixtureResponse(503), reply([]))
        result = second.run(self.queries[:2], self.clock.advance)
        self.assertEqual(result["counts"], {"failed": 1, "empty": 1})
        self.assertEqual(self.calls.count(self.queries[0].target), 3)
        self.assertGreaterEqual(self.clock.elapsed, 122)
        self.assertEqual(second.store.receipt(3)["result"]["rate_limit"], "concurrency")
        self.assertEqual(second.store.receipt(3)["result"]["retry_after_seconds"], 90)
        old = second.store.receipt(5)
        self.approval["sweep"] = 2
        job = self.job(reply([]))
        self.assertEqual(job.run(self.queries[1:2], self.clock.advance)["attempts"], 6)
        self.assertEqual(job.store.receipt(5), old)
        self.assertTrue(self.ledger.transition_ready())

    def test_schema_quarantine_malformed_and_zero_bytes_then_audit(self):
        wrong = {"date": "2017-01-01", "season": 2017, "missing": True}
        partial = {"date": "2017-01-04", "season": 2017, "teamId": 1}
        job = self.job(info(), reply([wrong]), FixtureResponse(200, (b"[",)),
                       FixtureResponse(200), reply([partial]), reply([]))
        report = job.run(self.queries[:5], self.clock.advance)
        self.assertEqual(report["counts"], {"quarantined": 1, "failed": 2, "captured": 1, "empty": 1})
        self.assertEqual(job.store.receipt(4)["result"]["reason"], "zero-bytes")
        for attempt in (3, 4):
            self.assertNotIn("payload_sha256", job.store.receipt(attempt))
        for _ in range(2):
            findings = audit(self.ledger.db, job.store, {}, self.root / "findings", "v1")
            self.assertFalse(findings["model_eligible"])
            self.assertEqual(findings["counts"]["quarantined"], 2)
            self.assertEqual(findings["counts"]["empty"], 1)
        obj = job.store.root / "objects" / job.store.receipt(2)["payload_sha256"]
        obj.chmod(0o600)
        obj.write_bytes(b"[]")
        with self.assertRaises(Rejected):
            audit(self.ledger.db, job.store, {}, self.root / "findings", "v2")

    def test_partition_and_unproven_identity_stop_before_retention(self):
        for year in (2016, 2026, 2027):
            with self.assertRaises(ScopeViolation):
                HistoricalQuery("/teams", year)
        with self.assertRaises(ScopeViolation):
            self.job().run([HistoricalQuery("/plays/game", 2025, game_id=1)], self.clock.advance)
        self.assertFalse(self.calls)
        job = self.job(info(), reply([{"date": "2017-01-01", "season": 2017,
                                       "child": [{"year": 2026, "marker": "private"}]}]))
        self.assertEqual(job.run(self.queries, self.clock.advance)["status"], "stopped")
        self.assertEqual(self.ledger.incident(), "monthly-partition")
        self.assertFalse(list((job.store.root / "objects").iterdir()))
        self.assertNotIn("private", str(job.store.receipt(2)))
        self.assertEqual(len(self.calls), 2)

    def test_recover_durable_receipt_without_another_send(self):
        first = self.job(info(), reply([]))
        first.run(self.queries, self.clock.advance, limit=1)
        with patch.object(first.ledger, "finish", side_effect=OSError):
            with self.assertRaises(OSError):
                first.run(self.queries[:1], self.clock.advance)
        self.assertTrue(self.ledger.unresolved())
        result = self.job().run(self.queries[:1], self.clock.advance)
        self.assertEqual(result["counts"], {"empty": 1})
        self.assertEqual(result["attempts"], 2)
        self.assertTrue(self.ledger.transition_ready())

    def test_unreceipted_start_is_counted_then_retried(self):
        first = self.job(info(), reply([]))
        first.run(self.queries, self.clock.advance, limit=1)
        with patch.object(first.store, "persist", side_effect=OSError):
            with self.assertRaises(OSError):
                first.run(self.queries[:1], self.clock.advance)
        job = self.job(reply([], remaining="499998"))
        self.assertEqual(job.run(self.queries[:1], self.clock.advance)["attempts"], 3)
        self.assertEqual(job.store.receipt(2)["result"]["outcome"], "interrupted")
        self.assertTrue(self.ledger.transition_ready())
        self.assertEqual(self.ledger.shared_remaining(job.budget, self.clock.now), 499998)

    def test_allocation_month_reset_and_revocation(self):
        self.assertEqual(self.approval["starts"], 100000)
        for params in ({"starts": 100001}, {"reserve": 7223}, {"sweep": False}):
            with self.assertRaises(Rejected):
                policy(self.clock.now, 0, 0, 0, **params)
        self.approval["starts"] = 2
        result = self.job(info(), reply([])).run(self.queries, self.clock.advance)
        self.assertEqual(result["status"], "allocation-paused")
        with self.assertRaises(Rejected):
            self.job(active=lambda: False)
        self.clock.advance(31 * 86400)
        with self.assertRaises(Rejected):
            self.job()
        self.approval = policy(self.clock.now, 0, 0, 0)
        result = self.job(info(self.clock.now), reply([])).run(self.queries[:2], self.clock.advance)
        self.assertEqual(result["attempts"], 2)
        self.assertEqual(result["counts"], {"empty": 2})
        self.assertEqual(self.calls.count(self.queries[0].target), 1)

    def test_project_and_provider_reserves_and_storage(self):
        with patch("scripts.monthly.shutil.disk_usage") as disk:
            disk.return_value.free = 0
            self.assertEqual(self.job().run(self.queries, self.clock.advance)["status"], "storage-paused")
        self.approval["outside_project"] = 400000 - 7224
        with self.assertRaises(Rejected):
            self.job().run(self.queries, self.clock.advance)
        self.assertFalse(self.calls)
        self.approval.update(outside_project=0, outside_metered=500000-7224)
        with self.assertRaises(Rejected):
            self.job(info()).run(self.queries, self.clock.advance)
        self.assertEqual(self.calls, ["/info"])

    def test_quota_contradiction_latches(self):
        job = self.job(info(), reply([], remaining="500000"))
        report = job.run(self.queries, self.clock.advance)
        self.assertEqual(report["status"], "stopped")
        self.assertEqual(report["reason"], "quota-mismatch")
        self.assertEqual(report["http_status"], 200)
        self.assertNotIn("observed_remaining", report)
        self.assertEqual(self.ledger.incident(), "monthly-quota")
        self.assertNotIn("payload_sha256", job.store.receipt(2))
        before = self.ledger.db.total_changes
        check = inspect_stop(self.ledger.db, job.store)
        self.assertEqual(self.ledger.db.total_changes, before)
        self.assertEqual(check["prior_bound"], 500000)
        self.assertEqual(check["minimum_remaining"], 499999)
        self.assertEqual(check["maximum_remaining"], 499999)
        self.assertEqual(check["observed_remaining"], 500000)
        self.assertEqual(check["protected_calls"], 7224)
        with patch.object(job.store, "receipt", return_value=job.store.receipt(1)):
            with self.assertRaises(Rejected):
                inspect_stop(self.ledger.db, job.store)

    def check_provider_stop(self, classification, reason):
        job = self.job(info(), FixtureResponse(429, (b"secret",), rate_limit=classification,
                                               retry_after_seconds=60))
        report = job.run(self.queries, self.clock.advance)
        self.assertEqual((report["status"], report["reason"]), ("stopped", reason))
        self.assertEqual(report["http_status"], 429)
        self.assertEqual(report["rate_limit"], classification or "unclassified")
        self.assertEqual(self.ledger.incident(), "monthly-quota")
        check = inspect_stop(self.ledger.db, job.store)
        self.assertEqual(check["http_status"], 429)
        self.assertEqual(check["rate_limit"], classification or "unclassified")
        self.assertEqual(check["retry_after_seconds"], 60)
        self.assertIsNone(check["observed_remaining"])
        self.assertNotIn("secret", str(job.store.receipt(2)))
        with self.assertRaises(Rejected):
            self.job().run(self.queries, self.clock.advance)
        self.assertEqual(len(self.calls), 2)

    def test_provider_monthly_limit_stays_latched(self):
        self.check_provider_stop("monthly-quota", "provider-monthly-quota")

    def test_unclassified_rate_limit_stays_latched(self):
        self.check_provider_stop(None, "unclassified-429")

    def test_429_and_contradictory_balance_preserve_both_signals(self):
        job = self.job(info(), FixtureResponse(429, remaining="0", rate_limit="monthly-quota"))
        report = job.run(self.queries, self.clock.advance)
        self.assertEqual(report["reason"], "quota-mismatch")
        self.assertEqual(report["http_status"], 429)
        self.assertEqual(report["rate_limit"], "monthly-quota")
        self.assertEqual(inspect_stop(self.ledger.db, job.store)["observed_remaining"], 0)
        self.assertEqual(self.ledger.incident(), "monthly-quota")

    def test_auth_failure_stops_without_raw_account_or_error(self):
        job = self.job(info(), FixtureResponse(401, (b"secret",)))
        self.assertEqual(job.run(self.queries, self.clock.advance)["status"], "stopped")
        for attempt in (1, 2):
            self.assertNotIn("payload_sha256", job.store.receipt(attempt))
            self.assertNotIn("secret", str(job.store.receipt(attempt)))
        self.assertEqual(len(self.calls), 2)

    def test_route_pause_then_systemic_stop(self):
        queries = self.queries + [HistoricalQuery("/teams", year) for year in (2017, 2018, 2019)]
        job = self.job(info(), *[FixtureResponse(404)] * 5)
        result = job.run(queries, self.clock.advance)
        self.assertEqual(result["status"], "systemic-stop")
        self.assertEqual(result["counts"], {"failed": 5, "blocked": 3})

    def test_saturation_keeps_parent_and_bisects(self):
        q = next(schedules())
        row = game("final", year=2017, tip=parse_stamp(q.start))
        job = self.job(info(), reply([row] * 3000), reply([row]), reply([]))
        result = job.run([q], self.clock.advance)
        self.assertEqual(result["counts"], {"captured": 1, "empty": 1})
        self.assertEqual(job.store.receipt(2)["result"]["outcome"], "split")
        left, right = q.split()
        self.assertEqual(left.stop, right.start)
        self.assertEqual(self.calls[-2:], [left.target, right.target])
        self.assertIn((2017, 123), job.games)

    def test_positive_schedule_constrains_boxes_and_events(self):
        rows = [[2025, 3, "2025-01-01T00:00:00Z", 1, 2, "final"],
                [2025, 4, "2025-01-01T00:00:00Z", 1, 2, "cancelled"]]
        games = load_seed(rows)
        q = HistoricalQuery("/plays/game", 2025, game_id=3)
        self.assertEqual(classify(q, [{"gameId": 3}], games)[0], "captured")
        for row in ({"gameId": 4}, {"gameId": 3, "teamId": 8}, {"gameId": 3, "season": 2026}):
            with self.assertRaises(ScopeViolation):
                classify(q, [row], games)
        box = day_window("/games/players", 2025, "2025-01-01")
        side = {"season": 2025, "gameId": 4, "startDate": rows[1][2],
                "teamId": 1, "opponentId": 2, "players": [], "isHome": True}
        self.assertEqual(classify(box, [side], games)[0], "captured")
        for fields in ({"isHome": False}, {"gameId": 7}, {"opponentId": 1}):
            with self.assertRaises(ScopeViolation):
                classify(box, [side | fields], games)
        with self.assertRaises(ScopeViolation):
            load_seed([[2026, *rows[0][1:]]])

    def test_monthly_archive_is_nonreplaceable_and_fixed_scope(self):
        owner = SimpleNamespace(pw_gid=os.getgid())
        args = SimpleNamespace(nonledger=5, outside_project=3, outside_metered=1, starts=100000,
                               storage_gib=80, reserve=7224, sweep=1)
        installed = ({"seed_sha256": "c"*64}, {}, (0, 1))
        active = self.root / "active.json"
        with (patch.object(cli, "CONFIG", self.root), patch.object(cli, "ACTIVE", active),
              patch.object(cli, "host_clock", self.clock), patch.object(cli, "installed", return_value=installed),
              patch.object(cli, "read_control", lambda p: decode_json(p.read_bytes())),
              patch.object(cli.pwd, "getpwnam", return_value=owner), patch.object(cli.os, "fchown"),
              patch.object(cli.os, "geteuid", return_value=0)):
            first = cli.authorize(args)
            self.assertEqual(first, cli.authorize(args))
            self.assertTrue(active.samefile(self.root / "2027-01.json"))
            args.starts -= 1
            with self.assertRaises(Rejected):
                cli.authorize(args)
            self.assertEqual(decode_json(active.read_bytes())["starts"], 100000)
            self.clock.advance(31 * 86400)
            cli.authorize(args)
            self.assertTrue(active.samefile(self.root / "2027-02.json"))
            self.assertTrue((self.root / "2027-01.json").exists())

    def test_all_automatic_selectors_and_resume_under_landlock(self):
        repo = Path(__file__).resolve().parents[1]
        child = textwrap.dedent("""
            from pathlib import Path
            import sys
            from scripts.prospective.isolation import kernel_filesystem
            from scripts.prospective.ledger import account_session
            from scripts.prospective.transport import check_target
            from scripts.monthly import policy, Downloader
            from scripts.monthly_scope import load_seed
            from test_prospective_acquisition import FakeClock, info, reply
            root = Path(sys.argv[1])
            clock = FakeClock()
            games = load_seed([[2025, 42, "2025-01-01T00:00:00Z", 1, 2, "final"]])
            seen = set()
            def fixture(target, deadline):
                check_target(target, ("/teams/directory", "/teams"))
                assert target not in seen and "2026" not in target
                seen.add(target)
                if target == "/info":
                    return info()
                if target.startswith("/teams/directory?"):
                    return reply(dict(season=int(target[-4:]), seasonLabel="test", teams=[], conferences=[]))
                return reply([])
            raw = root / "raw"
            raw.mkdir(mode=0o700)
            protected = root / "protected-2026"
            protected.write_bytes(b"fixture")
            with account_session(root / "ledger") as account:
                account.fence()
                kernel_filesystem((), (root / "ledger", raw))
                try:
                    protected.read_bytes()
                except PermissionError:
                    pass
                else:
                    raise AssertionError("Protected fixture was accessible")
                for expected in ("checkpoint", "complete"):
                    job = Downloader(account.db, raw, policy(clock.now, 0, 0, 0), clock, fixture, games=games)
                    report = job.run(None, clock.advance)
                    assert report["status"] == expected, report
                assert len(seen) == 160 and report["counts"]["empty"] == 159
                assert all(group["pending"] == 0 for group in report["groups"].values())
        """)
        env = os.environ | {"PYTHONPATH": os.pathsep.join([str(repo / "tools/offline"), str(repo / "tests")])}
        sandbox = self.root / "sandbox"
        sandbox.mkdir(mode=0o700)
        subprocess.run([sys.executable, "-c", child, str(sandbox)], cwd=repo, env=env, check=True, timeout=90)
