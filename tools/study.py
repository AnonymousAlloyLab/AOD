"""Verify the corpus crosswalk and import only historically paired exact edits."""
import argparse
import csv
import gzip
import hashlib
import json
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from study import score, spans, tokens
from tools.build_data import gzip_bytes


def records(path):
    with path.open(newline='', encoding='utf-8') as f:
        rows = list(csv.DictReader(f))
    by_line = {r['line']: r for r in rows}
    assert len(rows) == len(by_line) == 2236
    return by_line


def verify_corpus(output, wanted):
    with gzip.open(output/'study/data/crosswalk.csv.gz', 'rt', encoding='utf-8') as f:
        rows = list(csv.DictReader(f))
    crosswalk = {x['v38_path']: x for x in rows}
    assert len(rows) == len(crosswalk) == 61598
    selected = {}
    with gzip.open(ROOT/'data/corpus.jsonl.gz', 'rt', encoding='utf-8') as f:
        for i, row in enumerate(map(json.loads, f), 1):
            x = crosswalk.pop(row['path'])
            assert row['id'] == i and row['status'] == x['v38_label']
            assert (row['group'], row['predicate']) == (x['group'], x['predicate'])
            assert row['sha256'] == x['sha256'] == hashlib.sha256(row['source'].encode()).hexdigest()
            if x['studio_path'] in wanted:
                selected[x['studio_path']] = row
    assert not crosswalk and selected.keys() == wanted
    return selected


def build(output):
    paired = records(output/'unknown/data/submissions.csv')
    locations = records(output/'edit_locations/data/submissions.csv')
    assert paired.keys() == locations.keys()
    corpus = verify_corpus(output, {r['path'] for r in paired.values()})
    with ZipFile(output/'unknown/data/evidence.zip') as z:
        gold = json.loads(z.read('gold.json'))
    assert set(gold) == {r['uid'] for r in paired.values()} and len(gold) == 1028
    originals = {}
    for arm in ('full2095', 'multi'):
        with ZipFile(output/arm/'data/evidence.zip') as z:
            for row in json.loads(z.read('labels/rows.json')):
                line = str(row['line'])
                assert line not in originals
                originals[line] = row

    result = {}
    for line, case in paired.items():
        loc, raw, row = locations[line], originals[line], corpus[case['path']]
        uid, label = case['uid'], case['archived']
        g = gold[uid]
        assert loc['uid'] == uid and loc['path'] == case['path'] == raw['path']
        assert raw['id'] == case['source'] == g['source']
        assert raw['task'] == case['task'] == g['task'] == row['group'] + '/' + row['predicate']
        assert all(raw[k] == row[k] for k in ('sha256','body','prefix'))
        assert raw['label'] == g['label'] == label
        assert ' '.join(tokens(raw['revised'])) == g['target']
        source = list(spans(row['body']))
        offset = len(row['prefix'])
        sites = list(map(int, loc['archived_sites'].split()))
        assert len(sites) == int(case['k']) == g['k'] and sites == sorted(set(sites))
        ops = []
        for j, edit, span in zip(sites, raw.get('edits', [raw]), json.loads(loc['original_spans']), strict=True):
            a, b, old = source[j]
            assert old == edit['old'] and j == span['index']
            assert [a+offset, b+offset] == edit['token_range'] == [span['start'], span['end']]
            assert row['body'][a:b] == span['source_text']
            ops.append(f"{j}:{old}:{edit['new']}")
        # Building the full string preserves the colons within <: and :>.
        assert '|'.join(ops) == label
        entry = dict(body=raw['revised'], sites=sites, label=label, uid=uid)
        assert all(score(row['body'], [raw['revised']], entry).values())
        result[str(row['id'])] = entry
    assert len(result) == 2236 and sum(len(e['sites']) for e in result.values()) == 2677
    return result


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Verification requires assertions enabled')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', nargs='?', type=Path, default=ROOT.parent/'output',
                        help='Directory containing the original experiment outputs')
    entries = build(parser.parse_args().output)
    data = json.dumps(entries, sort_keys=True, separators=(',', ':')).encode()
    dest = ROOT/'data/study.json.gz'
    dest.write_bytes(gzip_bytes(data))
    print('Verified 61,598 paths, statuses and hashes against the v3.8 crosswalk. Imported 2,236 repairs and 2,677 token positions.')
