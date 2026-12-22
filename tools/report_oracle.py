"""Collect, score and export the frozen, row-weighted oracle experiment."""
import argparse
from collections import Counter
import csv
from functools import lru_cache
import gzip
import io
import json
from pathlib import Path
import platform
import sys
import time
from oracle import ROOT, Catalog, digest, manifest, pack, require
from recovery import sections, script, anchors
from study import tokens

FIELDS=('exact','locations','count','semantic','any_nearest')
BUDGET=8
lex=lru_cache(8192)(tokens)


def records(path):
    opener=gzip.open if path.suffix=='.gz' else open
    with opener(path,'rb') as f:
        for line in f:
            yield json.loads(line)


def collect(folder, dest):
    plan=json.loads((folder/'inputs.json').read_text())
    require(plan['hashes']==manifest(),'Input hashes changed')
    paths=sorted(folder.glob('*.jsonl'))
    rows={}
    for path in paths:
        for rec in records(path):
            require(rec['id'] not in rows, 'Duplicate result')
            rows[rec['id']]=pack(rec).encode()
    require(len(rows)==42820,'Incomplete results')
    for filename in ('glucose.retry','glucose-individual.retry','sat4j-individual.retry'):
        if not (folder/filename).exists():
            continue
        seen=set()
        for rec in records(folder/filename):
            k=rec['id']
            old=json.loads(rows[k])
            require(k not in seen and old['terminal']['result']=='timeout',k)
            seen.add(k)
            require(rec['steps'][:len(old['steps'])]==old['steps'],k)
            require(all(rec[f]==v for f,v in old.items() if f not in ('terminal','steps','attempts')),k)
            require(rec['attempts']==old.get('attempts',[])+[dict(round=len(old['steps']),**old['terminal'])],k)
            rows[k]=pack(rec).encode()
    dest.mkdir(parents=True,exist_ok=True)
    f=dest/'dialogues.jsonl.gz'
    with (dest/'dialogues.tmp').open('wb') as stream, gzip.GzipFile(
            filename='',fileobj=stream,mtime=0,mode='wb',compresslevel=6) as gz:
        for k in sorted(rows):
            gz.write(rows[k]+b'\n')
    (dest/'dialogues.tmp').replace(f)
    plan.update(python=platform.python_version(),dialoguesSha256=digest(f.read_bytes()))
    (dest/'inputs.json').write_text(json.dumps(plan,indent=2)+'\n')


def pools(rec):
    pairs=zip(rec['before'],rec['after'],strict=True)
    yes,no=(str(int(v)) for v in rec['labels'])
    pool=[j for j,(a,b) in enumerate(pairs) if a==yes and b==no]
    yield [rec['use'][j] for j in pool]
    for step in rec['steps']:
        if 'bank' in step:
            x=rec['bank'][step['bank']]
            bits=[x['bits'][j] for j in pool]
        else:
            x=step['solver']
            bits=x['bits']
        require(set(bits)=={'0','1'},'Non-splitting follow-up')
        pool=[j for j,b in zip(pool,bits,strict=True) if int(b)==x['answer']]
        yield [rec['use'][j] for j in pool]


def row_scores(cat,r,rec):
    menu=cat.menu(r)
    require(len(menu)==rec['proposed'] and rec['labels']==[r['accept'],not r['accept']],r['id'])
    stages=list(pools(rec))
    n=len(stages)-1
    require(n<=BUDGET,r['id'])
    stop=rec['terminal']['result']
    require((stop=='empty')== (not stages[-1]),r['id'])
    # Use the app's post-hoc scoring routine. Target metadata enters only after
    # the prediction sets for all rounds have been frozen.
    score=cat.targets.compare(r, menu, stages)
    primary=score['primary']['id']
    typed=set(rec['use'])
    possible={v['index'] for v in score['matches'] if v['ref']==primary}
    covered=bool(possible & typed)
    tied=any(v['index'] in typed for v in score['matches'])
    require(bool(possible & set(stages[0]))==covered,r['id'])
    row=dict(id=r['id'],path=r['path'],label=r['status'],basis=r['basis'],scope=r['scope'],
             bitwidth=r['bitwidth'],time=r['time'],reference=primary,minima=len(score['nearest']),
             distance=score['distance'],target_edits=len(score['edits']),proposed=len(menu),typed=len(typed),
             primary_proposed=int(bool(possible)),primary_available=int(covered),any_nearest_available=int(tied),
             questions=n,bank_questions=sum('bank' in s for s in rec['steps']),terminal=stop)
    for q in range(BUDGET+1):
        v=score['scores'][min(q,n)]
        require(v['exact']<=v['locations']<=v['count'],r['id'])
        require(not v['exact'] or (covered and v['nearestId']==primary),r['id'])
        row[f'Q{q}_survivors']=len(stages[min(q,n)])
        for field in ('exact','locations','count'):
            row[f'Q{q}_{field}']=int(v[field])
        row[f'Q{q}_any_nearest']=int(v['nearestId'] is not None)
        # Every further question witnesses a disagreement among the survivors.
        row[f'Q{q}_semantic']=int(q>=n and stop=='equivalent')
    return row


