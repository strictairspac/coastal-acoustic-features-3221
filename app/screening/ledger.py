"""展映与完播记录的登记、幂等重试和统计读取。

一致性保证：
- 登记展映与登记完播都在一个写事务内连同幂等回执一起提交；
- 同一场展映 (hall, screening_id) 唯一，完播用 UPDATE 落到同一行，
  断线重发同一个幂等键时直接回放旧回执，不会产生第二场或第二次完播；
- 统计读取在一个只读快照事务内完成全部聚合，值班员一次读到的当晚实绩和
  换版变化要么都包含某条晚到记录，要么都不包含，不会读到半新半旧的状态。
"""

from app.errors import BusinessError, Conflict
from app.jsoncodec import digest, dump, integer, load, text
from app.screening.metrics import HALLS, HALL_CN, build_report


def _fingerprint(action, payload):
    return digest([action, payload])


def _replay_or_run(db, actor, key, action, payload, operation):
    """幂等键保护：同键同内容回放回执，同键不同内容判冲突。"""
    key = text(key, "idempotency key", 96)
    identity = _fingerprint(action, payload)
    saved = db.execute(
        "SELECT fingerprint,response FROM screening_requests WHERE actor=? AND key=?",
        (actor, key),
    ).fetchone()
    if saved is not None:
        if saved["fingerprint"] != identity:
            raise Conflict("Idempotency key belongs to different content")
        return load(saved["response"])
    result = operation()
    db.execute(
        "INSERT INTO screening_requests(actor,key,fingerprint,response) VALUES (?,?,?,?)",
        (actor, key, identity, dump(result)),
    )
    return result


def _validate(payload, actor):
    hall = text(payload.get("hall"), "hall", 8)
    if hall not in HALLS:
        raise BusinessError("hall must be 'east' or 'west'")
    # 东厅账号只能登东厅记录、西厅账号只能登西厅记录，杜绝跨厅注入。
    if actor != hall:
        raise BusinessError(f"{HALL_CN[hall]} 的记录只能由 {HALL_CN[hall]} 账号登记")
    screening_id = text(payload.get("screening_id"), "screening_id", 80)
    version_no = integer(payload.get("version"), "version", 1)
    return hall, screening_id, version_no


def register_screening(db, actor, payload, key):
    """登记一场展映（找到片子即记一次），幂等。"""
    hall, screening_id, version_no = _validate(payload, actor)
    identity_payload = {"hall": hall, "screening_id": screening_id,
                        "version": version_no, "action": "register"}

    def operation():
        existing = db.execute(
            "SELECT version_no FROM screenings WHERE hall=? AND screening_id=?",
            (hall, screening_id),
        ).fetchone()
        if existing is not None:
            if existing["version_no"] != version_no:
                raise Conflict("screening already registered under another version")
            return {"hall": hall, "screening_id": screening_id,
                    "version": version_no, "registered": False, "reason": "already_exists"}
        db.execute(
            "INSERT INTO screenings(screening_id,version_no,hall,completed) VALUES (?,?,?,0)",
            (screening_id, version_no, hall),
        )
        return {"hall": hall, "screening_id": screening_id,
                "version": version_no, "registered": True}

    return _replay_or_run(db, actor, key, "register", identity_payload, operation)


def mark_completed(db, actor, payload, key):
    """登记一场展映的完播（听完任意一段即完播），支持晚到与断线重试。"""
    hall, screening_id, version_no = _validate(payload, actor)
    identity_payload = {"hall": hall, "screening_id": screening_id,
                        "version": version_no, "action": "complete"}

    def operation():
        row = db.execute(
            "SELECT version_no,completed FROM screenings WHERE hall=? AND screening_id=?",
            (hall, screening_id),
        ).fetchone()
        if row is None:
            raise BusinessError("screening is not registered",
                                details={"screening_id": screening_id})
        if row["version_no"] != version_no:
            raise Conflict("version does not match the registered screening")
        already = row["completed"] == 1
        if not already:
            # 晚到的完播记录只更新同一行；重试时 already=True，计数不变。
            db.execute(
                "UPDATE screenings SET completed=1 WHERE hall=? AND screening_id=?",
                (hall, screening_id),
            )
        return {"hall": hall, "screening_id": screening_id,
                "version": version_no, "newly_completed": not already}

    return _replay_or_run(db, actor, key, "complete", identity_payload, operation)


def _aggregate(db):
    """单条聚合查询，被 (version_no, hall) 覆盖索引支撑，只读且极快。"""
    return db.execute(
        "SELECT version_no, hall, COUNT(*) AS screenings, "
        "SUM(completed) AS completed FROM screenings "
        "GROUP BY version_no, hall ORDER BY version_no, hall"
    ).fetchall()


class ScreeningLedger:
    """展映统计应用服务：写操作各自独立写事务，读操作单快照事务。"""

    def __init__(self, store):
        self.store = store
        self.store.initialize()

    def register(self, actor, payload, key):
        with self.store.transaction(write=True) as db:
            return register_screening(db, actor, payload, key)

    def complete(self, actor, payload, key):
        with self.store.transaction(write=True) as db:
            return mark_completed(db, actor, payload, key)

    def bulk_load(self, rows):
        """单事务批量装载演示/种子数据。

        rows: [(version_no, hall, screenings, completed), ...]。
        生产登记仍走 register/complete 的逐场幂等路径，本方法只供离线装数，
        避免数千次独立事务的 fsync 开销。
        """
        with self.store.transaction(write=True) as db:
            for version_no, hall, screenings, completed in rows:
                if hall not in HALLS:
                    raise BusinessError("hall must be 'east' or 'west'")
                if completed > screenings:
                    raise BusinessError("completed cannot exceed screenings")
                for index in range(screenings):
                    db.execute(
                        "INSERT OR IGNORE INTO screenings"
                        "(screening_id,version_no,hall,completed) VALUES (?,?,?,?)",
                        (f"v{version_no}-{hall}-{index:04d}",
                         version_no, hall, 1 if index < completed else 0))

    def report(self):
        # 一个 BEGIN 快照事务包住全部聚合：实绩与换版变化来自同一快照。
        with self.store.transaction() as db:
            rows = _aggregate(db)
            return build_report([
                (row["version_no"], row["hall"], row["screenings"],
                 row["completed"] or 0) for row in rows
            ])

    def version_stats(self, version_no):
        report = self.report()
        for stats in report:
            if stats["version"] == integer(version_no, "version", 1):
                return stats
        raise BusinessError("version has no screenings")
