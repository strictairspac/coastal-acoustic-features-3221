"""周末特殊排期：签哪一版、西厅实绩支持什么、东厅缺场卡住哪个判断。"""

from app.screening.decision import evaluate, recommend
from tests.screening_support import ScreeningCase

OBSERVED = {
    "old_east_rate": 0.20,
    "old_west_rate": 0.80,
    "new_west_rate": 0.90,
}


class WeekendDecisionTests(ScreeningCase):
    def test_west_improvement_is_the_only_supported_judgment(self):
        result = evaluate(OBSERVED)
        west = result["scenarios"]["west_only"]
        self.assertEqual(west["old_version"]["rate_pct"], 80.0)
        self.assertEqual(west["new_version"]["rate_pct"], 90.0)
        self.assertEqual(west["new_vs_old_pp"], 10.0)
        self.assertIn("可证实", west["evidence"])

    def test_both_hall_comparison_is_blocked_by_missing_east_data(self):
        result = evaluate(OBSERVED)
        both = result["scenarios"]["both_halls_split"]
        # 旧版两厅各半：(20% + 80%)/2 = 50%。
        self.assertEqual(both["old_version"]["rate_pct"], 50.0)
        # 新版整体率算不出来：东厅检修、没有新版实绩。
        self.assertIsNone(both["new_version"])
        self.assertIsNone(result["observed"]["new"]["east"])

    def test_breakeven_east_rate_is_10_percent(self):
        # 0.5*east + 0.5*90% >= 50%  =>  east >= 10%
        breakeven = evaluate(OBSERVED)["scenarios"][
            "both_halls_split"]["east_new_rate_breakeven"]["rate_pct"]
        self.assertEqual(breakeven, 10.0)

    def test_recommendation_separates_supported_from_uncertain(self):
        result = recommend(OBSERVED)
        self.assertEqual(result["recommendation"]["sign"], "new")
        joined = " ".join(result["judgments"]["supported"])
        self.assertIn("10.0 个百分点", joined)
        uncertain = " ".join(result["judgments"]["uncertain"])
        self.assertIn("10.0%", uncertain)
        self.assertIn("无法", uncertain)
        # 备选方案与代价必须同时呈现，馆长可改选守底。
        self.assertEqual(result["recommendation"]["alternative"]["sign"], "old")
        self.assertIn("50%", result["recommendation"]["alternative"]["cost"])

    def test_breakeven_moves_with_observed_west_rate(self):
        # 西厅若只做到 70%，门槛升到 30%，西厅改善也随之变为负。
        weaker = dict(OBSERVED, new_west_rate=0.70)
        result = evaluate(weaker)
        self.assertEqual(result["scenarios"]["west_only"]["new_vs_old_pp"], -10.0)
        self.assertEqual(result["scenarios"]["both_halls_split"][
            "east_new_rate_breakeven"]["rate_pct"], 30.0)
