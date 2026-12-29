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
import zlib
from array import array
from concurrent.futures import Future
from functools import lru_cache
from itertools import islice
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

class PackedLines:
    """One-based random access to JSONL without keeping the expanded file.

    Pack small runs of adjacent lines together, so a page of search results
    usually needs only one or two inflations. No writable data directory or
    persistent cache is needed, even when running from the portable package.
    """
    BLOCK = 32

    def __init__(self, lines):
        lines = iter(lines)
        self.blocks = []
        self.count = 0
        while chunk := list(islice(lines, self.BLOCK)):
            self.blocks.append(zlib.compress(b''.join(chunk), 1))
            self.count += len(chunk)

    def __len__(self):
        return self.count + 1  # include the unused zero slot

    @staticmethod
    @lru_cache(16)
    def _unpack(block):
        return zlib.decompress(block).splitlines(keepends=True)

    def __getitem__(self, i):
        if not 1 <= i <= self.count:
            raise IndexError('Unknown submission')
        block, offset = divmod(i - 1, self.BLOCK)
        return self._unpack(self.blocks[block])[offset]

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

class _SolverJobs:
    """Join identical work before menu generation, validation and JVM dispatch."""
    def __init__(self, small_server):
        self.lock = threading.Lock()
        self.pending = {}
        self.clients = 0
        self.limit = 4 if small_server else None

    def run(self, operation, *args):
        # The bound method identifies the catalog (including its menu) and
        # operation. Keep input order, especially the indices for split bits.
        key = operation, args
        with self.lock:
            if self.limit is not None and self.clients >= self.limit:
                raise TimeoutError('Alloy is busy. Please try again shortly.')
            job = self.pending.get(key)
            leader = job is None
            if leader:
                job = self.pending[key] = Future()
            self.clients += 1
        try:
            if leader:
                try:
                    job.set_result(operation(*args))
                except BaseException as error:
                    job.set_exception(error)
                    raise
            return job.result()
        finally:
            with self.lock:
                self.clients -= 1
                if leader:
                    del self.pending[key]


class Worker:
    def __init__(self, *, small_server=False, fast_start=False):
        self.vm_args = (['-Xmx256m', '-XX:ActiveProcessorCount=1', '-XX:+UseSerialGC']
                        if small_server else ['-Xmx800m', '-XX:ActiveProcessorCount=3'])
        # C1 reduces compiler CPU on a cold JVM. Keep normal tiering for
        # long-lived workers where the optimized code pays for itself.
        if small_server and fast_start:
            self.vm_args.append('-XX:TieredStopAtLevel=1')
        self.shared = small_server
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
        # A long check on the shared JVM must not tie up all HTTP handlers
        # indefinitely. Waiting never interrupts another request's solver.
        if not self.lock.acquire(timeout=limit if self.shared else -1):
            raise TimeoutError('Alloy is busy. Please try again shortly.')
        try:
            if not self.proc or self.proc.poll() is not None:
                self.stop()
                self.proc = subprocess.Popen(
                    [JAVA,*self.vm_args,'-Dfile.encoding=UTF-8',
                     '-Dorg.slf4j.simpleLogger.defaultLogLevel=error','-cp',CLASSPATH,'Evaluate'],
                    cwd=ROOT,stdin=subprocess.PIPE,stdout=subprocess.PIPE)
            try:
                result = _exchange(self.proc, json.dumps(request,ensure_ascii=False).encode('utf-8')+b'\n', limit)
            except (OSError,ValueError):
                self.stop()
                raise
        finally:
            self.lock.release()
        if 'error' in result:
            raise ValueError('Alloy could not evaluate this request. '+result['error'][:280])
        return result

def request(row, **kwargs):
    return {k:row[k] for k in ('source','scope','bitwidth','predicate')} | kwargs

