# Latency Lab

**Experimental · Development paused**

If a sender cuts its rate three times and round-trip time stays high, should it start sending faster again?

That would make sense if the delay came from the return path. It would also be an easy way to refill a queue that was just starting to drain. This repository tests that decision in a small, reproducible simulation.

![Plain backoff and backoff with an effect check across four simulated conditions. In the mixed case the check raises goodput from 2.45 to 4.62 Mbps and p95 excess RTT from 190 to 326 ms.](docs/comparison.svg)

The extra check helped when the forward link had spare capacity. With extra delay confined to the return path, it recovered **15.18 Mbps** of a possible 16 Mbps, compared with 4.70 Mbps for plain backoff. Pacing at 16 Mbps without adapting did just as well on deadlines.

When competing traffic also occupied the forward link, the check increased p95 excess RTT in **all 20 paired runs**. It missed more 50 ms deadlines in 15 of them. I stopped here because the extra throughput came at the expense of the traffic the controller was meant to protect.

[Experiment and limitations](SIMULATION.md) · [Per-run data](results/simulation.csv) · [Related work](docs/background.md)

## Reproduce the results

Use Python 3.10 or later. The simulation runs offline and uses only the standard library. Run these commands from the repository root with a fresh CSV filename.

~~~sh
python -m unittest
python simulate.py --csv run.csv
python figures.py run.csv
~~~

The simulator prints a JSON summary and writes 800 rows across four scenarios, ten policies and twenty seeds. The last command regenerates both SVG figures in `docs/`. To redraw the figures without rerunning the simulation, use `python figures.py results/simulation.csv`.

## Windows measurements

The separate [measurement tools](docs/tools.md) can read interface counters, analyze existing timing traces and run bounded loopback tests. To sample traffic for 30 seconds without sending probes, run the following in PowerShell.

~~~powershell
python lab.py --seconds 30
~~~

Interface counters measure activity. RTT requires a timing trace or an explicit probe. The simulated controller never changes application bandwidth on your machine.

[MIT license](LICENSE)
