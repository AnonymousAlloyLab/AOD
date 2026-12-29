"""Import CanDis v3.8.3 minima and compare them with the frozen v3.8 study."""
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
from tools.build_data import COMMIT, HEADLINE, RELEASE, gzip_bytes

PINS = {
    'ranking-score-parity.json': 'ec0fcf21920bb9fe5d2c9c10036beaeae104b9ca96584e752d1b448b39c86918',
    'ranking-scores.jsonl.gz': '32d80b4a467aee626c4aa46761ffe48ca1ae8c095e6e19aff9bc0bd540897401',
    'inputs/references.jsonl.gz': 'b3582937fad909d73116cb1b85b01e4309abab238b97e86bab777f05708f0a9d',
    'nearest-distances.csv.gz': '5fd79a1054499d90e7b2a6e1fecc8f735f04b47d1251441766160f448ef0f8a6',
    'ast-identical-cross-file.csv': '19935c412c017d3e6ddba468edc3c629bc108c231204e80cc9df841f5f97aace',
}
STUDY_PINS = {
    'ranking-scores.jsonl.gz': '106a6b1a8b4dc05af2997cfe5685c98e5757312118567254a7f1bf81b54abceb',
    'nearest.csv.gz': 'fbf678bfc728a45f42ce8e56f4a1b030dd7531b29d7ba47c68c39f7d2dac6f5a',
    'references.csv': '6acce6e4303d809fe7b0fe68c32c308cd43b021e4890404b0455a5334a45d187',
}


def sha(content):
    return hashlib.sha256(content).hexdigest()


def require(ok, what):
    if not ok:
        raise ValueError(f'Invalid {RELEASE} import: {what}')


def read(path):
    opener = gzip.open if path.suffix == '.gz' else open
    with opener(path, 'rt', encoding='utf8', newline='') as f:
        yield from (csv.DictReader(f) if '.csv' in path.name else map(json.loads, f))


def build(acgn, evidence):
    files = {name: acgn / HEADLINE / name for name in PINS}
    baseline = acgn / 'docs/experimental-results/v3.8/headline'
    study_files = {name: (baseline if name == 'ranking-scores.jsonl.gz' else evidence) / name
                   for name in STUDY_PINS}
    for paths, pins in ((files, PINS), (study_files, STUDY_PINS)):
        for name, path in paths.items():
            require(sha(path.read_bytes()) == pins[name], path)
    parity = json.loads(files['ranking-score-parity.json'].read_bytes())
    provenance = json.loads((DATA / 'provenance.json').read_bytes())
    corpus_hash = sha((DATA / 'corpus.jsonl.gz').read_bytes())
    require(provenance['acgnRelease'] == RELEASE and provenance['acgnCommit'] == COMMIT and
            provenance['outputs']['corpus.jsonl.gz'] == corpus_hash and
            parity['commit'] == provenance['producer'] and parity['runId'] == provenance['runId'] and
            parity['jarSha256'] == provenance['producerJarSha256'] and parity['status'] == 'PASS' and
            parity['rankingSha256'] == PINS['ranking-scores.jsonl.gz'] and
            parity['referencesSha256'] == PINS['inputs/references.jsonl.gz'], 'ranking provenance')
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
    for ref, index in zip(read(files['inputs/references.jsonl.gz']), read(study_files['references.csv']), strict=True):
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
    changes = Counter()

    def order(i):
        # Alloy4FunAugmenter.Nearest.sort breaks ties by alias then relative path.
        return refs[i]['name'], refs[i]['source']

    for (p, ids, fast, cert), minimum, (old_path, old_ids, old, old_cert), study in zip(
            read(files['ranking-scores.jsonl.gz']), read(files['nearest-distances.csv.gz']),
            read(study_files['ranking-scores.jsonl.gz']), read(study_files['nearest.csv.gz']), strict=True):
        r = corpus[p]
        k, task = r['id'], (r['group'], r['predicate'])
        require(p in faults and p == minimum['path'] == old_path == study['path'] and k not in rows and
                ids == sorted(pools[task] - excluded[p]) == old_ids and
                len(ids) == len(fast) == len(old) == int(study['eligible']) and
                fast == cert and old == old_cert and all(type(x) is int and x > 0 for x in fast + cert), p)
        d = min(fast)
        winners = [i for i, value in zip(ids, fast) if value == d]
        require(d == int(minimum['canonicalDistance']) == int(minimum['legacyCanonicalDistance']), p)
        # The study index is an independent check on the old run, never a source of new targets.
        previous = min(old)
        prior = [i for i, value in zip(ids, old) if value == previous]
        require(previous == int(study['candis_min']) and len(prior) == int(study['n_min']) and
                prior == sorted(map(int, study['candis_min_ids'].split())), p)
        winners.sort(key=order)
        changes['pairScores'] += sum(x != y for x, y in zip(fast, old))
        changes['scoreVectors'] += fast != old
        changes['distances'] += d != previous
        changes['winnerSets'] += set(winners) != set(prior)
        changes['primary'] += winners[0] != min(prior, key=order)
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
            counts['minimizers'] == 1106735 and counts['tied'] == 37339 and counts['archived'] == 2236, counts)
    require(changes == dict(pairScores=20173, scoreVectors=1333, distances=1157, winnerSets=318,
                            primary=206), changes)
    payload = json.dumps({'refs': refs, 'rows': rows}, separators=(',', ':'), ensure_ascii=False).encode()
    blob = gzip_bytes(payload)
    report = dict(release=RELEASE, acgnCommit=COMMIT, producer=parity['commit'],
                  producerJarSha256=parity['jarSha256'], runId=parity['runId'],
                  headline=HEADLINE, changesFromV38=changes, studyHashes=STUDY_PINS,
                  counts=counts, labels=labels, references=len(refs), tasks=len(pools),
                  definition='Derived normalized source edits. Retain all minima ordered by reference alias then path.',
                  sourceHashes=PINS, corpusSha256=corpus_hash,
                  targetsSha256=sha(blob))
    (DATA / 'targets.json.gz').write_bytes(blob)
    (DATA / 'targets.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(counts, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('acgn', type=Path, help=f'ACGN {RELEASE} publication checkout')
    parser.add_argument('--evidence', type=Path, default=ROOT.parent / 'output/evidence/data')
    args = parser.parse_args()
    build(args.acgn, args.evidence)
