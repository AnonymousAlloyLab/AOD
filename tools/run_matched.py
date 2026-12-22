"""Repeat AOD on the archived submissions, changing only the candidate set."""
import argparse
from collections import Counter
import gc
import gzip
import json
import multiprocessing as mp
from pathlib import Path
import sys

import oracle
from oracle import ROOT, digest, manifest, pack, require

RESULTS = ROOT/'results/matched-2236'
FULL = ROOT/'results/oracle-v38'
ARMS = ('no-peers', 'mutations')


def indices(menu, arm):
    """Freeze provenance at the first insertion, exactly as in the AOD menu."""
    require(arm in ARMS, arm)
    return [j for j, (_, kind) in enumerate(menu)
            if (kind != 'peer' if arm == 'no-peers' else kind == 'mutation')]


class Restricted(oracle.Catalog):
    def menu(self, case):
        full = super().menu(case)
        return [full[j] for j in indices(full, self.arm)]


def shard(ids):
    worker = oracle.Worker()
    try:
        for i in ids:
            row = oracle.cat.case(i)
            for arm in ARMS:
                oracle.cat.arm = arm
                path = args.cache/arm/f'{i}.json'
                if path.exists():
                    continue
                trace = oracle.dialogue(row, worker)
                if trace['terminal']['result'] == 'timeout':
                    # Preserve the prefix on any longer attempt.
                    old = trace
                    try:
                        args.solve = 90
                        trace = oracle.dialogue(row, worker)
                    finally:
                        args.solve = 15
                    require(trace['steps'][:len(old['steps'])] == old['steps'], i)
                    require(all(trace[k] == v for k,v in old.items() if k not in ('steps','terminal')), i)
                    trace['attempts'] = [dict(round=len(old['steps']), **old['terminal'])]
                tmp = path.with_suffix('.tmp')
                tmp.write_text(pack(trace)+'\n')
                tmp.replace(path)
    finally:
        worker.close()
    return len(ids)


def run():
    original = json.loads((FULL/'inputs.json').read_text())
    require(manifest() == original['hashes'], 'AOD oracle inputs have changed')
    plan = dict(base='c0a440eb63b615960956c3f3dc629d084f084b81',
                oracleInputs=digest((FULL/'inputs.json').read_bytes()),
                runner=digest(Path(__file__).read_bytes()),
                arms=list(ARMS), evaluate=args.evaluate, solve=args.solve, retry=90)
    args.cache.mkdir(parents=True, exist_ok=True)
    meta = args.cache/'plan.json'
    if meta.exists():
        require(json.loads(meta.read_text()) == plan, 'Cache refers to another run')
    else:
        meta.write_text(pack(plan))
    for arm in ARMS:
        (args.cache/arm).mkdir(exist_ok=True)
    oracle.args = args
    oracle.cat = Restricted()
    ids = sorted(map(int, oracle.cat.study))
    require(len(ids) == 2236 and set(ids) <= oracle.cat.targets.rows.keys(), 'Cohort mismatch')
    print('Starting', len(ids), 'cases per arm', flush=True)
    gc.collect()
    gc.freeze()
    done = 0
    with mp.get_context('fork').Pool(args.jobs) as pool:
        for n in pool.imap_unordered(shard, [ids[k:k+16] for k in range(0,len(ids),16)]):
            done += n
            if done % 256 < 16 or done == len(ids):
                print(done, 'per arm', flush=True)
    args.results.mkdir(parents=True, exist_ok=True)
    plan['runs'] = {}
    for arm in ARMS:
        raw = []
        terminal = Counter()
        for i in ids:
            line = (args.cache/arm/f'{i}.json').read_bytes()
            item = json.loads(line)
            require(item['id'] == i, i)
            terminal[item['terminal']['result']] += 1
            raw.append(line)
        out = args.results/f'{arm}.jsonl.gz'
        out.write_bytes(gzip.compress(b''.join(raw), compresslevel=6, mtime=0))
        plan['runs'][arm] = dict(sha256=digest(out.read_bytes()), terminal=terminal)
        print(arm, terminal)
    (args.results/'runs.json').write_text(json.dumps(plan, indent=2)+'\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=ROOT/'.cache/matched-2236')
    parser.add_argument('--results', type=Path, default=RESULTS)
    parser.add_argument('-j', '--jobs', type=int, default=8)
    args = parser.parse_args()
    args.evaluate, args.solve, args.heap = 30, 15, 280
    run()
