"""Bounded TCP or UDP echo timing on IPv4 loopback only."""
import argparse
import csv
import json
import socket
import time
from contextlib import ExitStack, contextmanager

from lab import latency

LOCAL = ("127.0.0.1", 0)
KINDS = {"tcp": socket.SOCK_STREAM, "udp": socket.SOCK_DGRAM}


@contextmanager
def endpoints(protocol):
    with ExitStack() as stack:
        def local():
            sock = stack.enter_context(socket.socket(socket.AF_INET, KINDS[protocol]))
            sock.settimeout(0.5)
            sock.bind(LOCAL)
            return sock

        client, server = local(), local()
        if protocol == "tcp":
            server.listen(1)
            client.connect(server.getsockname())
            peer, address = server.accept()
            stack.enter_context(peer)
            server.close()
            if address != client.getsockname():
                raise OSError("Unexpected loopback connection")
            peer.settimeout(0.5)
        else:
            peer = server
            peer.connect(client.getsockname())
            client.connect(peer.getsockname())
        yield client, peer


def send_frame(src, payload, protocol):
    if protocol == "udp":
        if src.send(payload) != len(payload):
            raise OSError("Short datagram send")
    else:
        src.sendall(payload)


def receive_frame(dst, payload, protocol):
    if protocol == "udp":
        data = dst.recv(len(payload)+1)
    else:
        data = bytearray()
        while len(data) < len(payload):
            chunk = dst.recv(len(payload)-len(data))
            if not chunk:
                raise OSError("TCP connection closed early")
            data.extend(chunk)
    if data != payload:
        raise OSError("Unexpected loopback response")


def run(protocol, seconds, hz, size, flows=1, burst=1, direction="both"):
    if protocol not in KINDS or not (1 <= seconds <= 30 and 1 <= hz <= 20 and 4 <= size <= 1200):
        raise ValueError("Expected tcp/udp, 1-30 seconds, 1-20 Hz, 4-1200 bytes")
    if not 1 <= burst <= flows <= 4 or hz % burst or seconds*hz < flows:
        raise ValueError("Require 1 <= burst <= flows <= 4, burst divides Hz and enough exchanges per flow")
    if direction not in ("both", "upload", "download"):
        raise ValueError("Expected both, upload or download")
    up = 4 if direction == "download" else size
    down = 4 if direction == "upload" else size
    rows = []
    with ExitStack() as stack:
        pairs = [stack.enter_context(endpoints(protocol)) for _ in range(flows)]
        start = due = time.perf_counter()
        for first in range(0, seconds*hz, burst):
            time.sleep(max(0, due-time.perf_counter()))
            pending = []
            for seq in range(first, first+burst):
                flow = seq % flows
                client, peer = pairs[flow]
                tag = seq.to_bytes(4, "big")
                request, response = tag+bytes(up-4), tag+bytes(down-4)
                sent = time.perf_counter()
                if sent-start >= seconds:
                    break
                send_frame(client, request, protocol)
                pending.append((flow, sent, request, response))
            if not pending:
                break
            for flow, sent, request, response in pending:
                client, peer = pairs[flow]
                receive_frame(peer, request, protocol)
                send_frame(peer, response, protocol)
                receive_frame(client, response, protocol)
                reply = time.perf_counter()
                rows.append(dict(flow=flow, sent_ms=(sent-start)*1000, reply_ms=(reply-start)*1000,
                                 rtt_ms=(reply-sent)*1000, late_ms=(sent-due)*1000,
                                 up_bytes=up, down_bytes=down))
            due = pending[0][1]+burst/hz
    if not rows:
        raise ValueError("No exchanges completed")
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("protocol", choices=KINDS)
    parser.add_argument("--seconds", type=int, default=3)
    parser.add_argument("--hz", type=int, default=10)
    parser.add_argument("--size", type=int, default=64)
    parser.add_argument("--flows", type=int, default=1, help="1-4 loopback socket pairs")
    parser.add_argument("--burst", type=int, default=1, help="exchanges per burst, one per flow")
    parser.add_argument("--direction", choices=["upload", "download", "both"], default="both")
    parser.add_argument("--csv", help="create a new local timing CSV")
    args = parser.parse_args()
    try:
        rows = run(args.protocol, args.seconds, args.hz, args.size, args.flows, args.burst, args.direction)
        if args.csv:
            with open(args.csv, "x", newline="", encoding="utf-8") as dst:
                writer = csv.DictWriter(dst, fieldnames=rows[0])
                writer.writeheader()
                writer.writerows(rows)
        print(json.dumps(dict(mode="loopback", protocol=args.protocol,
                              planned=args.seconds*args.hz, completed=len(rows),
                              flows=args.flows, burst=args.burst, direction=args.direction,
                              total_payload_bytes=sum(r["up_bytes"]+r["down_bytes"] for r in rows),
                              exchanges_by_flow=[sum(r["flow"] == i for r in rows)
                                                 for i in range(args.flows)],
                              worst_late_ms=max(r["late_ms"] for r in rows),
                              latency=latency([r["rtt_ms"] for r in rows])), indent=2))
    except (ValueError, OSError) as exc:
        raise SystemExit(str(exc))
