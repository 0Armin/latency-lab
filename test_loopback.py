import unittest
from unittest.mock import Mock, patch

import loopback


class LoopbackTests(unittest.TestCase):
    @patch("loopback.socket.socket")
    def test_bounds_before_socket(self, create):
        for args in [("udp", 31, 1, 4), ("udp", 1, 21, 64), ("tcp", 1, 1, 1201),
                     ("tcp", 0, 1, 4), ("udp", 1, 0, 4), ("tcp", 1, 1, 3),
                     ("other", 1, 1, 4)]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                loopback.run(*args)
        create.assert_not_called()

    def test_fragmented_frame(self):
        dst = Mock()
        dst.recv.side_effect = [b"a", b"bcd"]
        loopback.receive_frame(dst, b"abcd", "tcp")
        self.assertEqual(dst.recv.call_count, 2)

    def test_early_close(self):
        dst = Mock()
        dst.recv.return_value = b""
        with self.assertRaises(OSError):
            loopback.receive_frame(dst, b"abcd", "tcp")

    def test_wrong_datagram(self):
        dst = Mock()
        dst.recv.return_value = b"abce"
        with self.assertRaises(OSError):
            loopback.receive_frame(dst, b"abcd", "udp")

    @patch("loopback.endpoints")
    @patch("loopback.receive_frame")
    @patch("loopback.send_frame")
    @patch("loopback.time.sleep")
    @patch("loopback.time.perf_counter", side_effect=[0, 0, .3, .31, .31, .8, .81, .81, 1.3])
    def test_stall_does_not_trigger_catchup(self, clock, sleep, send, receive, endpoints):
        endpoints.return_value.__enter__.return_value = (Mock(), Mock())
        rows = loopback.run("udp", 1, 2, 4)
        self.assertEqual(len(rows), 2)
        self.assertAlmostEqual(sleep.call_args.args[0], .49)
        self.assertEqual(send.call_count, 4)
        self.assertEqual(receive.call_count, 4)

    @patch("loopback.socket.socket")
    def test_aggregate_limits(self, create):
        for flows, burst in [(0, 1), (5, 1), (1, 2), (3, 3), (2, 0)]:
            with self.assertRaises(ValueError):
                loopback.run("udp", 30, 20, 1200, flows, burst)
        with self.assertRaises(ValueError):
            loopback.run("tcp", 1, 1, 4, 2, 1)
        with self.assertRaises(ValueError):
            loopback.run("tcp", 1, 1, 4, direction="invalid")
        create.assert_not_called()

    def test_short_send(self):
        src = Mock()
        src.send.return_value = 3
        with self.assertRaises(OSError):
            loopback.send_frame(src, b"abcd", "udp")

    @patch("loopback.endpoints")
    @patch("loopback.receive_frame")
    @patch("loopback.send_frame")
    @patch("loopback.time.sleep")
    @patch("loopback.time.perf_counter", return_value=0)
    def test_shared_budget(self, clock, sleep, send, receive, endpoints):
        endpoints.return_value.__enter__.return_value = (Mock(), Mock())
        for direction, up, down in [("upload", 1200, 4), ("download", 4, 1200),
                                    ("both", 1200, 1200)]:
            rows = loopback.run("tcp", 30, 20, 1200, 4, 4, direction)
            self.assertEqual(len(rows), 600)
            self.assertEqual([r["flow"] for r in rows], [0, 1, 2, 3]*150)
            self.assertEqual(sum(r["up_bytes"] for r in rows), 600*up)
            self.assertEqual(sum(r["down_bytes"] for r in rows), 600*down)
            self.assertAlmostEqual(sleep.call_args.args[0], .2)
