# Hermes gateway delivery measurements

**Scope correction.** This Rust experiment changed the direct frame writer. Normal session events arrive pre-encoded. The gateway timings here cannot establish the effect of native encoding on those events. See the [corrected session comparison](../session/RESULT.md) for verified encoder use through replay, fanout and loopback sockets.

**The largest repeatable latency saving was in the messaging queue.** For short completed replies with one active session, waking the consumer when work finishes cut the 95th percentile from 51.90 ms to 3.89 ms. The full mixed workload also includes replies where an ordinary preview arrives first. In that case the existing preview timer still applies.

The Rust encoder changed the cost of a small WebSocket delta from 1.98 to 0.34 µs. A 32-frame batch saves about 0.05 ms of encoding at those rates. The recording socket accepts writes without suspending, so its throughput measures processing cost only. In particular, its 32-session rate changed even between implementations with identical WebSocket code. The [direct writer check](../wire/RESULT.md) measures loopback capacity for unencoded inputs.

| Endpoint | Baseline | Candidate | Sample per version | Receipt |
| --- | ---: | ---: | ---: | --- |
| First adapter call, one session, short replies, p95 | 51.90 ms | 3.89 ms | 50 | [Python vs main](summary.json) |
| First adapter call, eight sessions, mixed p95 | 69.57 ms | 47.96 ms | 200 | [Python vs main](summary.json) |
| First adapter call, 32 sessions, mixed p95 | 161.71 ms | 104.56 ms | 320 | [Python vs main](summary.json) |
| Encoder only, median block mean | 1.98 µs | 0.34 µs | 5 × 16,000 frames | [Rust vs Python](summary.json) |

## What the real gateway did

