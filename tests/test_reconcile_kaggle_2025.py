"""Exercise the Kaggle score audit with synthetic files and a private offline cache."""

from contextlib import closing
import json
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from scripts import check_cbbd_coverage as cbbd, reconcile_kaggle_2025 as audit
from scripts.cbbd_cache import CbbdCache


def provider_game(game_id, home=11, away=22, **updates):
    return {"id": game_id, "homeTeamId": home, "awayTeamId": away, "homePoints": 58,
            "awayPoints": 77, "status": "final", "startDate": "2024-11-02T03:30:00Z",
            "startTimeTbd": False, **updates}


class KaggleAuditTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.source = self.root / "kaggle"
        self.source.mkdir()
        (self.source / "MTeams.csv").write_text(
            "TeamID,TeamName,FirstD1Season,LastD1Season\n1,Alpha,2017,2025\n2,Beta,2017,2025\n"
        )
        (self.source / "MTeamSpellings.csv").write_text(
            "TeamNameSpelling,TeamID\nalpha state,1\n"
        )
        (self.source / "MSeasons.csv").write_text("Season,DayZero\n2025,10/31/2024\n")
        self.header = "Season,DayNum,WTeamID,WScore,LTeamID,LScore,WLoc,NumOT\n"
        for filename in audit.PHASE_FILES.values():
            (self.source / filename).write_text(self.header)
        self.regular = self.source / audit.PHASE_FILES["regular_including_conference_tournaments"]
        self.regular.write_text(self.header + "2025,1,2,77,1,58,A,0\n")

    def cache(self, games, teams):
        directory = self.root / "cache"
        with closing(CbbdCache(directory)) as cache:
            def save(endpoint, params, rows):
                cache.store(cbbd.API_ORIGIN, endpoint, params, "2025-06-01T00:00:00Z",
                            json.dumps(rows).encode(), rows)

            save("/teams", {"season": 2025}, teams)
            boundaries = cbbd.window_boundaries(2025)
            for start, end in zip(boundaries, boundaries[1:]):
                save("/games", {
                    "season": 2025, "startDateRange": start.isoformat(timespec="milliseconds"),
                    "endDateRange": (end - cbbd.MILLISECOND).isoformat(timespec="milliseconds"),
                }, games if start.month == 11 else [])
        return directory

    def test_cli_reconciles_orientation_and_previous_local_date_in_private_report(self):
        cache = self.cache([provider_game(101)], [{"id": 11, "school": "Álpha State"},
                                                   {"id": 22, "school": "Beta"}])
        output = self.root / "private" / "report.json"
        overrides = self.root / "team-review.csv"
        overrides.write_text("season,kaggle_team_id,cbbd_team_id\n2025,2,22\n")
        command = [
            sys.executable, str(Path(audit.__file__).resolve()), "--source-dir", str(self.source),
            "--cache-dir", str(cache), "--output", str(output), "--start-season", "2025",
            "--reviewed-teams", str(overrides),
        ]
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(output.read_text())
        self.assertEqual(stat.S_IMODE(output.stat().st_mode), 0o600)
        self.assertEqual(report["cbbd_api_attempts"], 0)
        season, = report["seasons"]
        self.assertEqual(len(season["cbbd_capture_ids"]), 7)
        self.assertEqual([row["status"] for row in season["team_crosswalk"]],
                         ["unique_name_candidate", "reviewed"])
        game, = season["games"]
        self.assertEqual((game["status"], game["cbbd_game_id"]), ("scores_agree", 101))
        self.assertFalse(game["both_team_mappings_reviewed"])
        self.assertEqual(season["by_phase"]["ncaa_tournament"]["source_rows"], 0)
        self.assertEqual(season["provider_finals_without_pair_date_candidate"], [])

    def test_ambiguous_teams_and_contests_keep_unresolved_rows(self):
        cache = self.cache([provider_game(101), provider_game(102, awayPoints=78)], [
            {"id": 11, "school": "Alpha"}, {"id": 12, "school": "Alpha State"},
            {"id": 22, "school": "Beta"},
        ])
        report = audit.run(self.source, cache, range(2025, 2026))["seasons"][0]
        self.assertEqual(report["team_crosswalk"][0]["status"], "ambiguous_name")
        self.assertEqual(report["games"][0]["status"], "unresolved_team")
        overrides = self.root / "team-review.csv"
        overrides.write_text("season,kaggle_team_id,cbbd_team_id\n2025,1,11\n2025,2,22\n")
        report = audit.run(self.source, cache, range(2025, 2026), overrides)["seasons"][0]
        game, = report["games"]
        self.assertEqual(game["status"], "ambiguous_contest")
        self.assertEqual(game["candidates"], [101, 102])
        self.assertIsNone(game["cbbd_game_id"])

    def test_report_keeps_score_conflicts_and_duplicate_source_rows(self):
        cache = self.cache([provider_game(101, awayPoints=78)], [
            {"id": 11, "school": "Alpha"}, {"id": 22, "school": "Beta"},
        ])
        report = audit.run(self.source, cache, range(2025, 2026))["seasons"][0]
        self.assertEqual(report["games"][0]["status"], "score_conflict")
        self.assertEqual(report["games"][0]["cbbd_game_id"], 101)
        (self.source / audit.PHASE_FILES["ncaa_tournament"]).write_text(self.regular.read_text())
        report = audit.run(self.source, cache, range(2025, 2026))["seasons"][0]
        self.assertEqual([row["status"] for row in report["games"]], ["ambiguous_contest"] * 2)

    def test_newer_input_season_rejected_before_cache_open(self):
        self.regular.write_text(self.header + "2026,1,invalid,invalid,invalid,invalid,N,0\n")
        with self.assertRaisesRegex(ValueError, "season outside"):
            audit.run(self.source, self.root / "missing-cache", range(2025, 2026))


if __name__ == "__main__":
    unittest.main()
