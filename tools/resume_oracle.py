"""Retry terminal timeouts on a different SAT backend. Retain every earlier answer."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from oracle import ROOT, Catalog, validate, manifest, pack, request, require
from audit_experiment import replay


def solve(case, active, menu, backend, timeout):
    req = request(case, time=case['time'], bodies=[b for b,_ in menu], active=active, backend=backend)
    with tempfile.TemporaryDirectory(prefix='aod-resume-') as temp:
        command = ['java','-Xmx330m','-XX:+UseSerialGC','-XX:ActiveProcessorCount=2',
                   '-Djava.io.tmpdir='+temp,'-Dorg.slf4j.simpleLogger.defaultLogLevel=error',
                   '-cp','lib/*:.cache/classes','Resume']
        try:
            p = subprocess.run(command, input=pack(req)+'\n', capture_output=True, text=True,
                               cwd=ROOT, timeout=timeout)
        except subprocess.TimeoutExpired:
            return dict(result='timeout',seconds=timeout)
        require(p.returncode==0, p.stderr[-500:])
        reply = json.loads(p.stdout)
        if 'instance' in reply:
            validate(case['schema'],reply['instance'])
        return reply


def resume(item):
    rec = copy.deepcopy(item)
    case = cat.case(rec['id'])
    menu = cat.menu(case)
    stages, _, status = replay(rec,case,menu)
    require(status=='timeout','Can only resume a timeout')
    active = [rec['use'][i] for i in stages[-1]]
    rec.setdefault('attempts',[]).append(dict(round=len(rec['steps']),**rec['terminal']))
    while True:
        result = solve(case,active,menu,args.solver,args.limit)
        if result['result']!='split' or len(rec['steps'])==8:
            rec['terminal']=dict(backend=args.solver,**result)
            break
        rec['steps'].append(dict(solver=dict(backend=args.solver,**result)))
        active = [k for k,b in zip(active,result['bits'],strict=True) if (b=='1')==result['answer']]
        # A subset cannot acquire a new split in a bank that did not split its superset.
    replay(rec,case,menu)
    return rec


def run():
    info = json.loads((args.folder/'inputs.json').read_text())
    require(info['hashes']==manifest(),'Run inputs changed')
    dest=args.folder/(args.solver+'.retry')
    seen=set()
    if dest.exists():
        with dest.open() as f:
            seen={json.loads(line)['id'] for line in f}
    offsets={}
    n=0
    jobs=[]
    with ThreadPoolExecutor(args.jobs) as pool, dest.open('a') as out:
        while True:
            for path in sorted(args.folder.glob('*.jsonl')):
                with path.open('rb') as f:
                    f.seek(offsets.get(path,0))
                    while True:
                        line=f.readline()
                        if not line.endswith(b'\n'):break
                        offsets[path]=f.tell()
                        n+=1
                        if b'"timeout"' not in line:continue
                        r=json.loads(line)
                        if r['terminal']['result']=='timeout' and r['id'] not in seen:
                            jobs.append(pool.submit(resume,r))
            for f in list(jobs):
                if f.done():
                    item=f.result()
                    print(item['id'],len(item['steps']),item['terminal']['result'],flush=True)
                    out.write(pack(item)+'\n')
                    out.flush()
                    jobs.remove(f)
            if not jobs and (not args.follow or n==42820):break
            time.sleep(2)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--folder',type=Path,default=ROOT/'.cache/oracle-v38')
    parser.add_argument('--solver',choices=['glucose','minisat'],default='glucose')
    parser.add_argument('--jobs',type=int,default=2)
    parser.add_argument('--limit',type=int,default=30)
    parser.add_argument('--follow',action='store_true')
    args=parser.parse_args()
    cat=Catalog()
    run()
