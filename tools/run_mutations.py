"""Run the mutation-only AOD policy on the complete v3.8 incorrect cohort."""
import argparse
import concurrent.futures as cf
import gc
import json
import multiprocessing as mp
from pathlib import Path
import time

import oracle
from oracle import ROOT, digest, inventory, manifest, require
from run_matched import FULL, Restricted

CACHE = ROOT/'.cache/mutations-v38'
RESULTS = ROOT/'results/mutations-v38'


def catalog():
    c = Restricted()
    c.arm = 'mutations'
    require(len(c.targets.rows) == 42820, 'Incomplete v3.8 cohort')
    return c


def plan():
    original = json.loads((FULL/'inputs.json').read_text())
    require(manifest() == original['hashes'], 'Run inputs differ from the AOD baseline')
    return dict(base='1c913155852425604d4461fa821b53815c2991aa',
                policy='Only candidates tagged mutation. Same starting pair, balanced bank split '
                       'then Alloy and eight-question limit as AOD.',
                hashes=original['hashes'], evaluate=original['evaluate'], solve=original['solve'],
                scripts={s:digest((ROOT/s).read_bytes()) for s in
                         ['tools/run_mutations.py','tools/run_matched.py']},
                baselineInputs=digest((FULL/'inputs.json').read_bytes()),
                baselineDialogues=original['dialoguesSha256'])


def run(args):
    meta = plan()
    args.evaluate, args.solve = meta['evaluate'], meta['solve']
    args.out.mkdir(exist_ok=True, parents=True)
    path = args.out/'inputs.json'
    if path.exists():
        require(json.loads(path.read_text()) == meta, 'Worker inputs changed')
    else:
        require(not any(args.out.glob('*.jsonl')), 'Unidentified prior results')
        path.write_text(json.dumps(meta,indent=2)+'\n')
    oracle.args = args
    oracle.cat = cat = catalog()
    seen = inventory(args.out)
    require(seen.keys() <= cat.targets.rows.keys(), 'Unexpected IDs')
    # Start expensive temporal exercises early so they do not monopolize the last workers.
    todo = sorted(cat.targets.rows.keys()-seen.keys(),
                  key=lambda i:(cat.index[i-1][0] != 'trash_ltl',i))
    print('Starting',len(todo),'remaining of',len(cat.targets.rows),'with',args.jobs,'workers',flush=True)
    if not todo:
        return
    gc.collect()
    gc.freeze()
    ctx = mp.get_context('fork')
    queue = ctx.Queue()
    start = time.monotonic()
    with cf.ProcessPoolExecutor(max_workers=args.jobs,mp_context=ctx,
                                initializer=oracle.init_worker,initargs=(queue,)) as ex:
        workers = [ex.submit(oracle.start_worker) for _ in range(args.jobs)]
        for k in range(0,len(todo),16):
            queue.put(todo[k:k+16])
        for _ in workers:
            queue.put(None)
        while not all(f.done() for f in workers):
            done, _ = cf.wait(workers, timeout=30)
            for f in done:
                f.result()
            print('Elapsed',round(time.monotonic()-start),'seconds',flush=True)
        print('Workers',[f.result() for f in workers])
    seen = inventory(args.out)
    print('Recorded',len(seen),'including',sum(t=='timeout' for t in seen.values()),'timeouts')
    require(seen.keys() == cat.targets.rows.keys(), 'Missing submissions, rerun to fill gaps')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out',type=Path,default=CACHE)
    p.add_argument('-j','--jobs',type=int,default=12)
    p.add_argument('--heap',type=int,default=230)
    run(p.parse_args())
