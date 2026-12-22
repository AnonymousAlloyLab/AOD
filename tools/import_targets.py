"""Import every v3.8 CanDis minimum, checking both score vectors and the study index."""
import argparse
import csv
import gzip
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from recovery import DATA, patch_source, sections
from study import tokens

PINS = {
    'ranking-scores.jsonl.gz': '106a6b1a8b4dc05af2997cfe5685c98e5757312118567254a7f1bf81b54abceb',
    'inputs/references.jsonl.gz': 'b3582937fad909d73116cb1b85b01e4309abab238b97e86bab777f05708f0a9d',
    'nearest-distances.csv.gz': '24c669d678257b9630b6cb4ea34254a24a3a734127ba2a07e286dc39619a1aca',
    'ast-identical-cross-file.csv': '19935c412c017d3e6ddba468edc3c629bc108c231204e80cc9df841f5f97aace',
    'nearest.csv.gz': 'fbf678bfc728a45f42ce8e56f4a1b030dd7531b29d7ba47c68c39f7d2dac6f5a',
    'references.csv': '6acce6e4303d809fe7b0fe68c32c308cd43b021e4890404b0455a5334a45d187',
}


def sha(content):
    return hashlib.sha256(content).hexdigest()


def require(ok, what):
    if not ok:
        raise ValueError('Invalid v3.8 evidence: ' + str(what))


def read(path):
    opener = gzip.open if path.suffix == '.gz' else open
    with opener(path, 'rt', encoding='utf8', newline='') as f:
        yield from (csv.DictReader(f) if '.csv' in path.name else map(json.loads, f))


