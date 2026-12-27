# When three rate cuts change little

A sender can observe the time a round trip takes without knowing where the delay occurred. This experiment asks whether the response to a rate cut provides enough extra information to decide when to stop backing off.

## The two policies

**Plain backoff** starts at 16 Mbps. Once per second it checks the replies that arrived during that second. A median more than 20 ms above baseline or a timeout triggers a 20% cut if the sender is busy. After two quiet seconds below 8 ms of excess delay, it adds 0.5 Mbps per second. The allowed range is 1–16 Mbps.

**Backoff with an effect check** uses the same rules until three cuts each fail to lower the next observed median by at least 5 ms. If delay remains high without timeouts, the sender starts adding 0.5 Mbps per second. A timeout or the end of the high-delay episode clears this state. The code calls these policies `backoff` and `check`.

The other eight policies provide context. `open` releases 100 ms of work in one burst. `paced` spreads the same load over ten ticks. Four constant caps pace at 6, 8, 10 and 12 Mbps. `threshold` switches between 6 and 16 Mbps. `aimd` cuts by 20% on high delay and otherwise adds 0.5 Mbps per second. These are simplified application policies. The model runs no TCP stack.

## What changed

Each cell shows plain backoff followed by backoff with the check. Values are means of 20 run-level measurements.

| Condition | Goodput (Mbps) | p95 excess RTT (ms) | Missed deadlines (%) | Lost markers (%) |
|---|---:|---:|---:|---:|
| Sender only | 10.48 → 10.48 | 190.85 → 190.85 | 12.41 → 12.41 | 0.37 → 0.37 |
| Shared link | 4.98 → 5.00 | 247.40 → 247.43 | 24.19 → 24.59 | 1.67 → 1.66 |
| Reverse delay | 4.70 → 15.18 | 67.16 → 71.82 | 66.67 → 66.67 | 0.00 → 0.00 |
| Mixed | 2.45 → 4.62 | 189.63 → 325.58 | 75.14 → 77.50 | 1.34 → 2.67 |

![Paired differences for each mixed schedule. All 20 have higher p95 excess RTT. Deadline misses increase in 15, decrease in two and tie in three.](docs/mixed.svg)

On the mixed schedules, adding the check raised p95 excess RTT by a mean **135.95 ms** (95% bootstrap interval 105.47 to 168.82 ms). The missed-deadline fraction increased **2.36 percentage points** (1.31 to 3.48). Differences use unrounded values, so subtracting the displayed means can give a slightly different result.

The reverse-only case has a built-in limit. For two thirds of the load period the model adds 65 ms to every reply, already longer than the 50 ms deadline. No sender policy can save those replies. Even constant 16 Mbps pacing achieved the same deadline result in that condition.

## Decision criteria

The effect check had to improve reverse-only goodput by at least 10% without increasing missed deadlines. It did. For the other three conditions it had to retain at least 95% of plain backoff goodput without increasing either p95 excess RTT or missed deadlines. The mixed result rules it out.

The broader objective was at least 30% less p95 excess delay than the bursty sender while retaining 90% of its goodput under sender-only and shared load. The checked policy fell short of that goodput target by 1.12 and 1.17 Mbps respectively. A fixed 8 Mbps cap had 7.47 ms p95 excess delay under sender-only load and 306.68 ms on the shared link. The cap was a comparison point, not a recommended setting.

High RTT can persist while the sender still contributes to a queue. In this model, a small response to a rate cut was insufficient evidence that restoring bandwidth was safe. Actual receiver delivery timestamps would provide a different signal to test. No live controller was deployed.

## Model and accounting

- **Schedule.** Every run has 30 s idle, 90 s load and 30 s recovery. The sender always has work available during load. Each policy starts fresh and receives the same schedule for a given scenario and seed (0–19).
- **Link.** One first-in, first-out queue holds 3 Mbit. Each 10 ms tick admits a batch before service. Competing traffic and sender traffic share admitted space proportionally. Idle service cannot accumulate. The simulator uses cumulative service to find departure times, including partial ticks.
- **Scenarios.** Forward capacity changes every five seconds, uniformly from 9 to 17 Mbps. Shared and mixed scenarios add competing traffic at 25–75% of each interval's capacity. The reverse-only scenario instead uses a constant 24 Mbps link. Reverse-only and mixed scenarios add 65 ms to replies for the middle 60 seconds of load.
- **Timing.** One negligible-size marker samples a random tick and position within each 100 ms window. Base RTT is uniform from 6 to 8 ms. A marker beyond the admitted part of a batch is lost. Feedback reaches the policy on the next tick at or after delivery, or as a timeout after 400 ms.
- **Metrics.** Goodput counts sender payload delivered before load ends. Each run's p95 excess RTT uses delivered markers minus the idle p10. This includes late replies, even those received after the feedback timeout. A missing marker or RTT above 50 ms counts as a missed deadline. Always read the tail percentile alongside loss.
- **Recovery.** All checked runs recorded 20 consecutive markers within 10 ms of baseline during the first five seconds of recovery. Competing traffic stopped at the same time as sender traffic, making this a weak recovery test.

## Reading the output

[simulate.py](simulate.py) emits per-policy means and `check_minus_reference` comparisons. A key such as `open_mbps_x0.9` means checked goodput minus 90% of open goodput. Each array gives the mean paired difference and the 2.5th and 97.5th percentiles of 2,000 bootstrap resamples of the 20 seed pairs. Positive changes favor goodput and hurt latency or deadline misses.

The intervals describe variation across synthetic schedules. They do not measure uncertainty across real networks. The model omits retransmission, radio contention, codec behavior and transport feedback beyond the markers. The [Windows experiments](docs/tools.md) are separate from these results.