On [upstream main](https://github.com/NousResearch/hermes-agent/tree/e2b8af9c4b7e994c28311c5417098ab91c233942), median time before HTTP send was 484.5 ms on the first turn and 45.5 ms on the follow-up. At the WebSocket client, the corresponding first-text medians were 502.52 ms and 56.54 ms. The direct fake-provider controls were 8.45 ms and 6.86 ms. The timings are distributions with different start points. Do not subtract medians to estimate per-turn CPU.

| Main, cumulative ms since gateway receipt | Worker starts | Agent ready | Prompt built | HTTP send | First provider output |
| --- | ---: | ---: | ---: | ---: | ---: |
| First turn, median | 69 | 174 | 446 | 484.5 | 494 |
| Follow-up, median | 19 | 30 | 39 | 45.5 | 53 |

The two patched variants show overlapping first-text ranges. This experiment provides no reliable evidence for a substantial change in model first-token latency. The messaging consumer and the WebSocket client have distinct delivery paths.

## Reproduction and limits

[Comparison source](https://github.com/100yenadmin/hermes-agent-for-upstream-PR-only/tree/746b8c12299844383b72fd23c318da5977c82302/bench/gateway174043) · [Hosted run](https://github.com/100yenadmin/hermes-agent-for-upstream-PR-only/actions/runs/50774198333) · [Python patch](https://github.com/100yenadmin/hermes-agent-for-upstream-PR-only/commit/1e2065803553fe2a19db15327e0b9fd70a1a08e7) · [Frozen-clock regression run](https://github.com/100yenadmin/hermes-agent-for-upstream-PR-only/actions/runs/50773897376)

Run `bash bench/gateway174043/compare.sh` in the [pinned disposable Linux job](https://github.com/100yenadmin/hermes-agent-for-upstream-PR-only/blob/746b8c12299844383b72fd23c318da5977c82302/.github/workflows/gateway174043.yml). The job rotates three variants on one machine. Main uses the untouched product files. Python wakes the consumer on finish and synchronous flush. Rust adds orjson 3.11.5 for message.delta serialization, including conversion back to a string. Every completed replay checked delivery. No replay assertion failed. Time percentiles use nearest rank for p95 and the median for p50.

Re-score the [synthetic observations](replay.jsonl) and [gateway timings](probe.jsonl) with `python3 score.py > summary.json` in this directory. The raw rows contain no prompts or account data.

Not proven: Actual platform or model latency, client paint, audible playback, Telegram voice upload time, or a cause for any individual slow production turn. The speech test uses fake PCM and does not synthesize human speech. The hidden-reasoning case exercises filtering, not external tool execution. There is no live deployment.

## Messaging delivery

Times in ms from the first input chunk to the first adapter call, and from completion signal to consumer exit. Short replies are one quarter of this workload. A recording adapter excludes the time a platform spends on the network. Every block contains the same four variants.

| Version | Sessions | Turns | First p50 / p95 | End p50 / p95 | Short p50 / p95 | Long p50 / p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Main | 1 | 200 | 31.82 / 51.78 | 31.14 / 51.75 | 32.79 / 51.90 | 32.96 / 53.85 |
| Python wakeup | 1 | 200 | 3.83 / 44.98 | 4.36 / 4.57 | 3.71 / 3.89 | 33.09 / 54.32 |
| Wakeup + Rust | 1 | 200 | 3.85 / 45.09 | 4.38 / 4.61 | 3.77 / 3.96 | 33.02 / 53.86 |
| Main | 8 | 200 | 46.29 / 69.57 | 55.88 / 81.89 | 47.93 / 68.74 | 50.05 / 73.27 |
| Python wakeup | 8 | 200 | 3.74 / 47.96 | 4.15 / 4.57 | 3.47 / 3.85 | 35.31 / 54.27 |
| Wakeup + Rust | 8 | 200 | 3.71 / 48.35 | 4.17 / 4.59 | 3.46 / 3.94 | 35.13 / 54.20 |
| Main | 32 | 320 | 97.24 / 161.71 | 153.63 / 182.90 | 97.02 / 159.39 | 99.04 / 161.71 |
| Python wakeup | 32 | 320 | 21.29 / 104.56 | 18.62 / 88.51 | 16.52 / 55.37 | 74.95 / 125.18 |
| Wakeup + Rust | 32 | 320 | 24.47 / 97.58 | 18.69 / 89.62 | 16.33 / 55.59 | 70.74 / 123.00 |

A short reply arrives in one chunk. The burst splits it into three-character fragments. The third case prepends a hidden reasoning block. The long control delays completion 65 ms after the text so a preview can go out first. The delay before each burst sweeps 1–45 ms of the 50 ms poll. This is a controlled load, not a population estimate.

Throughput and first-call p95 improved in all five blocks at each load. At 32 sessions the tradeoff was a rise in CPU per turn from 5.29 to 5.50 ms (about 4%). The median peak memory difference was under 1 MiB. On a single long reply the preview p95 stayed near 54 ms. The wakeup targets completed output and explicit flushes.

## WebSocket and voice controls

Each WebSocket turn sends 32 JSON-RPC delta frames to the real batch writer and a recording socket. Each voice turn feeds one clause to the streaming speech consumer and verifies two synthetic chunks at the audio adapter. Times in ms.

| WebSocket | Sessions | Turns | First write p50 / p95 | Completion p50 / p95 |
| --- | ---: | ---: | ---: | ---: |
| Main | 1 | 200 | 0.07 / 0.08 | 0.14 / 0.15 |
| Python wakeup | 1 | 200 | 0.07 / 0.08 | 0.14 / 0.15 |
| Wakeup + Rust | 1 | 200 | 0.02 / 0.02 | 0.08 / 0.09 |
| Main | 8 | 200 | 0.07 / 0.08 | 0.14 / 0.16 |
| Python wakeup | 8 | 200 | 0.07 / 0.08 | 0.14 / 0.15 |
| Wakeup + Rust | 8 | 200 | 0.02 / 0.02 | 0.08 / 0.09 |
| Main | 32 | 320 | 0.07 / 0.08 | 0.14 / 0.15 |
| Python wakeup | 32 | 320 | 0.07 / 0.08 | 0.14 / 0.15 |
| Wakeup + Rust | 32 | 320 | 0.02 / 0.02 | 0.08 / 0.09 |

| Streaming audio | Sessions | Turns | First write p50 / p95 | Completion p50 / p95 |
| --- | ---: | ---: | ---: | ---: |
| Main | 1 | 200 | 0.20 / 0.25 | 0.38 / 0.48 |
| Python wakeup | 1 | 200 | 0.19 / 0.22 | 0.37 / 0.41 |
| Wakeup + Rust | 1 | 200 | 0.20 / 0.23 | 0.37 / 0.41 |
| Main | 8 | 200 | 1.31 / 2.03 | 2.47 / 3.13 |
| Python wakeup | 8 | 200 | 1.29 / 1.77 | 2.50 / 2.80 |
| Wakeup + Rust | 8 | 200 | 1.36 / 1.75 | 2.45 / 2.80 |
| Main | 32 | 320 | 5.69 / 6.63 | 7.62 / 9.24 |
| Python wakeup | 32 | 320 | 3.76 / 4.49 | 6.32 / 6.74 |
| Wakeup + Rust | 32 | 320 | 3.77 / 4.67 | 6.42 / 6.96 |

The Rust change applies only to WebSocket frame encoding. Messaging and streaming audio use independent paths. Differences between the two patched arms on those controls reflect run variation.

### Encoding only

| Version | µs per frame, median (range) |
| --- | ---: |
| Main | 1.98 (1.98–2.00) |
| Python wakeup | 1.98 (1.97–1.99) |
| Wakeup + Rust | 0.34 (0.33–0.34) |

## Capacity and resource use

Cells show the median and range across five blocks. Rates include the fixed workload and correctness checks. Memory is process high-water RSS through that step, including imports and earlier paths. These rates are specific to the replay and its synthetic sinks.

| message | Sessions | Turns/s | CPU ms per turn | Peak MiB |
| --- | ---: | ---: | ---: | ---: |
| Main | 1 | 14.46 (13.54–14.52) | 6.00 (5.93–6.19) | 144.1 |
| Python wakeup | 1 | 22.58 (22.38–22.78) | 5.93 (5.91–5.94) | 144.1 |
| Wakeup + Rust | 1 | 22.57 (22.36–22.77) | 5.94 (5.87–6.00) | 144.3 |
| Main | 8 | 57.12 (53.76–60.26) | 5.52 (5.48–5.58) | 144.1 |
| Python wakeup | 8 | 75.78 (73.04–78.03) | 5.68 (5.65–5.73) | 144.1 |
| Wakeup + Rust | 8 | 75.40 (72.72–78.31) | 5.68 (5.64–5.75) | 144.3 |
| Main | 32 | 132.51 (130.97–136.54) | 5.29 (5.26–5.32) | 144.3 |
| Python wakeup | 32 | 158.75 (143.53–164.72) | 5.50 (5.45–5.55) | 144.4 |
| Wakeup + Rust | 32 | 146.90 (141.00–167.34) | 5.48 (5.44–5.54) | 144.7 |

| ws | Sessions | Turns/s | CPU ms per turn | Peak MiB |
| --- | ---: | ---: | ---: | ---: |
| Main | 1 | 4303.37 (4282.01–4337.05) | 0.23 (0.23–0.23) | 144.3 |
| Python wakeup | 1 | 4308.65 (4292.47–4320.67) | 0.23 (0.23–0.23) | 144.4 |
| Wakeup + Rust | 1 | 5753.92 (5696.43–5774.77) | 0.17 (0.17–0.18) | 144.7 |
| Main | 8 | 4625.09 (4232.34–4654.12) | 0.22 (0.21–0.24) | 144.3 |
| Python wakeup | 8 | 4603.41 (4368.03–4623.15) | 0.22 (0.22–0.23) | 144.4 |
| Wakeup + Rust | 8 | 6277.80 (5974.24–6292.47) | 0.16 (0.16–0.17) | 144.7 |
| Main | 32 | 4590.95 (4573.09–4623.75) | 0.22 (0.22–0.22) | 144.3 |
| Python wakeup | 32 | 3991.38 (3986.79–4010.06) | 0.25 (0.25–0.25) | 144.5 |
| Wakeup + Rust | 32 | 5196.95 (5094.87–5237.56) | 0.19 (0.19–0.20) | 144.7 |

| voice | Sessions | Turns/s | CPU ms per turn | Peak MiB |
| --- | ---: | ---: | ---: | ---: |
| Main | 1 | 2377.66 (2119.15–2434.00) | 0.42 (0.41–0.42) | 144.4 |
| Python wakeup | 1 | 2499.90 (2442.15–2584.21) | 0.39 (0.38–0.40) | 144.7 |
| Wakeup + Rust | 1 | 2512.59 (2426.04–2621.46) | 0.39 (0.37–0.41) | 144.9 |
| Main | 8 | 2864.38 (2781.30–2913.97) | 0.43 (0.43–0.45) | 144.5 |
| Python wakeup | 8 | 2889.27 (2813.59–2924.75) | 0.42 (0.42–0.44) | 144.7 |
| Wakeup + Rust | 8 | 2863.20 (2765.88–3056.24) | 0.42 (0.40–0.45) | 144.9 |
| Main | 32 | 3904.23 (3790.23–3963.22) | 0.30 (0.29–0.30) | 144.5 |
| Python wakeup | 32 | 4521.86 (4445.69–4722.17) | 0.26 (0.25–0.26) | 144.7 |
| Wakeup + Rust | 32 | 4405.00 (4346.71–4629.43) | 0.27 (0.26–0.27) | 144.9 |

## Real gateway with a loopback model

Each version starts ten fresh gateway processes. Each process receives a first prompt and one follow-up in the same session. Replay each matching request body against the same fake HTTP provider. Measure to the first readable text at the WebSocket client. The clock starts on prompt submission, after gateway start and session creation. Cells show median ms (range).

| First turn | Direct first text | Provider received request | First WS text | Turn complete |
| --- | ---: | ---: | ---: | ---: |
| Main | 8.45 (7.56–9.28) | 494.22 (411.71–1322.74) | 502.52 (419.61–1331.01) | 600.42 (492.35–1432.49) |
| Python wakeup | 8.68 (7.89–11.53) | 596.95 (438.53–719.73) | 605.78 (446.11–728.51) | 709.75 (518.48–813.50) |
| Wakeup + Rust | 8.31 (7.75–14.80) | 534.42 (410.32–693.87) | 542.56 (419.53–702.98) | 649.07 (496.00–795.82) |

| Follow-up | Direct first text | Provider received request | First WS text | Turn complete |
| --- | ---: | ---: | ---: | ---: |
| Main | 6.86 (5.85–7.85) | 49.17 (39.79–79.87) | 56.54 (46.60–88.02) | 138.90 (135.21–160.22) |
| Python wakeup | 6.86 (6.14–7.41) | 52.47 (37.41–73.22) | 60.24 (44.31–80.75) | 117.83 (100.13–138.01) |
| Wakeup + Rust | 6.83 (6.46–14.06) | 47.93 (41.94–79.51) | 55.57 (48.03–88.79) | 113.04 (102.57–223.25) |
