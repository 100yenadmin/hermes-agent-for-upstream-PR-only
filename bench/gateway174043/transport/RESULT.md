# Hermes outbound transport comparison

**Rust helped most when many sessions produced data together.** At 32 peers, the median paired throughput gain over optimized Python was 36.3% on session text bursts, 72.3% on chat SSE and 60.9% on synthetic audio. All three comparisons favored batched Rust in every block. Paced text gained 3.7% in throughput and used 32.1% less sender CPU. The measurement covers outbound streams on one hosted Linux machine.

The biggest first-content saving against optimized Python at 32 peers was 6.74 ms for burst text. With one connection, burst text saved 0.42 ms and paced text saved 0.07 ms. The throughput results justify investigating a narrow native writer under high concurrency. They do not explain seconds of silence while Hermes prepares a request or waits on a provider.

## Where the time went

First-content p95 in milliseconds from wave launch and from each worker's own start. Do not subtract these percentiles. Worker admission still matters, especially when 32 sessions compete to produce text. The separate [default-pool control](../transport-control/RESULT.md) illustrates the effect of queueing.

| 32 peers | Optimized Python | Batched Rust | Python after worker start | Rust after worker start |
|---|---:|---:|---:|---:|
| burst | 19.751 | 13.012 | 12.621 | 0.826 |
| paced | 2.529 | 1.656 | 1.578 | 0.107 |
| chat | 8.335 | 4.806 | 5.012 | 0.423 |
| voice | 3.669 | 1.992 | 2.334 | 0.808 |

At 32 peers the burst text writer averaged 16.65 frames per flush in the median batched Rust block, versus 1.35 for immediate Rust. Sender CPU fell from 0.729 to 0.489 ms per stream between those Rust variants. Optimized Python still used less CPU on burst text (0.458 ms). The median paired CPU penalty there was 5.01%, with three blocks above 5%. Median peak RSS increased about 2% at 32 connections. For paced text the immediate Rust variant already achieved similar speed with slightly lower CPU.

## Batched Rust relative to optimized Python

The first figure in each cell is the median paired improvement. Positive means lower latency, CPU or memory, or higher throughput. The count shows blocks that improved. Each block contains 64 streams per version and load, or 32 for paced text.

| Traffic | Peers | First p95 | Last p95 | Streams/s | CPU | RSS |
|---|---:|---:|---:|---:|---:|---:|
| burst | 1 | 74.0% (5/5) | -4.0% (1/5) | 0.0% (3/5) | 4.0% (3/5) | -0.6% (0/5) |
| burst | 32 | 33.7% (5/5) | 32.3% (5/5) | 36.3% (5/5) | -5.0% (2/5) | -2.5% (0/5) |
| burst | 8 | 29.7% (5/5) | 24.9% (5/5) | 27.9% (5/5) | 0.0% (2/5) | -0.9% (0/5) |
| chat | 1 | 55.2% (5/5) | 13.9% (5/5) | 12.7% (5/5) | 1.9% (3/5) | -2.3% (0/5) |
| chat | 32 | 45.1% (5/5) | 44.8% (5/5) | 72.3% (5/5) | 6.2% (4/5) | -2.1% (0/5) |
| chat | 8 | 38.2% (5/5) | 37.0% (5/5) | 53.2% (5/5) | 5.3% (4/5) | -2.3% (0/5) |
| paced | 1 | 8.4% (3/5) | 0.2% (5/5) | 0.5% (5/5) | 34.7% (5/5) | -2.5% (0/5) |
| paced | 32 | 36.8% (5/5) | 3.6% (5/5) | 3.7% (5/5) | 32.1% (5/5) | -2.3% (0/5) |
| paced | 8 | 31.8% (5/5) | 1.5% (5/5) | 1.1% (5/5) | 29.9% (5/5) | -2.5% (0/5) |
| voice | 1 | 21.0% (5/5) | 18.6% (5/5) | 30.6% (5/5) | 16.1% (5/5) | -2.2% (0/5) |
| voice | 32 | 40.5% (5/5) | 40.3% (5/5) | 60.9% (5/5) | 23.3% (5/5) | -2.2% (0/5) |
| voice | 8 | 39.7% (5/5) | 39.4% (5/5) | 55.7% (5/5) | 21.5% (5/5) | -2.2% (0/5) |

