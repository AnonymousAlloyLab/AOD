"""Run the AOD dialogue policy at Q0..Q8 with the exercise oracle as respondent."""
import argparse
import concurrent.futures
import gc
import gzip
import hashlib
import json
import multiprocessing as mp
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine import Catalog, key, request
from validate import validate

INPUTS = ['data/' + s for s in ('corpus.jsonl.gz', 'examples.jsonl.gz', 'schemas.json',
           'targets.json.gz', 'replay.json', 'study.json.gz')] + [
           'engine.py','validate.py','candidates.py','recovery.py','study.py','web/dialogue.js',
           'tools/oracle.py'] + sorted(str(p.relative_to(ROOT)) for d in ('lib/*.jar','src/*.java')
                                        for p in ROOT.glob(d))


def pack(x):
    return json.dumps(x, separators=(',', ':'), ensure_ascii=False, sort_keys=True)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def manifest():
    return {p: digest((ROOT/p).read_bytes()) for p in INPUTS}


def require(ok, info):
    if not ok:
        raise ValueError(info)


class Worker:
    def __init__(self):
        self.proc = None
        self.temp = None

    def close(self):
        if self.proc is not None:
            self.proc.kill()
            self.proc.wait()
            self.proc.stdin.close()
            self.proc.stdout.close()
            self.proc = None
            self.temp.cleanup()

    def call(self, payload, seconds):
        if self.proc is None:
            self.temp = tempfile.TemporaryDirectory(prefix='aod-oracle-')
            self.proc = subprocess.Popen(['java', f'-Xmx{args.heap}m', '-XX:+UseSerialGC',
                '-XX:ActiveProcessorCount=2', '-Djava.io.tmpdir='+self.temp.name, '-Dfile.encoding=UTF-8',
                '-Dorg.slf4j.simpleLogger.defaultLogLevel=error', '-cp','lib/*:.cache/classes','Experiment'],
                cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        p = self.proc
        p.stdin.write(pack(payload).encode()+b'\n')
        p.stdin.flush()
        if not select.select([p.stdout], [], [], seconds)[0]:
            self.close()
            raise TimeoutError(seconds)
        result = json.loads(p.stdout.readline())
        require('error' not in result, result)
        return result


def prepare(case):
    menu = cat.menu(case)
    pair = [case['original'],case['edited']]
    seen = set(map(key,pair))
    require(len(seen)==2, 'Identical initial pair')
    examples = pair + [x for x in cat.bank(case) if key(x) not in seen]
    req = request(case,bodies=[b for b,_ in menu], time=case['time'], examples=examples)
    if case['suffix'].strip()=='}':
        # In the common case peer expressions cannot call the submitted predicate.
        # Cache only bodies without inv calls, in identical fixed environments.
        tail = case['source'][len(case['prefix'])+len(case['body']):]
        req['environment'] = digest(pack([case['prefix'],tail,case['scope'],case['bitwidth'],
                                          case['predicate'],case['time']]).encode())
    return req


def votes(case, req, out):
    use = out['use']
    results = out['results']
    require(len(results)==len(req['examples']) and use==sorted(set(use)), 'Misaligned evaluations')
    labels = [v['reference'] for v in results[:2]]
    require(labels==[case['accept'],not case['accept']], 'Endpoint labels changed')
    before,after = [v['bits'] for v in results[:2]]
    require(len(before)==len(after)==len(use), 'Wrong vote width')
    kept = out['kept']
    require(kept==[i for i in range(len(use)) if before[i]==str(int(labels[0]))
                   and after[i]==str(int(labels[1]))], 'Misaligned pair filter')
    bad = {i for i in range(len(use)) if '?' in (before[i],after[i])}
    votes = []
    for idx,v in enumerate(results[2:]):
        if 'error' in v:
            continue
        require(len(v['bits'])==len(kept), 'Misaligned bank')
        bits = ['-']*len(use)
        for i,b in zip(kept,v['bits']):
            if b=='?':
                bad.add(i)
            bits[i] = b
        votes.append((idx,bits,v['reference']))
    good = [i for i in range(len(use)) if i not in bad]
    def project(bits):
        return ''.join(bits[i] for i in good)
    return dict(id=case['id'], use=[use[i] for i in good], before=project(before),
                after=project(after), labels=labels, steps=[],
                bank=[dict(bits=project(bits),answer=answer,index=j) for j,bits,answer in votes],
                bankSha256=digest(pack(req['examples'][2:]).encode()),
                proposed=len(req['bodies']), excludedUnknown=len(bad))


def best(bank, pool):
    # No labels, oracle, rankings or target information in the selection rule.
    quality, choice = 0, None
    for j,bits in enumerate(bank):
        n = sum(bits[i]=='1' for i in pool)
        value = min(n,len(pool)-n)
        if value>quality:
            quality,choice=value,j
    return choice


def dialogue(case, worker):
    req = prepare(case)
    trace = votes(case, req, worker.call(req, args.evaluate))
    pool = [i for i in range(len(trace['use'])) if trace['before'][i]==str(int(trace['labels'][0]))
            and trace['after'][i]==str(int(trace['labels'][1]))]
    bank = trace['bank']
    terminal = {'result':'empty'}
    while pool:
        j = best((x['bits'] for x in bank), pool)
        if j is not None:
            if len(trace['steps'])==8:
                terminal = dict(result='bank',bank=j)
                break
            q = bank[j]
            trace['steps'].append(dict(bank=j))
            bits = ''.join(q['bits'][i] for i in pool)
        else:
            try:
                q = worker.call(dict(active=[trace['use'][i] for i in pool]), args.solve)
            except TimeoutError:
                terminal = dict(result='timeout',seconds=args.solve)
                break
            if 'instance' in q:
                validate(case['schema'],q['instance'])
            if q['result']!='split' or len(trace['steps'])==8:
                terminal=q
                break
            bits=q['bits']
            trace['steps'].append(dict(solver=q))
        require(len(bits)==len(pool) and set(bits)=={'0','1'}, 'No split')
        pool=[i for i,b in zip(pool,bits) if b==str(int(q['answer']))]
    trace['terminal']=terminal
    return trace


def worker_run(shards):
    worker = Worker()
    done, errors, timeouts = 0, 0, 0
    log = args.out/f'{os.getpid()}.jsonl'
    with log.open('a', encoding='utf8') as stream:
        try:
            while True:
                ids = shards.get()
                if not ids:
                    break
                for i in ids:
                    try:
                        record = dialogue(cat.case(i),worker)
                        stream.write(pack(record)+'\n')
                        timeouts += record['terminal']['result']=='timeout'
                        done+=1
                    except Exception:
                        print('Failed case',i,traceback.format_exc(),file=sys.stderr,flush=True)
                        worker.close()
                        errors+=1
                stream.flush()
        finally:
            worker.close()
    return done,errors,timeouts


def inventory(folder):
    seen = {}
    for f in sorted(folder.glob('*.jsonl')):
        with f.open() as src:
            for line in src:
                x = json.loads(line)
                require(x['id'] not in seen,'Duplicate row')
                seen[x['id']] = x['terminal']['result']
    return seen


def run():
    global cat
    cat = Catalog()
    args.out.mkdir(parents=True, exist_ok=True)
    info = dict(hashes=manifest(), solve=args.solve, evaluate=args.evaluate,
                base='b4c6d360383be26ce7dacc5c005020bdd52e6efa',
                policy='AOD menu, supplied pair, stable most balanced bank split then Alloy, eight questions')
    plan = args.out/'inputs.json'
    if plan.exists():
        require(info==json.loads(plan.read_text()), 'Run inputs changed')
    else:
        plan.write_text(json.dumps(info,indent=2)+'\n')
    seen = inventory(args.out)
    todo = []
    for key_, ids in cat.by_task.items():
        for i in ids:
            if i in cat.targets.rows and i not in seen:
                todo.append(i)
    require(set(todo).isdisjoint(seen) and set(todo)|set(seen)==set(cat.targets.rows),'Cohort drift')
    print('Starting',len(todo),'remaining of',len(cat.targets.rows),'workers',args.jobs,flush=True)
    if not todo:
        return
    start=time.monotonic()
    gc.collect()
    gc.freeze()
    ctx=mp.get_context('fork')
    queue=ctx.Queue()
    # Start the workers before the Queue feeder thread.
    with concurrent.futures.ProcessPoolExecutor(max_workers=args.jobs,mp_context=ctx,
              initializer=init_worker,initargs=(queue,)) as ex:
        futures=[ex.submit(start_worker) for _ in range(args.jobs)]
        for k in range(0,len(todo),40):
            queue.put(todo[k:k+40])
        for _ in futures:
            queue.put(None)
        while not all(f.done() for f in futures):
            concurrent.futures.wait(futures,timeout=20)
            if any(f.done() and f.exception() for f in futures):
                break
            print('elapsed',round(time.monotonic()-start),'s',flush=True)
        print('Workers',[f.result() for f in futures],flush=True)
    seen=inventory(args.out)
    print('Recorded',len(seen),'including',sum(x=='timeout' for x in seen.values()),'timeouts')
    require(set(seen)==set(cat.targets.rows),'Missing rows, rerun to fill gaps')


def init_worker(queue_arg):
    global workqueue
    workqueue=queue_arg


def start_worker():
    return worker_run(workqueue)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,default=ROOT/'.cache/oracle-v38')
    parser.add_argument('-j','--jobs',type=int,default=8)
    parser.add_argument('--heap',type=int,default=230)
    parser.add_argument('--solve',type=int,default=15)
    parser.add_argument('--evaluate',type=int,default=30)
    args=parser.parse_args()
    run()
