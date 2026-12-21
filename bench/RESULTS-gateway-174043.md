# Gateway communication experiments for [#174043](https://github.com/NousResearch/hermes-agent/issues/174043)

## Native transport

[Full report and measurements](gateway174043/transport/RESULT.md) · [Worker queueing control](gateway174043/transport-control/RESULT.md) · [Prototype](gateway174043/native)

The native prototype handles cross-thread queues, batching and actual socket writes. At 32 peers the median paired change in streams/s for batched Rust versus optimized Python was +36.3% on text bursts, +3.7% on paced text, +72.3% on synthetic chat SSE and +60.9% on synthetic desktop PCM. Each arm ran 320 streams per workload at that load, except paced text with 160. First content improved by less than 10 ms in each case. The sender spent more CPU on burst text and less on paced text. Use `bash bench/gateway174043/native/run.sh` in the linked experiment. No production transport was enabled.

## Earlier encoding and messaging experiments

**Use the [session test](gateway174043/session/RESULT.md) to assess encoding alone.** Hermes encodes those events before they reach the writer. With Rust on the actual encoding path, throughput improved in three of five paired 32-session blocks and first-frame p95 did not beat main.

| Run | Measurement | Main or optimized Python | Candidate | Sample per version | Reproduce |
| --- | --- | ---: | ---: | ---: | --- |
| [Delivery](gateway174043/replay/RESULT.md) | 8 sessions, mixed first adapter call p95 | 69.57 ms | 47.96 ms | 200 turns | `bash bench/gateway174043/compare.sh` |
| [Delivery](gateway174043/replay/RESULT.md) | 32 sessions, mixed first adapter call p95 | 161.71 ms | 104.56 ms | 320 turns | `bash bench/gateway174043/compare.sh` |
| [Session to socket](gateway174043/session/RESULT.md) | 32 sessions, first-frame p95 | 53.87 ms main, 58.00 ms Python | 54.92 ms with Rust | 320 batches | `bash bench/gateway174043/session_path.sh` |
| [Direct writer only](gateway174043/wire/RESULT.md) | 32 WebSockets, 32-frame batches per second | 2,017 | 2,315 with Rust | 1,280 batches | `bash bench/gateway174043/wire.sh` |

The linked reports specify pinned, disposable Linux environments, input data, source, limitations and re-scoring commands. The direct writer improvement was below the proposed 20% capacity threshold. The [candidate for upstream](https://github.com/100yenadmin/hermes-agent-for-upstream-PR-only/commit/1e2065803553fe2a19db15327e0b9fd70a1a08e7) is the Python messaging wakeup only. No private inputs or live calls were used.
