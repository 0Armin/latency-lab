import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import lab


class Tests(unittest.TestCase):
    def test_rates(self):
        self.assertEqual(lab.rates((1, 5), (250001, 500005), 2), [1, 2])

    def test_weighted_mean(self):
        rows = [dict(elapsed_s=1.25, rx_mbps=1), dict(elapsed_s=2, rx_mbps=5)]
        self.assertEqual(lab.rate_summary(rows, "rx_mbps"), dict(mean=2.5, peak=5))

    def test_reset(self):
        with self.assertRaises(ValueError):
            lab.rates((5, 6), (0, 7), 1)

    def test_missing(self):
        self.assertEqual(lab.latency([None]), {"samples": 1, "missing": 1})
        self.assertIsNone(lab.latency([0, None, 10])["jitter_ms"])

    def test_spikes(self):
        out = lab.latency([5]*10+[25, 30, None, 60])
        self.assertEqual(out["spike_runs"], 2)
        self.assertEqual(out["high_samples"], 3)
        self.assertEqual(out["jitter_ms"], 25/11)
        self.assertEqual(out["p95_ms"], 60)
        self.assertNotIn("spike_runs", lab.latency([0]*9))

    def test_quantiles(self):
        result = lab.latency(list(range(100, 0, -1)))
        self.assertEqual(result["median_ms"], 50.5)
        self.assertEqual(result["p99_ms"], 99)

    def test_csv(self):
        with tempfile.TemporaryDirectory() as folder:
            f = Path(folder)/"test.csv"
            f.write_text("i,rtt_ms\n1,0\n2,\n3,2.4\n")
            self.assertEqual(lab.read_trace(f), [0, None, 2.4])
            for bad in ["nan", "-1", "inf", "1\n"*3601]:
                f.write_text("rtt_ms\n"+bad)
                with self.assertRaises(ValueError):
                    lab.read_trace(f)

    @patch("lab.time.sleep")
    @patch("lab.time.perf_counter", side_effect=[0, 0, 1])
    def test_passive(self, clock, sleep):
        rows = lab.capture(iter([(0, 0), (125000, 0)]).__next__, 1)
        self.assertEqual(rows, [dict(elapsed_s=1, rx_mbps=1, tx_mbps=0)])

    @patch("lab.time.sleep")
    @patch("lab.time.perf_counter", side_effect=[0, 0, 4])
    def test_suspend(self, clock, sleep):
        with self.assertRaises(ValueError):
            lab.capture(lambda: (0, 0), 1)

    @unittest.skipUnless(__import__("sys").platform == "win32", "Windows only")
    def test_probe_limits(self):
        import windows
        with patch.object(windows, "create") as create:
            for target in ["example.org", "8.8.8.8", "192.168.1.255", "224.0.0.1"]:
                with self.assertRaises(ValueError):
                    with windows.echo(target):
                        self.fail()
            create.assert_not_called()
