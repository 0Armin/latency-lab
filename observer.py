"""Compare six consecutive JSON lines from bench.py --deadlines."""
import argparse
import json
import math
import statistics

ORDER = (False, True, True, False, False, True)


def compare(blocks):
    if len(blocks) != 6:
        raise ValueError("Expected three complete pairs")
    slots = blocks[0]["workload"]["slots"]
    if not isinstance(slots, int) or slots % 100 or not 100 <= slots <= 60000:
        raise ValueError("Invalid slot count")
    for block, expected in zip(blocks, ORDER):
        workload = block["workload"]
        if block["enabled"] is not expected or workload["slots"] != slots:
            raise ValueError("Block order or duration mismatch")
        if not (0 <= workload["skipped"] <= workload["missed"] <= slots):
            raise ValueError("Invalid miss count")
        if not (0 <= block["start_lag_ms"] < 10 and abs(block["seconds"]-slots/100) < .5):
            raise ValueError("Start lag or elapsed time outside tolerance")
        if not (0 <= block["cpu_pct_one_core"] <= 1000 and 0 < block["peak_mib"] < math.inf):
            raise ValueError("Invalid resource counters")

    deltas = []
    for i in range(0, 6, 2):
        off, on = sorted(blocks[i:i+2], key=lambda b: b["enabled"])
        deltas.append(100*(on["workload"]["missed"]-off["workload"]["missed"])/slots)
    active = [b for b in blocks if b["enabled"]]
    cpu = max(b["cpu_pct_one_core"] for b in active)
    memory = max(b["peak_mib"] for b in active)
    within = max(deltas) < 1 and cpu < .5 and memory < 50
    report = dict(block_seconds=slots//100, added_misses_pp=deltas,
                mean_added_misses_pp=statistics.mean(deltas), peak_mib=memory,
                max_cpu_pct_one_core=cpu, within_limits=within,
                status="pilot" if slots < 60000 else ("within limits" if within else "outside limits"))

    if all("slots_during_reads" in b["workload"] for b in active):
        for key in ("slots_during_reads", "misses_during_reads", "missed"):
            report[key] = sum(b["workload"][key] for b in active)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file")
    args = parser.parse_args()
    try:
        with open(args.file, encoding="utf-8-sig") as src:
            blocks = []
            for line in src:
                if len(blocks) == 6:
                    raise ValueError("Extra blocks")
                blocks.append(json.loads(line))
        print(json.dumps(compare(blocks), indent=2))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise SystemExit(f"Cannot compare blocks: {exc}")
