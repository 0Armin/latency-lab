"""Offline analysis of paired application RTTs on one monotonic clock."""
import csv
import math
from collections import Counter

PATHS = ("gateway", "lan", "remote")
PHASES = ("idle", "load", "recovery")
MAX_SKEW_MS = 50
MIN_VALID = 10
EXCESS_MS = 20


def timestamp(raw):
    value = float(raw)
    if not math.isfinite(value) or value < 0:
        raise ValueError("Expected a finite nonnegative timestamp")
    return value


def read_pairs(path, limit=3600):
    """Each row is one scheduled round, including timed-out observations."""
    with open(path, newline="", encoding="utf-8-sig") as src:
        reader = csv.DictReader(src, strict=True)
        fields = reader.fieldnames or []
        paths = [p for p in PATHS if p+"_sent_ms" in fields]
        required = {"phase"} | {p+suffix for p in paths for suffix in ("_sent_ms", "_reply_ms")}
        if len(paths) < 2 or set(fields) != required or len(fields) != len(required):
            raise ValueError("Expected phase and paired sent/reply columns for 2–3 paths")
        series = {phase: {p: [] for p in paths} for phase in PHASES}
        previous = {p: -1 for p in paths}
        phase_index = 0
        for n, row in enumerate(reader, 1):
            if n > limit:
                raise ValueError(f"Trace exceeds {limit} rounds")
            try:
                if None in row or None in row.values():
                    raise ValueError("Wrong number of fields")
                phase = row["phase"]
                current = PHASES.index(phase)
                if current < phase_index:
                    raise ValueError("Phases out of order")
                phase_index = current
                for p in paths:
                    sent = timestamp(row[p+"_sent_ms"])
                    if sent <= previous[p]:
                        raise ValueError("Send times must increase per path")
                    previous[p] = sent
                    raw = row[p+"_reply_ms"].strip()
                    rtt = timestamp(raw)-sent if raw else None
                    if rtt is not None and not 0 <= rtt <= 60000:
                        raise ValueError("Reply outside 0–60000 ms window")
                    series[phase][p].append(rtt)
                if max(previous.values())-min(previous.values()) > MAX_SKEW_MS:
                    raise ValueError("Send times differ by more than 50 ms")
            except ValueError as exc:
                raise ValueError(f"Round {n}: {exc}") from exc
    if not all(series[phase][paths[0]] for phase in ("idle", "load")):
        raise ValueError("Both idle and load rounds required")
    return series


def compare(series, summarize):
    paths = list(series["idle"])
    output = {"paths": {}, "threshold_excess_ms": EXCESS_MS}
    baseline = {}
    for p in paths:
        metrics = {}
        for phase in PHASES:
            samples = series[phase][p]
            if not samples:
                continue
            summary = summarize(samples, session_spikes=False)
            if phase == "idle" and summary["samples"]-summary["missing"] >= MIN_VALID:
                baseline[p] = summary["p10_ms"]
            if p in baseline and "p95_ms" in summary:
                summary["p95_minus_idle_p10_ms"] = summary["p95_ms"]-baseline[p]
            metrics[phase] = summary
        output["paths"][p] = metrics

    incomplete = 0
    patterns = Counter()
    for values in zip(*(series["load"][p] for p in paths)):
        if None in values:
            incomplete += 1
        elif len(baseline) == len(paths):
            high = [p for p, rtt in zip(paths, values) if rtt-baseline[p] >= EXCESS_MS]
            patterns["+".join(high) or "none"] += 1
    complete = len(series["load"][paths[0]])-incomplete
    output.update(complete_load_rounds=complete, incomplete_load_rounds=incomplete,
                  idle_p10_ms=baseline)
    if len(baseline) != len(paths):
        output["insufficient"] = "Need 10 valid idle RTTs per path"
    elif complete < MIN_VALID:
        output["insufficient"] = "Need 10 complete load rounds"
    else:
        output["elevated_paths_by_round"] = dict(patterns)
    return output
