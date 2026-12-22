"""Produce a compact, runnable pair for every catalog id and check both endpoints."""
import concurrent.futures, copy, gzip, json, hashlib, os, sys, subprocess, threading, time
from pathlib import Path
from collections import Counter
from archive import witness
ROOT=Path(__file__).resolve().parents[1]
os.chdir(ROOT)
sys.path.insert(0,str(ROOT))
from validate import validate

def lines(name):
    with gzip.open(name,'rt') as src:
        yield from map(json.loads,src)

def pack(x):
    return json.dumps(x,separators=(',',':'),sort_keys=True,ensure_ascii=False)

def build():
    ledger={r['new_path']:r for r in lines('data/directional.jsonl.gz')}
    with open('.cache/witnesses.jsonl') as src:
        seeds=dict(map(json.loads,src))
    stats=Counter()
    schemas={}
    with open('.cache/examples.gz','wb') as dest, gzip.GzipFile(fileobj=dest,filename='',mode='wb',mtime=0,compresslevel=5) as out:
        for row in lines('data/corpus.jsonl.gz'):
            task=row['group']+'/'+row['predicate']
            correct=row['status']=='CORRECT'
            mode='over' if row['status']=='OVERCONSTRAINED' else 'under'
            key=('schema' if correct or row['basis']!='DEFAULT' else mode)+'/'+row['sha256']
            result=seeds[key]
            schema=result['schema']
            skey=pack(schema)
            schemaid=schemas.setdefault(skey,len(schemas))
            if correct:
                result=seeds['negative/'+task]
            elif row['basis']!='DEFAULT':
                result=witness(ledger[row['path']],mode)
            original=result['instance']
            accepted=result['reference']
            moment='/'+str(result['time']) if result.get('time') else ''
            suggested=copy.deepcopy(seeds[('negative/' if accepted else 'positive/')+task+moment]['instance'])
            for instance in [original,suggested]:
                if not schema['temporal'] and len(instance['frames'])>1:
                    # A static environment may have a temporal student in another submission.
                    assert all(f==instance['frames'][0] for f in instance['frames'])
                    instance['frames']=instance['frames'][:1]
                    instance['loop']=0
                for sig in schema['sigs']:
                    if sig['ordered']:
                        name=sig['name']
                        for frame in instance['frames']:
                            frame[name]=[name+'$'+str(i) for i in range(schema['scope'])]
            if task=='trash_rl/inv3' and row['body'].strip() in ('lone File - Trash','one File - Trash','some File - Trash'):
                # Retain the original artifact's single-tuple example, independently replayed below.
                def files(in_bin):
                    return {'frames':[{'File':['File$0'],'Trash':['File$0'] if in_bin else [],
                        'Protected':['File$0'],'File.link':[]}],'loop':0}
                original=files(False);suggested=files(True);accepted=False
            for instance in [original,suggested]:
                validate(schema,instance)
            example=dict(id=row['id'],schema=schemaid,original=original,edited=suggested,
                         accept=accepted,time=result.get('time',0))
            stats[(row['basis'],row['status'])]+=1
            out.write((pack(example)+'\n').encode())
    print(sum(stats.values()),stats,len(schemas),'schemas',flush=True)
    Path('.cache/examples.gz').replace('data/examples.jsonl.gz')
    Path('data/schemas.json').write_text(pack(list(map(json.loads,schemas)))+'\n')

local=threading.local()
procs=[]
def check(job):
    row,ex=job
    if not hasattr(local,'p'):
        local.p=subprocess.Popen(['java','-Xmx440m','-XX:ActiveProcessorCount=2','-XX:+UseSerialGC','-cp','lib/*:.cache/classes',
            '-Dorg.slf4j.simpleLogger.defaultLogLevel=error','Evaluate'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
        procs.append(local.p)
    p=local.p
    req={k:row[k] for k in ['predicate','source','scope','bitwidth']}
    req['examples']=[{'time':ex['time'],'instance':ex[n]} for n in ['original','edited']]
    p.stdin.write(pack(req)+'\n');p.stdin.flush()
    a=json.loads(p.stdout.readline())
    if a.get('results'):
        start,end=a['results']
        control=row['status']=='CORRECT'
        if (start.get('reference')==ex['accept'] and start.get('student')==(ex['accept']==control)
            and end.get('reference')== (not ex['accept']) and (not control or end.get('student')==end.get('reference'))):
            return
    return [row['id'],row['path'],row['status'],row['basis'],ex['accept'],a]

def audit(workers):
    t=time.time()
    errors=[]
    stats=Counter()
    schema=json.loads(Path('data/schemas.json').read_text())
    def inputs():
        for i,(row,ex) in enumerate(zip(lines('data/corpus.jsonl.gz'),lines('data/examples.jsonl.gz'),strict=True),1):
            assert i==row['id']==ex['id']
            assert hashlib.sha256(row['source'].encode()).hexdigest()==row['sha256']
            for key in ['original','edited']:validate(schema[ex['schema']],ex[key])
            stats[row['status']]+=1
            yield row,ex
    it=inputs()
    from itertools import islice
    with concurrent.futures.ThreadPoolExecutor(workers) as pool:
        while batch:=list(islice(it,1000)):
            for failure in pool.map(check,batch):
                if failure:
                    errors.append(failure)
                    if len(errors)<=10:print('FAIL',failure,flush=True)
            if sum(stats.values())%5000==0:print(sum(stats.values()),'rows',len(errors),'errors',round(time.time()-t,1),'s',flush=True)
    for p in procs:p.stdin.close();p.wait()
    print(stats,len(errors),'errors',flush=True)
    Path('.cache/replay-errors.json').write_text(pack(errors))
    if errors or sum(stats.values())!=61598:raise SystemExit(1)
    paths=['data/corpus.jsonl.gz','data/examples.jsonl.gz','data/schemas.json','data/directional.jsonl.gz']
    report=dict(rows=sum(stats.values()),labels=stats,contrasts=stats['CORRECT'],counterexamples=61598-stats['CORRECT'],
                endpoints=2*61598,errors=0,sha256={p:hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in paths})
    Path('data/replay.json').write_text(json.dumps(report,indent=2)+'\n')
if __name__=='__main__':
    if '--check' not in sys.argv:build()
    audit(5)
