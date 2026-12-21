"""Rescore loopback output using the Python standard library."""
import json
from pathlib import Path
from statistics import median
from math import ceil

rows = [json.loads(line) for line in Path('wire.jsonl').read_text().splitlines()]
assert len(rows)==45
def dist(v):
    return {f:round(x,5) for f,x in (('p50',median(v)),('p95',sorted(v)[ceil(.95*len(v))-1]),('min',min(v)),('max',max(v)))}

out={}
for n in [1,8,32]:
    for arm in ['base','python','rust']:
        blocks = sorted([r for r in rows if r['arm']==arm and r['load']==n],key=lambda r:r['block'])
        assert [r['block'] for r in blocks]==list(range(5))
        samples=[s for r in blocks for s in r['samples']]
        assert len(samples)==1280
        res=dict(n=len(samples),first=dist([s[0] for s in samples]),last=dist([s[1] for s in samples]))
        for metric in ('rate','cpu_ms','rss_kib'):
            res[metric]=dist([r[metric] for r in blocks])
        res['blocks']=[dict(first95=dist([s[0] for s in r['samples']])['p95'],
                            last95=dist([s[1] for s in r['samples']])['p95'],
                            **{k:r[k] for k in ('rate','cpu_ms','rss_kib')}) for r in blocks]
        out[f'{n}-{arm}']=res
    for a,b in [('base','python'),('python','rust'),('base','rust')]:
        changes={}
        for metric in ('rate','cpu_ms','first95','last95','rss_kib'):
            pair=[round((j[metric]/i[metric]-1)*(100 if metric=='rate' else -100),2)
                  for i,j in zip(out[f'{n}-{a}']['blocks'],out[f'{n}-{b}']['blocks'])]
            changes[metric]=dict(pair_pct=pair,median_pct=median(pair),wins=sum(x>0 for x in pair))
        out[f'{n}-{b}-vs-{a}']=changes
print(json.dumps(out,indent=2,sort_keys=True))
