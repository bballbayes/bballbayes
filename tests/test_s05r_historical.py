from contextlib import closing
from datetime import datetime, timedelta, timezone
from email.message import Message
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import s05r_historical as history
from scripts.s05r_acquire import PLAYER_BOX, ROSTER, Stop
from scripts.s05r_historical_audit import Appearance, make_audit, prior_appearance_proxy, summarize_year
from scripts.s05r_preflight import open_ledger


NOW = datetime(2026, 12, 10, tzinfo=timezone.utc)


def approval():
    return {
        "authorize": "execute historical player-box and roster acquisition", "plan_sha256": "digest",
        "approved_utc_date": "2026-12-10", "quota_month_utc": "2026-12",
        "terms_effective_date": history.RIGHTS_VERSION, "core_endpoints_confirmed": True,
        "other_account_clients_paused": True, "licensee": "Fixture", "accounting_evidence": "Fixture",
        "additional_cost_usd": 0, "approved_attempts": 10, "approved_workspace_bytes": 40 * 1024**2,
        "dashboard_remaining_metered_calls": 1000, "nonledger_project_attempts_upper_bound": 5,
        "other_project_commitments_upper_bound": 0, "other_shared_metered_commitments_upper_bound": 0,
    }


class FakeResponse:
    def __init__(self, body, remaining=None):
        self.body = json.dumps(body).encode()
        self.status = 200
        self.length = len(self.body)
        self.headers = Message()
        self.headers["Content-Type"] = "application/json"
        if remaining is not None:
            self.headers["X-CallLimit-Remaining"] = str(remaining)

    def getheader(self, name, default=None):
        return self.headers.get(name, default)

    def read(self, size):
        return self.read1(size)

    def read1(self, size):
        chunk, self.body = self.body[:size], self.body[size:]
        self.length -= len(chunk)
        return chunk