def table(path,rows):
    stream=io.StringIO(newline='')
    writer=csv.DictWriter(stream,fieldnames=list(rows[0]),lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    data=stream.getvalue().encode()
    if path.suffix=='.gz':
        data=gzip.compress(data,compresslevel=6,mtime=0)
    path.write_bytes(data)


def summarize(folder,rows):
    require(len(rows)==42820,'Missing rows')
    table(folder/'submissions.csv.gz',rows)
    for penalty,name in ((False,'rates'),(True,'target-required')):
        rates=[]
        for q in range(BUDGET+1):
            item=dict(round='Q'+str(q),total=len(rows))
            for field in FIELDS:
                count=sum(r[f'Q{q}_{field}'] for r in rows if not penalty or r['primary_available'])
                item[field]=count
                item[field+'_pct']=f'{100*count/len(rows):.6f}'
            item['answered']=sum(r['questions']>=q for r in rows)
            item['unresolved']=sum(r['questions']<=q and r['terminal']=='timeout'
                                   and (not penalty or r['primary_available']) for r in rows)
            rates.append(item)
        table(folder/(name+'.csv'),rates)
    def group(field):
        return dict(sorted(Counter(r[field] for r in rows).items()))
    report=dict(submissions=len(rows), labels=group('label'),basis=group('basis'),
                terminal=group('terminal'),rounds=group('questions'),
                unresolved=[r['id'] for r in rows if r['terminal']=='timeout'])
    for f in ['proposed','typed','primary_proposed','primary_available','any_nearest_available',
              'questions','bank_questions']:
        report[f]=sum(r[f] for r in rows)
    report['solver_questions']=report['questions']-report['bank_questions']
    require(report['primary_proposed']==13566,'Proposal coverage drifted')
    (folder/'summary.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))
    print((folder/'rates.csv').read_text())


def score(args):
    cat=Catalog()
    cache={}
    fingerprint=digest((Path(__file__).read_bytes()+pack(manifest()).encode()))
    if args.cache and args.cache.exists():
        for record in records(args.cache):
            if record[0]==fingerprint:
                cache[record[1]]=record[2]
    stream=args.cache.open('a') if args.cache else None
    def scored(rec):
        k=digest(pack(rec).encode())
        if k not in cache:
            row=row_scores(cat,cat.case(rec['id']),rec)
            if stream:
                stream.write(pack([fingerprint,k,row])+'\n')
            cache[k]=row
        return cache[k]
    try:
        if args.warm:
            for path in sorted(args.folder.glob('*.jsonl')):
                with path.open('rb') as f:
                    for line in f:
                        if line.endswith(b'\n'):scored(json.loads(line))
                print(len(cache),'cases cached',flush=True)
            return
        rows=[]
        for rec in records(args.results/'dialogues.jsonl.gz'):
            rows.append(scored(rec))
            if len(rows)%5000==0:print(len(rows),'scored',flush=True)
        require([r['id'] for r in rows]==sorted(cat.targets.rows),'Invalid cohort')
        summarize(args.results,rows)
    finally:
        if stream:
            stream.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--folder',type=Path,default=ROOT/'.cache/oracle-v38')
    parser.add_argument('--results',type=Path,default=ROOT/'results/oracle-v38')
    parser.add_argument('--cache',type=Path,help='Optional digest-keyed intermediate scoring cache')
    parser.add_argument('--warm',action='store_true',help='Cache partial scores without publishing tables')
    parser.add_argument('--collect',action='store_true',help='Freeze a complete set of worker logs')
    args=parser.parse_args()
    if args.collect:
        collect(args.folder,args.results)
    score(args)
