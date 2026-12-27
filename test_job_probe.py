import ctypes as c
import unittest
from unittest.mock import Mock, patch

import job_probe


class JobProbeTests(unittest.TestCase):
    def setUp(self):
        self.kernel = Mock()
        self.kernel.CreateJobObjectW.return_value = 10
        self.kernel.GetCurrentProcess.return_value = 20
        self.rate = job_probe.Rate()

        def apply(job, info, ptr, size):
            c.memmove(c.byref(self.rate), ptr, size)
            return True

        def query(job, info, ptr, size, returned):
            c.memmove(ptr, c.byref(self.rate), size)
            return True

        self.kernel.SetInformationJobObject.side_effect = apply
        self.kernel.QueryInformationJobObject.side_effect = query
        binding = patch.object(c, "WinDLL", return_value=self.kernel, create=True)
        binding.start()
        self.addCleanup(binding.stop)

    @patch("job_probe.trial")
    def test_self_only_and_no_default_traffic(self, trial):
        result = job_probe.probe()
        self.assertEqual([r["bandwidth"] for r in result], [125000, 250000, 0])
        self.assertEqual([r["flags"] for r in result], [3, 3, 0])
        self.kernel.AssignProcessToJobObject.assert_called_once_with(10, 20)
        self.kernel.CloseHandle.assert_called_once_with(10)
        trial.assert_not_called()

    @patch("job_probe.trial", return_value={"exchanges": 80})
    def test_initial_state_read_before_writing(self, trial):
        result = job_probe.probe(True)
        self.assertEqual([r["bandwidth"] for r in result], [0, 4096, 0])
        self.assertEqual(self.kernel.SetInformationJobObject.call_count, 2)
        self.assertEqual(trial.call_count, 3)

    def test_reject_stale_readback_and_close(self):
        self.kernel.SetInformationJobObject.side_effect = None
        with self.assertRaises(ValueError):
            job_probe.probe()
        self.kernel.CloseHandle.assert_called_once_with(10)
