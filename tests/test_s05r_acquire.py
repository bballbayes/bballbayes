from collections import Counter
from datetime import datetime, timezone
from email.message import Message
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts import s05r_acquire as acquire
from scripts.s05r_preflight import open_ledger


NOW = datetime(2026, 12, 10, tzinfo=timezone.utc)
DASHBOARD = {
    "tier": "Tier 6", "monthly_limit": 500000, "quota_month_utc": "2026-12",
    "snapshot_date_utc": "2026-12-08", "recorded_project_attempts": 210,
    "remaining_metered_calls": 499990,
    "recorded_calls_by_endpoint": {"/games": 76, "/games/teams": 120, "/teams": 12, "/info": 2},
}
ATTESTATION = {
    "quota_month_utc": "2026-12", "dashboard_snapshot_date_utc": "2026-12-08",
    "owner_reviewed_on_utc": "2026-12-10", "unrecorded_transport_failures_upper_bound": 3,
    "other_attempts_outside_dashboard_and_request_ledger_upper_bound": 2,
    "outstanding_project_commitments_upper_bound": 399675,
    "outstanding_shared_metered_commitments_upper_bound": 499880,
    "attempts_and_commitments_evidence": "Synthetic records", "licensee": "Fixture",
    "rights_and_limits_evidence": "Synthetic review", "terms_effective_date": "2026-08-12",
    "core_endpoints_confirmed": True, "other_account_clients_paused_during_run": True,
    "additional_spend_usd": 0,
}


class Response:
    def __init__(self, payload, status, remaining):
        self.body = json.dumps(payload).encode()
        self.status = status
        self.length = len(self.body)
        self.headers = Message()
        self.headers["Content-Type"] = "application/json"
        self.headers["X-CallLimit-Remaining"] = str(remaining)

    def getheader(self, key, default=None):
        return self.headers.get(key, default)

    def read(self, length):
        return self.read1(length)

    def read1(self, length):
        chunk, self.body = self.body[:length], self.body[length:]
        self.length -= len(chunk)
        return chunk


class AcquisitionTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(os.umask, os.umask(0o077))
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.database = open_ledger(self.root)
        self.addCleanup(self.database.close)
        self.attempts = []
        self.data_responses = {}
        ids = {(year, team): index for year in acquire.SEASONS
               for index, team in enumerate(acquire.PANEL, start=1)}
        self.inputs = (self.database, self.root, "synthetic-bearer-token", ids, "panel-hash", DASHBOARD)

    def make_request(self, method, target, headers):
        self.assertEqual(method, "GET")
        self.assertEqual(headers["Authorization"], "Bearer synthetic-bearer-token")
        self.attempts.append(target)
        account = {
            "tierName": "Tier 6", "patronLevel": 6, "monthlyLimit": 500000,
            "remainingCalls": 499990, "usedCalls": 10,
            "sharedPool": True, "products": ["cfb", "cbb"], "resetAt": "2027-01-01T00:00:00Z",
        }
        if target == "/info":
            return Response(account, 200, 499990)
        status, payload = (self.data_responses[target].pop(0)
                           if self.data_responses.get(target) else (200, []))
        return Response(payload, status, 499990 - (len(self.attempts) - 1))

    def execute(self, attestation=ATTESTATION, *, live=True):
        with patch("scripts.s05r_acquire.utc_now", return_value=NOW):
            with patch("scripts.s05r_preflight.datetime", wraps=datetime) as clock:
                clock.now.return_value = NOW
                with patch("scripts.s05r_acquire.HTTPSConnection") as data, patch(
                    "scripts.s05r_preflight.HTTPSConnection"
                ) as info, patch("scripts.s05r_acquire.time.sleep"), patch(
                    "scripts.s05r_acquire.shutil.disk_usage",
                    return_value=SimpleNamespace(free=2 * acquire.WORKSPACE_LIMIT),
                ):
                    for transport in (info, data):
                        def request(*args, _transport=transport, **kwargs):
                            _transport.return_value.getresponse.return_value = self.make_request(*args, **kwargs)
                        transport.return_value.request.side_effect = request
                    return acquire.run(*self.inputs, attestation, execute=live)

    def test_budget_requires_amounts_and_rejects_one_attempt_over(self):
        self.assertEqual(acquire.budget(DASHBOARD, ATTESTATION, NOW, other_attempts=0), (499880, 499990, 5))
        for update in (
            {"unrecorded_transport_failures_upper_bound": None},
            {"other_attempts_outside_dashboard_and_request_ledger_upper_bound": True},
            {"outstanding_project_commitments_upper_bound": 399676},
            {"outstanding_shared_metered_commitments_upper_bound": 499881},
        ):
            with self.subTest(update=update), self.assertRaises(acquire.Stop):
                self.execute(ATTESTATION | update)
        self.assertEqual(self.attempts, [])

    def test_exact_plan_and_persistent_cache_resume(self):
        self.assertEqual(self.execute(live=False), 94)
        self.assertEqual(self.attempts, [])
        self.assertEqual(self.execute(), 0)
        endpoints = Counter(target.split("?")[0] for target in self.attempts)
        self.assertEqual(endpoints, {"/info": 1, acquire.PLAYER_BOX: 36, acquire.ROSTER: 36,
                                     acquire.RECRUITS: 18, acquire.PORTAL: 4})
        self.assertTrue(any("Saint%20Mary%27s" in target for target in self.attempts))
        self.assertFalse(any("seasonType" in target or "2026" in target for target in self.attempts))
        manifest = json.loads((self.root / "acquisition.json").read_text())
        self.assertEqual((manifest["empty_responses"], manifest["sentinel_repeats_pending"]), (94, 3))
        self.assertEqual(self.execute(), 0)
        self.assertEqual(len(self.attempts), 95)
        ledger = (self.root / "requests.sqlite3").read_bytes()
        self.assertNotIn(b"synthetic-bearer-token", ledger)

    def test_503_retries_once_and_429_stops(self):
        target = "/games/players?season=2017&team=Duke"
        self.data_responses[target] = [(503, []), (429, [])]
        with self.assertRaises(acquire.Stop):
            self.execute()
        self.assertEqual(self.attempts, ["/info", target, target])
        with self.assertRaises(acquire.Stop):
            self.execute()
        self.assertEqual(len(self.attempts), 3)

    def test_wrong_year_stays_private_and_blocks_resume(self):
        target = "/games/players?season=2017&team=Duke"
        self.data_responses[target] = [(200, [{"season": 2026}])]
        with self.assertRaises(acquire.Stop):
            self.execute()
        self.assertEqual(len(self.attempts), 2)
        self.assertEqual(sorted(item.suffix for item in (self.root / "raw").iterdir()), [".pending"])
        with self.assertRaises(acquire.Stop):
            self.execute()
        self.assertEqual(len(self.attempts), 2)

    def test_saturated_player_box_is_replaced_by_two_disjoint_queries(self):
        target = "/games/players?season=2017&team=Duke"
        row = {"season": 2017, "teamId": 1, "team": "Duke", "startDate": "2017-01-01T00:00:00Z",
               "players": [], "gameId": 1}
        self.data_responses[target] = [(200, [row] * 1000)]
        self.assertEqual(self.execute(), 0)
        split = [target for target in self.attempts if "DateRange" in target]
        self.assertEqual(len(split), 2)
        self.assertTrue(all(target.startswith("/games/players?season=2017&team=Duke&") for target in split))
        self.assertIn("2016-12-31T23%3A59%3A59.999", split[0])
        self.assertIn("2017-01-01T00%3A00%3A00.000", split[1])
        self.assertEqual(len(self.attempts), 97)

    def test_split_capacity_is_checked_before_issuing_more_requests(self):
        target = "/games/players?season=2017&team=Duke"
        row = {"season": 2017, "teamId": 1, "team": "Duke", "startDate": "2017-01-01T00:00:00Z",
               "players": [], "gameId": 1}
        self.data_responses[target] = [(200, [row] * 1000)]
        with patch("scripts.s05r_acquire.PILOT_LIMIT", 98), self.assertRaises(acquire.Stop):
            self.execute()
        self.assertEqual(self.attempts, ["/info", target])

    def test_credential_echo_is_stopped_before_body_is_persisted(self):
        target = "/games/players?season=2017&team=Duke"
        self.data_responses[target] = [(200, [{"secret": "synthetic-bearer-token"}])]
        with self.assertRaises(acquire.Stop):
            self.execute()
        raw = list((self.root / "raw").iterdir())
        self.assertEqual(len(raw), 1)
        self.assertNotIn(b"synthetic-bearer-token", raw[0].read_bytes())

    def test_storage_blocks_before_any_transport(self):
        with patch("scripts.s05r_acquire.RAW_LIMIT", acquire.BODY_LIMIT):
            with self.assertRaises(acquire.Stop):
                self.execute()
        self.assertEqual(self.attempts, [])

    def test_portal_rows_do_not_inherit_player_box_cap(self):
        rows = [{"year": 2024, "origin": None, "destination": None}] * 1001
        self.assertEqual(
            acquire.response_rows(acquire.PORTAL, {"year": 2024}, {}, json.dumps(rows)), 1001
        )

    def test_other_jobs_reserve_attempts_before_pilot_transport(self):
        with self.database:
            self.database.executemany(
                "INSERT INTO requests(quota_month, work_package, endpoint, params_json, metered, "
                "started_at_utc) VALUES (?, 'other job', '/info', '{}', 0, ?)",
                [("2026-11", NOW.isoformat()), ("2026-12", NOW.isoformat())],
            )
        with self.assertRaisesRegex(acquire.Stop, "project ceiling"):
            self.execute()
        self.assertEqual(self.attempts, [])
        self.assertEqual(self.execute(
            ATTESTATION | {"outstanding_project_commitments_upper_bound": 399674},
            live=False,
        ), 94)

    def test_valid_status_from_a_different_tier_blocks_data_requests(self):
        self.inputs = (*self.inputs[:-1], DASHBOARD | {
            "tier": "Tier 5", "monthly_limit": 200000, "remaining_metered_calls": 199990,
        })
        with self.assertRaisesRegex(acquire.Stop, "tier or advertised limit"):
            self.execute(ATTESTATION | {"outstanding_shared_metered_commitments_upper_bound": 0})
        self.assertEqual(self.attempts, ["/info"])
