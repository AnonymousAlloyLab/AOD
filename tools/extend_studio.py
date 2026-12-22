"""Continue only timed-out Studio queries at the original bounds and budget."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
from pathlib import Path
import re
import time

import oracle
from oracle import require, pack
from audit_experiment import replay
from report_oracle import records
from run_studio import CACHE, catalog, plan
from resume_oracle import solve


def extend(trace):
    i = trace['id']
    source = cat.case(i)
    menu = cat.menu(source)
    stages,_,status = replay(trace,source,menu)
    require(status=='timeout','Can only retry unresolved solver checks')
    live = [trace['use'][j] for j in stages[-1]]
    steps = trace['steps']
    trace.setdefault('attempts',[]).append(dict(round=len(steps),**trace['terminal']))
    while True:
        try:
            result = solve(source,live,menu,args.solver,args.limit)
        except json.JSONDecodeError as exc:
            result,end = json.JSONDecoder().raw_decode(exc.doc)
            suffix = exc.doc[end:].strip().splitlines()
            require(suffix and all(re.fullmatch(r'c last restart ## conflicts\s*:\s*\d+\s+\d+',
                                                s.strip()) for s in suffix), 'Unexpected solver output')
            if 'instance' in result:
                oracle.validate(source['schema'],result['instance'])
        result.update(backend=args.solver,limit=args.limit)
        if result['result']!='split' or len(steps)==8:
            trace['terminal'] = result
            break
        steps.append(dict(solver=result))
        live = [j for j,b in zip(live,result['bits'],strict=True) if (b=='1')==result['answer']]
    replay(trace,source,menu)
    return trace


def run():
    global cat
    require(json.loads((args.folder/'inputs.json').read_text())==plan(),'Changed inputs')
    cat = catalog()
    # Use the two per-case retry slots supported by report_oracle.collect. Each
    # query still asks about the entire surviving pool, with the full bounds.
    src,dst = (('glucose.retry','glucose-individual.retry') if args.solver=='glucose'
               else ('glucose-individual.retry','sat4j-individual.retry'))
    if args.initial:
        require(args.solver=='glucose','Initial retries use Glucose')
        src,dst = None,'glucose.retry'
    output = args.folder/dst
    done = {r['id'] for r in records(output)} if output.exists() else set()
    with ThreadPoolExecutor(args.jobs) as executor, output.open('a') as log:
        while True:
            jobs = []
            for path in [args.folder/src] if src else sorted(args.folder.glob('*.jsonl')):
                with path.open('rb') as f:
                    for line in f:
                        if not line.endswith(b'\n'):
                            break
                        if b'"timeout"' not in line:
                            continue
                        r = json.loads(line)
                        if (r['terminal']['result']=='timeout' and r['id'] not in done and
                                (not args.ids or r['id'] in args.ids)):
                            jobs.append(executor.submit(extend,r))
            for future in as_completed(jobs):
                r = future.result()
                log.write(pack(r)+'\n')
                log.flush()
                done.add(r['id'])
                print(r['id'],len(r['steps']),r['terminal']['result'],flush=True)
            if not args.follow or (args.folder/'retries.done').exists():
                break
            time.sleep(5)


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--folder',type=Path,default=CACHE)
    p.add_argument('--solver',choices=('sat4j','glucose'),default='glucose')
    p.add_argument('--limit',type=int,default=300)
    p.add_argument('-j','--jobs',type=int,default=4)
    p.add_argument('--ids',nargs='+',type=int,help='Optional disjoint batch of cases to resume')
    p.add_argument('--initial',action='store_true',help='First retry of regular worker timeouts')
    p.add_argument('--follow',action='store_true',help='Poll for new attempts until retries.done exists')
    args = p.parse_args()
    run()
