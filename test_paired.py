import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import lab
import paired


def synthetic():
    lines = ["phase,gateway_sent_ms,gateway_reply_ms,lan_sent_ms,lan_reply_ms,"
             "remote_sent_ms,remote_reply_ms"]
    for i in range(32):
        t = i*1000
        phase = "idle" if i < 10 else "load" if i < 22 else "recovery"
        shared = 20 if i in (10, 11) else 0
        remote = 30 if 10 <= i < 22 else 0
        reply = t+25+remote if i != 21 else ""
        lines.append(f"{phase},{t},{t+2+shared},{t+3},{t+8+shared},{t+5},{reply}")
    return lines


class PairedTests(unittest.TestCase):
    def analyze(self, lines):
        with tempfile.TemporaryDirectory() as folder:
            f = Path(folder)/"events.csv"
            f.write_text("\n".join(lines))
            return paired.compare(paired.read_pairs(f), lab.latency)

    def test_patterns(self):
        report = self.analyze(synthetic())
        self.assertEqual(report["idle_p10_ms"], dict(gateway=2, lan=5, remote=20))
        self.assertEqual(report["elevated_paths_by_round"],
                         {"gateway+lan+remote": 2, "remote": 9})
        self.assertEqual(report["incomplete_load_rounds"], 1)
        remote = report["paths"]["remote"]
        self.assertEqual(remote["load"]["p95_minus_idle_p10_ms"], 30)
        self.assertEqual(remote["recovery"]["p95_minus_idle_p10_ms"], 0)
        self.assertNotIn("spike_runs", remote["load"])

    def test_insufficient(self):
        lines = synthetic()
        for subset in (lines[:1]+lines[2:], lines[:19]):
            result = self.analyze(subset)
            self.assertIn("insufficient", result)
            self.assertNotIn("elevated_paths_by_round", result)

    def test_two_paths(self):
        lines = [",".join(line.split(",")[:5]) for line in synthetic()]
        report = self.analyze(lines[:23])
        self.assertEqual(report["elevated_paths_by_round"], {"gateway+lan": 2, "none": 10})
        self.assertNotIn("recovery", report["paths"]["lan"])

    def test_invalid_rounds(self):
        for bad in ["idle,0,2,51,55,5,20", "idle,0,2,3,8,5,4",
                    "idle,0,2,3,8,5,nan", "idle,0,2,3,8,5",
                    "load,0,2,3,8,5,10", "idle,1000,1002,1003,1008,1005,1025"]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.analyze([synthetic()[0], bad]+synthetic()[2:])


@unittest.skipUnless(sys.platform == "win32", "IP Helper bindings")
class WindowsTests(unittest.TestCase):
    def test_discontinuity(self):
        import windows
        for field in ("status", "connected", "network", "guid", "index", "luid"):
            with self.subTest(field=field), patch.object(windows, "get_row") as get:
                def fill(pointer):
                    row = pointer._obj
                    row.index, row.status, row.rx, row.tx = 7, 1, 42, 18
                    if get.call_count > 1:
                        if field in ("network", "guid"):
                            getattr(row, field)[0] = 2
                        else:
                            setattr(row, field, 2)
                    return 0
                get.side_effect = fill
                read = windows.counter_reader(7, 9)
                self.assertEqual(read(), (42, 18))
                with self.assertRaises(OSError):
                    read()

    def test_timeout_and_close(self):
        import windows
        with patch.object(windows, "create", return_value=7), \
                patch.object(windows, "send", return_value=0), \
                patch.object(windows.c, "get_last_error", return_value=11010), \
                patch.object(windows, "close") as close:
            with windows.echo("127.0.0.1") as ping:
                self.assertIsNone(ping())
            close.assert_called_once_with(7)
