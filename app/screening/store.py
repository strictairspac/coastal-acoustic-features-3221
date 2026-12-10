"""展映统计的 SQLite 连接管理（WAL、忙等待、读写事务）。"""

import sqlite3
from contextlib import contextmanager
from pathlib import Path

from app.errors import Unavailable
from app.screening.schema import SCHEMA, VERSION


class ScreeningStore:
    def __init__(self, path):
        self.path = Path(path)

    def connect(self):
        db = sqlite3.connect(self.path, isolation_level=None, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        # 闭馆时三个岗位并发查同一份统计：忙等待让并发写不打回读请求。
        db.execute("PRAGMA busy_timeout=5000")
        # WAL 下 NORMAL 不会在每次提交都 fsync（仅 checkpoint 时同步），
        # 崩溃不会损坏库，最多丢失最后一个事务；逐场登记因此不需要等磁盘。
        db.execute("PRAGMA synchronous=NORMAL")
        return db

    def initialize(self):
        self.path.parent.mkdir(exist_ok=True, parents=True)
        with self.transaction(write=True, prepare=True) as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version > VERSION:
                raise Unavailable("Screening database was written by a newer version")
            if version != VERSION:
                for statement in SCHEMA.split(";"):
                    if statement.strip():
                        db.execute(statement)
                db.execute(f"PRAGMA user_version={VERSION}")

    @contextmanager
    def transaction(self, write=False, prepare=False):
        try:
            db = self.connect()
        except sqlite3.Error as error:
            raise Unavailable("Screening database cannot be opened") from error
        try:
            if prepare:
                db.execute("PRAGMA journal_mode=WAL")
            # 读用延迟开启的快照事务；写用 IMMEDIATE，把并发重试串行化到行锁上。
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()
        except sqlite3.OperationalError as error:
            db.rollback()
            raise Unavailable("Screening database is busy or unavailable") from error
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()
