"""Check v3.8 target patches against the supplied examples and bounded exercise."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
import gzip
import hashlib
import json
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import threading
import time
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from recovery import Targets, patch_source

DATA = ROOT / 'data'
FILES = ('targets.json.gz', 'corpus.jsonl.gz', 'examples.jsonl.gz')


def hashes():
    return {'data/' + name: hashlib.sha256((DATA / name).read_bytes()).hexdigest() for name in FILES}


class Context(NamedTuple):
    source: str
    predicate: str
    scope: int
    bitwidth: int
    time: int


def collect():
    """Share solver work only for identical patched modules and settings."""
    targets = Targets()
    primary = defaultdict(list)
    groups = {}
    labels = Counter()
    with gzip.open(DATA / FILES[1]) as corpus, gzip.open(DATA / FILES[2]) as examples:
        for i, (raw, line) in enumerate(zip(corpus, examples, strict=True), 1):
            row, pair = json.loads(raw), json.loads(line)
            if not (row['id'] == i == pair['id']):
                raise ValueError(f'Misaligned case {i}')
            if row['status'] == 'CORRECT':
                if i in targets.rows:
                    raise ValueError(f'Control {i} has a repair target')
                continue
            labels[row['status']] += 1
            _, ids = targets.rows[i]
            settings = row['predicate'], row['scope'], row['bitwidth'], pair['time']
            patched = patch_source(row, targets.refs[ids[0]])
            primary[Context(patched, *settings)].append(line)
            # Within a group the only varying text is the body we overwrite.
            suffix = row['source'][len(row['prefix']) + len(row['body']):]
            _, winners = groups.setdefault((row['prefix'], suffix, settings), (row, Counter()))
            winners.update(ids)
    counts = Counter()
    refs = defaultdict(set)
    for (_, _, settings), (row, winners) in groups.items():
        for rid, n in winners.items():
            key = Context(patch_source(row, targets.refs[rid]), *settings)
            counts[key] += n
            refs[key].add(rid)
    if (i != 61598 or sum(labels.values()) != 42820 or sum(counts.values()) != 1106192
            or not primary.keys() <= counts.keys()):
        raise ValueError('Incomplete target coverage')
    return primary, counts, refs, labels


local = threading.local()
processes = []


def verify(key, seconds, examples=None, solver=''):
    """With no example batch, search for a disagreement at this observation."""
    if not hasattr(local, 'proc') or local.proc.poll() is not None:
        # Alloy writes parsed modules to temporary files, including on timeout.
        work = tempfile.TemporaryDirectory(prefix='aod-targets-')
        local.proc = subprocess.Popen(
            ['java', '-Xmx390m', '-XX:+UseSerialGC', '-XX:ActiveProcessorCount=2',
             '-Djava.io.tmpdir=' + work.name,
             '-Dorg.slf4j.simpleLogger.defaultLogLevel=error', '-cp', 'lib/*:.cache/classes',
             'VerifyTargets'], cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        processes.append((local.proc, work))
    p = local.proc
    solve = examples is None
    req = dict(key._asdict(), examples=examples or [], solve=solve, solver=solver)
    try:
        p.stdin.write(json.dumps(req).encode() + b'\n')
        p.stdin.flush()
        if not select.select([p.stdout], [], [], seconds)[0]:
            p.kill()
            p.wait()
            return {'status': 'timeout'}
        reply = json.loads(p.stdout.readline())
        if reply['status'] == 'ok' and (reply['solved'] != solve or reply['checked'] != len(req['examples'])):
            raise ValueError('Incomplete verification response')
        return reply
    except (ValueError, OSError) as exc:
        p.kill()
        p.wait()
        raise RuntimeError(f'Check ./compile.sh and JVM logs for {key.predicate}') from exc


def replay(key, lines):
    pairs = list(map(json.loads, lines))
    examples = [dict(instance=p[side], time=p['time']) for p in pairs for side in ('original', 'edited')]
    reply = verify(key, 20, examples)
    if reply['status'] != 'ok':
        raise ValueError(f'Endpoint failure in {[p["id"] for p in pairs]}: {reply}')
    return len(examples)


def bounded(key, seconds):
    result = verify(key, seconds)
    if result['status'] not in ('ok', 'different'):
        # A timeout leaves the comparison unresolved. Still check the actual patched source.
        parsed = verify(key, 15, [])
        if parsed['status'] != 'ok':
            raise ValueError(f'Patch failed type checking for {key.predicate}: {parsed}')
    return result


def summarize(digests, labels, primary, counts, refs, results, timeout, tie_timeout, retries):
    report = dict(sha256=digests, labels=labels, submissions=sum(labels.values()),
                  primaryContexts=len(primary), allContexts=len(counts),
                  minimumPairs=sum(counts.values()), endpoints=2 * sum(labels.values()),
                  typecheckedContexts=len(counts), initialSolver='sat4j', retries=retries,
                  primaryTimeoutSeconds=timeout, otherTimeoutSeconds=tie_timeout,
                  primaryBySubmission=Counter(), primaryByContext=Counter(),
                  allByPair=Counter(), allByContext=Counter(), diagnostics=[])
    for key in counts:
        result = results[key]
        status = result['status']
        if key in primary:
            report['primaryBySubmission'][status] += len(primary[key])
            report['primaryByContext'][status] += 1
        report['allByPair'][status] += counts[key]
        report['allByContext'][status] += 1
        if status != 'ok':
            issue = dict(referenceIds=sorted(refs[key]), predicate=key.predicate,
                         scope=key.scope, bitwidth=key.bitwidth, time=key.time,
                         sourceSha256=hashlib.sha256(key.source.encode()).hexdigest(),
                         primaryCases=[json.loads(line)['id'] for line in primary.get(key, [])],
                         pairs=counts[key], result=result)
            report['diagnostics'].append(issue)
    if hashes() != digests:
        raise ValueError('Data changed during replay')
    report['diagnostics'].sort(key=lambda x: (x['referenceIds'], x['scope'], x['bitwidth'], x['time']))
    temp = DATA / 'targets-replay.tmp'
    temp.write_text(json.dumps(report, sort_keys=True, indent=2) + '\n')
    temp.replace(DATA / 'targets-replay.json')
    print(report['primaryBySubmission'], report['allByContext'], flush=True)
    return not report['diagnostics']


def audit(pool, args):
    start = time.monotonic()
    digests = hashes()
    primary, counts, refs, labels = collect()
    print(len(primary), 'primary contexts,', len(counts), 'contexts including ties', flush=True)
    retries = []
    if args.retry:
        previous = json.loads((DATA / 'targets-replay.json').read_text())
        if (previous['sha256'] != digests or previous['endpoints'] != 85640 or
                previous['typecheckedContexts'] != len(counts)):
            raise ValueError('Retry requires a matching completed replay')
        timeout, tie_timeout = previous['primaryTimeoutSeconds'], previous['otherTimeoutSeconds']
        retries = previous.get('retries', [])
        contexts = {(hashlib.sha256(k.source.encode()).hexdigest(), *k[1:]): k for k in counts}
        results = {k: {'status': 'ok'} for k in counts}
        for item in previous['diagnostics']:
            k = contexts[item['sourceSha256'], item['predicate'], item['scope'], item['bitwidth'], item['time']]
            if item['referenceIds'] != sorted(refs[k]) or item['pairs'] != counts[k]:
                raise ValueError('Mismatched target diagnostics')
            results[k] = item['result']
        if (Counter(r['status'] for r in results.values()) != previous['allByContext'] or
                Counter(results[k]['status'] for k in primary) != previous['primaryByContext']):
            raise ValueError('Incomplete target diagnostics')
        pending = sorted((k for k in counts if results[k]['status'] == 'timeout'),
                         key=lambda k: k not in primary)
        jobs = {pool.submit(verify, k, args.timeout if k in primary else args.tie_timeout,
                            solver=args.retry): k for k in pending}
        attempts = []
        for f in as_completed(jobs):
            k = jobs[f]
            results[k] = f.result()
            attempt = dict(referenceIds=sorted(refs[k]), scope=k.scope, bitwidth=k.bitwidth,
                           time=k.time, status=results[k]['status'],
                           seconds=args.timeout if k in primary else args.tie_timeout)
            print('Retry', args.retry, attempt, flush=True)
            attempts.append(attempt)
        retries.append(dict(solver=args.retry, attempts=sorted(attempts, key=lambda a: a['referenceIds'])))
    else:
        timeout, tie_timeout = args.timeout, args.tie_timeout
        pending = [pool.submit(replay, key, rows[i:i+32])
                   for key, rows in primary.items() for i in range(0, len(rows), 32)]
        endpoints = sum(f.result() for f in as_completed(pending))
        if endpoints != sum(labels.values()) * 2:
            raise ValueError('Incomplete pair replay')
        print(endpoints, 'primary endpoints verified', flush=True)
        # Start the primary repairs first, then use free workers to check the remaining minima.
        order = [*primary, *(k for k in counts if k not in primary)]
        jobs = {pool.submit(bounded, k, timeout if k in primary else tie_timeout): k for k in order}
        results = {}
        for n, f in enumerate(as_completed(jobs), 1):
            key = jobs[f]
            results[key] = f.result()
            if results[key]['status'] != 'ok':
                print('Check', sorted(refs[key]), key[1:], results[key]['status'], flush=True)
            if n % 500 == 0 or n == len(jobs):
                print(n, 'contexts checked in', round(time.monotonic() - start, 1), 'seconds', flush=True)
    return summarize(digests, labels, primary, counts, refs, results, timeout, tie_timeout, retries)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('-j', type=int, default=4)
    parser.add_argument('--timeout', type=int, default=30, help='Seconds per primary solve')
    parser.add_argument('--tie-timeout', type=int, default=4, help='Seconds per other solve')
    parser.add_argument('--retry', choices=['glucose', 'minisat', 'sat4j'],
                        help='Retry only timeouts in the existing replay with this solver')
    args = parser.parse_args()
    try:
        with ThreadPoolExecutor(args.j) as pool:
            ok = audit(pool, args)
    finally:
        for proc, work in processes:
            proc.stdin.close()
            proc.wait()
            proc.stdout.close()
            work.cleanup()
    sys.exit(0 if ok else 1)
