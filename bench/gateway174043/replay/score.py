"""Rescore exported synthetic results with the Python standard library."""
from collections import Counter
import json
from math import ceil
from pathlib import Path
from statistics import median

arms = ('base', 'python', 'rust')
def rows(name):
    return [json.loads(line) for line in Path(name+'.jsonl').read_text().splitlines()]

def p95(values):
    return sorted(values)[ceil(len(values)*.95)-1]

def stats(values):
    return {k: round(f(values), 5) for k,f in [('p50',median),('p95',p95),('min',min),('max',max)]}

replay = rows('replay')
assert len(replay) == 150
metrics = {}
for path in ('message', 'ws', 'voice'):
    for load in (1,8,32):
        for arm in arms:
            blocks = sorted([r for r in replay if r['arm']==arm and r.get('load')==load and r['path']==path],
                            key=lambda r:r['block'])
            assert [r['block'] for r in blocks]==list(range(5))
            samples = [s for row in blocks for s in row['samples']]
            assert len(samples)==5*ceil(40/load)*load
            def entry(sub):
                return dict(n=len(sub),first=stats([s['first'] for s in sub]),last=stats([s['last'] for s in sub]))
            report = entry(samples)
            for name in ('cpu_ms','rss_kib','rate'):
                report[name] = stats([r[name] for r in blocks])
            report['blocks'] = [dict(first95=p95([s['first'] for s in r['samples']]),
                last95=p95([s['last'] for s in r['samples']]), **{k:r[k] for k in ('cpu_ms','rss_kib','rate')})
                for r in blocks]
            if path=='message':
                report['variants']={v:entry([s for s in samples if s['variant']==v]) for v in ('short','tool','burst','long')}
                report['frames']=dict(Counter(s['frames'] for s in samples))
                report['queue_after_submit']=stats([s['depth'] for s in samples])
            if path=='voice':
                report['to_provider']=stats([s['to_provider'] for s in samples])
            metrics[f'{path}-{load}-{arm}'] = report

for arm in arms:
    encoded = [r['us'] for r in replay if r['path']=='encode' and r['arm']==arm]
    assert len(encoded)==5
    metrics['encode-'+arm]=stats(encoded)
probes = rows('probe')
assert len(probes)==60
for arm in arms:
    for turn in (0,1):
        selected = [r for r in probes if r['arm']==arm and r['turn']==turn]
        assert sorted(r['sample'] for r in selected)==list(range(10))
        hops = [r.get('trace_ms',{}) for r in selected]
        metrics[f'gateway-{turn}-{arm}'] = {
            k:stats([r[k] for r in selected]) for k in ('direct_ms','request_ms','text_ms','complete_ms')}
        for k in ('agent_ready','worker_start','http_send','first_delta','prompt_built'):
            if all(k in h for h in hops):
                metrics[f'gateway-{turn}-{arm}'][k]=stats([h[k] for h in hops])
for path in ('message','ws','voice'):
    for load in (1,8,32):
        a,b,c = [metrics[f'{path}-{load}-{arm}'] for arm in arms]
        for x,y,label in ((a,b,'python_vs_base'),(b,c,'rust_vs_python')):
            deltas = {}
            for key in ('first95','last95','cpu_ms','rss_kib','rate'):
                sign = 1 if key=='rate' else -1
                values = [round(sign*100*(j[key]/i[key]-1),2) for i,j in zip(x['blocks'],y['blocks'])]
                deltas[key]=dict(paired_pct=values,median_pct=median(values),wins=sum(v>0 for v in values))
            metrics[f'{path}-{load}-{label}']=deltas
print(json.dumps(metrics,indent=2,sort_keys=True))
