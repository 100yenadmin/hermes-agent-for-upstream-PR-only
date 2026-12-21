"""Re-score the immutable synthetic transport observations with standard Python."""
from pathlib import Path
import json
from statistics import median
from math import ceil

rows = [json.loads(line) for line in Path("transport.jsonl").read_text().splitlines()]
assert len(rows) == 240
summary = {}


def dist(values):
    return dict(p50=median(values), p95=sorted(values)[ceil(.95 * len(values)) - 1],
                low=min(values), high=max(values))


for case, frame_count in dict(burst=32, paced=8, chat=35, voice=10).items():
    for load in [1, 8, 32]:
        group = summary[f"{case}-{load}"] = {}
        for arm in ["base", "python", "rust", "batch"]:
            blocks = sorted((r for r in rows if (r["case"], r["arm"], r["load"]) ==
                             (case, arm, load)), key=lambda r: r["block"])
            assert [r["block"] for r in blocks] == list(range(5))
            all_samples, paired = [], []
            for block in blocks:
                samples = block["samples"]
                assert len(samples) == (32 if case == "paced" else 64)
                assert all(0 <= worker <= first <= last for first, last, worker in samples)
                assert block["frames"] == len(samples) * frame_count
                assert 0 < block["flushes"] <= block["frames"]
                all_samples.extend(samples)
                paired.append(dict(first=dist([s[0] for s in samples])["p95"],
                                   last=dist([s[1] for s in samples])["p95"],
                                   batch=block["frames"]/block["flushes"],
                                   **{k: block[k] for k in ("rate", "cpu", "rss")}))
            group[arm] = dict(n=len(all_samples), blocks=paired,
                              first=dist([s[0] for s in all_samples]),
                              last=dist([s[1] for s in all_samples]),
                              worker=dist([s[2] for s in all_samples]),
                              from_worker=dist([s[0]-s[2] for s in all_samples]),
                              **{k: dist([b[k] for b in paired])
                                 for k in ("rate", "cpu", "rss", "batch")})
        for a,b in [("base","python"), ("python","rust"), ("base","rust"), ("python","batch"), ("base","batch"), ("rust","batch")]:
            changes = group[f"{b}-vs-{a}"] = {}
            for k in ["first", "last", "rate", "cpu", "rss"]:
                pct = [(j[k]/i[k]-1) * (100 if k == "rate" else -100)
                       for i,j in zip(group[a]["blocks"], group[b]["blocks"])]
                changes[k] = dict(wins=sum(x>0 for x in pct), losses_over_5=sum(x < -5 for x in pct),
                                  median=median(pct), percent=pct)
print(json.dumps(summary, indent=2, sort_keys=True))
