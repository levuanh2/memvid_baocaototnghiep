import json,statistics
from pathlib import Path
M=2**20
data=[json.loads(x) for x in Path("results.jsonl").read_text().splitlines()]
assert len(data)==8
for d in data:
    assert all(k['digest']==d['out']['digest'] for k in d['kids'])
    assert len(d['kids'])==(2 if d['out']['rev']==1 else 6)
def stat(k,v,scale=1):
    v=[i/scale for i in v]
    print(f"{k:24s} {statistics.median(v):9.3f} [{min(v):.3f}, {max(v):.3f}]")
for n in (1024,8192):
    ds=[x for x in data if x['out']['n']==n and x['out']['rev']>1]
    assert len(ds)==3
    ss=[d['out'] for d in ds]
    print(n,'CHUNKS',sum(ss[0]['files'].values()),'bytes')
    stat('stage_ms',[x['stage_ms'] for x in ss])
    for key in ('base','stage_peak'):stat(key,[x[key] for x in ss],M)
    stat('stage_files',[x['stage_disk'][1] for x in ss],M)
    for kind in ('blob','files'):
        ks=[k for d in ds for k in d['kids'] if k['kind']==kind]
        w=[x for x in ks if x['mode']=='write']
        print(kind)
        for key in ('ms','lock_ms','scan_ms','commit_ms'):stat(key,[x[key] for x in w])
        for key in ('base','loaded','peak'):stat(key,[x[key] for x in w],M)
        stat('disk_peak',[x['peak_disk'][1] for x in w],M)
        stat('journal_peak_KiB',[x['peak_disk'][2] for x in w],1024)
        stat('plus_stage_peak',[max(x['peak_disk'][1],x['start_disk'][1]+s['stage_disk'][1]) for x,s in zip(w,ss)],M)
        print('end MiB per replacement',[round(x['end_disk'][1]/M,3) for x in w])
        for mode in ('pin','verify','load'):
            rows=[x for x in ks if x['mode']==mode]
            if rows:
                stat(mode+' ms',[t for x in rows for t in x['ms']])
                stat(mode+' first ms',[x['ms'][0] for x in rows])
                stat(mode+' base',[x['base'] for x in rows],M)
                stat(mode+' peak',[x['peak'] for x in rows],M)

