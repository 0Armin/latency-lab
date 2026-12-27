import unittest

import simulate as sim


class SimulationTests(unittest.TestCase):
    def flat(self, capacity):
        return ([capacity*i for i in range(sim.STOP+1)], [0]*sim.STOP,
                {i: (0, 7) for i in range(0, sim.STOP, 10)})

    def test_idle_service_cannot_be_banked(self):
        result = sim.run(self.flat(8), "paced")
        self.assertAlmostEqual(result["mbps"], 8)
        self.assertAlmostEqual(result["p95_ms"], 365)
        self.assertGreater(result["miss_pct"], 99)
        self.assertEqual(result["recovered_pct"], 100)

    def test_capacity_above_offered(self):
        result = sim.run(self.flat(20), "cap8")
        self.assertEqual(result["mbps"], 8)
        self.assertEqual(result["miss_pct"], 0)
        self.assertEqual(result["p95_ms"], 0)

    def test_shared_service(self):
        service, _, markers = self.flat(12)
        cross = [8 if sim.IDLE <= i < sim.END else 0 for i in range(sim.STOP)]
        result = sim.run((service, cross, markers), "paced")
        self.assertAlmostEqual(result["mbps"], 8)

    def test_loss_counts_as_failure(self):
        service, cross, markers = self.flat(10)
        for i in range(sim.IDLE, sim.END, 20):
            markers[i] = (1, 7)
        result = sim.run((service, cross, markers), "paced", buffer=10)
        self.assertEqual(result["loss_pct"], 50)
        self.assertEqual(result["miss_pct"], 50)

    def test_missing_feedback_and_timeout(self):
        c = sim.Control("check")
        c.update([], 7, 16)
        self.assertEqual(c.rate, 16)
        c.update([None], 7, 16)
        self.assertAlmostEqual(c.rate, 12.8)

    def test_same_input_replays(self):
        a = sim.schedule("mixed", 7)
        self.assertEqual(a, sim.schedule("mixed", 7))
        result = sim.run(a, "check")
        sim.run(a, "open")
        self.assertEqual(sim.run(a, "check"), result)

    def test_paired_resampling(self):
        rows = [dict(seed=i, policy=p, mbps=i+int(p=="check"))
                for i in range(5) for p in ["check", "backoff"]]
        self.assertEqual(sim.paired(rows, "backoff", "mbps"), [1, 1, 1])
