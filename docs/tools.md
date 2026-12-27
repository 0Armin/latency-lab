# Measurement tools

## Quick start

Use 64-bit Python 3.10+ on Windows. Tested on Python 3.13.15. Run from the repository root in PowerShell.

~~~powershell
python lab.py --list
python lab.py --seconds 30
python lab.py --seconds 60 --csv activity.csv
python -m unittest -v
~~~

Default mode reads one active physical interface at 1 Hz with Windows IP Helper. If needed append `--interface N` using an index from the list. Type 71 means Wi-Fi, 6 Ethernet, 24 loopback. A physical interface need not be the default route. Select one layer when using a VPN. Never add virtual and physical counts together.

The JSON summary reports mean and peak interval rates in decimal Mbps. CSV records monotonic elapsed seconds and receive/transmit rates. Counter deltas include other applications and protocol overhead. They do not measure unique delivered application bytes, available capacity, latency or loss. No probe, DNS lookup, payload capture or persistent configuration. Maximum 3600 intervals. Stop with Ctrl+C. Results are written only after completion, with exclusive file creation. Rates use actual elapsed intervals and time-weighted means. A counter rollback, interface failure, change in the reported interface or network identity, or scheduling slip over 500 ms invalidates the run.

## Latency sources

**Offline** — Analyze up to 3600 ordered observations from an existing application. Supply a local CSV with a column named `rtt_ms` and one row per scheduled observation. Include an index column when representing blank measurements. A passive activity-only export has no RTT column.

~~~powershell
python lab.py --trace timings.csv
~~~

**Active, optional** — This self-test uses loopback only. To probe a real peer use only a known authorized unicast host on your own network. No discovery, hostnames or public IPs. The allowlist accepts loopback and RFC 1918 addresses ending in 1 through 254. Check your subnet and route first. Windows chooses the route independently of the counter interface.

~~~powershell
python lab.py --ping 127.0.0.1 --seconds 30 --csv loopback.csv
python lab.py --trace loopback.csv
~~~

One scheduled IPv4 ICMP echo per second, 2 payload bytes, 400 ms timeout, 120 attempts maximum. RTT is Windows integer milliseconds. Zero can mean sub-millisecond. Timeout is missing, other API errors stop the run. Each row pairs the preceding traffic interval with an echo sent just after the counter read. Never interpret loopback as Wi-Fi performance or an echo timeout as proven application loss.

**Reading results** — Percentiles use nearest rank, median uses midpoint for even counts, variance is population variance. Jitter here means mean absolute change between adjacent valid RTTs without bridging gaps. With ≥10 valid samples, flag consecutive observations at least 20 ms above the session p10. Missing values break runs. This descriptive reference can hide persistent congestion. A run is a count of observations, not precise spike duration. Small samples give unstable tails and 1 Hz misses short bursts. Use longer independent sessions and faster application feedback for experiments.

## Comparing paths offline

Run `python lab.py --paired rounds.csv` on cooperative application timestamps. Use one CSV row per scheduled round, with two or three of the gateway, lan and remote column pairs. Example layout (excerpt only):

~~~csv
phase,gateway_sent_ms,gateway_reply_ms,lan_sent_ms,lan_reply_ms,remote_sent_ms,remote_reply_ms
idle,0,2,3,8,5,25
idle,1000,1002,1003,1008,1005,1025
load,10000,10002,10003,10008,10005,
recovery,20000,20002,20003,20008,20005,20025
~~~

Use the sender's single monotonic clock in milliseconds for both send and reply. Leave the reply blank on timeout. Record every scheduled round, including failures. Do not splice independently started captures or mix network identities. This importer does not send probes or synchronize clocks. It rejects reordered phases, non-increasing send times, skew above 50 ms, impossible RTTs and traces over 3600 rounds.

Idle and load are required, recovery is optional. The comparison needs ≥10 valid idle samples per path and ≥10 complete load rounds. It counts which paths rose at least 20 ms above their respective idle p10 in the same round. Incomplete rounds are counted separately. Per-path summaries use all available observations, including partial rounds. A remote-only rise is compatible with delay beyond the LAN peer, but cannot locate a queue. Missing replies may bias the counts. The threshold is exploratory.

## Loopback timing check

~~~powershell
python loopback.py tcp --seconds 3 --csv tcp.csv
python loopback.py udp --seconds 3 --csv udp.csv
python lab.py --trace udp.csv
~~~

This tool binds ephemeral ports only on 127.0.0.1. It checks application framing and pacing. The same process drives both ends, so RTT includes local scheduling and service order. It cannot establish Wi-Fi latency or capacity. The CSV records flow number, send and reply times, application RTT, lateness relative to burst release and directional payload byte counts. No payloads are exported.

~~~powershell
python loopback.py tcp --flows 4 --burst 4 --hz 20 --direction upload --size 512
python loopback.py udp --flows 2 --burst 2 --hz 10 --direction download --size 512
~~~

