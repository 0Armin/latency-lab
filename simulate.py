"""Paired offline FIFO experiment. No network or third-party dependencies."""
import argparse
from bisect import bisect_left
import csv
from heapq import heappop, heappush
from itertools import accumulate
import json
import math
import random
from statistics import median, mean

SCENARIOS = ("self", "shared", "reverse", "mixed")
POLICIES = ("open", "paced", "cap6", "cap8", "cap10", "cap12",
            "threshold", "aimd", "backoff", "check")
IDLE, END, STOP = 3000, 12000, 15000  # 10 ms ticks
DEMAND = 16


def percentile(values, p):
    return sorted(values)[math.ceil(len(values)*p/100)-1] if values else None


def schedule(scenario, seed):
    rng = random.Random(seed)
    rates, cross, markers = [], [], {}
    for i in range(STOP):
        if i % 500 == 0:
            capacity = rng.uniform(9, 17)
            share = rng.uniform(.25, .75)
        rates.append(24 if scenario == "reverse" else capacity)
        busy = IDLE <= i < END
        cross.append(capacity*share if busy and scenario in ("shared", "mixed") else 0)
        if i % 10 == 0:
            # One marker per 100 ms, with random phase to avoid locking to bursts.
            tick = i+rng.randrange(10)
            reverse = 65 if scenario in ("reverse", "mixed") and 4500 <= i < 10500 else 0
            markers[tick] = (rng.random(), 7+rng.uniform(-1, 1)+reverse)
    return list(accumulate(rates, initial=0)), cross, markers


class Control:
    def __init__(self, policy):
        self.policy = policy
        self.rate = int(policy[3:]) if policy.startswith("cap") else DEMAND
        self.before = None
        self.failed = self.quiet = 0
        self.abstain = False

    def update(self, feedback, baseline, offered):
        if self.policy not in ("threshold", "aimd", "backoff", "check") or not feedback:
            return
        valid = [x for x in feedback if x is not None]
        lost = len(valid) != len(feedback)
        delay = median(valid)-baseline if valid else 400
        high = delay > 20 or lost
        self.quiet = self.quiet+1 if delay < 8 and not lost else 0
        if self.policy == "threshold":
            self.rate = 6 if high else DEMAND
            return
        if self.policy == "aimd":
            self.rate = max(1, .8*self.rate) if high else min(DEMAND, self.rate+.5)
            return
        if self.policy == "check":
            if self.before is not None:
                self.failed = self.failed+1 if high and delay > self.before-5 else 0
                self.before = None
            if self.failed >= 3 and not lost:
                self.abstain = True
            if not high or lost:
                self.abstain = False
                self.failed = 0
            if self.abstain:
                self.rate = min(DEMAND, self.rate+.5)
                return
        if high and offered >= .9*self.rate:
            self.before = delay
            self.rate = max(1, .8*self.rate)
        elif self.quiet >= 2:
            self.rate = min(DEMAND, self.rate+.5)


def run(trace, policy, buffer=300):
    # Work units are 10 kbit. A rate of 1 Mbps contributes one unit per tick.
    service, cross, markers = trace
    tail = delivered = 0.
    ctrl = Control(policy)
    events, feedback, idle, loaded, recovery = [], [], [], [], []
    offered = 0.
    for i in range(STOP):
        while events and events[0][0] <= i:
            _, _, value = heappop(events)
            feedback.append(value)
        if i == IDLE:
            baseline = percentile(idle, 10)
            feedback.clear()
        elif IDLE < i < END and i % 100 == 0:
            ctrl.update(feedback, baseline, offered/100)
            feedback.clear()
            offered = 0.
        busy = IDLE <= i < END
        own = ctrl.rate if busy else 0
        if policy == "open":
            own = own*10 if i % 10 == 0 else 0
        offered += own
        total = own+cross[i]
        # Absolute FIFO position in cumulative service. Idle service cannot be banked.
        tail = max(tail, service[i])
        admitted = min(total, max(0, service[i]+buffer-tail))
        if own:
            delivered += own/total*min(admitted, max(0, service[END]-tail))
        if i in markers:
            position, base = markers[i]
            offset = total*position
            rtt = None
            if offset <= admitted:
                work = tail+offset
                j = bisect_left(service, work, i)
                finish = j if service[j] == work else j-1+(work-service[j-1])/(service[j]-service[j-1])
                rtt = base+10*(finish-i)
            if i < IDLE:
                idle.append(rtt)
            elif busy:
                loaded.append(rtt)
                # The controller sees only replies or expired 400 ms timers.
                wait = min(rtt, 400) if rtt is not None else 400
                heappush(events, (i+math.ceil(wait/10), i, rtt if wait < 400 else None))
            else:
                recovery.append((i, rtt))
        tail += admitted
    valid = [x-baseline for x in loaded if x is not None]
    streak = 0
    recovered = False
    for tick, rtt in recovery:
        streak = streak+1 if rtt is not None and rtt <= baseline+10 else 0
        if streak >= 20:
            recovered = tick < END+500
            break
    return dict(p95_ms=percentile(valid, 95), mbps=delivered/(END-IDLE),
                miss_pct=100*sum(x is None or x > 50 for x in loaded)/len(loaded),
                loss_pct=100*(len(loaded)-len(valid))/len(loaded),
                recovered_pct=100*int(recovered))


def experiment():
    for scenario in SCENARIOS:
        for seed in range(20):
            trace = schedule(scenario, seed)
            for policy in POLICIES:
                yield dict(scenario=scenario, seed=seed, policy=policy, **run(trace, policy))


def paired(rows, reference, metric, factor=1):
    """Mean check minus scaled reference and paired 95% bootstrap interval."""
    data = {(r["seed"], r["policy"]): r[metric] for r in rows}
    keys = sorted({seed for seed, _ in data})
    diffs = [data[i, "check"]-factor*data[i, reference] for i in keys]
    rng = random.Random(731)
    draws = [sum(rng.choices(diffs, k=len(keys)))/len(keys) for _ in range(2000)]
    return [round(x, 4) for x in (mean(diffs), percentile(draws, 2.5), percentile(draws, 97.5))]


def report(rows):
    for scenario in SCENARIOS:
        subset = [r for r in rows if r["scenario"] == scenario]
        results = {}
        for policy in POLICIES:
            group = [r for r in subset if r["policy"] == policy]
            results[policy] = {key: round(mean(r[key] for r in group), 3)
                               for key in ("p95_ms", "mbps", "miss_pct", "loss_pct", "recovered_pct")}
        margins = {}
        for ref, metric, factor in [
            ("open", "p95_ms", .7), ("open", "mbps", .9), ("open", "miss_pct", 1),
            ("cap8", "p95_ms", .9), ("cap8", "mbps", .95),
            ("backoff", "mbps", 1.1 if scenario == "reverse" else .95),
            ("backoff", "miss_pct", 1), ("backoff", "p95_ms", 1)]:
            margins[f"{ref}_{metric}_x{factor}"] = paired(subset, ref, metric, factor)
        yield dict(scenario=scenario, means=results, check_minus_reference=margins)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", help="create a new file of per-seed observations")
    args = parser.parse_args()
    rows = list(experiment())
    if args.csv:
        with open(args.csv, "x", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=rows[0])
            writer.writeheader()
            writer.writerows(rows)
    print(json.dumps(list(report(rows)), indent=2))
