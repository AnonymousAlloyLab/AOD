#!/usr/bin/env python3
"""Exercise the live loopback API with one fault per task, controls and edge cases."""
import argparse
import gzip
import json
import sys
from collections import Counter
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine import key
from validate import validate


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def sample():
    """Use the frozen row order independently of search results on the server."""
    faults, controls, exceptions = {}, {}, {}
    with gzip.open(ROOT / 'data/corpus.jsonl.gz') as src, gzip.open(ROOT / 'data/examples.jsonl.gz') as pairs:
        for line, pair in zip(src, pairs, strict=True):
            row = json.loads(line)
            group, pred = row['group'], row['predicate']
            if row['status'] == 'CORRECT':
                controls.setdefault(group, row)
            else:
                faults.setdefault((group, pred), row)
            if row['basis'] != 'DEFAULT':
                setting = row['basis'], row['scope'], row['bitwidth'], json.loads(pair)['time']
                exceptions.setdefault(setting, row)
    return faults, controls, exceptions


def inspect_case(api, row):
    i = row['id']
    case = api('case', id=i)
    require(case == api('case', id=i), 'Unstable case response')
    require(all(case[k] == row[k] for k in row), 'Case differs from the catalog')
    schema = case['schema']
    require(schema['observation'] == case['time'] and schema['scope'] == case['scope']
            and schema['bitwidth'] == case['bitwidth'], 'Mismatched evaluation settings')
    for name in ('original', 'edited'):
        validate(schema, case[name])
    seen = {key(case['original']), key(case['edited'])}
    require(len(seen) == 2, 'Identical endpoints')

    result = api('analyze', id=i, edited=case['edited'])
    opts = result['options']
    indices = {o['index'] for o in opts}
    require(len(indices) == len(opts) and all(0 <= j < result['proposed'] for j in indices),
            'Invalid candidate indices')
    student = result['student']
    require(len(student) == 2 and all(isinstance(v, bool) for v in student), 'Invalid student labels')
    require((student[0] == case['accept']) == (case['status'] == 'CORRECT'),
            'Original label does not match the case status')
    questions = result['questions']
    for question in questions:
        validate(schema, question['instance'])
        identity = key(question['instance'])
        require(identity not in seen, 'Repeated question or endpoint')
        seen.add(identity)
    for vector in [result['before'], result['after']] + [q['bits'] for q in questions]:
        require(len(vector) == len(opts) and set(vector) <= {'0', '1'}, 'Invalid prediction vector')

    keep = [j for j in range(len(opts))
            if (result['before'][j] == '1') == case['accept']
            and (result['after'][j] == '1') != case['accept']]
    require(case['hasTarget'] == (row['status'] != 'CORRECT'), 'Target population differs')
    require('v38' not in result and 'archive' not in result, 'Scorer leaked into the question bank')
    rounds = [[opts[j]['index'] for j in keep]]
    recovery = api('recovery', id=i, rounds=rounds)
    v38 = recovery['v38']
    require(bool(recovery['archive']) == case['hasArchive'], 'Incorrect legacy recovery flag')
    if case['hasTarget']:
        target = v38['primary']
        require(target['id'] == v38['nearest'][0]['id'] and len(v38['scores']) == 1,
                'Missing target or incomplete round score')
        detail = api('target', id=i, ref=target['id'])
        require(detail['reference'] == target and detail['edits'] == v38['edits']
                and detail['source'].startswith(row['prefix'] + target['body'])
                and detail['bounded'] == v38['nearest'][0]['bounded'], 'Reference detail mismatch')
        attempt = {k:target[k] for k in ('body','support')}
        manual = api('recovery', id=i, rounds=rounds, proposal=attempt)['v38']
        require(manual['manual']['score']['exact'] and manual['scores'] == v38['scores'],
                'Manual score failed or changed dialogue results')
    else:
        require(v38 is None, 'Control was scored')
    split = any(len({q['bits'][j] for j in keep}) > 1 for q in questions)
    fallback = None
    if not split and keep:
        outcome = api('check', id=i, indices=[opts[j]['index'] for j in keep])
        fallback = outcome['result']
        require(fallback in ('split', 'different', 'equivalent'), 'Unexpected solver outcome')
        if fallback != 'equivalent':
            validate(schema, outcome['instance'])
        if fallback == 'split':
            require(len(outcome['bits']) == len(keep) and set(outcome['bits']) == {'0', '1'},
                    'Solver question does not distinguish the surviving formulas')
        if fallback == 'different':
            labels = api('review', id=i, instances=[outcome['instance']])
            require(labels == [outcome['reference']], 'Disagreement witness failed replay')
    return len(questions), len(keep), split, fallback


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8791)
    parser.add_argument('--output', type=Path, default=ROOT / '.cache/smoke-results.json')
    args = parser.parse_args()

    def api(endpoint, **params):
        url = f'http://127.0.0.1:{args.port}/api/{endpoint}'
        if endpoint in ('analyze', 'check', 'review', 'recovery', 'target'):
            request = Request(url, json.dumps(params).encode(), {'Content-Type': 'application/json'})
        else:
            request = Request(url + '?' + urlencode(params))
        try:
            with urlopen(request, timeout=60) as response:
                return json.load(response)
        except HTTPError as error:
            raise ValueError(f'{endpoint} HTTP {error.code} {error.read().decode()[:250]}') from error

    meta = api('meta')
    expected = json.loads((ROOT / 'data/provenance.json').read_text())
    require(meta['total'] == expected['rows'] == 61598 and meta['counts'] == expected['status'],
            'Metadata counts disagree')
    require(meta['acgnRelease'] == expected['acgnRelease'], 'Incorrect ACGN release')
    require(meta['targetCount'] == 42820, 'Incorrect recovery coverage')
    faults, controls, exceptions = sample()
    tasks = {(g, p) for g, predicates in meta['tasks'].items() for p in predicates}
    require(len(tasks) == 181 and tasks == set(faults), 'Incorrect task inventory')
    require(len(meta['tasks']) == 17 and set(meta['tasks']) == set(controls), 'Incorrect family inventory')
    for filters, count in [({}, 61598), ({'basis': 'REVISED'}, 434), ({'status': 'FAULT'}, 42820)]:
        require(api('search', **filters)['total'] == count, f'Incorrect search count for {filters}')

    cases = {r['id']: r for rows in (faults, controls, exceptions) for r in rows.values()}
    counts = Counter()
    solver = {}
    no_survivors, no_split, singles, failures = [], [], [], {}
    for n, (i, row) in enumerate(cases.items(), 1):
        try:
            questions, survivors, split, fallback = inspect_case(api, row)
            if fallback:
                solver[i] = fallback
            counts['passed'] += 1
            counts['unscoredControls' if row['status']=='CORRECT' else 'scoredTargets'] += 1
            counts['questions'] += questions
            if split:
                counts['with_split'] += 1
            else:
                no_split.append(i)
                if not survivors:
                    no_survivors.append(i)
                elif survivors == 1:
                    singles.append(i)
        except Exception as error:
            failures[i] = str(error)
            print(f'#{i}: {error}', file=sys.stderr, flush=True)
        if n % 25 == 0:
            print(f'{n}/{len(cases)} submissions checked', file=sys.stderr, flush=True)
    report = dict(tasks=len(faults), control_families=len(controls), revised_settings=len(exceptions),
                  revised_ids=[r['id'] for r in exceptions.values()], cases=len(cases),
                  passed=counts['passed'], questions=counts['questions'], with_split=counts['with_split'],
                  zero_survivors=len(no_survivors), without_split=len(no_split),
                  no_survivors=no_survivors, one_survivor=singles, no_initial_split=no_split,
                  solver_fallback=solver, scoredTargets=counts['scoredTargets'],
                  unscoredControls=counts['unscoredControls'], failures=failures)
    text = json.dumps(report, indent=2) + '\n'
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(text)
    print(text, end='')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