## Absolute measurements

| Traffic | Peers | Arm | n | First p50 / p95 ms | Last p95 ms | Streams/s | CPU ms/stream | Peak MiB | Frames/flush |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|
| burst | 1 | [base](summary.json) | 320 | 0.581 / 0.639 | 1.049 | 872.3 | 1.142 | 159.0 | 1.0 |
| burst | 1 | [python](summary.json) | 320 | 0.540 / 0.582 | 0.615 | 1399.7 | 0.504 | 159.0 | 32.0 |
| burst | 1 | [rust](summary.json) | 320 | 0.112 / 0.148 | 0.626 | 1397.7 | 0.964 | 160.0 | 1.0 |
| burst | 1 | [batch](summary.json) | 320 | 0.128 / 0.165 | 0.702 | 1400.3 | 0.485 | 160.0 | 16.0 |
| burst | 32 | [base](summary.json) | 320 | 19.018 / 22.626 | 32.135 | 961.7 | 1.102 | 164.3 | 1.0 |
| burst | 32 | [python](summary.json) | 320 | 15.876 / 19.751 | 19.781 | 1726.1 | 0.458 | 162.8 | 32.0 |
| burst | 32 | [rust](summary.json) | 320 | 8.356 / 16.062 | 16.350 | 1960.9 | 0.729 | 166.7 | 1.4 |
| burst | 32 | [batch](summary.json) | 320 | 6.527 / 13.012 | 13.401 | 2281.0 | 0.489 | 166.9 | 16.7 |
| burst | 8 | [base](summary.json) | 320 | 5.605 / 7.126 | 8.571 | 920.5 | 1.116 | 160.8 | 1.0 |
| burst | 8 | [python](summary.json) | 320 | 4.184 / 4.981 | 5.009 | 1636.6 | 0.502 | 160.3 | 32.0 |
| burst | 8 | [rust](summary.json) | 320 | 2.099 / 4.058 | 4.391 | 1771.5 | 0.819 | 161.8 | 1.1 |
| burst | 8 | [batch](summary.json) | 320 | 1.914 / 3.601 | 3.843 | 2092.8 | 0.505 | 161.8 | 17.1 |
| chat | 1 | [base](summary.json) | 320 | 0.353 / 0.404 | 0.749 | 1329.5 | 0.764 | 165.0 | 1.0 |
| chat | 1 | [python](summary.json) | 320 | 0.237 / 0.272 | 0.299 | 2623.8 | 0.263 | 163.7 | 17.5 |
| chat | 1 | [rust](summary.json) | 320 | 0.086 / 0.115 | 0.241 | 2985.0 | 0.401 | 167.3 | 1.4 |
| chat | 1 | [batch](summary.json) | 320 | 0.095 / 0.125 | 0.257 | 2954.6 | 0.261 | 167.4 | 15.4 |
| chat | 32 | [base](summary.json) | 320 | 13.837 / 18.598 | 19.204 | 1677.8 | 0.791 | 165.0 | 1.0 |
| chat | 32 | [python](summary.json) | 320 | 6.703 / 8.335 | 8.359 | 3723.4 | 0.206 | 164.0 | 17.5 |
| chat | 32 | [rust](summary.json) | 320 | 3.197 / 5.830 | 5.936 | 4936.4 | 0.346 | 167.3 | 1.1 |
| chat | 32 | [batch](summary.json) | 320 | 2.691 / 4.806 | 4.847 | 6306.0 | 0.199 | 167.6 | 11.0 |
| chat | 8 | [base](summary.json) | 320 | 3.795 / 5.019 | 5.353 | 1521.6 | 0.848 | 165.0 | 1.0 |
| chat | 8 | [python](summary.json) | 320 | 1.798 / 2.208 | 2.233 | 3429.3 | 0.231 | 163.8 | 17.5 |
| chat | 8 | [rust](summary.json) | 320 | 0.865 / 1.555 | 1.628 | 4499.5 | 0.366 | 167.3 | 1.2 |
| chat | 8 | [batch](summary.json) | 320 | 0.793 / 1.352 | 1.420 | 5230.6 | 0.220 | 167.4 | 11.1 |
| paced | 1 | [base](summary.json) | 160 | 0.355 / 0.640 | 37.634 | 26.8 | 2.786 | 164.3 | 1.0 |
| paced | 1 | [python](summary.json) | 160 | 0.287 / 0.691 | 36.911 | 27.2 | 1.906 | 162.9 | 1.0 |
| paced | 1 | [rust](summary.json) | 160 | 0.295 / 0.582 | 36.724 | 27.3 | 1.258 | 166.7 | 1.0 |
| paced | 1 | [batch](summary.json) | 160 | 0.284 / 0.624 | 36.801 | 27.3 | 1.245 | 166.9 | 1.0 |
| paced | 32 | [base](summary.json) | 160 | 6.900 / 7.897 | 54.330 | 590.9 | 2.210 | 165.0 | 1.0 |
| paced | 32 | [python](summary.json) | 160 | 2.209 / 2.529 | 39.762 | 805.5 | 0.806 | 163.7 | 1.0 |
| paced | 32 | [rust](summary.json) | 160 | 0.814 / 1.644 | 38.012 | 836.7 | 0.497 | 167.3 | 1.0 |
| paced | 32 | [batch](summary.json) | 160 | 1.023 / 1.656 | 38.115 | 835.4 | 0.538 | 167.4 | 1.0 |
| paced | 8 | [base](summary.json) | 160 | 1.657 / 1.932 | 40.216 | 199.5 | 2.579 | 164.3 | 1.0 |
| paced | 8 | [python](summary.json) | 160 | 0.730 / 0.866 | 37.463 | 213.8 | 0.980 | 162.9 | 1.0 |
| paced | 8 | [rust](summary.json) | 160 | 0.348 / 0.556 | 37.011 | 216.1 | 0.691 | 166.7 | 1.0 |
| paced | 8 | [batch](summary.json) | 160 | 0.366 / 0.576 | 36.999 | 216.0 | 0.687 | 166.9 | 1.0 |
| voice | 1 | [base](summary.json) | 320 | 0.185 / 0.237 | 0.444 | 2619.7 | 0.410 | 165.0 | 1.0 |
| voice | 1 | [python](summary.json) | 320 | 0.180 / 0.212 | 0.219 | 4482.1 | 0.176 | 164.0 | 10.0 |
| voice | 1 | [rust](summary.json) | 320 | 0.116 / 0.153 | 0.161 | 6029.7 | 0.151 | 167.5 | 5.6 |
| voice | 1 | [batch](summary.json) | 320 | 0.121 / 0.173 | 0.185 | 5582.3 | 0.152 | 167.7 | 7.3 |
| voice | 32 | [base](summary.json) | 320 | 5.116 / 6.894 | 7.082 | 4474.8 | 0.295 | 165.0 | 1.0 |
| voice | 32 | [python](summary.json) | 320 | 2.720 / 3.669 | 3.676 | 9742.2 | 0.108 | 164.3 | 10.0 |
| voice | 32 | [rust](summary.json) | 320 | 1.392 / 1.999 | 2.009 | 15601.8 | 0.092 | 167.7 | 7.6 |
| voice | 32 | [batch](summary.json) | 320 | 1.363 / 1.992 | 2.000 | 15675.2 | 0.086 | 167.9 | 7.1 |
| voice | 8 | [base](summary.json) | 320 | 1.505 / 2.178 | 2.419 | 3476.4 | 0.363 | 165.0 | 1.0 |
| voice | 8 | [python](summary.json) | 320 | 0.828 / 1.105 | 1.112 | 7433.6 | 0.143 | 164.0 | 10.0 |
| voice | 8 | [rust](summary.json) | 320 | 0.434 / 0.633 | 0.641 | 12042.0 | 0.110 | 167.5 | 6.3 |
| voice | 8 | [batch](summary.json) | 320 | 0.437 / 0.635 | 0.643 | 11881.0 | 0.116 | 167.7 | 6.3 |

