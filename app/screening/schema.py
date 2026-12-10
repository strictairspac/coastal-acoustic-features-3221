"""展映统计的表结构与迁移版本。

设计要点：
- screenings 一场一行，completed 只允许 0/1，同一场展映由 (hall, screening_id)
  唯一确定；晚到的完播记录与断线重试都落到同一行，天然不重复计数。
- screening_requests 保存幂等键指纹与回执，重试必须携带同一业务内容，
  换内容复用键会被拒绝（与主服务 journal.once 的语义一致）。
- 唯一索引 (version, hall, screening_id) 覆盖统计聚合，查询走索引且只读。
"""

VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS screenings (
    screening_id TEXT NOT NULL,
    version_no INTEGER NOT NULL CHECK(version_no >= 1),
    hall TEXT NOT NULL CHECK(hall IN ('east','west')),
    completed INTEGER NOT NULL CHECK(completed IN (0,1)),
    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (hall, screening_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS screenings_version_hall_idx
    ON screenings(version_no, hall, screening_id);
CREATE TABLE IF NOT EXISTS screening_requests (
    actor TEXT NOT NULL,
    key TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    response TEXT NOT NULL,
    PRIMARY KEY (actor, key)
);
"""
