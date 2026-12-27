"""Generate the study figures from the per-seed simulation CSV."""
import csv
from pathlib import Path
from statistics import mean
import sys

from simulate import SCENARIOS, POLICIES

INK, MUTED, BLUE, ORANGE = "#182c3a", "#526573", "#186597", "#b7471c"


def label(x, y, text, size=16, color=INK, bold=False, anchor="start"):
    return (f'<text x="{x}" y="{y}" fill="{color}" text-anchor="{anchor}" '
            f'font-size="{size}" font-weight="{700 if bold else 400}">{text}</text>')


def rect(x, y, width, height, color):
    return f'<rect x="{x:.2f}" y="{y}" width="{width:.2f}" height="{height}" fill="{color}"/>'


def write(name, height, elements):
    path = Path(__file__).parent / "docs" / name
    header = (f'<svg xmlns="http://www.w3.org/2000/svg" width="960" height="{height}" '
              f'viewBox="0 0 960 {height}" font-family="Arial, Helvetica, sans-serif">')
    path.write_text("\n".join([header, rect(0, 0, 960, height, "#fafbfc"), *elements,
                               "</svg>", ""]), encoding="utf-8")


def overview(data):
    parts = [label(26, 37, "Sender response by network condition", 23, bold=True),
             label(26, 65, "Simulation  /  mean of 20 paired runs per condition", 16, MUTED)]
    for x, name, color in [(595, "Plain backoff", BLUE), (762, "With effect check", ORANGE)]:
        parts += [rect(x, 26, 17, 12, color), label(x+25, 38, name, 16, color, True)]
    for i, name in enumerate(["Sender only", "Shared link", "Reverse delay", "Mixed"]):
        y = 154+i*72
        parts += [rect(26, y-35, 907, 1, "#dce3e8"), label(26, y+5, name, 17, bold=True)]
    for x, metric, maximum, title in [(193, "mbps", 16, "Delivered payload  /  Mbps"),
                                      (584, "p95_ms", 350, "95th percentile excess RTT  /  ms")]:
        parts.append(label(x, 104, title, 17, bold=True))
        for i, scenario in enumerate(SCENARIOS):
            for policy, offset, color in [("backoff", -17, BLUE), ("check", 5, ORANGE)]:
                value = mean(float(data[scenario, seed, policy][metric]) for seed in range(20))
                y = 154+i*72+offset
                length = 280*value/maximum
                parts += [rect(x, y, length, 13, color),
                          label(x+length+8, y+12, f"{value:.2f}", 16, color, True)]
    write("comparison.svg", 410, parts)


def differences(data):
    parts = [label(26, 37, "Mixed congestion  /  change from plain backoff", 22, bold=True),
             label(26, 65, "Each row uses the same schedule for both policies. Positive values mean worse results.", 16, MUTED),
             label(26, 103, "Seed", bold=True)]
    for seed in range(20):
        y = 130+seed*24
        if seed % 2 == 0:
            parts.append(rect(25, y-14, 905, 23, "#eef2f5"))
        parts.append(label(48, y+3, seed, 15, MUTED, anchor="middle"))
    for x, metric, scale, title in [(98, "p95_ms", 1.15, "Excess RTT at p95  /  ms"),
                                     (587, "miss_pct", 42, "Missed deadlines  /  percentage points")]:
        parts += [label(x if x < 500 else x-55, 103, title, 17, bold=True),
                  rect(x-1, 115, 1, 480, MUTED)]
        for seed in range(20):
            delta = (float(data["mixed", seed, "check"][metric])
                     - float(data["mixed", seed, "backoff"][metric]))
            y = 130+seed*24
            length = delta*scale
            color = ORANGE if delta > 0 else BLUE if delta < 0 else MUTED
            parts += [rect(x+min(0, length), y-9, abs(length), 12, color),
                      label(x+max(0, length)+8, y+3, f"{delta:+.2f}" if delta else "0", 15, color)]
    write("mixed.svg", 611, parts)


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8", newline="") as src:
        rows = list(csv.DictReader(src))
    data = {(r["scenario"], int(r["seed"]), r["policy"]): r for r in rows}
    keys = {(s, i, p) for s in SCENARIOS for i in range(20) for p in POLICIES}
    if set(data) != keys or len(rows) != len(keys):
        raise SystemExit("Expected one row per scenario, seed and policy")
    overview(data)
    differences(data)
