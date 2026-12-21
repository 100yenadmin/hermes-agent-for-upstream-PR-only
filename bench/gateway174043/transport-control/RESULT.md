# Control run with the runner's default executor

This preliminary [hosted job](https://github.com/100yenadmin/hermes-agent-for-upstream-PR-only/actions/runs/50789848741) found a measurement problem. Thirty-two connected clients did not mean 32 producers could run at once. In the first paced wave the worker timestamps cluster in four groups of eight. Each occupied a worker for seven 5 ms gaps. The last group waited about 109 ms to start. See the [corrected comparison](../transport/RESULT.md) for a 32-worker pool and an additional Rust batching policy.

| 32 paced sessions | First content p95 from wave (ms) | First content p95 from worker (ms) | Receipt |
| --- | ---: | ---: | --- |
| base | 114.873 | 1.605 | [paced-32](summary.json) |
| python | 109.876 | 0.702 | [paced-32](summary.json) |
| rust | 109.633 | 0.343 | [paced-32](summary.json) |

Five rotating blocks, 32 paced sessions per block. The intervals use each sample's own timestamps. For a burst of 32 text frames at 32 connections, Rust flushed just 1.21 frames at a time on the median block, versus 32.00 for optimized Python. This was the reason to compare an explicit tail batching policy. All arms used a separate receiving process, the same payloads, and real loopback sockets.

[Run source](https://github.com/100yenadmin/hermes-agent-for-upstream-PR-only/tree/90960449068d2f57d881289f53e50de90aa2bdb7/bench/gateway174043/native) · [Raw synthetic rows](transport.jsonl) · [Block statistics](summary.json)

Run `bash bench/gateway174043/native/run.sh` in the matching hosted workflow. Re-score here with `sha256sum -c SHA256SUMS` and `python3 score.py > summary.json`. The two jobs ran on different machines. Compare arms within each job only.

Not proven: production concurrency, model response time, actual synthesis or playback.
