# 潮音展展映完播统计

独立子域（`app/screening/`），只依赖标准库与 SQLite/WAL，不与主声档服务共表。

## 统计口径（修复辛普森悖论）

周五五版每版 1000 场，首版东厅 900/西厅 100，每换一版 200 场客流由东厅转西厅；
东厅完播率恒为 20%、西厅恒为 80%。旧统计里每版"提高 12 个百分点"全部来自客流
结构变化，不是节目效果。

报告对每版同时给出两个率：

| 字段 | 口径 | 用途 |
| --- | --- | --- |
| `actual_completion_rate_pct` | 两厅完场合计 / 展映合计 | 当晚实际展映的完播率，照实报 |
| `fixed_weight_standardized_rate_pct` | 0.5×东厅率 + 0.5×西厅率 | 明天两厅各坐一半时的预期率 |

换版增减 `change_vs_previous.standardized_delta_pp` 用标准化率之差（百分点）：
权重固定为 50/50，结构效应被消除，只有各厅真实起色才会非零；两厅各自有起色时，
`change_vs_previous.halls.<厅>.completion_rate_delta_pp` 分别可见。
旧的实际率差值保留在 `actual_rate_delta_pp`，仅用于对照错误来源。

某厅在某版无展映（如周末东厅检修）时，该厅率与标准化率返回 `null`，
`standardized_available=false`，不拿另一厅数据顶替。

## 并发与重试

- 一场展映由 `(hall, screening_id)` 唯一确定，完播用 UPDATE 落同一行，
  晚到记录与断线重试都不会重复计数。
- 写操作携带幂等键：同键同内容回放首次回执，同键不同内容返回冲突。
- 东厅账号只能写东厅、西厅账号只能写西厅。
- 统计读取在单个只读快照事务内完成聚合，实绩与换版变化要么都含某条晚到记录、
  要么都不含。聚合走 `(version_no, hall)` 覆盖索引，三岗位并发下实测 p95 约 4ms
  （时限 60ms），基准见 `tests/test_screening_latency.py`。

## 命令

```sh
python3 -m app.screening.cli --db data/screening.sqlite3 seed
python3 -m app.screening.cli --db data/screening.sqlite3 report
python3 -m app.screening.cli --db data/screening.sqlite3 register \
    --actor east --key retry-1 --body examples/screening/register.json
python3 -m app.screening.cli --db data/screening.sqlite3 complete \
    --actor east --key done-1 --body examples/screening/complete.json
python3 -m app.screening.cli weekend
```

## 周末续排意见（`weekend`）

- 已证实：西厅单独看新版 90% 对旧版 80%，+10 个百分点，两版均有西厅实绩。
- 拿不准：两厅各半时新版整体率无法计算（新版无东厅实绩）；反推门槛为东厅新版
  完播率 ≥ 10% 才不低于旧版 50% 的两厅整体水平。
- 推荐签新版以锁定确定的西厅收益，东厅复开后首场即核对 10% 门槛；
  若守住两厅整体水平是硬约束，则备选签旧版，代价是放弃 +10 个百分点。