By default the tool runs one flow, one request at a time, at 10 Hz with 64 bytes each way. Choose 1–4 socket pairs. Each burst sends one request per selected flow before answering in order. Flows rotate between bursts. Burst size must divide the aggregate Hz and cannot exceed the number of flows. Upload and download modes use a four-byte sequence number on the smaller side. The default both mode uses the requested size in both directions. For 20 Hz with bursts of four, release a group every 200 ms. Aggregate offered payload rate is Hz × (request bytes + reply bytes) × 8 bits/s. It excludes transport headers.

Limits are 1–30 seconds, 1–20 exchanges per second across all flows and 4–1200 bytes per direction. The total stays below or equal to 600 exchanges and 1,440,000 payload bytes. At most four requests are outstanding. Stalls delay the next group without catch-up. A timeout (500 ms per socket operation) or malformed message aborts the run. Ctrl+C stops it. No external peer option exists.

## Optional Windows job probe

`python job_probe.py` starts a disposable process, places only itself in a new unnamed job and checks two outbound bandwidth settings and their removal. It sends no test traffic. It accepts no PID, executable or target address. An existing job hierarchy may prevent assignment. Do not retry with elevation.

`python job_probe.py --loopback` compares three four-second UDP windows on 127.0.0.1 only, with an untouched job, a requested 4,096 bytes/s limit and the rule cleared. Both endpoints run inside the child. At most 240 exchanges occur. The setting is scoped to the disposable job. An accepted setting does not establish traffic enforcement. See [the local results](background.md#windows-outbound-feasibility).

## Measuring sampler overhead

Run `python bench.py --seconds 30` for six fresh processes in off/on, on/off, off/on order. Both modes initialize and warm the same interface. Off waits on one-second deadlines. On runs the passive capture loop including timing each counter read. Process CPU excludes startup and reporting. Peak working set covers the process through the end of sampling. Use `--interface N` on multi-adapter systems.

| 30-second block | Timer CPU % of one core | Capture CPU % of one core | Timer / capture peak MiB | Median / max read ms | Worst sample lateness ms |
|---|---:|---:|---:|---:|---:|
| Pair 1 | 0 | 0 | 17.84 / 18.06 | 0.472 / 9.51 | 45.56 |
| Pair 2 | 0 | 0 | 18.11 / 18.35 | 0.450 / 14.11 | 39.14 |
| Pair 3 | 0 | 0.052 | 17.84 / 17.80 | 0.484 / 10.36 | 56.72 |

A short local pilot only. Process CPU resolution is coarse and unrelated desktop activity was uncontrolled. Lateness includes wake-up delay and the read. The separate maxima cannot be subtracted to estimate scheduler cost. No hard real-time guarantees or application impact conclusions. The longer experiment below remains open.

### Observer interference

Use PowerShell 7 from the project directory. Choose a new output name per session. The default experiment takes just over three minutes. The longer version uses `--seconds 600` and takes just over an hour.

~~~powershell
python bench.py --deadlines --seconds 30 | Tee-Object -FilePath pilot.jsonl
python observer.py pilot.jsonl
~~~

Each block runs a separate, deterministic worker on a shared monotonic time base. It sums a fixed 1,920-byte frame every 10 ms without accessing audio devices, sockets or user data. Frames unfinished at the next release count as misses, including slots already expired when the worker wakes. The completed-frame p99 excludes skipped frames. Inspect the miss count and longest streak alongside it. The sampler process alone supplies CPU and memory figures. Off still wakes at 1 Hz to control for the timer. No polling data or identifiers are logged.

The comparison uses three adjacent pairs, off/on, on/off and off/on. Positive differences mean more missed deadlines with sampling, in percentage points. Keep all six records together in acquisition order. The analyzer rejects a sampler start lag of one frame or more, block length error of at least 500 ms, inconsistent durations and incomplete pairs. Preserve failed trials and investigate why they failed before repeating them.

For the engineering check, require every enabled block below 0.5% of one core and 50 MiB, and every pair below one added percentage point. Only a six-block run of 600 seconds each is eligible for the long check. A shorter run is always reported as a pilot. These are engineering thresholds. Pairs from a single desktop session cannot establish a causal effect or predict actual playback quality.

The optional overlap counts compare each scheduled 10 ms frame window with the actual start and end of counter reads, using one monotonic clock across processes. A window is counted once even if multiple reads intersect it. `observer.py` sums those counts and total misses for enabled blocks only. These describe timing coincidence. A common scheduling stall can lengthen both a read and a frame, and delayed effects can occur outside a read.

### Deadline results

Each block scheduled 3,000 frames. Timing-only and sampling blocks ran in the same desktop session under uncontrolled background activity.

| Pair | Off misses | On misses | On minus off, percentage points |
|---|---:|---:|---:|
| 1 | 207 | 296 | +2.97 |
| 2 | 309 | 300 | −0.30 |
| 3 | 339 | 311 | −0.93 |

The mean difference was +0.58 percentage points. Pair 1 exceeded the per-pair limit. Timer-only misses varied from 6.9% to 11.3%, so attributing the difference to the sampler would be premature. Enabled peak working set was 18.53 MiB. Process CPU read zero at the available resolution in all blocks. The long validation remains open.
