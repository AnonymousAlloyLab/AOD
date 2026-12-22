"""Discharge unresolved group comparisons with separate full-bounds Alloy checks.

Only a proof of agreement for every survivor establishes terminal recovery.
A timeout or counterexample on an individual comparison leaves the group
unresolved unless a different check has already shown a disagreement.
"""
import argparse
import json
from pathlib import Path
import sys

from oracle import ROOT, Catalog, digest, manifest, pack, require
from audit_experiment import replay
import verify_targets as checks


def prove(cat,trace,memo,args):
    row=cat.case(trace['id'])
    menu=cat.menu(row)
    stages,_,result=replay(trace,row,menu)
    require(result=='timeout','Already resolved')
    proofs=[]
    for k in stages[-1]:
        i=trace['use'][k]
        body=menu[i][0]
        # VerifyTargets compares the given student to its <student>c. Leave helpers
        # unchanged, and avoid substitution if the candidate calls the student.
        if row['predicate'] in body or row['suffix'].strip()!='}':
            raise ValueError('Needs a separate wrapper for dependent helpers')
        src = row['prefix']+'\n'+body+'\n'+row['source'][len(row['prefix'])+len(row['body']):]
        ctx=checks.Context(src,row['predicate'],row['scope'],row['bitwidth'],row['time'])
        if ctx not in memo:
            memo[ctx]=checks.verify(ctx,args.limit,solver=args.solver)
        v=memo[ctx]
        proofs.append(dict(index=i,module=digest(src.encode()),status=v['status']))
        if v['status']!='ok':
            break
    previous=trace['terminal']
    trace.setdefault('attempts',[]).append(dict(round=len(trace['steps']),**previous))
    ok=bool(proofs) and all(x['status']=='ok' for x in proofs)
    trace['terminal']=dict(result='equivalent' if ok else 'timeout',backend=args.solver,seconds=args.limit,
                           method='individual',checks=proofs)
    return trace


def run(args):
    info=json.loads((args.folder/'inputs.json').read_text())
    require(manifest()==info['hashes'],'Inputs changed')
    out=args.folder/(args.solver+'-individual.retry')
    memo={}
    cat=Catalog()
    seen=set()
    if out.exists():
        with out.open() as f:
            seen={json.loads(line)['id'] for line in f}
    with (args.folder/args.input).open() as f, out.open('a') as dst:
        for row in map(json.loads,f):
            if row['terminal']['result']!='timeout' or row['id'] in seen:
                continue
            item=prove(cat,row,memo,args)
            dst.write(pack(item)+'\n')
            dst.flush()
            print(row['id'],len(item['terminal']['checks']),item['terminal']['result'],flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--folder',type=Path,default=ROOT/'.cache/oracle-v38')
    parser.add_argument('--solver',choices=['glucose','sat4j','minisat'],default='glucose')
    parser.add_argument('--input',default='glucose.retry')
    parser.add_argument('--limit',type=int,default=10)
    try:
        run(parser.parse_args())
    finally:
        for proc,work in checks.processes:
            proc.stdin.close()
            proc.wait()
            proc.stdout.close()
            work.cleanup()
