"""Latency Lab. No probes unless --ping is specified."""
import argparse
import csv
import json
import math
import statistics as stats
import time
from contextlib import nullcontext

LIMIT = 3600


def latency(samples, *, session_spikes=True):
    valid = [x for x in samples if x is not None]
    result = dict(samples=len(samples), missing=len(samples)-len(valid))
    if not valid:
        return result
    ordered = sorted(valid)
    for p in (10, 50, 90, 95, 99):
        result[f"p{p}_ms"] = ordered[math.ceil(p*len(valid)/100)-1]
    changes = [abs(b-a) for a, b in zip(samples, samples[1:])
               if a is not None and b is not None]
    result.update(min_ms=min(valid), max_ms=max(valid), median_ms=stats.median(valid),
                  variance_ms2=stats.pvariance(valid),
                  jitter_ms=stats.mean(changes) if changes else None)
    if session_spikes and len(valid) >= 10:
        threshold = result["p10_ms"] + 20
        flags = [x is not None and x >= threshold for x in samples]
        result.update(spike_threshold_ms=threshold, high_samples=sum(flags),
                      spike_runs=sum(v and not prev for prev, v in zip([False]+flags, flags)))
    return result


def read_trace(path):
    samples = []
    with open(path, newline="", encoding="utf-8-sig") as src:
        reader = csv.DictReader(src)
        if "rtt_ms" not in (reader.fieldnames or []):
            raise ValueError("CSV requires an rtt_ms column")
        for row in reader:
            if len(samples) >= LIMIT:
                raise ValueError("Trace exceeds 3600 rows")
            raw = row["rtt_ms"]
            if raw is None:
                raise ValueError("Truncated trace row")
            x = float(raw) if raw.strip() else None
            if x is not None and not 0 <= x <= 60000:
                raise ValueError("Invalid RTT")
            samples.append(x)
    if not samples:
        raise ValueError("Empty trace")
    return samples


def rates(old, new, elapsed):
    if elapsed <= 0 or any(b < a for a, b in zip(old, new)):
        raise ValueError("Clock or counter discontinuity. Restart capture.")
    return [(b-a)*8e-6/elapsed for a, b in zip(old, new)]


def capture(read, seconds, ping=None):
    rows = []
    old = read()
    start = previous = time.perf_counter()
    for i in range(1, seconds+1):
        time.sleep(max(0, start+i-time.perf_counter()))
        new = read()
        now = time.perf_counter()
        if now-start-i > 0.5:
            raise ValueError("Missed sampling deadline. Restart capture.")
        rx, tx = rates(old, new, now-previous)
        row = dict(elapsed_s=now-start, rx_mbps=rx, tx_mbps=tx)
        if ping:
            row["rtt_ms"] = ping()
        rows.append(row)
        old, previous = new, now
    return rows


def rate_summary(rows, key):
    previous = total = 0
    for row in rows:
        total += row[key]*(row["elapsed_s"]-previous)
        previous = row["elapsed_s"]
    return dict(mean=total/previous, peak=max(r[key] for r in rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--list", action="store_true", help="show active interface indices")
    mode.add_argument("--trace", help="analyze local CSV with rtt_ms column")
    mode.add_argument("--paired", help="compare synchronized application timing CSV offline")
    parser.add_argument("--interface", type=int, help="interface index for byte counters")
    parser.add_argument("--seconds", type=int, default=30, help="1-3600 at 1 Hz")
    parser.add_argument("--ping", help="ACTIVE echo to one authorized private IPv4 host, max 120 s")
    parser.add_argument("--csv", help="create new sample file after capture")
    args = parser.parse_args()
    if args.trace or args.list or args.paired:
        if args.ping or args.csv or args.interface is not None:
            parser.error("Use --trace, --paired or --list alone")
    if args.paired:
        from paired import compare, read_pairs
        report = compare(read_pairs(args.paired, LIMIT), latency)
        print(json.dumps(dict(mode="offline-paired", **report), indent=2))
        return
    if args.trace:
        print(json.dumps(dict(mode="offline", latency=latency(read_trace(args.trace))), indent=2))
        return
    if not 1 <= args.seconds <= (120 if args.ping else LIMIT):
        parser.error("Invalid duration (1–3600 s passive, 1–120 s active)")
    import windows
    choices = windows.interfaces()
    if args.list:
        for index, (_, hardware, kind) in choices.items():
            print(index, "hardware" if hardware else "virtual/other", "type", kind)
        return
    index = args.interface
    if index is None:
        physical = [i for i, (_, hw, _) in choices.items() if hw]
        if len(physical) != 1:
            parser.error("Select one --interface from --list")
        index = physical[0]
    if index not in choices:
        parser.error("Unknown or inactive interface")
    luid = choices[index][0]
    cpu = time.process_time()
    with windows.echo(args.ping) if args.ping else nullcontext() as ping:
        rows = capture(windows.counter_reader(index, luid), args.seconds, ping)
    result = dict(mode="active" if args.ping else "passive", interface=index,
                  intervals=len(rows), elapsed_s=rows[-1]["elapsed_s"],
                  capture_cpu_ms=(time.process_time()-cpu)*1000)
    for key in ("rx_mbps", "tx_mbps"):
        result[key] = rate_summary(rows, key)
    if args.ping:
        result["latency"] = latency([r["rtt_ms"] for r in rows])
    if args.csv:
        with open(args.csv, "x", newline="", encoding="utf-8") as dst:
            writer = csv.DictWriter(dst, fieldnames=rows[0])
            writer.writeheader()
            writer.writerows(rows)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, csv.Error) as error:
        raise SystemExit(str(error))