class HistoricalTest(unittest.TestCase):
    def test_exact_seasons_partitions_and_split(self):
        queries = list(history.base_queries())
        self.assertEqual(len(queries), 225)
        self.assertEqual({params["season"] for _, params in queries}, set(range(2017, 2026)))
        for year in history.YEARS:
            windows = [params for route, params in queries if route == PLAYER_BOX and params["season"] == year]
            self.assertEqual(len(windows), 24)
            self.assertEqual(history.parse_time(windows[0]["startDateRange"]).date().isoformat(),
                             f"{year-1}-07-01")
            for a, b in zip(windows, windows[1:]):
                self.assertEqual(history.parse_time(a["endDateRange"]) + history.MILLISECOND,
                                 history.parse_time(b["startDateRange"]))
        descendants = history.split_window(queries[0][1])
        self.assertEqual(descendants[0][1]["startDateRange"], queries[0][1]["startDateRange"])
        self.assertEqual(descendants[1][1]["endDateRange"], queries[0][1]["endDateRange"])
        self.assertEqual(history.parse_time(descendants[0][1]["endDateRange"]) + history.MILLISECOND,
                         history.parse_time(descendants[1][1]["startDateRange"]))

    def test_roster_fallback_reuses_exact_pilot_program_capture(self):
        query = ROSTER, {"season": 2018}
        plan = {"pilot_captures": [{"endpoint": ROSTER, "team_id": 2, "params": {"season": 2018}}],
                "seasons": {"2018": {"programs": {"1": "One", "2": "Two", "3": "Three", "4": None}}}}
        ledger = {history.query_key(*query): [{"outcome": "accepted", "returned_team_ids": [1]}]}
        with patch.object(history, "base_queries", return_value=iter([query])):
            self.assertEqual(history.pending_queries(plan, ledger), [(ROSTER, {"season": 2018, "team": "Three"})])

    def test_protected_or_misdirected_response_is_rejected(self):
        payload = [{"season": 2026, "teamId": 1, "team": "One", "players": []}]
        with self.assertRaises(Stop):
            history.validate_rows(ROSTER, {"season": 2025}, {}, payload)
        payload[0]["season"] = 2025
        with self.assertRaises(Stop):
            history.validate_rows(ROSTER, {"season": 2025, "team": "Two"}, {"1": "One"}, payload)

    def test_approval_date_and_exact_plan_are_required(self):
        self.addCleanup(os.umask, os.umask(0o077))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "approval.json"
            path.write_text(json.dumps(approval()))
            self.assertEqual(history.authorize(path, "digest", NOW)["approved_attempts"], 10)
            with self.assertRaises(Stop):
                history.authorize(path, "different", NOW)
            with self.assertRaises(Stop):
                history.authorize(path, "digest", NOW + timedelta(days=1))
            path.write_text(json.dumps(approval() | {"approved_attempts": 5001}))
            with self.assertRaises(Stop):
                history.authorize(path, "digest", NOW)

    def test_http_simulation_shares_ledger_and_reuses_accepted_capture(self):
        self.addCleanup(os.umask, os.umask(0o077))
        query = ROSTER, {"season": 2018}
        plan = {"pilot_manifest_sha256": "pilot", "pilot_captures": [],
                "seasons": {"2018": {"programs": {"1": "One"}}}}
        account = {"tierName": "Tier 6", "patronLevel": 6, "monthlyLimit": 500000,
                   "remainingCalls": 1000, "usedCalls": 499000, "sharedPool": True,
                   "products": ["cfb", "cbb"], "resetAt": "2027-01-01T00:00:00Z"}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            workspace = root / "job"
            workspace.mkdir(mode=0o700)
            with closing(open_ledger(root)) as db, patch.multiple(
                history, utc_now=lambda: NOW, pilot_inputs=lambda _: ("pilot", []),
                base_queries=lambda: iter([query]),
            ), patch("scripts.s05r_preflight.datetime", wraps=datetime) as clock, patch(
                "scripts.s05r_preflight.HTTPSConnection"
            ) as info, patch("scripts.s05r_acquire.HTTPSConnection") as transport, patch(
                "scripts.s05r_acquire.utc_now", return_value=NOW
            ), patch("scripts.s05r_historical.time.sleep"):
                clock.now.return_value = NOW
                info.return_value.getresponse.return_value = FakeResponse(account)
                transport.return_value.getresponse.return_value = FakeResponse(
                    [{"season": 2018, "teamId": 1, "team": "One", "players": []}], 999,
                )
                history.run(db, workspace, root, plan, "digest", approval(), "fixture-secret")
                history.run(db, workspace, root, plan, "digest", approval(), "fixture-secret")
                self.assertEqual(db.execute("SELECT count(*) FROM requests").fetchone()[0], 2)
                info.return_value.request.assert_called_once()
                transport.return_value.request.assert_called_once()
                self.assertNotIn(b"fixture-secret", (workspace / "raw/2.json").read_bytes())

    def test_offline_audit_rejects_tampered_saturated_parent(self):
        self.addCleanup(os.umask, os.umask(0o077))
        with tempfile.TemporaryDirectory() as folder, closing(open_ledger(Path(folder))) as database:
            root = Path(folder)
            history.bind_job(database, "digest")
            with database:
                database.execute(
                    "INSERT INTO requests VALUES (1, ?, ?, ?, ?, 1, ?, ?)",
                    ("2026-12", history.PACKAGE, PLAYER_BOX, "{}", NOW.isoformat(),
                     json.dumps({"outcome": "saturated", "path": "raw/1.json", "sha256": "wrong"})),
                )
            (root / "raw").mkdir(mode=0o700)
            (root / "raw/1.json").write_text("[]")
            with patch("scripts.s05r_historical_audit.read_plan", return_value=({}, "digest")), patch(
                "scripts.s05r_historical_audit.pending_queries", return_value=[]
            ):
                with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                    make_audit(root, root, root)

    def test_over_budget_stops_before_status_request(self):
        self.addCleanup(os.umask, os.umask(0o077))
        with tempfile.TemporaryDirectory() as folder, closing(open_ledger(Path(folder))) as database:
            owner = approval() | {"other_project_commitments_upper_bound": 400000}
            with self.assertRaisesRegex(Stop, "project attempt"):
                history.gate(database, NOW, owner, 0, [], True)