## What ran

[Hosted run](https://github.com/100yenadmin/hermes-agent-for-upstream-PR-only/actions/runs/50790507394) · [Source](https://github.com/100yenadmin/hermes-agent-for-upstream-PR-only/tree/143eb7bfe95059c7d791aefd5af9024c6d183aea/bench/gateway174043/native) · [Rust queue and writer](https://github.com/100yenadmin/hermes-agent-for-upstream-PR-only/blob/143eb7bfe95059c7d791aefd5af9024c6d183aea/bench/gateway174043/native/src/lib.rs) · [Python transport](https://github.com/100yenadmin/hermes-agent-for-upstream-PR-only/blob/143eb7bfe95059c7d791aefd5af9024c6d183aea/bench/gateway174043/native/peers.py) · [Producer](https://github.com/100yenadmin/hermes-agent-for-upstream-PR-only/blob/143eb7bfe95059c7d791aefd5af9024c6d183aea/bench/gateway174043/native/compare.py) · [Client](https://github.com/100yenadmin/hermes-agent-for-upstream-PR-only/blob/143eb7bfe95059c7d791aefd5af9024c6d183aea/bench/gateway174043/native/client.py)

All versions send the same ordered messages to an independent Python process over connected loopback sockets. Each session has one peer. The producer pool allows 32 workers. Five blocks rotate the version order, with fresh processes per version and block. Each case and load gets two warm-up waves. A wave launches all its sessions together, with no barrier forcing producers to start at the same instant. The [first run](../transport-control/RESULT.md) showed why producer admission matters. The runs are separate experiments on different hosts.

- **base** uses [SessionEvents.publish](https://github.com/NousResearch/hermes-agent/blob/e2b8af9c4b7e994c28311c5417098ab91c233942/gateway/session_events.py#L162-L190), Hermes fanout, a drain thread and [WSTransport](https://github.com/NousResearch/hermes-agent/blob/e2b8af9c4b7e994c28311c5417098ab91c233942/tui_gateway/ws.py#L333-L369) for text. For SSE and audio it models a callback per frame using [ThreadSafeAsyncQueue](https://github.com/NousResearch/hermes-agent/blob/e2b8af9c4b7e994c28311c5417098ab91c233942/gateway/platforms/api_server.py#L198-L209) and an individual socket write. These two controls model the handoff only.
- **python** uses a bounded mailbox with one wake on the transition from idle to active. One asynchronous task drains each socket in groups of up to 32. It assembles separate, uncompressed WebSocket frames into one transport write or joins complete SSE events. No timer.
- **rust** is a PyO3 module with a bounded queue and one shared Tokio I/O thread. The Rust task handles the loopback connection, handshake, batching, WebSocket framing via tungstenite or HTTP body writes, and close. It immediately flushes whatever is queued, up to 32 frames.
- **batch** adds a Rust policy for bursts. The first content and any preceding metadata are eligible for immediate delivery. A tail frame arriving within 1 ms of its predecessor can start a fixed 1 ms timer. A full batch or explicit end-of-stream signal releases it earlier. Scheduling can overshoot that timer. The explicit signal comes from the test producer. A production integration would need to provide it at the same logical boundary.

Both optimized paths replace fanout for a single fixed subscriber after Python stamps the event and stores replay bytes. They cap queued data at 16,384 frames or 4 MiB plus one in-flight batch. Overflow terminates the test peer. Checks cover Unicode, replay sequence, ordered payloads, byte and count overflow, rejection after disconnect and cancellation, and a tail without an end signal. No partial-send retries. This is a loopback test implementation. It does not replace the live server or implement multiplexed subscriptions, reconnect gaps, in-flight generation revocation, client commands, or authenticated upgrades.

## Workloads and interpretation

- **burst** publishes 32 small text deltas per session through Hermes. **paced** publishes eight with a 5 ms sleep between them. The real replay encoder, session lock and payload format are shared across versions.
- **chat** uses [Hermes SSE framing](https://github.com/NousResearch/hermes-agent/blob/e2b8af9c4b7e994c28311c5417098ab91c233942/gateway/platforms/api_server.py#L212-L222), a role, 32 content events, stop and DONE on a fixed HTTP/1.1 event stream. First receipt means the first content event. The [chat writer](https://github.com/NousResearch/hermes-agent/blob/e2b8af9c4b7e994c28311c5417098ab91c233942/gateway/platforms/api_server_openai_routes.py#L1177-L1214) normally serializes on the loop. This fixture serializes on the producer for all arms and isolates outbound transport. It omits HTTP routing, media, reasoning, interruption, usage accounting and provider requests. The [Responses API](https://github.com/NousResearch/hermes-agent/blob/e2b8af9c4b7e994c28311c5417098ab91c233942/gateway/platforms/api_server_openai_routes.py#L558-L589) uses its own 50 ms timer. [Provider client reuse](https://github.com/NousResearch/hermes-agent/blob/e2b8af9c4b7e994c28311c5417098ab91c233942/agent/agent_runtime_helpers_dead_connections.py#L34-L50) also lies outside this test.
- **voice** follows [desktop speak-stream framing](https://github.com/NousResearch/hermes-agent/blob/e2b8af9c4b7e994c28311c5417098ab91c233942/hermes_cli/web_routers/audio.py#L737-L848). Start metadata, eight binary 960-byte chunks of synthetic mono PCM16 at 24 kHz, then end. First receipt means first PCM. Each chunk represents 20 ms of audio. The fixture sends them as a burst on a persistent test socket, with no synthesis, rate pacing or playback. The real route learns the rate from the provider, handles barge-in and closes after a turn. File uploads and live voice calls differ.

The first and last times start at wave launch and end at client receipt. They include worker admission, handoff and event-loop contention. Independent sample p50 and nearest-rank p95 are pooled across blocks. Rate is completed synthetic streams per second including client verification and acknowledgement. CPU measures process time on the sender including its worker threads. RSS is its cumulative high-water mark. Rate, CPU, RSS and frames per application flush are medians of five block values. Flushes need not equal network packets. A paired percentage compares matching blocks first, so it can differ from the percentage between table medians.

Use a 20% capacity or CPU improvement at 8 or 32 peers, or 10 ms and 10% lower first-content p95, as a screen for further integration. Look for agreement in at least four of five blocks without repeatable regressions above 5% in other primary metrics. Transport streams are only a proxy for completed turns. No production adoption decision follows from these rows alone.

## Reproduction

Use the [pinned disposable Linux job](https://github.com/100yenadmin/hermes-agent-for-upstream-PR-only/blob/143eb7bfe95059c7d791aefd5af9024c6d183aea/.github/workflows/gateway174043.yml) and run `bash bench/gateway174043/native/run.sh` from its checkout with a fresh results directory. The script builds the locked extension in release mode. Production dependencies and the default install are unchanged. Re-score here with `sha256sum -c SHA256SUMS` and `python3 score.py > summary.json`. [Raw data](transport.jsonl) · [Block statistics and paired changes](summary.json) · [Scorer](score.py). Sample fields are first content, last frame and producer entry in ms from wave launch.

Not proven: end-to-end user latency, production safety, remote network behavior, TLS, service capacity, model TTFT, real speech latency, screen paint or a cause for the reported multi-second gap.