def build(headline, evidence):
    files = {k: (evidence if k in ('nearest.csv.gz', 'references.csv') else headline) / k for k in PINS}
    for name, path in files.items():
        require(sha(path.read_bytes()) == PINS[name], path)
    corpus = {}
    environments = {}
    faults = set()
    for r in read(DATA / 'corpus.jsonl.gz'):
        del r['trace'], r['prompt']
        p, task = r['path'], (r['group'], r['predicate'])
        require(p not in corpus and r['id'] == len(corpus) + 1 and
                sha(r['source'].encode()) == r['sha256'] and
                r['source'].startswith(r['prefix'] + r['body']), p)
        support, grading = sections(r)
        fixed = r['prefix'], grading
        require(environments.setdefault(task, fixed) == fixed, p)
        corpus[p] = r
        if r['status'] != 'CORRECT':
            faults.add(p)
    require((len(corpus), len(faults), len(environments)) == (61598, 42820, 181), 'corpus')
    with gzip.open(DATA / 'study.json.gz') as f:
        archive = json.load(f)
    refs, pools, lookup, keys = [], defaultdict(set), {}, {}
    ref_tokens = []
    for ref, index in zip(read(files['inputs/references.jsonl.gz']), read(files['references.csv']), strict=True):
        i, p, task = len(refs), ref['source'], tuple(ref['group'])
        row = corpus[p]
        oracle = ref['kind'] == 'oracle'
        require(i == ref['id'] == int(index['id']) and ref['sha'] == row['sha256'] and
                task == (row['group'], row['predicate']) == (index['model'], index['invariant']) and
                p == index['source'] and ref['kind'] == index['kind'] and
                ref['operator'] == index['operator'] == row['predicate'] + ('c' if oracle else '') and
                oracle == (not pools[task]) and
                (oracle or (ref['kind'] == 'correct-student' and row['status'] == 'CORRECT')), p)
        pools[task].add(i)
        lookup[task, ref['name'], p] = i
        # Some oracle references live in incorrect files. Only the designated operator counts.
        ref['body'] = row['oracle' if oracle else 'body']
        ref['support'] = '\n\n' if oracle else sections(row)[0]
        body = tokens(ref['body'])
        require((task, body) not in keys and (oracle or patch_source(row, ref) == row['source']), p)
        keys[task, body] = i
        ref_tokens.append(body)
        refs.append(ref)
    require(len(refs) == len(lookup) == 4323 and len(pools) == 181, 'references')

    excluded = defaultdict(set)
    for ex in read(files['ast-identical-cross-file.csv']):
        task = ex['questionSet'], ex['invariantId']
        p = ex['incorrectPath']
        i = lookup[task, ex['referenceName'], ex['referenceSource']]
        require(p in faults and task == (corpus[p]['group'], corpus[p]['predicate']) and
                refs[i]['kind'] == ex['referenceKind'] and i not in excluded[p], p)
        excluded[p].add(i)
    require(sum(map(len, excluded.values())) == 21, 'AST exclusions')

    counts, labels, rows = Counter(), Counter(), {}
    for (p, ids, fast, cert), minimum, study in zip(read(files['ranking-scores.jsonl.gz']),
            read(files['nearest-distances.csv.gz']), read(files['nearest.csv.gz']), strict=True):
        r = corpus[p]
        k, task = r['id'], (r['group'], r['predicate'])
        require(p in faults and p == minimum['path'] == study['path'] and k not in rows and
                ids == sorted(pools[task] - excluded[p]) and len(ids) == len(fast) == int(study['eligible']) and
                fast == cert and all(type(x) is int and x > 0 for x in fast + cert), p)
        d = min(fast)
        winners = [i for i, value in zip(ids, fast) if value == d]
        require(d == int(minimum['canonicalDistance']) == int(minimum['legacyCanonicalDistance'])
                == int(study['candis_min']) and len(winners) == int(study['n_min']) and
                winners == sorted(map(int, study['candis_min_ids'].split())), p)
        # Mirror Alloy4FunAugmenter.Nearest.sort, including lexicographic alias order.
        winners.sort(key=lambda i: (refs[i]['name'], refs[i]['source']))
        chosen = refs[winners[0]]
        require(keys.get((task, tokens(r['body']))) not in winners, p)
        patched = patch_source(r, chosen)
        require(chosen['kind'] == 'oracle' or sha(patched.encode()) == chosen['sha'], p)
        rows[k] = (d, winners)
        labels[r['status']] += 1
        counts['ranked'] += 1
        counts['eligiblePairs'] += len(ids)
        counts['minimizers'] += len(winners)
        counts['tied'] += len(winners) > 1
        counts['unique'] += len(winners) == 1
        counts['primaryOracle'] += chosen['kind'] == 'oracle'
        counts['supportChanges'] += tokens(sections(r)[0]) != tokens(chosen['support'])
        if str(k) in archive:
            saved = tokens(archive[str(k)]['body'])
            counts['archived'] += 1
            counts['archiveBodyMatchesPrimary'] += saved == ref_tokens[winners[0]]
            counts['archiveBodyMatchesSomeMinimum'] += keys.get((task, saved)) in winners
    require(counts['ranked'] == 42820 and counts['eligiblePairs'] == 1849678 and
            counts['minimizers'] == 1106192 and counts['tied'] == 37354 and counts['archived'] == 2236, counts)
    payload = json.dumps({'refs': refs, 'rows': rows}, separators=(',', ':'), ensure_ascii=False).encode()
    blob = gzip.compress(payload, mtime=0)
    report = dict(release='v3.8', producer='fa0511cb21a2d136e43d2ee8468a21a1fdbe0e38',
                  counts=counts, labels=labels, references=len(refs), tasks=len(pools),
                  definition='Derived normalized source edits. Retain all minima ordered by reference alias then path.',
                  sourceHashes=PINS, corpusSha256=sha((DATA / 'corpus.jsonl.gz').read_bytes()),
                  targetsSha256=sha(blob))
    (DATA / 'targets.json.gz').write_bytes(blob)
    (DATA / 'targets.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(counts, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('acgn', type=Path, help='ACGN v3.8 publication checkout')
    parser.add_argument('--evidence', type=Path, default=ROOT.parent / 'output/evidence/data')
    args = parser.parse_args()
    build(args.acgn / 'docs/experimental-results/v3.8/headline', args.evidence)
