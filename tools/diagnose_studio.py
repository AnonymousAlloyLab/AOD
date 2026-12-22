"""Replay unknown Studio votes with exception logging in a temporary Experiment.

Run after collecting the final dialogues. --sample N reads complete cache lines
for a diagnostic test only. Candidate indices refer to the zero-based raw menu,
before typechecking, unknown-vote exclusion, and the two-example filter.
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import csv
import gzip
import io
import json
from pathlib import Path
import select
import subprocess
import tempfile

import oracle
from oracle import ROOT, digest, pack, require
from run_studio import CACHE, RESULTS, catalog, plan
from studio_mutations import legacy

PRIOR = ROOT/'results/mutations-v38'
EXPERIMENT = '7bcb05d7e9c4854b6b8a136766d2f55d2033b863845944216b1487dd5d598659'


def instrument(directory):
    """Retain native evaluation, control flow, cache policy and '?' fallback."""
    src = (ROOT/'src/Experiment.java').read_bytes()
    require(digest(src) == EXPERIMENT, 'Unexpected Experiment source')
    text = src.decode()
    edits = [
        ('StringBuilder bits=new StringBuilder();',
         'StringBuilder bits=new StringBuilder(); JSONArray failures=new JSONArray();'),
        ("catch(Exception e){value='?';}",
         """catch(Exception e){value='?';
             failures.put(new JSONArray().put(use.get(i)).put(e.getClass().getName()));}"""),
        ('.put("bits",bits.toString());', '.put("bits",bits.toString()).put("failures",failures);')]
    for before, after in edits:
        require(text.count(before) == 1, 'Instrumentation anchor changed')
        text = text.replace(before, after)
    copy = directory/'Experiment.java'
    copy.write_text(text, encoding='utf-8')
    others = sorted(p for p in (ROOT/'src').glob('*.java') if p.name != copy.name)
    subprocess.run(['javac','-J-XX:ActiveProcessorCount=2','-encoding','UTF-8','-cp','lib/*',
                    '-d',directory,copy,*others], cwd=ROOT, check=True)
    return digest(copy.read_bytes())


def evaluate(worker, request, seconds):
    worker.stdin.write(pack(request).encode()+b'\n')
    worker.stdin.flush()
    if not select.select([worker.stdout], [], [], seconds)[0]:
        raise TimeoutError('Diagnostic replay timed out')
    response = json.loads(worker.stdout.readline())
    require('error' not in response, response)
    return response


def unknowns(response, count):
    """Check every logged exception against the exact slot of its '?' vote."""
    use = response['use']
    require(all(0 <= k < count for k in use), 'Invalid raw menu index')
    failures = defaultdict(set)
    phases = Counter()
    for j, value in enumerate(response['results']):
        if 'error' in value:
            require(value == {'error':'facts'} and j >= 2, 'Unexpected skipped example')
            continue
        order = use if j < 2 else [use[k] for k in response['kept']]
        bits = value['bits']
        require(set(bits) <= set('01?'), 'Invalid vote')
        missing = [idx for idx,bit in zip(order,bits,strict=True) if bit == '?']
        require(missing == [idx for idx,_ in value['failures']], 'Exception log mismatch')
        for idx, name in value['failures']:
            failures[idx].add(name)
            phases[('before','after')[j] if j < 2 else 'bank'] += 1
    return failures, phases


def check_votes(worker, row, request, trace, seconds):
    i = trace['id']
    menu = request['bodies']
    response = evaluate(worker,request,seconds)
    votes = oracle.votes(row, request, response)
    for key, result in votes.items():
        if key != 'steps':
            require(result == trace[key], (i,'Changed replay',key))
    failures, phases = unknowns(response,len(menu))
    require(len(failures) == trace['excludedUnknown'] and
            [k for k in response['use'] if k not in failures] == trace['use'],
            (i,'Wrong exclusion mask'))
    return response['use'], failures, phases


def replay(worker, trace, baseline, seconds):
    i = trace['id']
    row = oracle.cat.case(i)
    request = oracle.prepare(row)
    prefix = legacy(row['body'])
    n = len(prefix)
    require(request['bodies'][:n] == prefix and n == baseline['proposed'], (i,'Different legacy prefix'))
    use, failures, phases = check_votes(worker,row,request,trace,seconds)
    prior_use, prior_errors = baseline['use'], {}
    if baseline['excludedUnknown']:
        # Rebuild the original mask before exclusion, without sharing concrete
        # vote memo entries across arms. The recorded mask alone lacks these ids.
        old = dict(request, bodies=prefix)
        old.pop('environment',None)
        prior_use, prior_errors, _ = check_votes(worker,row,old,baseline,seconds)
    require({idx:names for idx,names in failures.items() if idx<n} == prior_errors,
            (i,'Changed unknown legacy votes'))
    require([k for k in use if k < n] == prior_use and
            [k for k in trace['use'] if k < n] == baseline['use'], (i,'Changed legacy mask'))
    width = len(baseline['use'])
    for field in ('before','after'):
        require(trace[field][:width] == baseline[field], (i,'Changed legacy pair votes'))
    for a,b in zip(baseline['bank'],trace['bank'],strict=True):
        require(a == {**b,'bits':b['bits'][:width]}, (i,'Changed legacy bank votes'))
    require(all(baseline[k] == trace[k] for k in ('labels','bankSha256')), (i,'Different examples'))
    return [(i,idx,'|'.join(sorted(names))) for idx,names in sorted(failures.items())], phases, n


def traces(folder, sample):
    if sample:
        for path in sorted(folder.glob('*.jsonl')):
            with path.open('rb') as src:
                for line in src:
                    if line.endswith(b'\n'):
                        yield json.loads(line)
    else:
        with gzip.open(folder/'dialogues.jsonl.gz') as src:
            yield from map(json.loads,src)


def checked_inputs(folder, sample):
    meta = json.loads((folder/'inputs.json').read_bytes())
    expected = plan()
    require(all(meta.get(k) == v for k,v in expected.items()), 'Studio run inputs changed')
    hashes = {'inputs.json':digest((folder/'inputs.json').read_bytes()),
              'tools/diagnose_studio.py':digest(Path(__file__).read_bytes()),
              'src/Experiment.java':EXPERIMENT}
    if not sample:
        hashes['dialogues.jsonl.gz'] = digest((folder/'dialogues.jsonl.gz').read_bytes())
        require(hashes['dialogues.jsonl.gz'] == meta['dialoguesSha256'], 'Changed dialogues')
    prior = (PRIOR/'inputs.json').read_bytes()
    hashes['results/mutations-v38/inputs.json'] = digest(prior)
    require(digest(prior) == expected['mutationsInputs'], 'Unmatched baseline inputs')
    prior_hash = digest((PRIOR/'dialogues.jsonl.gz').read_bytes())
    require(prior_hash == json.loads(prior)['dialoguesSha256'], 'Unmatched baseline dialogues')
    hashes['results/mutations-v38/dialogues.jsonl.gz'] = prior_hash
    return hashes, meta['evaluate']


def run(sample,jobs):
    folder = CACHE if sample else RESULTS
    dest = ROOT/'.cache/studio-diagnostics' if sample else RESULTS
    hashes, seconds = checked_inputs(folder,sample)
    oracle.cat = catalog()
    seen = set()
    affected = {}
    for trace in traces(folder,sample):
        i = trace['id']
        require(i in oracle.cat.targets.rows and i not in seen, (i,'Unexpected or duplicate id'))
        seen.add(i)
        require(type(trace['excludedUnknown']) is int and trace['excludedUnknown'] >= 0,
                (i,'Invalid exclusion count'))
        if trace['excludedUnknown']:
            affected[i] = trace
            if sample and len(affected) == sample:
                break
    if sample:
        require(affected, 'No complete examples with excluded predictions in cache')
    else:
        require(seen == oracle.cat.targets.rows.keys(), 'Incomplete v3.8 cohort')
    prior = {}
    for t in traces(PRIOR,False):
        if t['id'] in seen and t['excludedUnknown']:
            require(t['id'] in affected, (t['id'],'Disappearing legacy exclusions'))
        if t['id'] in affected:
            prior[t['id']] = t
    require(prior.keys() == affected.keys(), 'Missing prior traces')
    print('Replaying',len(affected),'affected submissions of',len(seen),'scanned',flush=True)
    rows = []
    phases = Counter()
    legacy_classes, studio_classes = Counter(), Counter()
    with tempfile.TemporaryDirectory(prefix='aod-diagnose-') as tmp:
        instrumented = instrument(Path(tmp))
        def shard(ids):
            with tempfile.TemporaryDirectory(prefix='aod-votes-') as work:
                cmd = ['java','-Xmx280m','-XX:+UseSerialGC','-XX:ActiveProcessorCount=2',
                       '-Djava.io.tmpdir='+work, '-Dfile.encoding=UTF-8',
                       '-Dorg.slf4j.simpleLogger.defaultLogLevel=error','-cp','lib/*:'+tmp,'Experiment']
                with subprocess.Popen(cmd,cwd=ROOT,stdin=subprocess.PIPE,stdout=subprocess.PIPE) as worker:
                    try:
                        return [replay(worker,affected[i],prior[i],seconds) for i in ids]
                    finally:
                        worker.kill()
        ids = sorted(affected)
        with ThreadPoolExecutor(jobs) as pool:
            for results in pool.map(shard,[ids[k::jobs] for k in range(jobs)]):
                for details, counts, prefix in results:
                    rows.extend(details)
                    phases.update(counts)
                    for _,idx,name in details:
                        (legacy_classes if idx < prefix else studio_classes)[name] += 1
                print(len(rows),'excluded candidates verified',flush=True)
        rows.sort()
    require(len(rows) == sum(t['excludedUnknown'] for t in affected.values()), 'Count mismatch')
    output = io.StringIO()
    writer = csv.writer(output,lineterminator='\n')
    writer.writerow(('id','candidateIndex','exceptionClass'))
    writer.writerows(rows)
    data = output.getvalue().encode()
    hashes['exclusions.csv'] = digest(data)
    result = dict(mode='sample' if sample else 'complete', rows=len(seen), withUnknown=len(affected),
                  excludedUnknown=len(rows), legacyExcluded=legacy_classes.total(),
                  legacyWithUnknown=sum(t['excludedUnknown'] > 0 for t in prior.values()),
                  studioWithUnknown=sum(t['excludedUnknown'] > prior[i]['excludedUnknown']
                                        for i,t in affected.items()),
                  studioExcluded=studio_classes.total(), newLegacyExcluded=0,
                  legacyByClass=legacy_classes, studioByClass=studio_classes,
                  byClass=Counter(name for _,_,name in rows), exceptionVotes=phases,
                  candidateIndex='Zero-based raw proposal index. Multiple classes are joined by |.',
                  affectedTracesSha256=digest(pack([affected[i] for i in sorted(affected)]).encode()),
                  instrumentedExperimentSha256=instrumented,sha256=hashes)
    dest.mkdir(exist_ok=True,parents=True)
    (dest/'exclusions.csv').write_bytes(data)
    (dest/'exclusions.json').write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
    print('Verified',len(rows),'excluded candidates',dict(result['byClass']),flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sample',type=int,help='Replay up to N affected cache entries, writing only in .cache')
    parser.add_argument('-j','--jobs',type=int,default=1)
    args = parser.parse_args()
    if args.sample is not None and args.sample <= 0:
        parser.error('--sample must be positive')
    run(args.sample,args.jobs)
