"""Extract learner-only Alloy syntax occurrences and resolve source offsets.

The JSONL has one row per corpus id, a sha256 of its UTF-8 body and a preorder
list of nodes. Node children are zero-based indexes. start:end and lo:hi are
half-open Python slices into that body for an occurrence and its operator or
name respectively. An implicit or unlocated operator has lo=hi=-1. The types
are coarse Alloy categories (bool, int, relN). Variable slots are local to a
submission. A structure is an opaque occurrence with no editable token, e.g.
because Alloy folded a join to none. An empty body has no occurrences.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT/'.cache/tree'
CORPUS = ROOT/'data/corpus.jsonl.gz'
TREE = ROOT/'data/studio-trees.jsonl.gz'
REPORT = ROOT/'data/studio-trees.json'
JAVA = ROOT/'tools/StudioTree.java'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def pack(item):
    return json.dumps(item, ensure_ascii=False, separators=(',',':'), sort_keys=True).encode()


def corpus():
    with gzip.open(CORPUS) as stream:
        for i,item in enumerate(map(json.loads,stream),1):
            prefix, body, suffix = (item[s] for s in ('prefix','body','suffix'))
            source = prefix+body+suffix
            # Use only the declarations, submission and local helpers. The
            # fixed corpus uses ASCII, so JVM code units are Python characters.
            if item['id'] != i or not source.isascii() or re.search(r'\binv\d+c\b',source):
                raise ValueError(f'Unexpected learner module at {i}')
            raw = pack(dict(source=source, offset=len(prefix), length=len(body) if body.strip() else 0,
                            predicate=item['predicate']))
            yield i, body, raw


def parse(chunk):
    with tempfile.TemporaryDirectory() as workspace:
        opts = ['java','-Xmx250m','-XX:+UseSerialGC','-XX:ActiveProcessorCount=2',
                '-Djava.io.tmpdir='+workspace, '-Dorg.slf4j.simpleLogger.defaultLogLevel=error',
                '-cp', 'lib/*:.cache/tree', 'StudioTree']
        result = subprocess.run(opts, cwd=ROOT, input=b'\n'.join(chunk)+b'\n',
                                stdout=subprocess.PIPE, check=True)
        return dict(zip(map(digest,chunk),result.stdout.splitlines(),strict=True))


def provenance():
    inputs=[JAVA,*sorted((ROOT/'lib').glob('*.jar'))]
    return {str(path.relative_to(ROOT)):digest(path.read_bytes()) for path in inputs}


def extract(jobs):
    CACHE.mkdir(exist_ok=True,parents=True)
    subprocess.run(['javac','-encoding','UTF-8','-cp','lib/*','-d',str(CACHE),str(JAVA)],
                   cwd=ROOT,check=True)
    modules = list(dict.fromkeys(raw for i,b,raw in corpus()))
    print('Distinct learner modules', len(modules),flush=True)
    results = {}
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for item in pool.map(parse, [modules[k::jobs] for k in range(jobs)]):
            results.update(item)
            print('Resolved',len(results),flush=True)
    with gzip.open(CACHE/'raw.gz','wb',compresslevel=1) as dst:
        dst.write(pack(provenance())+b'\n')
        for key, nodes in sorted(results.items()):
            dst.write(key.encode()+b' '+nodes+b'\n')


def raw_data():
    with gzip.open(CACHE/'raw.gz') as src:
        meta = json.loads(next(src))
        if meta != provenance():
            raise ValueError('Stale parser output')
        return {key.decode():nodes for key,nodes in (line.split(b' ',1) for line in src)}


DELIMS = re.compile(r'/\*.*?\*/|//[^\n]*|--[^\n]*|"(?:\\.|[^"\\])*"|[()[\]{}]',re.S)
NEG = re.compile(r'(?:!|not)\s*(?:in|=|<=|>=|=<|<|>)')
ARROW = re.compile(r'(?:(?:one|some|lone|set)\s*)?->(?:\s*(?:one|some|lone|set)\b)?')
ALIAS = {'!':'not','=>':'implies','<=>':'iff','&&':'and','||':'or','=<':'<=',
         'notin':'!in','not=':'!=','{':'comprehension'}


def normalize(body,raw):
    if isinstance(raw,dict):
        raise ValueError(raw)
    if not raw:
        if body.strip():
            raise ValueError('Nonempty body has no syntax tree')
        return []
    stack, pairs = [], []
    for m in DELIMS.finditer(body):
        if m[0] in '([{':
            stack.append(m.start())
        elif m[0] in ')]}':
            pairs.append((stack.pop(),m.start()))
    if stack:
        raise ValueError('Unmatched source delimiters')
    nodes = []
    def walk(index):
        n=raw[index]
        lo,hi=n['lo'],n['hi']
        op,kind=n['op'],n['kind']
        if kind=='unary' and op=='one' and body[lo:hi]!='one':
            return walk(n['children'][0])
        j=len(nodes)
        nodes.append(n)
        a,b=n['start'],n['end']
        # Synthetic typed none products or implicit true bodies can have
        # no source location. Keep their closest located parent opaque.
        if any(raw[i]['start']==raw[i]['end']==-1 for i in n['children']):
            n.update(kind='structure',op='',children=[])
            kind,op,lo,hi='structure','',-1,-1
        sub=n['children']=[walk(i) for i in n['children']]
        if kind=='let':
            match=re.search(r'\blet\s*$',body[:nodes[sub[0]]['start']])
            if match:
                lo=match.start()
                hi=lo+3
                a=min(a,lo)
        for k in sub:
            a=min(a,nodes[k]['start'])
            b=max(b,nodes[k]['end'])
        for left,right in pairs:
            if left<a<=right<b:
                a=left
            if a<=left<b<=right:
                b=right+1
        n['start'],n['end']=a,b=max(a,0),min(b,len(body))
        if a>=b:
            raise ValueError(f'Empty occurrence {n}')
        if 'name' in n:
            label=n['name'].removeprefix('this/')
            if body[lo:hi]==label or label.endswith('/'+body[lo:hi]):
                n['name']=body[lo:hi]
            else:
                if kind not in ('constant','reference'):
                    raise ValueError(f'Unresolved symbol {n}')
                n.pop('name')
                n['kind']='structure'
                lo=hi=-1
        else:
            n['op']=op='disj' if op=='disjoint' else ALIAS.get(op,op)
            if lo>=0 and kind=='binary' and (op.startswith('!') or '->' in op):
                m=(NEG if op.startswith('!') else ARROW).match(body,lo)
                if m:
                    hi=m.end()
            if op=='disj' and body.startswith('disj',lo):
                hi=lo+4
            token=''.join(body[lo:hi].split())
            if '->' in token:
                token=token.removeprefix('set').removesuffix('set')
            actual=ALIAS.get(token,token)
            if actual!=op and not (kind=='ite' and actual=='implies'):
                lo=hi=-1
        if not a<=lo<hi<=b:
            lo=hi=-1
        n['lo'],n['hi']=lo,hi
        return j
    walk(0)
    validate(body,nodes)
    return nodes


def validate(body,nodes):
    slots={}
    for j,n in enumerate(nodes):
        lo,hi=n['lo'],n['hi']
        a,b=n['start'],n['end']
        if not (0<=a<b<=len(body) and (lo==hi==-1 or a<=lo<hi<=b)):
            raise ValueError(f'Invalid occurrence {n}')
        if 'name' in n and body[lo:hi]!=n['name']:
            raise ValueError(f'Invalid token {n}')
        if n['kind']=='variable':
            if n['declaration']:
                if n['slot'] in slots:
                    raise ValueError(f'Duplicate binder {n}')
                slots[n['slot']]=n['name']
            if slots.get(n['slot'])!=n['name']:
                raise ValueError(f'Unresolved binder {n}')
        last=a
        for k in sorted(n['children'],key=lambda i:nodes[i]['start']):
            child=nodes[k]
            start,end=child['start'],child['end']
            if k<=j or not last<=start<end<=b or max(lo,start)<min(hi,end):
                raise ValueError(f'Invalid child {child} of {n}')
            last=end


def export():
    raw=raw_data()
    computed={}
    kinds,ops,hidden=Counter(),Counter(),Counter()
    opaque=[]
    empty=0
    tmp=TREE.with_suffix('.tmp')
    with tmp.open('wb') as z,gzip.GzipFile(filename='',fileobj=z,mode='wb',mtime=0,compresslevel=4) as dst:
        for i,body,req in corpus():
            key=digest(req)
            if key not in computed:
                try:
                    nodes=normalize(body,json.loads(raw[key]))
                except Exception:
                    print(i,repr(body))
                    raise
                computed[key]=(pack(nodes),Counter(n['kind'] for n in nodes),
                    Counter(n['op'] for n in nodes if n['op']),
                    Counter(n['op'] for n in nodes if n['op'] and n['lo']==-1),
                    bool(nodes and nodes[0]['kind']=='structure'))
            encoded,ks,os,hs,opaque_root=computed[key]
            if opaque_root:
                opaque.append(i)
            if not ks:
                empty+=1
            kinds.update(ks)
            ops.update(os)
            hidden.update(hs)
            dst.write(b'{"id":%d,"sha256":"%s","nodes":%s}\n'%(i,digest(body.encode()).encode(),encoded))
    if i!=61598:
        raise ValueError('Expected all 61,598 paired submissions')
    tmp.replace(TREE)
    report=dict(rows=i,modules=len(computed),empty=empty,opaqueRoots=opaque,
        kinds=kinds,operators=ops,implicitOrUnlocated=hidden,
        sha256={str(p.relative_to(ROOT)):digest(p.read_bytes()) for p in
             [TREE,CORPUS,JAVA,Path(__file__).resolve(),*sorted((ROOT/'lib').glob('*.jar'))]})
    REPORT.write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
    print(report)


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--jobs',type=int,default=4)
    cli.add_argument('--reuse',action='store_true',help='reuse matching local raw parser cache')
    opts=cli.parse_args()
    if opts.jobs<=0:
        cli.error('--jobs must be positive')
    if not opts.reuse:
        extract(opts.jobs)
    export()