class ProxyTest(unittest.TestCase):
    def test_uses_only_eligible_past_same_team_and_marks_verified_separately(self):
        cutoff = datetime(2025, 1, 10, tzinfo=timezone.utc)
        def row(season, game, team, identity, hours, **extra):
            return Appearance(season, game, team, (identity, str(identity)), 8,
                              cutoff - timedelta(hours=hours), NOW, **extra)
        data = [
            row(2025, 1, 1, 1, 25), row(2024, 2, 1, 2, 900), row(2025, 8, 1, 3, 25),
            row(2025, 3, 2, 4, 25), row(2025, 4, 1, 5, 23), row(2026, 5, 1, 6, 25),
            row(2025, 6, 1, 7, 25, known_late_at=cutoff + timedelta(days=1)),
        ]
        kwargs = {"target_season": 2025, "target_game": 8, "team": 1, "cutoff": cutoff}
        inferred = prior_appearance_proxy(data, **kwargs, delay_hours=24)
        self.assertEqual(inferred, {"same_season": {(1, "1"): 8}, "previous_season": {(2, "2"): 8}})
        self.assertEqual(len(prior_appearance_proxy(data, **kwargs, delay_hours=12)["same_season"]), 2)
        self.assertEqual(len(prior_appearance_proxy(data, **kwargs, delay_hours=48)["same_season"]), 0)
        self.assertFalse(any(prior_appearance_proxy(data, **kwargs, delay_hours=24,
                                                   require_verified_version=True).values()))

    def test_only_cutoff_eligible_keys_can_create_namespace_conflicts(self):
        cutoff = datetime(2025, 1, 10, tzinfo=timezone.utc)
        older = Appearance(2025, 1, 1, (1, "a"), 10, cutoff - timedelta(days=2), NOW)
        future = Appearance(2025, 2, 1, (1, "b"), 12, cutoff + timedelta(days=1), NOW)
        values = {"target_season": 2025, "target_game": 5, "team": 1, "cutoff": cutoff, "delay_hours": 24}
        self.assertEqual(prior_appearance_proxy([older, future], **values)["same_season"], {(1, "a"): 10})
        competing = Appearance(2025, 3, 1, (1, "b"), 12, cutoff - timedelta(days=1), NOW)
        self.assertFalse(prior_appearance_proxy([older, competing], **values)["same_season"])

    def test_reconciliation_preserves_empty_final_and_roster_denominators(self):
        key = (2025, 1, 9)
        schedule = {"season": 2025, "id": 1, "status": "final", "homeTeamId": 9, "awayTeamId": 10,
                    "homePoints": 25, "awayPoints": 24, "homePeriodPoints": [12, 13],
                    "awayPeriodPoints": [12, 12], "startTimeTbd": False,
                    "startDate": "2025-01-01T08:00:00Z"}
        refs = {"/games": {(2025, 1): [schedule]},
                "/games/teams": {key: [{"teamStats": {"fouls": {"total": 2}}}]}, "/teams": {}}
        player = {"athleteId": 11, "athleteSourceId": "11", "minutes": 35, "starter": True,
                  "points": 25, "fouls": 1}
        box = {"players": [player], "gameMinutes": 40}
        rosters = {9: {"a": [{"id": 11, "sourceId": "11", "startSeason": 2025, "endSeason": 2025}]}}
        report, _, _, _, _ = summarize_year(2025, {9, 10}, refs, {key: {"a": box}},
                                            rosters, {(key, "a"): NOW}, set())
        self.assertEqual(report["expected_final_sides"], 2)
        self.assertEqual(report["thresholds"]["coverage"]["numerator"], 1)
        self.assertEqual(report["thresholds"]["points_to_final"]["denominator"], 2)
        self.assertEqual(report["thresholds"]["nonempty_rosters"]["denominator"], 2)
        self.assertEqual(report["thresholds"]["same_season_join"]["status"], "pass")
        self.assertEqual(report["thresholds"]["minutes_qualified"]["status"], "fail")

        self.assertEqual(report["thresholds"]["fouls"],
                         {"numerator": 0, "denominator": 2, "floor": .95, "status": "fail"})
        self.assertEqual(report["thresholds"]["player_field:fouls"],
                         {"numerator": 1, "denominator": 1, "floor": .99, "status": "pass"})
        self.assertEqual(report["signed_differences"]["fouls"], {-1: 1})

        # The projections can agree even when full source-record hashes differ.
        conflicting, _, events, _, _ = summarize_year(
            2025, {9, 10}, refs, {key: {"a": box, "b": box}}, rosters, {}, set(),
        )
        self.assertEqual(conflicting["conflicting_revisions"], 1)
        self.assertEqual(conflicting["thresholds"]["coverage"]["numerator"], 1)
        self.assertEqual(conflicting["metrics"]["fouls"], {"no_comparison": 2})
        self.assertEqual(conflicting["metrics"]["five_starters"], {"no_comparison": 1})
        self.assertFalse(events)
