"""Allow extra time for ordinary concrete evaluations that produced no trace."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

import oracle
from oracle import require, pack
from run_studio import CACHE, catalog, plan, UNIV


def evaluate(i):
    worker = oracle.Worker()
    try:
        row = oracle.cat.case(i)
        trace = oracle.dialogue(row,worker)
        trace['evaluationLimit'] = oracle.args.evaluate
        return trace
    finally:
        worker.close()


def run(args):
    dest = args.folder
    require(json.loads((dest/'inputs.json').read_text())==plan(),'Changed inputs')
    oracle.cat = catalog()
    oracle.args = argparse.Namespace(evaluate=args.evaluate,solve=plan()['solve'],heap=360)
    # The growing files can be read only up to their last complete record.
    seen = set()
    for path in dest.glob('*.jsonl'):
        with path.open('rb') as src:
            for line in src:
                if not line.endswith(b'\n'):
                    break
                i = json.loads(line)['id']
                require(i not in seen,'Duplicate submission')
                seen.add(i)
    missing = set(oracle.cat.targets.rows)-seen-set(UNIV)
    todo = sorted(missing if not args.ids else missing.intersection(args.ids))
    print('Retrying',len(todo),'concrete evaluations',flush=True)
    with ThreadPoolExecutor(args.jobs) as pool, (dest/'late.jsonl').open('a') as out:
        for trace in pool.map(evaluate,todo):
            out.write(pack(trace)+'\n')
            out.flush()
            print(trace['id'],len(trace['steps']),trace['terminal']['result'],flush=True)


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--folder',type=Path,default=CACHE)
    p.add_argument('--evaluate',type=int,default=300)
    p.add_argument('-j','--jobs',type=int,default=2)
    p.add_argument('ids',type=int,nargs='*',help='Only IDs already known to have failed, or all missing after workers exit')
    run(p.parse_args())
