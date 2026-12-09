"""Exercise the offline builder and coverage checker with synthetic CSVs."""

from pathlib import Path
import subprocess
import stat
import sys
from tempfile import TemporaryDirectory
import unittest

from scripts.build_cbb_reference import build_reference
from scripts.check_cbbd_coverage import load_reference


class ReferenceBuilderTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.membership = self.write("membership.csv", (
            "season,reference_team_id,division\n"
            "2025,a,D1\n2025,b,NON_D1\n2026,a,D1\n2026,b,D1\n2026,c,NON_D1\n"
        ))
        self.results = self.write("results.csv", (
            "season,reference_game_id,date,home_reference_team_id,away_reference_team_id,"
            "home_points,away_points\n"
            "2025,001,2024-11-13,a,b,77,65\n"
            "2026,002,2025-11-10,a,,97,63\n"
            "2026,001,2025-11-13,a,b,70,61\n"
        ))
        self.crosswalk = self.write("crosswalk.csv", (
            "season,entity,reference_id,cbbd_id\n"
            "2025,team,a,90\n2025,team,b,91\n2026,team,a,90\n2026,team,c,92\n"
            "2025,game,001,101\n2026,game,001,102\n"
        ))

    def write(self, name, content):
        path = self.root / name
        path.write_text(content, encoding="utf-8")
        return path

    def build(self, seasons=range(2025, 2027)):
        return build_reference(
            self.membership, self.results, self.crosswalk, seasons,
            "Synthetic NCAA membership", "Synthetic NCAA completed games",
        )

    def test_cli_output_is_repeatable_and_loads_in_checker(self):
        script = Path(__file__).resolve().parents[1] / "scripts" / "build_cbb_reference.py"
        command = [
            sys.executable, str(script), "--start-season", "2025", "--end-season", "2026",
            "--membership", str(self.membership), "--results", str(self.results),
            "--crosswalk", str(self.crosswalk), "--membership-source", "Synthetic NCAA membership",
            "--results-source", "Synthetic NCAA completed games",
        ]
        first = self.root / "first.json"
        second = self.root / "second.json"
        for output in (first, second):
            outcome = subprocess.run(
                [*command, "--output", str(output)], capture_output=True, text=True, check=False
            )
            self.assertEqual(outcome.returncode, 0, outcome.stderr)
        self.assertEqual(first.read_bytes(), second.read_bytes())
        reference = load_reference(first, range(2025, 2027))
        self.assertEqual(reference["2025"]["non_division_i_team_ids"], [91])
        self.assertEqual(reference["2026"]["non_division_i_team_ids"], [92])
        self.assertEqual(reference["2026"]["unmapped_division_i_teams"], 1)
        self.assertEqual(reference["2026"]["final_schedule"]["games"], [
            {"reference_game_id": "001", "cbbd_game_id": 102, "date": "2025-11-13",
             "matchup": "division_i_vs_division_i", "participants": [[90, 70], [None, 61]]},
            {"reference_game_id": "002", "cbbd_game_id": None, "date": "2025-11-10",
             "matchup": "unknown_membership", "participants": [[90, 97], [None, 63]]},
        ])
        self.assertEqual(stat.S_IMODE(first.stat().st_mode), 0o600)
        self.assertEqual(reference["2025"]["final_schedule"]["games"][0]["matchup"],
                         "division_i_vs_non_division_i")
        self.assertIn("SHA-256", reference["2026"]["membership_source"])

    def test_duplicate_contests_and_crosswalk_collisions_are_rejected(self):
        original = self.results.read_text()
        self.write("results.csv", original + "2026,001,2025-11-13,b,a,61,70\n")
        with self.assertRaisesRegex(ValueError, "duplicate game ID"):
            self.build()
        self.write("results.csv", original)
        self.write("crosswalk.csv", self.crosswalk.read_text() + "2026,game,002,102\n")
        with self.assertRaisesRegex(ValueError, "duplicate crosswalk ID"):
            self.build()

    def test_crosswalk_cannot_create_records_and_requested_seasons_cannot_be_empty(self):
        original = self.crosswalk.read_text()
        self.write("crosswalk.csv", original + "2026,game,003,103\n")
        with self.assertRaisesRegex(ValueError, "no independent source record"):
            self.build()
        self.write("crosswalk.csv", original)
        with self.assertRaisesRegex(ValueError, "Season 2024"):
            self.build(range(2024, 2027))

    def test_final_game_requires_a_reviewed_division_i_participant(self):
        self.write("results.csv", self.results.read_text().replace("a,,97", "c,,97"))
        with self.assertRaisesRegex(ValueError, "verified D1 participant"):
            self.build()


if __name__ == "__main__":
    unittest.main()
