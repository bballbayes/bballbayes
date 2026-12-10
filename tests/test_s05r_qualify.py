import unittest

from scripts.s05r_qualify import audited_duration, source_conflicts


class QualificationTest(unittest.TestCase):
    def test_nit_quarters_and_overtime_use_period_scores(self):
        game = {
            "season": 2018, "tournament": "NIT", "homePoints": 77, "awayPoints": 75,
            "homePeriodPoints": [18, 22, 12, 18, 7], "awayPeriodPoints": [19, 18, 21, 12, 5],
        }
        self.assertEqual(audited_duration(game), 45)
        self.assertIsNone(audited_duration(game | {"tournament": None}))
        self.assertIsNone(audited_duration(game | {"awayPoints": 74}))

    def test_halves_require_ties_before_each_overtime(self):
        game = {
            "season": 2025, "homePoints": 80, "awayPoints": 79,
            "homePeriodPoints": [32, 40, 2, 6], "awayPeriodPoints": [40, 32, 2, 5],
        }
        self.assertEqual(audited_duration(game), 50)
        self.assertIsNone(audited_duration(game | {"awayPeriodPoints": [40, 31, 3, 5]}))

    def test_namespace_conflict_is_bidirectional_and_cross_source(self):
        players = [
            {"athleteId": 1, "athleteSourceId": "a"}, {"athleteId": 2, "athleteSourceId": "b"},
            {"athleteId": 3, "athleteSourceId": "c"}, {"athleteId": 4, "athleteSourceId": "d"},
        ]
        roster = [{"id": 1, "sourceId": "b"}, {"id": 3, "sourceId": "c"}]
        self.assertEqual(source_conflicts(players, roster), {1, 2})
