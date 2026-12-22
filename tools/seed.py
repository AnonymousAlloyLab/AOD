"""Generate a checked starting instance per source and contrasting exercise examples."""
import argparse, collections, concurrent.futures, gzip, hashlib, json, os, random, select, subprocess, threading, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
local = threading.local()
processes = []

def solve(job):
    key, r, mode = job
    if not hasattr(local,'proc') or local.proc.poll() is not None:
        local.proc = subprocess.Popen(['java','-XX:ActiveProcessorCount=2','-Xmx470m','-XX:+UseSerialGC',
            '-Dorg.slf4j.simpleLogger.defaultLogLevel=error','-cp','lib/*:.cache/classes','Seed'],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
        processes.append(local.proc)
    p = local.proc
    q = {k:r[k] for k in ['source','scope','bitwidth','predicate']}
    q['time']=r.get('time',0)
    try:
        p.stdin.write(json.dumps(dict(q,mode=mode))+'\n')
        p.stdin.flush()
        if not select.select([p.stdout],[],[],35)[0]: raise TimeoutError('time limit')
        answer = json.loads(p.stdout.readline())
        if r['status']=='BOTH' and mode=='under' and ('error' in answer or answer.get('unsat')):
            # Try the other direction if the first model fails concrete replay.
            alternative = solve((key,r,'over'))[1]
            if 'instance' in alternative:
                alternative['fallback'] = answer.get('error','unsat')
                answer = alternative
    except Exception as e:
        p.kill();p.wait()
        answer = {'error':str(e)}
    return key,answer

def jobs(rows):
    ledger={x['new_path']:x for x in map(json.loads,gzip.open('data/directional.jsonl.gz'))}
    for r in rows:
        task = r['group']+'/'+r['predicate']
        # Only identical full sources in the same request mode can share a solver result.
        mode = 'over' if r['status']=='OVERCONSTRAINED' else 'under'
        if r['basis']=='DEFAULT' and r['status']!='CORRECT':
            yield mode+'/'+r['sha256'], (r,mode)
        else:
            yield 'schema/'+r['sha256'],(r,'schema')
        if r['basis']=='LATER_SAT':
            t=ledger[r['path']][mode]['time']
            kind='positive' if mode=='under' else 'negative'
            yield kind+'/'+task+'/'+str(t),(dict(r,time=t),kind)
        if r['basis']=='DEFAULT':
            for kind in ('positive','negative'):
                yield kind+'/'+task,(r,kind)

def run(workers, rows, cache):
    requests={}
    for key,entry in jobs(rows):
        requests.setdefault(key,entry)
    done={}
    if cache.exists():
        for line in cache.open():
            key,x=json.loads(line)
            if 'error' not in x: done[key]=x
    todo=[(key,*v) for key,v in requests.items() if key not in done]
    random.Random(38).shuffle(todo)
    todo.sort(key=lambda job:job[-1] not in ('positive','negative','schema'))
    print('Unique jobs',len(requests),'remaining',len(todo),flush=True)
    t=time.monotonic()
    with cache.open('a') as out, concurrent.futures.ThreadPoolExecutor(workers) as ex:
        fs=[ex.submit(solve,j) for j in todo]
        for i,f in enumerate(concurrent.futures.as_completed(fs),1):
            key,x=f.result()
            if 'error' in x: print(key,x,flush=True)
            out.write(json.dumps([key,x],separators=(',',':'))+'\n')
            done[key]=x
            if i%500==0 or i==len(todo):
                out.flush()
                print(i,'/',len(todo),'in',round(time.monotonic()-t,1),'seconds',flush=True)
    for p in processes:
        p.stdin.close();p.wait()
    print(collections.Counter((k.split('/')[0],'error' if 'error' in x else 'unsat' if x.get('unsat') else 'done') for k,x in done.items()))
    return done

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('-j',type=int,default=5)
    opts=ap.parse_args()
    rows=[json.loads(line) for line in gzip.open('data/corpus.jsonl.gz')]
    run(opts.j,rows,Path('.cache/witnesses.jsonl'))
