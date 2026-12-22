"""Compare batch evidence to the unmodified live AOD API on all 181 tasks."""
import argparse
import gzip
import json
import sys
import time
from collections import Counter
from pathlib import Path
from urllib.request import Request, urlopen

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from engine import key
from oracle import digest, pack, require


def read(folder):
    if folder.is_file():
        with gzip.open(folder) as f:
            for line in f:
                yield json.loads(line)
    else:
        offsets={}
        while True:
            for name in sorted(folder.glob('*.jsonl')):
                with name.open('rb') as f:
                    f.seek(offsets.get(name,0))
                    while True:
                        line=f.readline()
                        if not line.endswith(b'\n'):
                            break
                        offsets[name]=f.tell()
                        yield json.loads(line)
            time.sleep(3)


def compare(args):
    def api(route,**params):
        req=Request(f'http://127.0.0.1:{args.port}/api/'+route,
                    json.dumps(params).encode() if params else None,{'Content-Type':'application/json'})
        with urlopen(req,timeout=75) as r:
            return json.load(r)
    wanted={}
    with gzip.open(ROOT/'data/corpus.jsonl.gz') as f:
        for r in map(json.loads,f):
            if r['status']!='CORRECT':
                wanted.setdefault((r['group'],r['predicate']),r['id'])
    require(len(wanted)==181,'Task inventory changed')
    needed=set(wanted.values())|{6,25030,52568,59861}
    results={}
    for trace in read(args.input):
        i=trace['id']
        if i not in needed:
            continue
        c=api(f'case?id={i}')
        a=api('analyze',id=i,edited=c['edited'])
        require([o['index'] for o in a['options']]==trace['use'],f'Candidate mask #{i}')
        require([a[k] for k in ('before','after')]==[trace[k] for k in ('before','after')],f'Pair #{i}')
        require(len(a['questions'])==len(trace['bank']),f'Bank #{i}')
        worlds=[c['original'],c['edited']]+[q['instance'] for q in a['questions']]
        labels=api('review',id=i,instances=worlds)
        require(labels==trace['labels']+[b['answer'] for b in trace['bank']],f'Oracle answers #{i}')
        used=0
        for b,q in zip(trace['bank'],a['questions'],strict=True):
            require(all(x in ('-',y) for x,y in zip(b['bits'],q['bits'],strict=True)),f'Votes #{i}')
            used+=len(b['bits'])-b['bits'].count('-')
        solver=[s['solver'] for s in trace['steps'] if 'solver' in s]
        if trace['terminal']['result']=='split':
            solver.append(trace['terminal'])
        if solver:
            replies=api('review',id=i,instances=[q['instance'] for q in solver])
            require(replies==[q['answer'] for q in solver],f'Solver oracle #{i}')
        results[i]=dict(task=c['group']+'/'+c['predicate'],preFilter=len(trace['use']),
                        pairVotes=len(trace['use'])*2,bankVotes=used,
                        bankLabels=len(trace['bank']),solverLabels=len(solver),
                        evidenceSha256=digest(pack(trace).encode()))
        needed.remove(i)
        if len(results)%20==0:print(len(results),'cases checked',flush=True)
        if not needed:
            break
    require(not needed,sorted(needed))
    counts={k:sum(r[k] for r in results.values()) for k in ('pairVotes','bankVotes','bankLabels','solverLabels')}
    summary=dict(cases=len(results),tasks=len(wanted),**counts,discrepancies=0,
                 sample='First incorrect submission per task plus 6, 25030, 52568 and 59861.',
                 casesById=dict(sorted(results.items())))
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(summary,indent=2)+'\n')
    print('Live API matched',len(results),'cases.',counts)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=8791)
    parser.add_argument('--input',type=Path,default=ROOT/'results/oracle-v38/dialogues.jsonl.gz',
                        help='Frozen dialogues or a directory of in-progress worker logs')
    parser.add_argument('--output',type=Path,default=ROOT/'results/oracle-v38/api-comparison.json')
    compare(parser.parse_args())
