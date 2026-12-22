"""Replay generated source edits on every correct control without grading it."""
import argparse
from collections import Counter
import gc
import hashlib
import json
import multiprocessing as mp
from pathlib import Path

from oracle import digest, pack, require
from run_studio import RESULTS, catalog, plan
from studio_mutations import apply, DEPTH, LIMIT, legacy


def check(i):
    source = cat.row(i)
    require(source['status']=='CORRECT' and i not in cat.targets.rows,i)
    menu = cat.programs(i)
    require(len(menu)<=LIMIT and len(set(b for b,_ in menu)) == len(menu),i)
    base = legacy(source['body'])
    require(menu[:len(base)]==[(b,()) for b in base],i)
    for body,program in menu[len(base):]:
        require(1<=len(program)<=DEPTH and apply(source['body'],program)==body,i)
    signature = digest(pack([i,source['sha256'],[b for b,_ in menu]]).encode())
    return len(menu),len(base),signature


def run(jobs):
    global cat
    meta = plan()
    cat = catalog()
    ids = sorted(set(range(1,len(cat.raw)))-cat.targets.rows.keys())
    require(len(ids)==18778,'Incorrect control cohort')
    gc.collect()
    gc.freeze()
    sha = hashlib.sha256()
    counts = Counter()
    with mp.get_context('fork').Pool(jobs) as workers:
        for n,old,signature in workers.imap(check,ids,chunksize=40):
            counts.update(controls=1,proposed=n,legacy=old,expanded=n-old,
                          withNewPrograms=int(n>old),atLimit=int(n==LIMIT))
            sha.update(bytes.fromhex(signature))
            if counts['controls']%5000==0:
                print(counts['controls'],'checked',flush=True)
    result = dict(counts,mode='Source generation and replay only',menuSha256=sha.hexdigest(),
                  planSha256=digest(pack(meta).encode()),checker=digest(Path(__file__).read_bytes()))
    RESULTS.mkdir(exist_ok=True,parents=True)
    (RESULTS/'controls.json').write_text(json.dumps(result,indent=2)+'\n')
    print(result)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('-j','--jobs',type=int,default=4)
    run(parser.parse_args().jobs)
