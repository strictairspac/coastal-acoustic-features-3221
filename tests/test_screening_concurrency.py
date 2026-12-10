"""幂等、晚到完播、跨厅注入防护与并发原子性。"""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from app.errors import BusinessError, Conflict
from tests.screening_support import ScreeningCase


class IdempotencyTests(ScreeningCase):
    def test_retry_same_key_does_not_duplicate_screening_or_completion(self):
        payload = {"hall": "west", "screening_id": "s-1", "version": 1}
        self.register("west", "s-1", 1, key="k-reg")
        with self.assertRaises(BusinessError):
            self.ledger.complete("west", {"hall": "west", "screening_id": "ghost",
                                          "version": 1}, "k-ghost")

        ok = self.ledger.complete("west", payload, "k-done")
        self.assertTrue(ok["newly_completed"])
        # 断线后用同一个幂等键重试：回放首次回执，结果完全一致，计数不增加。
        retry = self.ledger.complete("west", payload, "k-done")
        self.assertEqual(retry, ok)

        stats = self.ledger.version_stats(1)
        self.assertEqual(stats["halls"]["west"]["screenings"], 1)
        self.assertEqual(stats["halls"]["west"]["completed"], 1)

    def test_same_key_with_different_content_is_conflict(self):
        self.register("east", "s-2", 1, key="shared")
        with self.assertRaises(Conflict):
            self.register("east", "s-3", 1, key="shared")

    def test_late_completion_updates_the_single_screening_row(self):
        self.register("east", "late-1", 2, key="r1")
        before = self.ledger.version_stats(2)
        self.assertEqual(before["halls"]["east"]["completed"], 0)
        self.complete("east", "late-1", 2, key="c1")
        after = self.ledger.version_stats(2)
        self.assertEqual(after["halls"]["east"]["completed"], 1)
        self.assertEqual(after["halls"]["east"]["screenings"], 1)

    def test_hall_account_cannot_write_the_other_hall(self):
        with self.assertRaises(BusinessError):
            self.ledger.register("east", {"hall": "west", "screening_id": "x",
                                          "version": 1}, "cross")

    def test_duplicate_registration_is_one_screening(self):
        payload = {"hall": "east", "screening_id": "dup", "version": 1}
        first = self.ledger.register("east", payload, "dk")
        second = self.ledger.register("east", payload, "dk-other-key")
        self.assertTrue(first["registered"])
        self.assertFalse(second["registered"])
        self.assertEqual(self.ledger.version_stats(1)["halls"]["east"]["screenings"], 1)

    def test_completion_under_wrong_version_is_conflict(self):
        self.register("west", "sv", 1, key="reg-sv")
        with self.assertRaises(Conflict):
            self.complete("west", "sv", 2, key="done-sv")


class ConcurrencyTests(ScreeningCase):
    def test_concurrent_identical_retries_count_once(self):
        self.register("west", "race", 1, key="reg-race")
        workers = 8
        gate = Barrier(workers)
        payload = {"hall": "west", "screening_id": "race", "version": 1}

        def fire(_):
            gate.wait(timeout=5)
            return self.ledger.complete("west", payload, "race-key")

        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(fire, range(workers)))
        # 所有并发重试共享同一份首次回执，完播只计数一次。
        self.assertEqual(results, [results[0]] * workers)
        self.assertTrue(results[0]["newly_completed"])
        self.assertEqual(self.ledger.version_stats(1)["halls"]["west"]["completed"], 1)

    def test_concurrent_reads_never_mix_actuals_and_changes_across_snapshot(self):
        # 三个岗位并发查统计，同时东厅晚到完播持续写入；每次读到的报告必须
        # 内部自洽：实绩与换版变化来自同一个快照，不能半新半旧。
        for i in range(200):
            self.register("east", f"e-{i}", 1, key=f"kr-{i}")
        for i in range(100):
            self.register("west", f"w-{i}", 1, key=f"kw-{i}")
        for i in range(80):
            self.complete("west", f"w-{i}", 1, key=f"kc-{i}")

        observed = []
        gate = Barrier(4)

        def reader(_):
            gate.wait(timeout=5)
            for _ in range(50):
                report = self.ledger.report()
                observed.append(report)

        def writer():
            gate.wait(timeout=5)
            for i in range(100):
                self.complete("east", f"e-{i}", 1, key=f"late-{i}")

        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = [pool.submit(reader, i) for i in range(3)]
            futures.append(pool.submit(writer))
            for future in futures:
                future.result(timeout=30)

        east_counts = set()
        for report in observed:
            row = report[0]
            # 快照自洽性 1：分厅完播数之和等于全厅完播数。
            hall_completed = sum(h["completed"] for h in row["halls"].values())
            self.assertEqual(hall_completed, row["total_completed"])
            # 快照自洽性 2：实际率必须正好等于完播数/展映数。
            self.assertAlmostEqual(
                row["actual_completion_rate"],
                row["total_completed"] / row["total_screenings"])
            # 快照自洽性 3：固定权重率必须正好等于两厅率的均值。
            east = row["halls"]["east"]["completion_rate"]
            west = row["halls"]["west"]["completion_rate"]
            self.assertAlmostEqual(row["fixed_weight_standardized_rate"],
                                   0.5 * east + 0.5 * west)
            east_counts.add(row["halls"]["east"]["completed"])
        # 写入确实在推进，读请求看到了多个一致快照，而不是卡死或读到脏状态。
        self.assertGreater(len(east_counts), 1)
