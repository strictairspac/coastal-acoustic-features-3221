"""周五五版数据的统计修复：实际率照报，换版变化改用固定 50/50 权重。"""

from app.screening.demo import seed_friday
from tests.screening_support import ScreeningCase


class FridayStatsTests(ScreeningCase):
    def setUp(self):
        super().setUp()
        seed_friday(self.ledger)
        self.report = self.ledger.report()

    def test_every_version_has_1000_screenings(self):
        self.assertEqual([row["total_screenings"] for row in self.report],
                         [1000] * 5)

    def test_actual_rates_match_the_mix_driven_numbers(self):
        # 实际完播率：26% -> 38% -> 50% -> 62% -> 74%，每版虚高 12 个百分点。
        self.assertEqual([row["actual_completion_rate_pct"] for row in self.report],
                         [26.0, 38.0, 50.0, 62.0, 74.0])

    def test_hall_rates_never_move_across_versions(self):
        for row in self.report:
            self.assertEqual(row["halls"]["east"]["completion_rate_pct"], 20.0)
            self.assertEqual(row["halls"]["west"]["completion_rate_pct"], 80.0)

    def test_fixed_weight_standardized_rate_is_stable_at_50_percent(self):
        self.assertEqual(
            [row["fixed_weight_standardized_rate_pct"] for row in self.report],
            [50.0] * 5)

    def test_change_vs_previous_uses_standardized_not_actual_rate(self):
        # 修复后的决策口径：标准化差值始终为 0，节目本身没有起色。
        deltas = [row["change_vs_previous"]["standardized_delta_pp"]
                  for row in self.report[1:]]
        self.assertEqual(deltas, [0.0, 0.0, 0.0, 0.0])
        # 原始口径保留在报告里，但仅用于对照旧统计的错误来源。
        raw = [row["change_vs_previous"]["actual_rate_delta_pp"]
               for row in self.report[1:]]
        self.assertEqual(raw, [12.0, 12.0, 12.0, 12.0])

    def test_first_version_has_no_previous_change(self):
        self.assertIsNone(self.report[0]["change_vs_previous"])

    def test_hall_level_improvement_remains_visible_when_it_happens(self):
        # 额外造一版：东厅提到 30%、西厅提到 90%，固定权重必须如实反映。
        self.seed_version(6, east=100, west=900, east_done=30, west_done=810)
        row = self.ledger.report()[-1]
        change = row["change_vs_previous"]
        self.assertEqual(change["halls"]["east"]["completion_rate_delta_pp"], 10.0)
        self.assertEqual(change["halls"]["west"]["completion_rate_delta_pp"], 10.0)
        self.assertEqual(change["standardized_delta_pp"], 10.0)


class MissingHallTests(ScreeningCase):
    def test_standardized_rate_unavailable_when_a_hall_is_closed(self):
        # 只有西厅开门（模拟周末东厅检修）。
        self.seed_version(1, east=0, west=100, east_done=0, west_done=90)
        row = self.ledger.version_stats(1)
        self.assertFalse(row["standardized_available"])
        self.assertIsNone(row["fixed_weight_standardized_rate_pct"])
        self.assertIsNone(row["halls"]["east"]["completion_rate_pct"])
        # 实际率仍可报，且只基于真实存在的展映。
        self.assertEqual(row["actual_completion_rate_pct"], 90.0)
        # 缺厅时换版差值不可算，绝不拿西厅数据顶替东厅。
        self.seed_version(2, east=100, west=100, east_done=20, west_done=80)
        change = self.ledger.report()[-1]["change_vs_previous"]
        self.assertIsNone(change["standardized_delta_pp"])
        self.assertEqual(change["halls"]["west"]["completion_rate_delta_pp"], -10.0)
