from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from scripts.s05r_preflight import check_info, checked_account, open_ledger


class AccountCheckTest(unittest.TestCase):
    def test_known_account_contract_and_current_reset(self):
        now = datetime(2025, 12, 10, tzinfo=timezone.utc)
        account = {
            "tierName": "Free", "patronLevel": 0, "monthlyLimit": 1000, "remainingCalls": 810,
            "usedCalls": 190, "sharedPool": True, "products": ["cfb", "cbb"],
            "resetAt": "2026-01-01T00:00:00.000Z",
        }
        result = checked_account(json.dumps(account), now)
        self.assertEqual(result["remaining_calls"], 810)
        self.assertEqual(result["reset_at_utc"], "2026-01-01T00:00:00+00:00")
        for change in ({"usedCalls": 189}, {"tierName": "Admin"}, {"products": ["cfb"]},
                       {"resetAt": "2025-12-01T00:00:00Z"}, {"patronLevel": 6}, {"monthlyLimit": 500000}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                checked_account(json.dumps(account | change), now)

    def test_failed_attempt_is_reserved_before_transport_and_not_repeated(self):
        with tempfile.TemporaryDirectory() as raw_dir:
            directory = Path(raw_dir)
            first = open_ledger(directory)
            self.addCleanup(first.close)
            observer = open_ledger(directory)
            self.addCleanup(observer.close)

            def network_failure(*args, **kwargs):
                self.assertEqual(observer.execute(
                    "SELECT endpoint, params_json, metered, result_json FROM requests"
                ).fetchall(), [("/info", "{}", 0, None)])
                raise OSError("synthetic transport failure")

            with patch("scripts.s05r_preflight.HTTPSConnection") as transport:
                connection = transport.return_value
                connection.request.side_effect = network_failure
                self.assertEqual(check_info(first, "synthetic-value"), "transport_failure")
                with self.assertRaises(sqlite3.IntegrityError):
                    check_info(observer, "synthetic-value")
                connection.request.assert_called_once()

            result = observer.execute("SELECT result_json FROM requests").fetchone()[0]
            self.assertEqual(json.loads(result)["outcome"], "transport_failure")
            self.assertNotIn("synthetic", result)

    def test_http_failure_body_is_not_read_or_retained(self):
        with tempfile.TemporaryDirectory() as raw_dir:
            database = open_ledger(Path(raw_dir))
            self.addCleanup(database.close)
            response = MagicMock(status=403)
            response.getheader.return_value = "810"
            with patch("scripts.s05r_preflight.HTTPSConnection") as transport:
                transport.return_value.getresponse.return_value = response
                self.assertEqual(check_info(database, "synthetic-value"), "http_failure")
            response.read.assert_not_called()
            result = json.loads(database.execute("SELECT result_json FROM requests").fetchone()[0])
            self.assertEqual((result["status"], result["remaining_header"]), (403, 810))
            self.assertNotIn("account", result)

    def test_success_persists_only_validated_account_fields(self):
        with tempfile.TemporaryDirectory() as raw_dir:
            database = open_ledger(Path(raw_dir))
            self.addCleanup(database.close)
            now = datetime(2025, 12, 10, tzinfo=timezone.utc)
            response = MagicMock(status=200)
            response.getheader.return_value = "810"
            response.read.return_value = json.dumps({
                "tierName": "Free", "patronLevel": 0, "monthlyLimit": 1000, "remainingCalls": 810,
                "usedCalls": 190, "sharedPool": True, "products": ["cfb", "cbb"],
                "resetAt": "2026-01-01T00:00:00.000Z", "unexpected": "synthetic-value",
            }).encode()
            with patch("scripts.s05r_preflight.HTTPSConnection") as transport:
                with patch("scripts.s05r_preflight.datetime", wraps=datetime) as clock:
                    clock.now.return_value = now
                    transport.return_value.getresponse.return_value = response
                    self.assertEqual(check_info(database, "synthetic-value"), "verified")
            result = database.execute("SELECT result_json FROM requests").fetchone()[0]
            self.assertEqual(json.loads(result)["account"]["used_calls"], 190)
            self.assertNotIn("synthetic", result)
