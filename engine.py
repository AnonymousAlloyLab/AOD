"""Offline catalog, source-only proposals, concrete Alloy evaluation, and bounded checks."""
import atexit
import collections
import gzip
import hashlib
import json
import os
import random
import re
import subprocess
import sys
import threading
from functools import lru_cache
from pathlib import Path

from candidates import propose
from validate import validate
from study import score
from recovery import Targets

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'data'
CLASSPATH = os.pathsep.join(('lib/*', '.cache/classes'))
JAVA = 'java'
if (ROOT / 'runtime/versions.json').is_file():
    # Windows searches system directories before PATH for a bare executable name.
    home = ROOT / 'runtime/java'
    if sys.platform == 'darwin':
        home = home / 'Contents/Home'
    elif os.name == 'nt' and os.environ.get('JAVA_HOME'):
        alias = Path(os.environ['JAVA_HOME'])
        if alias.is_dir() and alias.samefile(home):
            home = alias
    JAVA = str(home / 'bin' / ('java.exe' if os.name == 'nt' else 'java'))
DEMO = re.compile(r'(lone|one|some) File - Trash')

def key(x):
    """Tuple order is immaterial. Keep frame order and loop identity."""
    return (x['loop'],tuple(tuple((k,tuple(sorted(tuple(a) if isinstance(a,list) else a for a in v)))
                                  for k,v in sorted(f.items())) for f in x['frames']))

def short(body):
    return ' '.join(body.split())

def _exchange(proc, payload, limit):
    """Bound both writes and complete-line reads, including on Windows pipes."""
    expired = threading.Event()

    def interrupt():
        expired.set()
        proc.kill()

    deadline = threading.Timer(limit, interrupt)
    deadline.start()
    try:
        proc.stdin.write(payload)
        proc.stdin.flush()
        line = proc.stdout.readline()
    except OSError:
        # A timed-out write may report a broken pipe as the process exits.
        if not expired.is_set():
            raise
        line = b''
    finally:
        deadline.cancel()
        # Finish cancellation before another request can reuse this process.
        deadline.join()
    if expired.is_set():
        raise TimeoutError('Alloy reached the time limit. The result remains unresolved.')
    if not line.endswith(b'\n'):
        raise ValueError('Alloy stopped before returning a complete response.')
    return json.loads(line)

class Worker:
    def __init__(self):
        self.lock = threading.Lock()
        self.proc = None
        atexit.register(self.stop)

    def stop(self):
        if self.proc:
            proc, self.proc = self.proc, None
            proc.kill()
            proc.wait()
            try:
                proc.stdin.close()
            except OSError:
                # The child may have closed its pipe with pending input.
                pass
            proc.stdout.close()

    def call(self, request, limit=20):
        with self.lock:
            if not self.proc or self.proc.poll() is not None:
                self.stop()
                self.proc = subprocess.Popen(
                    [JAVA,'-Xmx800m','-XX:ActiveProcessorCount=3','-Dfile.encoding=UTF-8',
                     '-Dorg.slf4j.simpleLogger.defaultLogLevel=error','-cp',CLASSPATH,'Evaluate'],
                    cwd=ROOT,stdin=subprocess.PIPE,stdout=subprocess.PIPE)
            try:
                result = _exchange(self.proc, json.dumps(request,ensure_ascii=False).encode('utf-8')+b'\n', limit)
            except (OSError,ValueError):
                self.stop()
                raise
        if 'error' in result:
            raise ValueError('Alloy could not evaluate this request. '+result['error'][:280])
        return result

def request(row, **kwargs):
    return {k:row[k] for k in ('source','scope','bitwidth','predicate')} | kwargs

