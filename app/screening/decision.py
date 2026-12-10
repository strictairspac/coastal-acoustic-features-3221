"""周末特殊排期的续排意见。

事实：
- 旧版：东厅完播率 20%，西厅 80%，两厅都有实绩。
- 新版试映：东厅检修未开门，只有西厅实绩 90%；东厅新版完播率未知。
- 约束：两厅共用一份授权，今晚必须在两版中签下一版；西厅明早一定开门，
  东厅能否复开要锁定后才知道；若复开则两厅各接一半预约（50/50）。

决策结构：
- 一定发生的未来是"西厅单独可验证的部分"——这部分新版有实绩支撑（90% 对 80%）。
- 两厅都开门时的整体水平按 50/50 标准化率比较；旧版可算（50%），
  新版因东厅缺场不可直接算，只能给出反推门槛：东厅新版率 ≥ 10% 才不低于旧版。
- 模块只摆事实、条件和门槛，推荐意见把"可下的结论"和"拿不准的判断"分开陈述。
"""

from app.screening.metrics import FIXED_WEIGHTS, pct, pp_difference, standardized_rate


def _rate_block(rate):
    return {"rate": rate, "rate_pct": pct(rate)}


def _observed(observed):
    return {
        "old": {
            "east": _rate_block(observed["old_east_rate"]),
            "west": _rate_block(observed["old_west_rate"]),
        },
        "new": {
            "east": None,  # 东厅检修，没有新版实绩
            "west": _rate_block(observed["new_west_rate"]),
        },
    }


def evaluate(observed):
    """observed 键：old_east_rate / old_west_rate / new_west_rate（分数）。"""
    old_rates = {"east": observed["old_east_rate"],
                 "west": observed["old_west_rate"]}
    new_west = observed["new_west_rate"]

    old_standardized = standardized_rate(old_rates)
    # 西厅一定开门，西厅实绩直接可比，这是今晚唯一有完整证据支撑的改善判断。
    west_delta_pp = pp_difference(new_west, old_rates["west"])

    # 守住旧节目两厅水平所需的东厅新版最低完播率：
    # 0.5*east_new + 0.5*new_west >= old_standardized
    east_breakeven = (old_standardized - FIXED_WEIGHTS["west"] * new_west) \
        / FIXED_WEIGHTS["east"]

    return {
        "observed": _observed(observed),
        "scenarios": {
            "west_only": {
                "description": "东厅未复开，只有确定开门的西厅放映",
                "old_version": _rate_block(old_rates["west"]),
                "new_version": _rate_block(new_west),
                "new_vs_old_pp": west_delta_pp,
                "evidence": "两版西厅实绩均已观测，判断可证实",
            },
            "both_halls_split": {
                "description": "东厅复开，两厅各接一半预约（固定 50/50 权重）",
                "old_version": _rate_block(old_standardized),
                "new_version": None,  # 东厅新版率未知，整体率不可算
                "east_new_rate_breakeven": _rate_block(east_breakeven),
                "rule": "东厅新版完播率达到门槛时，新版两厅整体率才不低于旧版；"
                        "低于门槛则新版反而更差",
                "evidence": "新版缺东厅实绩，整体对比无法证实，只能给条件门槛",
            },
        },
        "judgments": {
            "supported": [
                f"西厅单独看，新版比旧版高 {west_delta_pp} 个百分点"
                f"（{pct(new_west)}% 对 {pct(old_rates['west'])}%），"
                "两版都有西厅实绩，改善判断成立",
            ],
            "uncertain": [
                "两厅各半时新版的整体完播率无法计算：新版没有东厅实绩",
                f"东厅新版完播率不低于 {pct(east_breakeven)}% 才能守住旧版 "
                f"{pct(old_standardized)}% 的两厅整体水平，该门槛是否达到今晚无法验证",
            ],
        },
    }


def recommend(observed):
    """给出续排意见。默认签下新版以锁定已证实的西厅改善，同时把条件讲清楚。"""
    evaluation = evaluate(observed)
    breakeven_pct = evaluation["scenarios"]["both_halls_split"][
        "east_new_rate_breakeven"]["rate_pct"]
    west_delta = evaluation["scenarios"]["west_only"]["new_vs_old_pp"]
    return {
        **evaluation,
        "recommendation": {
            "sign": "new",
            "summary": "今晚签新版",
            "reasons": [
                f"西厅明早一定开门，新版在西厅的改善已被实绩证实（+{west_delta} 个百分点），"
                "签新版可以锁定这份确定收益",
                f"旧版两厅整体 {evaluation['scenarios']['both_halls_split']['old_version']['rate_pct']}% "
                "的水平是否被守住，取决于明早东厅复开后的新版表现，"
                f"这是今晚无法消除的不确定性，与签哪一版无关",
            ],
            "condition_to_monitor": (
                f"东厅一旦复开，首场即核对其新版完播率；低于 {breakeven_pct}% 门槛时，"
                "下一锁档期应回切旧版或重排"
            ),
            "alternative": {
                "sign": "old",
                "summary": "若守住两厅整体水平是不可让渡的硬约束，则签旧版",
                "cost": f"放弃已证实的西厅 +{west_delta} 个百分点改善，"
                        "换取两厅同开时 50% 整体率的确定性",
            },
        },
    }
