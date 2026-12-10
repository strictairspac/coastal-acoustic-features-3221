"""演示数据：本周五版节目，每版 1000 场。

首版东厅 900 场、西厅 100 场；此后每换一版有 200 场客流从东厅转到西厅。
东厅每百场完播 20 场（20%），西厅每百场完播 80 场（80%），五版始终不变。
因此旧统计里"每版提高 12 个百分点"完全来自客流结构变化，而非节目起色。
"""

from app.screening.metrics import EAST, WEST

EAST_RATE = 0.20
WEST_RATE = 0.80
SCREENINGS_PER_VERSION = 1000
VERSIONS = 5
SHIFT_PER_VERSION = 200
FIRST_VERSION_EAST = 900


def friday_mix():
    """返回 [(version, hall, screenings, completed), ...]，与题面完全一致。"""
    rows = []
    for version in range(1, VERSIONS + 1):
        east = FIRST_VERSION_EAST - SHIFT_PER_VERSION * (version - 1)
        west = SCREENINGS_PER_VERSION - east
        rows.append((version, EAST, east, round(east * EAST_RATE)))
        rows.append((version, WEST, west, round(west * WEST_RATE)))
    return rows


def seed_friday(ledger):
    """把五版数据单事务批量写入，模拟两厅账号各自登记后的库内状态。"""
    ledger.bulk_load(friday_mix())


# 周末特殊排期的观测事实（分数）。
WEEKEND_OBSERVED = {
    "old_east_rate": 0.20,
    "old_west_rate": 0.80,
    "new_west_rate": 0.90,
}