class Catalog:
    def __init__(self):
        self.worker=Worker()
        self.verifier=Worker()
        self.report=json.loads((DATA/'replay.json').read_bytes())
        for path,digest in self.report['sha256'].items():
            if hashlib.sha256((ROOT/path).read_bytes()).hexdigest()!=digest:
                raise ValueError('Data hash mismatch for '+path)
        self.schemas=json.loads((DATA/'schemas.json').read_bytes())
        with gzip.open(DATA/'study.json.gz') as src:
            self.study=json.load(src)
        self.targets = Targets()
        self.raw=[None]
        self.index=[]
        self.peers=collections.defaultdict(collections.Counter)
        self.tasks=collections.defaultdict(set)
        self.by_group=collections.defaultdict(list)
        self.by_task=collections.defaultdict(list)
        with gzip.open(DATA/'corpus.jsonl.gz') as sources,gzip.open(DATA/'examples.jsonl.gz') as pairs:
            for i,(source,pair) in enumerate(zip(sources,pairs,strict=True),1):
                r=json.loads(source)
                g,p=r['group'],r['predicate']
                if r['id']!=i: raise ValueError('Source ordering changed')
                if (i in self.targets.rows) != (r['status'] != 'CORRECT'):
                    raise ValueError('v3.8 target cohort mismatch')
                self.raw.append((source,pair))
                self.tasks[g].add(p)
                self.by_group[g].append(i)
                self.by_task[g,p].append(i)
                body=r['body'].strip()
                # Do not use correctness, oracle or historical trace to choose peers.
                if body and len(body)<500 and r['suffix'].strip()=='}':
                    self.peers[g,p][body]+=1
                self.index.append((g,p,r['status'],r['basis'],(r['path']+' '+short(body)+' '+r['prompt']).lower()))
        if len(self.index)!=61598: raise ValueError('Incomplete catalog')
        self.meta={'tasks':{g:sorted(ps,key=lambda x:int(x[3:])) for g,ps in self.tasks.items()},
                   'counts':self.report['labels'],'total':len(self.index),'targetCount':len(self.targets.rows)}

    def search(self,q='',group='',predicate='',status='',basis='',page=0,size=24):
        q=short(q).lower()
        ids=[i for i,(g,p,s,b,text) in enumerate(self.index,1)
            if (not group or g==group) and (not predicate or predicate==p)
            and (not status or status==s or (status=='FAULT' and s!='CORRECT'))
            and (not basis or basis==b or (basis=='REVISED' and b!='DEFAULT'))
            and (not q or q in text or str(i)==q.lstrip('#'))]
        start=page*size
        return {'total':len(ids),'page':page,'size':size,'items':[self.preview(i) for i in ids[start:start+size]]}

    def preview(self,i):
        r=self.row(i)
        return {k:r[k] for k in ('id','path','group','predicate','status','basis')} | {'excerpt':short(r['body'])[:105]}

    @lru_cache(300)
    def row(self,i):
        if type(i)!=int or not 1<=i<len(self.raw):raise ValueError('Unknown submission')
        return json.loads(self.raw[i][0])

    @lru_cache(300)
    def example(self,i):
        x=json.loads(self.raw[i][1])
        if x['id']!=i: raise ValueError('Mismatched submission')
        return x

    def case(self,i):
        row=self.row(i)
        ex=self.example(i)
        return {**row,**ex,'hasArchive':str(i) in self.study,'hasTarget':i in self.targets.rows,'schema':dict(self.schemas[ex['schema']],observation=ex['time'],group=row['group'])}

    def menu(self,r):
        body=r['body'].strip()
        menu={c.strip():'mutation' for c in propose(r['body'])}
        if DEMO.fullmatch(body) and r['group']=='trash_rl' and r['predicate']=='inv3':
            return list(menu.items())
        # Include the unchanged submission as a comparison when it fits the user's labels.
        menu[body]='unchanged'
        for candidate,_ in self.peers[r['group'],r['predicate']].most_common(18):
            menu.setdefault(candidate,'peer')
        # Simple, explicit cardinality constraints cover empty bodies and
        # examples whose relevant relation never occurs in the submission.
        schema=r['schema']
        targets=[s['name'] for s in schema['sigs'] if not s['ordered']]
        for field in schema['fields']:
            owner,rel=field['name'].split('.')
            targets.append('('+owner+' <: '+rel+')')
        for target in targets:
            for op in ('no','some','one','lone'):
                menu.setdefault(op+' '+target,'constraint')
        return list(menu.items())

    def bank(self,r):
        g,p,i=r['group'],r['predicate'],r['id']
        schema=r['schema']
        if g=='trash_rl' and p=='inv3' and DEMO.fullmatch(r['body'].strip()):
            atoms=['File$'+str(j) for j in range(schema['scope'])]
            return [{'frames':[{'File':atoms[:n],'Trash':atoms[:t], 'Protected':atoms[:min(n,1)],'File.link':[]}],'loop':0}
                for n in range(len(atoms)+1) for t in range(n+1)]
        # Reuse legal, unlabeled outputs from this environment. Mix same-task
        # witnesses and other exercises to keep easy cases informative.
        output={}
        rng=random.Random(38+i)
        for ids,cap in [(self.by_task[g,p],16),(self.by_group[g],26)]:
            for j in rng.sample(ids,min(150,len(ids))):
                x=self.example(j)['original']
                if len(x['frames'])>schema['maxSteps']:continue
                if any(s['ordered'] for s in schema['sigs']):
                    # Ordering is exact. Smaller examples extend at the high end.
                    x=json.loads(json.dumps(x))
                    for s in schema['sigs']:
                        if s['ordered']:
                            for f in x['frames']: f[s['name']]=[s['name']+'$'+str(k) for k in range(schema['scope'])]
                try:validate(schema,x)
                except ValueError:continue
                output.setdefault(key(x),x)
                if len(output)>=cap:break
        return sorted(output.values(),key=lambda x:sum(len(v) for f in x['frames'] for v in f.values()))

    @lru_cache(32)
    def analyze(self,i,encoded):
        r=self.case(i)
        edited=json.loads(encoded)
        validate(r['schema'],edited)
        before=r['original']
        if key(before)==key(edited):raise ValueError('The two instances are identical. Edit a set or relation first.')
        menu=self.menu(r)
        seen={key(edited),key(before)}
        worlds=[before,edited]+[x for x in self.bank(r) if key(x) not in seen]
        req=request(r,bodies=[c for c,_ in menu],examples=[{'instance':x,'time':r['time']} for x in worlds])
        out=self.worker.call(req)
        values=out['results']
        for v in values[:2]:
            if 'error' in v:raise ValueError(v['error'])
        if values[0]['reference']!=r['accept']:raise ValueError('Starting label failed replay')
        worlds=[(x,v) for x,v in zip(worlds,values,strict=True) if 'error' not in v]
        good=[j for j in range(len(out['use'])) if all(v['bits'][j]!='?' for _,v in worlds)]
        options=[{'index':k,'body':menu[k][0],'kind':menu[k][1]} for k in (out['use'][j] for j in good)]
        votes=[''.join(v['bits'][j] for j in good) for _,v in worlds]
        return {'options':options,'proposed':len(menu),'before':votes[0],'after':votes[1],
                'student':[v['student'] for x,v in worlds[:2]],
                'questions':[{'instance':x,'bits':bits} for (x,v),bits in zip(worlds[2:],votes[2:])]}

    def check(self,i,indices):
        r=self.case(i)
        menu=self.menu(r)
        if not isinstance(indices,list) or not indices or len(indices)>len(menu) or any(
                type(k)!=int or not 0<=k<len(menu) for k in indices) or len(set(indices))!=len(indices):
            raise ValueError('Invalid candidate selection')
        result=self.verifier.call(request(r,bodies=[menu[k][0] for k in indices],check=True,time=r['time']),limit=15)
        if 'instance' in result:
            validate(r['schema'],result['instance'])
        return result

    def recovery(self, i, rounds, proposal=None):
        r = self.case(i)
        menu = self.menu(r)
        if not isinstance(rounds, list) or len(rounds) > 128:
            raise ValueError('Invalid number of rounds')
        for indices in rounds:
            if (not isinstance(indices, list) or len(indices) > len(menu)
                    or any(type(k) != int or not 0 <= k < len(menu) for k in indices)
                    or len(set(indices)) != len(indices)):
                raise ValueError('Invalid candidate selection')
        historical = self.study.get(str(i))
        scores = []
        if historical:
            scores = [score(r['body'], [menu[k][0] for k in indices], historical) for indices in rounds]
        return {'archive':historical, 'scores':scores,
                'v38':self.targets.compare(r, menu, rounds, proposal)}

    def review(self,i,instances):
        r=self.case(i)
        if not isinstance(instances,list) or not 1<=len(instances)<=128:
            raise ValueError('Invalid list of instances')
        for instance in instances:validate(r['schema'],instance)
        examples=[{'instance':x,'time':r['time']} for x in instances]
        labels=self.worker.call(request(r,examples=examples))['results']
        if any('error' in x for x in labels):raise ValueError('An example violates the model facts.')
        return [x['reference'] for x in labels]
