"""Import the original pooled, hidden-count paths into an ID-keyed replay file.

Only rebuilding this file needs the historical output tree. Use the archived
sampler, typecheck mask and audited split records. No new Alloy queries are made.
"""
import argparse
from collections import Counter, defaultdict
import csv
import gzip
import hashlib
import json
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine import Catalog, key
from recovery import sections
from study import tokens

ORIGINAL = (
    'unknown/build.py', 'multi/menu.py', 'full2095/grammar.py', 'full2095/prepare.py',
    'full2095/twin.py', 'full2095/results.py', 'unknown/data/evidence.zip',
    'unknown/data/submissions.csv', 'edit_locations/data/submissions.csv',
    'study/data/crosswalk.csv.gz',
)
LOCAL = (
    'tools/import_archive_pools.py', 'engine.py', 'study.py', 'recovery.py',
    'data/corpus.jsonl.gz', 'data/study.json.gz', 'data/targets.json.gz',
    'data/examples.jsonl.gz',
)


def hashes(root, paths):
    return {path: hashlib.sha256((root / path).read_bytes()).hexdigest() for path in paths}


def published(path):
    with path.open(encoding='utf-8', newline='') as f:
        rows = list(csv.DictReader(f))
    indexed = {int(row['line']): row for row in rows}
    assert len(indexed) == len(rows) == 2236
    return indexed


def endpoint_key(world):
    # The archive serializes a field tuple as "a->b". AOD stores ["a", "b"].
    frames = [{k: [v.split('->') for v in vs] if '.' in k else vs
               for k, vs in frame.items()} for frame in world['frames']]
    return key(dict(loop=world['loop'], frames=frames))


def sampled(archive, source, ctx, sizes, draw):
    batch = []
    for k in range(1, 6):
        available, items = draw(ctx['source'], ctx['temporal'], k)
        assert available == sizes[str(k)] and len(items) == min(1024, available)
        batch.extend(items)
    typed = json.loads(archive.read(f'sample/typed/{source}.json'))
    valid, invalid = set(typed['valid']), set(typed['invalid'])
    assert valid.isdisjoint(invalid) and valid | invalid == set(map(str, range(len(batch))))
    assert len(dict(batch)) == len(batch)
    return dict(batch[int(j)] for j in typed['valid'])


def replay(archive, uid, target, desired, menu):
    source, tag, label = target['source'], target['tag'], target['label']
    if label not in menu:
        return {}, []

    def load(name):
        return json.loads(archive.read(f'{name}/{source}.json'))

    observed, trace, audit = load('observed')[tag], load('paths')[tag], load('audit')
    assert audit['summary']['mismatches'] == 0
    checked = audit['paths'][tag]
    assert checked['uid'] == uid and checked['final_disagreement'] == 'UNSAT'
    assert observed['source'] == trace['source'] == checked['source'] == source
    votes = observed['bits']
    assert set(menu) == set(votes) and 2 * len(votes) == checked['initial_votes']
    assert observed['desired'] == votes[label] == desired
    assert ' '.join(tokens(menu[label])) == target['target']
    live = sorted(op for op, bits in votes.items() if bits == desired)
    assert live == trace['pre'] and len(live) == checked['pre_count']
    stages = [live]
    pool = {op: menu[op] for op in live}
    for step, proof in zip(trace['steps'], checked['steps'], strict=True):
        yes, no = step['yes'], step['no']
        assert yes and no and sorted(yes + no) == live and len(live) == proof['candidate_bits']
        assert step['balance'] == min(len(yes), len(no))
        assert step['answer'] == proof['answer'] == ('yes' if label in yes else 'no')
        live = sorted(step[step['answer']])
        assert len(live) == proof['after_count'] and label in live
        stages.append(live)
    assert live == trace['final'] and len(live) == checked['final_count']
    assert len(stages) <= 9
    return pool, stages


def sites(label):
    return tuple(sorted(int(change.split(':', 1)[0]) for change in label.split('|')))


def check_scores(row, stages, label):
    expected = sites(label)
    assert row['archived_sites'] == ' '.join(map(str, expected))
    assert int(row['covered']) == bool(stages)
    assert int(row['questions'] or 0) == max(0, len(stages) - 1)
    for q in range(9):
        live = stages[min(q, len(stages) - 1)] if stages else []
        anchors = {sites(op) for op in live}
        scores = dict(exact=live == [label], locations=anchors == {expected},
                      count_identified={len(v) for v in anchors} == {len(expected)},
                      semantic=bool(live) and q >= len(stages) - 1)
        for metric, value in scores.items():
            assert int(row[f'q{q}_{metric}']) == value, (row['line'], q, metric)


