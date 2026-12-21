# How much does Rust encoding help normal Hermes WebSocket events?

**No repeatable capacity win at 32 sessions.** In this synthetic burst test, changing the encoder improved throughput in three of five paired blocks. First-frame p95 fell from 58.00 to 54.92 ms against the Python control, but untouched main measured 53.87 ms. The result falls short of a 10 ms and 10% latency improvement and provides no basis for shipping a Rust dependency.

## What changed in this comparison

The [earlier writer comparison](../wire/RESULT.md) handed dictionaries directly to the WebSocket writer. Normally [SessionEvents.publish](https://github.com/NousResearch/hermes-agent/blob/e2b8af9c4b7e994c28311c5417098ab91c233942/gateway/session_events.py#L162-L190) calls [the replay encoder](https://github.com/NousResearch/hermes-agent/blob/e2b8af9c4b7e994c28311c5417098ab91c233942/tui_gateway/event_replay.py#L69-L91) first. [Fanout](https://github.com/NousResearch/hermes-agent/blob/e2b8af9c4b7e994c28311c5417098ab91c233942/tui_gateway/transport.py#L305-L317) accepts that encoded string and bypasses the encoder tested earlier. The writer-only gain cannot be applied to regular session traffic.

Here [the benchmark patch](https://github.com/100yenadmin/hermes-agent-for-upstream-PR-only/blob/19f5a1ab63d0acfd649baf562a4089e6c73d5129/bench/gateway174043/stamp.patch) uses orjson 3.11.5 for message.delta parameters during replay capture, with UTF-8 conversion for the wire. All three versions use the same Python session management, bounded fanout queues, drain threads, WebSocket implementation and loopback TCP. The Python wakeup in [#174052](https://github.com/NousResearch/hermes-agent/pull/174052) affects a separate messaging consumer. Differences between the two Python controls illustrate run variability.

In a separate [gateway probe](probe.jsonl), an actual gateway process received two prompts per version against FakeLLM. The native encoder ran on all 12 text deltas in the Rust arm, six on each turn. The controls reported zero calls. All versions delivered the expected text. The timed benchmark also checks encoder selection and replay bytes outside the timed interval.

## Client receipt and capacity

| Version | Sessions | First p50 / p95 (ms) | Last p95 (ms) | Batches/s, median (range) | CPU ms/batch | Peak MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Main | 1 | 1.52 / 2.02 | 2.10 | 580.5 (466.5–625.1) | 1.78 | 137.7 |
| Python wakeup | 1 | 1.65 / 2.51 | 2.60 | 515.4 (357.9–650.6) | 2.03 | 137.6 |
| Wakeup + Rust encoder | 1 | 1.33 / 1.88 | 1.96 | 667.6 (501.2–690.2) | 1.57 | 137.6 |
| Main | 8 | 11.08 / 15.91 | 17.32 | 585.3 (476.0–710.1) | 1.84 | 139.2 |
| Python wakeup | 8 | 11.82 / 19.62 | 21.95 | 569.9 (349.6–592.8) | 1.88 | 139.0 |
| Wakeup + Rust encoder | 8 | 11.23 / 16.38 | 19.85 | 546.1 (444.9–629.3) | 1.82 | 140.7 |
| Main | 32 | 42.56 / 53.87 | 59.40 | 628.6 (519.3–731.9) | 1.69 | 141.9 |
| Python wakeup | 32 | 41.18 / 58.00 | 60.68 | 626.8 (478.9–640.7) | 1.71 | 141.9 |
| Wakeup + Rust encoder | 32 | 40.28 / 54.92 | 69.60 | 537.7 (455.7–669.9) | 1.92 | 144.5 |

Five rotated blocks per version on the same hosted runner. Each block runs two warm-up waves, then 64 measured batches per load. Each batch contains 32 ordered Unicode deltas for one session, giving 320 batches per row. Times start at the common wave launch. Percentiles use all observations in a row with nearest rank for p95. Rates, CPU and peak RSS are medians of block values. The client checks every session ID, sequence and payload. Throughput and CPU include both ends and validation.

The median of the five paired rate changes was +2.01% at eight sessions (four wins) and +4.49% at 32 (three wins, −28.02% to +12.28%). The paired median against main at 32 was +0.32%. These differ from ratios between independent medians in the table because the block rankings change. The 32-session last-frame p95 was also higher with Rust in the pooled data. No consistent 20% gain emerged. Batch rates measure transport work only. A capacity claim about completed agent turns would require separate evidence.

## Where the first frame waited

| Version | Sessions | Start to worker | Worker to first write | Start to first write | First send call | Send return to receipt |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Main | 1 | 0.06 | 0.67 | 0.74 | 0.039 | 0.67 |
| Python wakeup | 1 | 0.07 | 0.67 | 0.75 | 0.046 | 0.67 |
| Wakeup + Rust encoder | 1 | 0.06 | 0.57 | 0.63 | 0.039 | 0.66 |
| Main | 8 | 1.29 | 6.16 | 8.03 | 0.016 | 3.29 |
| Python wakeup | 8 | 1.24 | 6.79 | 8.46 | 0.022 | 3.60 |
| Wakeup + Rust encoder | 8 | 1.23 | 5.92 | 7.76 | 0.021 | 3.59 |
| Main | 32 | 7.40 | 21.49 | 30.83 | 0.018 | 11.95 |
| Python wakeup | 32 | 8.25 | 20.50 | 29.81 | 0.018 | 12.24 |
| Wakeup + Rust encoder | 32 | 7.61 | 20.03 | 28.39 | 0.020 | 13.15 |

Independent medians in ms. Start to first write includes the first two intervals. Do not sum medians. At 32 sessions the Python control took 29.81 ms to reach the first write. The first call to send took 0.018 ms. The larger interval includes scheduling, publication, queueing and dispatch to the event loop. Those intervals warrant investigating cross-thread handoffs. Their duration does not predict the savings. Both ends share an event loop, so client receipt includes contention from other writes, parsing and scheduling. A send return measures local acceptance. Network transit is outside that interval.

## Reproduce

[Hosted run](https://github.com/100yenadmin/hermes-agent-for-upstream-PR-only/actions/runs/50779332740) · [Workflow](https://github.com/100yenadmin/hermes-agent-for-upstream-PR-only/blob/19f5a1ab63d0acfd649baf562a4089e6c73d5129/.github/workflows/gateway174043.yml) · [Benchmark source](https://github.com/100yenadmin/hermes-agent-for-upstream-PR-only/tree/19f5a1ab63d0acfd649baf562a4089e6c73d5129/bench/gateway174043) · [Observations](wire.jsonl) · [Distributions and paired changes](summary.json)

Run `bash bench/gateway174043/session_path.sh` in the pinned disposable Linux job after setup with an empty results directory. To re-score in this report directory run `sha256sum -c SHA256SUMS` and `python3 score.py > summary.json`. The six sample fields in milliseconds from wave start are first receipt, final receipt, worker entry, first publish return, first send entry and first send return.

This measures connected loopback sockets with compression off, one client per session, an adapter around websockets.send and bursty producers. It excludes connection setup, TLS, remote networks, platform delivery, real provider work, audio output and UI rendering. No Rust socket stack was tested. The encoder patch is experimental and has no production compatibility claim.
