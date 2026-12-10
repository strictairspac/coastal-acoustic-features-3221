"""完播率统计与换版变化口径。

口径说明（修复点）：
- 当晚实际完播率 = 两厅完播场次合计 / 两厅展映场次合计。它同时受各厅真实完播率
  和客流结构影响；周五每换一版有 200 场客流从东厅（低完播率）转到西厅
  （高完播率），实际率因此每版虚高 12 个百分点——这是辛普森悖论，不是节目效果。
- 换版增减改用**固定权重标准化率**：假设明天两厅各坐一半预约（各 0.5 权重），
  standardized = 0.5*东厅率 + 0.5*西厅率。权重不随版本变化，结构效应被消除，
  只有各厅真实起色才会让差值非零，两厅各自有起色时馆长也能从分厅差值看到。
- 某厅在某版没有展映时，该厅率与标准化率不可用（返回 None），绝不拿另一厅的
  数据顶替——周末新版东厅检修即为此情形。
"""

from app.jsoncodec import integer

EAST = "east"
WEST = "west"
HALLS = (EAST, WEST)
HALL_CN = {EAST: "东厅", WEST: "西厅"}
# 明天预约名额平分给两厅，标准化权重固定，不随当晚客流结构漂移。
FIXED_WEIGHTS = {EAST: 0.5, WEST: 0.5}
# 对外只保留两位小数的百分点/百分比，内部仍用精确分数参与运算。
PCT_DIGITS = 2


def rate(completed, screenings):
    """返回完播率分数；没有展映时为 None（不可计算，不伪造为 0）。"""
    if screenings == 0:
        return None
    return completed / screenings


def pct(value):
    """分数转百分比数值，保留两位小数；None 透传。"""
    if value is None:
        return None
    return round(value * 100, PCT_DIGITS)


def pp_difference(current, previous):
    """两个完播率分数之差，单位为百分点；任一不可算则为 None。"""
    if current is None or previous is None:
        return None
    return round((current - previous) * 100, PCT_DIGITS)


def standardized_rate(hall_rates):
    """固定 50/50 权重的标准化完播率；任一厅缺数据则不可用。"""
    if any(hall_rates.get(hall) is None for hall in HALLS):
        return None
    return sum(FIXED_WEIGHTS[hall] * hall_rates[hall] for hall in HALLS)


def _hall_block(hall, completed, screenings):
    hall_rate = rate(completed, screenings)
    return {
        "hall": hall,
        "hall_cn": HALL_CN[hall],
        "screenings": screenings,
        "completed": completed,
        "completion_rate": hall_rate,
        "completion_rate_pct": pct(hall_rate),
    }


def build_version_stats(version_no, counts):
    """counts: {hall: (screenings, completed)}，缺厅按 (0, 0) 处理。"""
    integer(version_no, "version_no", 1)
    halls = {}
    total_screenings = 0
    total_completed = 0
    for hall in HALLS:
        screenings, completed = counts.get(hall, (0, 0))
        integer(screenings, f"{hall} screenings", 0)
        integer(completed, f"{hall} completed", 0)
        if completed > screenings:
            raise ValueError("completed cannot exceed screenings")
        halls[hall] = _hall_block(hall, completed, screenings)
        total_screenings += screenings
        total_completed += completed

    hall_rates = {hall: halls[hall]["completion_rate"] for hall in HALLS}
    actual = rate(total_completed, total_screenings)
    standardized = standardized_rate(hall_rates)
    return {
        "version": version_no,
        "total_screenings": total_screenings,
        "total_completed": total_completed,
        "halls": halls,
        "actual_completion_rate": actual,
        "actual_completion_rate_pct": pct(actual),
        "fixed_weight_standardized_rate": standardized,
        "fixed_weight_standardized_rate_pct": pct(standardized),
        "standardized_available": standardized is not None,
        "weights": dict(FIXED_WEIGHTS),
    }


def attach_changes(current, previous):
    """把与上一版的对比写入当前版本统计（原地补充并返回）。"""
    if previous is None:
        current["change_vs_previous"] = None
        return current
    hall_changes = {}
    for hall in HALLS:
        hall_changes[hall] = {
            "hall": hall,
            "hall_cn": HALL_CN[hall],
            "completion_rate_delta_pp": pp_difference(
                current["halls"][hall]["completion_rate"],
                previous["halls"][hall]["completion_rate"],
            ),
        }
    current["change_vs_previous"] = {
        "previous_version": previous["version"],
        # 决策口径：明天两厅各坐一半时的完播率差（百分点）。
        "standardized_delta_pp": pp_difference(
            current["fixed_weight_standardized_rate"],
            previous["fixed_weight_standardized_rate"],
        ),
        # 结构未校正的原始差值，仅用于展示旧统计错在哪里，不作为续排依据。
        "actual_rate_delta_pp": pp_difference(
            current["actual_completion_rate"],
            previous["actual_completion_rate"],
        ),
        "halls": hall_changes,
    }
    return current


def build_report(version_rows):
    """version_rows: [(version_no, hall, screenings, completed), ...]，按版本升序。"""
    grouped = {}
    for version_no, hall, screenings, completed in version_rows:
        grouped.setdefault(version_no, {})[hall] = (screenings, completed)
    report = []
    previous = None
    for version_no in sorted(grouped):
        stats = build_version_stats(version_no, grouped[version_no])
        attach_changes(stats, previous)
        report.append(stats)
        previous = stats
    return report