def run(output, dest):
    # Use the actual historical sampler and twin-world decoder from the study.
    sys.path.insert(0, str(output / 'unknown'))
    from build import draw
    from results import endpoint

    provenance = dict(archive=hashes(output, ORIGINAL), aod=hashes(ROOT, LOCAL))
    old = published(output / 'unknown/data/submissions.csv')
    curves = published(output / 'edit_locations/data/submissions.csv')
    assert old.keys() == curves.keys()
    cat = Catalog()
    selected = {cat.row(int(i))['path']: int(i) for i in cat.study}
    matched = {}
    with gzip.open(output / 'study/data/crosswalk.csv.gz', 'rt', encoding='utf-8') as f:
        for link in csv.DictReader(f):
            if link['v38_path'] in selected:
                i = selected[link['v38_path']]
                row = cat.row(i)
                assert row['sha256'] == link['sha256'] == hashlib.sha256(row['source'].encode()).hexdigest()
                assert row['status'] == link['v38_label'] and i in cat.targets.rows
                assert link['studio_path'] not in matched
                matched[link['studio_path']] = i
    assert len(selected) == len(matched) == len(old)
    result = {}
    totals = Counter()
    with ZipFile(output / 'unknown/data/evidence.zip') as archive:
        src, gold, examples, sizes, cohort = (
            json.loads(archive.read(k + '.json')) for k in ('src', 'gold', 'examples', 'space', 'cohort'))
        by_uid, by_source = defaultdict(list), defaultdict(list)
        for item in cohort:
            if item['status'] == 'paired':
                by_uid[item['uid']].append(item)
        for uid, target in gold.items():
            by_source[target['source']].append(uid)
        assert set(by_uid) == gold.keys() and len(gold) == 1028
        assert set(by_source) == src.keys() and len(src) == 1022
        for source, ctx in src.items():
            menu = sampled(archive, source, ctx, sizes[source], draw)
            forms = {tokens(body) for body in menu.values()}
            for uid in by_source[source]:
                target = gold[uid]
                tag, label = target['tag'], target['label']
                example = examples[source][tag]
                desired = example['desired']
                pair = tuple(endpoint_key(endpoint(example['snapshot'], side)) for side in (False, True))
                pool, stages = replay(archive, uid, target, desired, menu)
                totals['coveredGroups'] += bool(stages)
                totals['groupAnswers'] += max(0, len(stages) - 1)
                for item in by_uid[uid]:
                    line, path = item['line'], item['path']
                    previous, published_row = old[line], curves[line]
                    i = matched[path]
                    row, entry = cat.case(i), cat.study[str(i)]
                    assert previous['path'] == published_row['path'] == path
                    assert entry['uid'] == previous['uid'] == published_row['uid'] == uid
                    assert previous['input'] == published_row['input'] == tag
                    assert previous['source'] == item['source'] == source
                    assert entry['label'] == previous['archived'] == label
                    assert int(previous['menu']) == len(menu) and int(previous['covered']) == bool(stages)
                    assert ctx['task'] == target['task'] == item['task'] == row['group'] + '/' + row['predicate']
                    assert tokens(row['body']) == tokens(ctx['source'])
                    assert ' '.join(tokens(entry['body'])) == target['target']
                    check_scores(published_row, stages, label)
                    env = row['prefix'].rsplit('pred ' + row['predicate'], 1)[0]
                    primary = cat.targets.refs[cat.targets.rows[i][1][0]]
                    present = (tokens(primary['support']) == tokens(sections(row)[0])
                               and tokens(primary['body']) in forms)
                    assert str(i) not in result
                    result[str(i)] = dict(uid=uid, line=line, covered=bool(stages), menu=len(menu),
                                          pool=pool, stages=stages, bounds=ctx['bounds'], desired=desired,
                                          initialPairSame=pair == (key(row['original']), key(row['edited'])),
                                          envSame=tokens(ctx['env']) == tokens(env),
                                          oracleSame=tokens(target['oracle']) == tokens(row['oracle']),
                                          primaryAvailable=present, path=path, input=tag)
    assert set(result) == set(cat.study)
    for field in ('covered', 'primaryAvailable', 'initialPairSame', 'envSame', 'oracleSame'):
        totals[field] = sum(x[field] for x in result.values())
    assert totals['covered'] == 2188
    assert provenance == dict(archive=hashes(output, ORIGINAL), aod=hashes(ROOT, LOCAL))
    payload = json.dumps(result, separators=(',', ':'), sort_keys=True, ensure_ascii=False).encode()
    packed = gzip.compress(payload, compresslevel=6, mtime=0)
    provenance.update(submissions=len(result), groups=len(by_uid), sources=len(by_source),
                      totals=totals, sha256=hashlib.sha256(packed).hexdigest(),
                      evidence='Reconstructed the historical typed operator menus, starting votes, '
                               'audited splits and terminal verdicts. Verified every per-submission '
                               'metric against edit_locations. No new Alloy solves.',
                      initialPairSame='Same ordered concrete endpoints with tuple order normalized. '
                                      'Atom identities, frame order and loop indices retained.')
    dest.mkdir(parents=True, exist_ok=True)
    (dest / 'archive.json.gz').write_bytes(packed)
    (dest / 'archive-inputs.json').write_text(json.dumps(provenance, indent=2) + '\n')
    print('Verified', len(result), 'matched rows.', dict(totals))


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Enable assertions to check the archive')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT.parent / 'output',
                        help='Original study tree, including the historical sampler code')
    parser.add_argument('--dest', type=Path, default=ROOT / 'results/matched-2236')
    options = parser.parse_args()
    run(options.output.resolve(), options.dest)
