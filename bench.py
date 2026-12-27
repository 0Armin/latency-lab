"""Paired passive capture benchmark. No probes or sample files."""
import argparse
import ctypes as c
import json
from pathlib import Path
import statistics
import subprocess
import sys
import time

import deadlines
import lab
import windows


def peak_mib():
    class Memory(c.Structure):
        _fields_ = [("size", c.c_uint32), ("faults", c.c_uint32),
                    ("peak", c.c_size_t), ("rest", c.c_size_t * 7)]

    data = Memory()
    data.size = c.sizeof(data)
    if not c.windll.kernel32.K32GetProcessMemoryInfo(
            c.c_void_p(-1), c.byref(data), data.size):
        raise c.WinError()
    return data.peak / 2**20


def block(index, luid, seconds, enabled, start_ns=None, reads=None):
    read = windows.counter_reader(index, luid)
    read()
    costs = []

    def timed():
        begin = time.perf_counter_ns()
        values = read()
        end = time.perf_counter_ns()
        costs.append((end-begin)/1000)
        if reads is not None:
            reads.append((begin, end))
        return values

    if start_ns is not None:
        time.sleep(max(0, (start_ns-time.perf_counter_ns())/1e9))
    start = time.perf_counter()
    cpu = time.process_time()
    if enabled:
        rows = lab.capture(timed, seconds)
    else:
        for i in range(1, seconds+1):
            time.sleep(max(0, start+i-time.perf_counter()))
    cpu = time.process_time()-cpu
    elapsed = time.perf_counter()-start
    result = dict(enabled=enabled, seconds=elapsed, cpu_pct_one_core=100*cpu/elapsed,
                  peak_mib=peak_mib())
    if start_ns is not None:
        result["start_lag_ms"] = (start-start_ns/1e9)*1000
    if enabled:
        result.update(median_read_us=statistics.median(costs), max_read_us=max(costs),
                      worst_late_ms=max((r["elapsed_s"]-i)*1000 for i, r in enumerate(rows, 1)))
    return result


def with_deadlines(index, luid, seconds, enabled):
    worker = Path(__file__).with_name("deadlines.py")
    with subprocess.Popen([sys.executable, str(worker)], text=True,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        try:
            if proc.stdout.readline().strip() != "ready":
                raise RuntimeError("Workload did not start")
            start = time.perf_counter_ns()+200_000_000
            proc.stdin.write(f"{start} {seconds}\n")
            proc.stdin.flush()
            reads = []
            result = block(index, luid, seconds, enabled, start, reads)
            output, _ = proc.communicate(timeout=5)
            if proc.returncode:
                raise RuntimeError("Workload failed")
            workload = json.loads(output)
            misses = workload.pop("missed_slots")
            workload.update(deadlines.overlap(start, workload["slots"], misses, reads))
            result["workload"] = workload
            return result
        finally:
            if proc.poll() is None:
                proc.kill()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=30, help="seconds per block, 6 blocks")
    parser.add_argument("--deadlines", action="store_true", help="run periodic workload in another process")
    parser.add_argument("--interface", type=int)
    parser.add_argument("--block", choices=["off", "on"], help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not 1 <= args.seconds <= 600:
        parser.error("Choose 1 to 600 seconds per block")
    choices = windows.interfaces()
    index = args.interface
    if index is None:
        hw = [i for i, (_, physical, _) in choices.items() if physical]
        if len(hw) != 1:
            parser.error("Select --interface from python lab.py --list")
        index = hw[0]
    if index not in choices:
        parser.error("Interface unavailable")
    if args.block:
        measure = with_deadlines if args.deadlines else block
        print(json.dumps(measure(index, choices[index][0], args.seconds, args.block == "on")))
    else:
        for mode in ("off", "on", "on", "off", "off", "on"):
            subprocess.run([sys.executable, __file__, "--interface", str(index),
                            "--seconds", str(args.seconds), "--block", mode,
                            *(["--deadlines"] if args.deadlines else [])], check=True)
