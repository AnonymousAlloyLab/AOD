"""Run the expanded mutation-only policy on the complete v3.8 incorrect cohort."""
import argparse
import concurrent.futures as cf
import gc
import json
import multiprocessing as mp
from pathlib import Path
import time

import oracle
from oracle import ROOT, digest, inventory, manifest, require
from run_matched import FULL
from retry_mutations import UNIV
from studio_catalog import make_catalog, trees
from studio_mutations import LIMIT, DEPTH

CACHE = ROOT/'.cache/studio-v38'
RESULTS = ROOT/'results/studio-v38'


def catalog():
    c = make_catalog(oracle.Catalog(), 'studio')
    require(len(trees()) == len(c.raw), 'Incomplete tree inventory')
    require(len(c.targets.rows) == 42820, 'Incomplete v3.8 cohort')
    return c


def plan():
    original = json.loads((FULL/'inputs.json').read_text())
    require(manifest() == original['hashes'], 'Run inputs differ from the AOD baseline')
    files = ['studio_catalog.py','studio_mutations.py','data/studio-grammar.json',
             'data/studio-trees.jsonl.gz','data/studio-trees.json','tools/build_studio_tree.py',
             'tools/StudioTree.java','tools/import_studio_grammar.py','tools/run_studio.py',
             'tools/StudioUniv.java','tools/retry_studio.py','tools/Resume.java',
             'tools/resume_oracle.py','tools/retry_mutations.py','tools/univ_cases.py']
    return dict(base='a173ecd49b8e97978082868147e448187114f1d1',
                policy='Original local mutations plus bounded source edits using AlloyStudio vocabulary. '
                       'Same starting pair, balanced bank split then Alloy, up to eight questions.',
                limit=LIMIT, depth=DEPTH, quantified=list(UNIV),
                mutationsInputs=digest((ROOT/'results/mutations-v38/inputs.json').read_bytes()),
                hashes=original['hashes'], evaluate=original['evaluate'], solve=original['solve'],
                scripts={s:digest((ROOT/s).read_bytes()) for s in files},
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
    todo = sorted(cat.targets.rows.keys()-seen.keys()-set(UNIV),
                  key=lambda i:(cat.index[i-1][0] != 'trash_ltl',i))
    print('Starting',len(todo),'regular rows with',args.jobs,'workers. Run retry_studio.py for',len(UNIV),'large products.',flush=True)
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
    require(seen.keys() | set(UNIV) == cat.targets.rows.keys(), 'Missing submissions, rerun to fill gaps')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out',type=Path,default=CACHE)
    p.add_argument('-j','--jobs',type=int,default=12)
    p.add_argument('--heap',type=int,default=280)
    run(p.parse_args())
