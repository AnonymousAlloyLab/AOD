"""Replay current CanDis targets, including ties, with the published AOD verifier."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
import gzip
import hashlib
import json
import sys

# The original CLI is checksum-pinned to the v3.8 study and its pair count.
# Reuse its Java protocol, bounds, timeout handling and report format.
import verify_targets as checker
from recovery import DATA, Targets, patch_source


def collect():
    targets = Targets()
    primary, refs = defaultdict(list), defaultdict(set)
    counts, labels = Counter(), Counter()
    with gzip.open(DATA / 'corpus.jsonl.gz') as corpus, gzip.open(DATA / 'examples.jsonl.gz') as examples:
        for i, (raw, line) in enumerate(zip(corpus, examples, strict=True), 1):
            row, pair = json.loads(raw), json.loads(line)
            if not (row['id'] == i == pair['id']) or (i in targets.rows) != (row['status'] != 'CORRECT'):
                raise ValueError(f'Misaligned case {i}')
            if i not in targets.rows:
                continue
            labels[row['status']] += 1
            for rank, rid in enumerate(targets.rows[i][1]):
                source = patch_source(row, targets.refs[rid])
                key = checker.Context(source, row['predicate'], row['scope'], row['bitwidth'], pair['time'])
                counts[key] += 1
                refs[key].add(rid)
                if rank == 0:
                    primary[key].append(line)
    if i != 61598 or sum(labels.values()) != len(targets.rows) or sum(counts.values()) != targets.minimum_pairs:
        raise ValueError('Incomplete target coverage')
    return primary, counts, refs, labels


def resume(hashes, primary, counts, refs, labels):
    """Restore the per-context results only for an exact replay of these inputs."""
    report = json.loads((DATA / 'targets-replay.json').read_bytes())
    if (report['sha256'] != hashes or report['labels'] != labels or
            report['endpoints'] != 2 * sum(labels.values()) or
            report['typecheckedContexts'] != len(counts) or
            report['minimumPairs'] != sum(counts.values())):
        raise ValueError('Retry requires a matching completed replay')
    index = {(hashlib.sha256(k.source.encode()).hexdigest(), *k[1:]): k for k in counts}
    results = {k: {'status': 'ok'} for k in counts}
    for item in report['diagnostics']:
        k = index.pop((item['sourceSha256'], item['predicate'], item['scope'], item['bitwidth'], item['time']))
        if item['referenceIds'] != sorted(refs[k]) or item['pairs'] != counts[k]:
            raise ValueError('Mismatched target diagnostics')
        results[k] = item['result']
    if (Counter(r['status'] for r in results.values()) != report['allByContext'] or
            Counter(results[k]['status'] for k in primary) != report['primaryByContext']):
        raise ValueError('Incomplete target diagnostics')
    return results, report['retries']


def check_endpoints(pool, primary, labels):
    batches = [pool.submit(checker.replay, key, rows[i:i+32])
               for key, rows in primary.items() for i in range(0, len(rows), 32)]
    endpoints = sum(job.result() for job in as_completed(batches))
    if endpoints != 2 * sum(labels.values()):
        raise ValueError('Incomplete endpoint replay')
    print(endpoints, 'primary endpoints verified', flush=True)


def audit(pool, retry):
    hashes = checker.hashes()
    primary, counts, refs, labels = collect()
    print(len(primary), 'primary contexts,', len(counts), 'including ties', flush=True)
    # Reuse the study's solve budgets, with an optional longer pass on timeouts.
    if retry:
        results, retries = resume(hashes, primary, counts, refs, labels)
        passes = [(retry, 60, 35)]
    else:
        check_endpoints(pool, primary, labels)
        results, retries = {}, []
        passes = [('sat4j', 30, 4), ('glucose', 60, 9), ('minisat', 40, 10)]
    pending = sorted((k for k in counts if k not in results or results[k]['status'] == 'timeout'),
                     key=lambda k: k not in primary)
    for solver, main, tie in passes:
        if not pending:
            break
        initial = not retry and solver == 'sat4j'
        jobs = {}
        for key in pending:
            seconds = main if key in primary else tie
            job = (pool.submit(checker.bounded, key, seconds) if initial else
                   pool.submit(checker.verify, key, seconds, solver=solver))
            jobs[job] = key
        for n, job in enumerate(as_completed(jobs), 1):
            results[jobs[job]] = job.result()
            if n % 1000 == 0 or n == len(jobs):
                print(solver, n, 'of', len(jobs), 'contexts', flush=True)
        if not initial:
            attempts = [dict(referenceIds=sorted(refs[k]), scope=k.scope, bitwidth=k.bitwidth,
                             time=k.time, status=results[k]['status'], seconds=main if k in primary else tie)
                        for k in pending]
            retries.append(dict(solver=solver, attempts=sorted(attempts, key=lambda a: a['referenceIds'])))
        pending = [k for k in pending if results[k]['status'] == 'timeout']
    return checker.summarize(hashes, labels, primary, counts, refs, results, 30, 4, retries)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('-j', type=int, default=4, help='parallel Alloy workers')
    parser.add_argument('--retry', choices=('glucose', 'minisat', 'sat4j'),
                        help='retry remaining timeouts with longer tie checks')
    args = parser.parse_args()
    try:
        with ThreadPoolExecutor(args.j) as pool:
            ok = audit(pool, args.retry)
    finally:
        for proc, work in checker.processes:
            proc.stdin.close()
            proc.wait()
            proc.stdout.close()
            work.cleanup()
    sys.exit(0 if ok else 1)
