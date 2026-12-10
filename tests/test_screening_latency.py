"""闭馆并发查单的第 95 百分位延迟约束：至多 60 毫秒。"""

import time
from concurrent.futures import ThreadPoolExecutor

from app.screening.demo import seed_friday
from tests.screening_support import ScreeningCase

P95_LIMIT_MS = 60.0


class LatencyTests(ScreeningCase):
    def test_report_p95_under_60ms_with_three_concurrent_clerks(self):
        seed_friday(self.ledger)  # 5 版 × 1000 场，覆盖索引上的聚合
        samples_per_clerk = 100

        def timed_reads(_):
            latencies = []
            for _ in range(samples_per_clerk):
                start = time.perf_counter()
                report = self.ledger.report()
                latencies.append((time.perf_counter() - start) * 1000)
                self.assertEqual(len(report), 5)
            return latencies

        with ThreadPoolExecutor(max_workers=3) as pool:
            collected = sum(pool.map(timed_reads, range(3)), [])

        ordered = sorted(collected)
        p95 = ordered[round(0.95 * len(ordered)) - 1]
        self.assertLess(
            p95, P95_LIMIT_MS,
            f"p95 {p95:.2f}ms 超过查单时限 {P95_LIMIT_MS}ms")
