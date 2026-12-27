"""Independent, synthetic 10 ms periodic workload. No audio devices or sockets."""
import json
import math
import sys
import time

PERIOD_NS = 10_000_000


def run(start_ns, seconds):
    if not 1 <= seconds <= 600:
        raise ValueError("Block length outside 1–600 seconds")
    frame = bytes(range(256))*7 + bytes(range(128))  # 1920 bytes
    slots = seconds*100
    missed = skipped = streak = longest = 0
    completed = []
    missed_slots = []
    for i in range(slots):
        due = start_ns+i*PERIOD_NS
        remaining = due-time.perf_counter_ns()
        if remaining > 0:
            time.sleep(remaining/1e9)
        now = time.perf_counter_ns()
        if now >= due+PERIOD_NS:
            skipped += 1
        else:
            sum(frame)
            now = time.perf_counter_ns()
            completed.append(now-due)
        if now >= due+PERIOD_NS:
            missed_slots.append(i)
            missed += 1
            streak += 1
            longest = max(longest, streak)
        else:
            streak = 0
    completed.sort()
    return dict(missed_slots=missed_slots, slots=slots, missed=missed, skipped=skipped, longest_miss_run=longest,
                miss_pct=100*missed/slots,
                completed_p99_ms=(completed[math.ceil(.99*len(completed))-1]/1e6
                                  if completed else None))


def overlap(start_ns, slots, misses, reads):
    """Count distinct frame windows intersected by reads, using half-open intervals."""
    hit = set()
    for begin, end in reads:
        if end <= begin:
            continue
        first = max(0, (begin-start_ns)//PERIOD_NS)
        last = min(slots-1, (end-1-start_ns)//PERIOD_NS)
        hit.update(range(first, last+1))
    return dict(slots_during_reads=len(hit), misses_during_reads=len(hit.intersection(misses)))


if __name__ == "__main__":
    print("ready", flush=True)
    start, seconds = map(int, input().split())
    print(json.dumps(run(start, seconds)))
