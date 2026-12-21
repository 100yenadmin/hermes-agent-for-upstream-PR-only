# Gateway frame encoding over simultaneous WebSockets

**Scope correction.** This Rust experiment changed the direct frame writer. Normal session events arrive pre-encoded. The gateway timings here cannot establish the effect of native encoding on those events. See the [corrected session comparison](../session/RESULT.md) for verified encoder use through replay, fanout and loopback sockets.

The Rust encoder helped in all five blocks. At 32 connections, throughput rose from 2,017 to 2,315 batches/s (+14.8%) and first-frame p95 fell from 15.71 to 13.65 ms (−2.07 ms, using unrounded values). CPU per batch fell about 13%. These gains fall short of the proposed 20% capacity or 10 ms plus 10% latency criteria.

## Method

The first [recording-socket experiment](../replay/RESULT.md) accepted each write immediately. That measures encoding and scheduling in isolation. This follow-up exercised the same [Hermes WebSocket writer](https://github.com/NousResearch/hermes-agent/blob/e2b8af9c4b7e994c28311c5417098ab91c233942/tui_gateway/ws.py#L329-L366) against connected clients over loopback TCP. Each session gets its own socket. Compression is off. A shared start time for each wave includes time waiting for the other sessions on the event loop.

Each batch contains 32 small ordered text-delta frames. Each block checks the decoded payloads of 256 batches at each concurrency. Each row represents five rotated blocks, 1,280 batches and 40,960 frames. Every batch passed. Throughput includes client-side parsing, equality checks and the sender. CPU covers both ends. RSS is the process high-water mark. No model or platform service is involved.

| Version | Connections | First frame p50 / p95 (ms) | Last frame p95 (ms) | Batches/s, median (range) | CPU ms/batch | Peak MiB | Receipt |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Main | 1 | 0.420 / 0.439 | 0.468 | 1951.0 (1922.9–1967.0) | 0.5125 | 143.6 | [1-base](summary.json) |
| Python wakeup | 1 | 0.420 / 0.437 | 0.466 | 1951.9 (1941.0–1959.8) | 0.5123 | 143.7 | [1-python](summary.json) |
| Wakeup + Rust | 1 | 0.357 / 0.374 | 0.403 | 2228.9 (2213.8–2242.0) | 0.4487 | 144.0 | [1-rust](summary.json) |
| Main | 8 | 3.556 / 3.858 | 3.884 | 2032.9 (2013.1–2036.4) | 0.4918 | 144.0 | [8-base](summary.json) |
| Python wakeup | 8 | 3.543 / 3.839 | 3.865 | 2036.8 (2026.5–2050.7) | 0.4910 | 144.1 | [8-python](summary.json) |
| Wakeup + Rust | 8 | 3.028 / 3.330 | 3.356 | 2340.9 (2335.5–2357.5) | 0.4272 | 144.4 | [8-rust](summary.json) |
| Main | 32 | 14.623 / 15.830 | 15.854 | 1994.7 (1985.4–2017.3) | 0.5013 | 145.4 | [32-base](summary.json) |
| Python wakeup | 32 | 14.520 / 15.714 | 15.740 | 2016.5 (1985.1–2022.2) | 0.4959 | 145.4 | [32-python](summary.json) |
| Wakeup + Rust | 32 | 12.450 / 13.645 | 13.672 | 2315.4 (2301.7–2320.7) | 0.4319 | 145.8 | [32-rust](summary.json) |

The Python wakeup does not touch the WebSocket implementation. At 32 connections its throughput changed by about 1% relative to main in this check. The apparent 13% drop in the earlier recording-socket control did not reproduce. These two runs use different sinks and separate hosted machines. Compare implementations within a run only.

## Reproduction

[Source](https://github.com/100yenadmin/hermes-agent-for-upstream-PR-only/tree/fb4af0a1fe1f6bc9517204e917747a7dce3cebec/bench/gateway174043) · [Hosted run](https://github.com/100yenadmin/hermes-agent-for-upstream-PR-only/actions/runs/50776144158) · [Raw synthetic timings](wire.jsonl) · [Block statistics](summary.json)

Run `bash bench/gateway174043/wire.sh` in the [pinned disposable Linux job](https://github.com/100yenadmin/hermes-agent-for-upstream-PR-only/blob/fb4af0a1fe1f6bc9517204e917747a7dce3cebec/.github/workflows/gateway174043.yml). Re-score from this directory with `python3 score.py > summary.json`. Percentages compare medians of block rates. First-frame p95 is the nearest-rank percentile across all batches in a row.

Not proven: Concurrent model throughput, internet latency, client paint, TTS speed or user-perceived response time. This test isolates a batch of small frames. It does not evaluate a Rust gateway replacement.