class Catalog:
    def __init__(self, *, small_server=False, fast_start=False):
        self.worker=Worker(small_server=small_server,fast_start=fast_start)
        self.verifier=self.worker if small_server else Worker()
        self.jobs=_SolverJobs(small_server)
        self.report=json.loads((DATA/'replay.json').read_bytes())
        for path,digest in self.report['sha256'].items():
            if hashlib.sha256((ROOT/path).read_bytes()).hexdigest()!=digest:
                raise ValueError('Data hash mismatch for '+path)
        self.schemas=json.loads((DATA/'schemas.json').read_bytes())
        with gzip.open(DATA/'study.json.gz') as src:
            self.study=json.load(src)
        self.targets = Targets()
        self.index=[]
        self.tasks=collections.defaultdict(set)
        self.by_group=collections.defaultdict(list)
        self.by_task=collections.defaultdict(list)
        self.by_predicate=collections.defaultdict(list)
        self.by_status=collections.defaultdict(list)
        self.by_basis=collections.defaultdict(list)
        with gzip.open(DATA/'corpus.jsonl.gz') as sources:
            self.raw=PackedLines(self._index_sources(sources))
        with gzip.open(DATA/'examples.jsonl.gz') as pairs:
            self.examples=PackedLines(pairs)
        if len(self.index)!=61598 or len(self.raw)!=len(self.examples):
            raise ValueError('Incomplete catalog')
        self.meta={'tasks':{g:sorted(ps,key=lambda x:int(x[3:])) for g,ps in self.tasks.items()},
                   'counts':self.report['labels'],'total':len(self.index),'targetCount':len(self.targets.rows),
                   'acgnRelease':self.targets.release}

    def _index_sources(self,sources):
        peers=collections.defaultdict(collections.Counter)
        for i,source in enumerate(sources,1):
            r=json.loads(source)
            g,p=sys.intern(r['group']),sys.intern(r['predicate'])
            if r['id']!=i: raise ValueError('Source ordering changed')
            if (i in self.targets.rows) != (r['status'] != 'CORRECT'):
                raise ValueError('CanDis target cohort mismatch')
            self.tasks[g].add(p)
            self.by_group[g].append(i)
            self.by_task[g,p].append(i)
            self.by_predicate[p].append(i)
            status,basis=sys.intern(r['status']),sys.intern(r['basis'])
            self.by_status[status].append(i)
            self.by_basis[basis].append(i)
            if status!='CORRECT':
                self.by_status['FAULT'].append(i)
            if basis!='DEFAULT':
                self.by_basis['REVISED'].append(i)
            body=r['body'].strip()
            # Do not use correctness, oracle or historical trace to choose peers.
            if body and len(body)<500 and r['suffix'].strip()=='}':
                peers[g,p][body]+=1
            text=(r['path']+' '+short(body)+' '+r['prompt']).lower()
            self.index.append((g,p,status,basis,text))
            yield source
        self.peers={task:counts.most_common(18) for task,counts in peers.items()}

    def search(self,q='',group='',predicate='',status='',basis='',page=0,size=24):
        ids=self._matches(short(q).lower(),group,predicate,status,basis)
        start=page*size
        return {'total':len(ids),'page':page,'size':size,'items':[self.preview(i) for i in ids[start:start+size]]}

    @lru_cache(16)
    def _matches(self,q,group,predicate,status,basis):
        # Start with the narrowest ordered list. Cache only IDs across pages.
        pools=[]
        if group and predicate:
            pools.append(self.by_task.get((group,predicate),()))
        elif group:
            pools.append(self.by_group.get(group,()))
        elif predicate:
            pools.append(self.by_predicate.get(predicate,()))
        if status:
            pools.append(self.by_status.get(status,()))
        if basis:
            pools.append(self.by_basis.get(basis,()))
        ids=min(pools,key=len,default=range(1,len(self.raw)))
        if not q and len(pools)<=1:
            return ids
        # An ID may also be a literal substring in a different submission.
        number=q.lstrip('#')
        exact=int(number) if re.fullmatch('[1-9][0-9]{0,4}',number) else None
        if len(pools)<=1:
            return array('I',(i for i in ids if i==exact or q in self.index[i-1][4]))
        matches=array('I')
        for i in ids:
            g,p,s,b,text=self.index[i-1]
            if (not group or group==g) and (not predicate or predicate==p) and (
                    not status or status==s or (status=='FAULT' and s!='CORRECT')) and (
                    not basis or basis==b or (basis=='REVISED' and b!='DEFAULT')) and (
                    not q or q in text or i==exact):
                matches.append(i)
        return matches

    def preview(self,i):
        r=self.row(i)
        return {k:r[k] for k in ('id','path','group','predicate','status','basis')} | {'excerpt':short(r['body'])[:105]}

    @lru_cache(300,typed=True)
    def row(self,i):
        if type(i)!=int or not 1<=i<len(self.raw):raise ValueError('Unknown submission')
        return json.loads(self.raw[i])

    @lru_cache(300)
    def example(self,i):
        x=json.loads(self.examples[i])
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
        for candidate,_ in self.peers.get((r['group'],r['predicate']),()):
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

    def analyze(self,i,encoded):
        self.row(i)  # reject booleans and floats before Python compares cache keys
        return self.jobs.run(self._analyze,i,encoded)

    @lru_cache(32)
    def _analyze(self,i,encoded):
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
        self.row(i)
        if not isinstance(indices,list) or not indices or any(type(k)!=int for k in indices):
            raise ValueError('Invalid candidate selection')
        return self.jobs.run(self._check,i,tuple(indices))

    @lru_cache(64)
    def _check(self,i,indices):
        r=self.case(i)
        menu=self.menu(r)
        if (len(indices)>len(menu) or any(not 0<=k<len(menu) for k in indices)
                or len(set(indices))!=len(indices)):
            raise ValueError('Invalid candidate selection')
        result=self.verifier.call(request(r,bodies=[menu[k][0] for k in indices],check=True,time=r['time']),limit=15)
        if result.get('result') in ('split','different'):
            validate(r['schema'],result['instance'])
        elif result.get('result')!='equivalent':
            raise ValueError('Alloy did not return a completed check.')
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
        self.row(i)
        if not isinstance(instances,list) or not 1<=len(instances)<=128:
            raise ValueError('Invalid list of instances')
        return self.jobs.run(self._review,i,json.dumps(instances,sort_keys=True))

    def _review(self,i,encoded):
        r=self.case(i)
        instances=json.loads(encoded)
        for instance in instances:validate(r['schema'],instance)
        examples=[{'instance':x,'time':r['time']} for x in instances]
        labels=self.worker.call(request(r,examples=examples))['results']
        if any('error' in x for x in labels):raise ValueError('An example violates the model facts.')
        return [x['reference'] for x in labels]
