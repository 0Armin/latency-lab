import unittest
from unittest.mock import patch

import deadlines
import observer


class DeadlineTests(unittest.TestCase):
    def test_bad_duration(self):
        for seconds in (0, 601):
            with self.assertRaises(ValueError):
                deadlines.run(0, seconds)

    @patch("deadlines.time.sleep")
    @patch("deadlines.time.perf_counter_ns", return_value=2_000_000_000)
    def test_skipped_slots_are_misses(self, clock, sleep):
        result = deadlines.run(0, 1)
        self.assertEqual(result["miss_pct"], 100)
        self.assertEqual(result["longest_miss_run"], 100)
        self.assertIsNone(result["completed_p99_ms"])
        sleep.assert_not_called()

    @patch("deadlines.time.sleep")
    def test_one_late_completion_and_two_skips(self, sleep):
        # First slot starts on time but finishes exactly at the deadline.
        # The next wake-up occurs 25 ms late, then scheduling recovers.
        tick = deadlines.PERIOD_NS
        times = [0, 0, tick, tick, 35_000_000, 35_000_000, 35_000_000]
        for i in range(3, 100):
            times.extend([i*tick]*3)
        with patch("deadlines.time.perf_counter_ns", side_effect=times):
            result = deadlines.run(0, 1)
        self.assertEqual(result["missed"], 3)
        self.assertEqual(result["skipped"], 2)
        self.assertEqual(result["longest_miss_run"], 3)
        self.assertEqual(result["miss_pct"], 3)
        self.assertEqual(result["completed_p99_ms"], 10)


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        self.blocks = [dict(enabled=on, seconds=600, start_lag_ms=.5,
                            peak_mib=19, cpu_pct_one_core=.1,
                            workload=dict(slots=60000, missed=100, skipped=0))
                       for on in observer.ORDER]

    def test_reverse_order_and_boundary(self):
        self.blocks[2]["workload"]["missed"] = 700
        result = observer.compare(self.blocks)
        self.assertEqual(result["added_misses_pp"], [0, 1, 0])
        self.assertEqual(result["status"], "outside limits")
        self.blocks[2]["workload"]["missed"] = 699
        self.assertEqual(observer.compare(self.blocks)["status"], "within limits")

    def test_active_overlap_totals(self):
        for block in self.blocks:
            if block["enabled"]:
                block["workload"].update(slots_during_reads=610, misses_during_reads=8)
        report = observer.compare(self.blocks)
        self.assertEqual(report["slots_during_reads"], 1830)
        self.assertEqual(report["misses_during_reads"], 24)
        self.assertEqual(report["missed"], 300)

    def test_short_run_never_passes_gate(self):
        for block in self.blocks:
            block["seconds"] = 30
            block["workload"]["slots"] = 3000
        self.assertEqual(observer.compare(self.blocks)["status"], "pilot")

    def test_invalid_blocks(self):
        with self.assertRaises(ValueError):
            observer.compare(self.blocks[:-1])
        for key, bad in [("start_lag_ms", 10), ("seconds", 598),
                         ("enabled", True), ("peak_mib", float("nan"))]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                observer.compare([dict(self.blocks[0], **{key: bad})]+self.blocks[1:])


class OverlapTests(unittest.TestCase):
    def test_exact_boundaries_and_duplicates(self):
        step = deadlines.PERIOD_NS
        start = 10*step
        reads = [(0, start), (start, start+step), (start+1, start+3),
                 (start+2*step-1, start+2*step+1), (start+4*step, start+5*step)]
        result = deadlines.overlap(start, 4, [0, 2, 3], reads)
        self.assertEqual(result, dict(slots_during_reads=3, misses_during_reads=2))
