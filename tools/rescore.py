"""Rescore frozen Q0–Q8 dialogues with v3.8.3 references, without rerunning Alloy."""
import argparse
import csv
from copy import copy
import gzip
import json
from pathlib import Path
import subprocess

from oracle import Catalog, ROOT, digest, require
from report_oracle import BUDGET, FIELDS, records, row_scores, table
from studio_catalog import make_catalog

BASE = '183a607f746b1a80dd3e6a26e3fc7dc8cd0dab9e'
TARGETS = 'data/targets.json.gz'
OUT = ROOT / 'results/rescored-v383'
ARMS = {'original': ('oracle-v38', 'aod'), 'local': ('mutations-v38', 'mutations'),
        'expanded': ('studio-v38', 'studio')}
ROUNDS = range(BUDGET + 1)
N = 42820


def baseline(path):
    if path:
        return path.read_bytes()
    try:
        return subprocess.check_output(['git', 'show', f'{BASE}:{TARGETS}'], cwd=ROOT)
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ValueError(f'Use --baseline with {TARGETS} from AOD {BASE}') from exc


def verify_inputs(old_sha):
    hashes = {}
    for study, _ in ARMS.values():
        folder = ROOT / 'results' / study
        pins = {name: value for value, name in
                (line.split(maxsplit=1) for line in (folder / 'SHA256SUMS').read_text().splitlines())}
        names = ['inputs.json', 'dialogues.jsonl.gz', 'submissions.csv.gz', 'rates.csv']
        if study == 'studio-v38':
            names.append('comparison.csv')
        for name in names:
            path = folder / name
            key = path.relative_to(ROOT).as_posix()
            hashes[key] = digest(path.read_bytes())
            require(hashes[key] == pins[key], key)
        inputs = json.loads((folder / 'inputs.json').read_bytes())
        require(inputs['hashes'][TARGETS] == old_sha and inputs['dialoguesSha256'] ==
                hashes[f'results/{study}/dialogues.jsonl.gz'], (study, 'baseline mismatch'))
        for name, pin in {**inputs['hashes'], **inputs.get('scripts', {})}.items():
            if (name.startswith('data/') and name != TARGETS) or name in (
                    'candidates.py', 'study.py', 'studio_catalog.py', 'studio_mutations.py'):
                hashes[name] = digest((ROOT / name).read_bytes())
                require(hashes[name] == pin, name)
    for name in (TARGETS, 'data/targets.json', 'tools/report_oracle.py', 'tools/rescore.py'):
        hashes[name] = digest((ROOT / name).read_bytes())
    return hashes


def check_table(path, rows):
    with path.open(newline='') as stream:
        require(list(csv.DictReader(stream)) == [{k: str(v) for k, v in r.items()} for r in rows], path)


def rates(hits, answered, unresolved):
    for q in ROUNDS:
        item = dict(round=f'Q{q}', total=N)
        for field in FIELDS:
            n = len(hits[q, field])
            item[field] = n
            item[field + '_pct'] = f'{100*n/N:.6f}'
        yield dict(item, answered=answered[q], unresolved=unresolved[q])


def compare(arms):
    for q in ROUNDS:
        for field in ('exact', 'locations', 'count', 'semantic'):
            a, b = (arms[name][q, field] for name in ('local', 'expanded'))
            delta = len(b) - len(a)
            yield dict(round=f'Q{q}', metric=field, total=N, mutations=len(a),
                       mutations_pct=f'{100*len(a)/N:.6f}', studio=len(b), studio_pct=f'{100*len(b)/N:.6f}',
                       delta=delta, delta_pp=f'{100*delta/N:.6f}', both=len(a & b),
                       gained=len(b - a), lost=len(a - b), neither=N - len(a | b))


def rescore(cat, previous, folder):
    prior = copy(cat)
    prior.targets = previous
    before = {(q, field): set() for q in ROUNDS for field in FIELDS}
    after = {key: set() for key in before}
    answered, unresolved = [0] * len(ROUNDS), [0] * len(ROUNDS)
    traces = records(folder / 'dialogues.jsonl.gz')
    with gzip.open(folder / 'submissions.csv.gz', 'rt', newline='') as stream:
        for i, trace, row in zip(sorted(previous.rows), traces, csv.DictReader(stream), strict=True):
            case = cat.case(i)
            distance, winners = previous.rows[i]
            questions, stop = len(trace['steps']), trace['terminal']['result']
            expected = dict(id=i, path=case['path'], label=case['status'], basis=case['basis'],
                            scope=case['scope'], bitwidth=case['bitwidth'], time=case['time'],
                            reference=winners[0], minima=len(winners), distance=distance,
                            questions=questions, terminal=stop)
            require(trace['id'] == i and all(row[k] == str(v) for k, v in expected.items()), (folder, i))
            # The edit scores depend on the ordered minimizers, never on the numeric distance.
            # For changed lists first reproduce the published row using the original targets.
            if winners != cat.targets.rows[i][1]:
                check = row_scores(prior, case, trace)
                require(all(row[k] == str(v) for k, v in check.items()), (folder, i, 'old score'))
                revised = row_scores(cat, case, trace)
            else:
                revised = row
            for q in ROUNDS:
                answered[q] += questions >= q
                unresolved[q] += questions <= q and stop == 'timeout'
                semantic = int(questions <= q and stop == 'equivalent')
                col = f'Q{q}_semantic'
                require(int(row[col]) == int(revised[col]) == semantic, (folder, i, col))
                for field in FIELDS:
                    col = f'Q{q}_{field}'
                    if int(row[col]):
                        before[q, field].add(i)
                    if int(revised[col]):
                        after[q, field].add(i)
    check_table(folder / 'rates.csv', rates(before, answered, unresolved))
    return before, after, list(rates(after, answered, unresolved))


def main(path):
    blob = baseline(path)
    hashes = verify_inputs(digest(blob))
    info = json.loads((ROOT / 'data/targets.json').read_bytes())
    require(info['release'] == 'v3.8.3' and info['targetsSha256'] == hashes[TARGETS], 'Expected v3.8.3')
    base = Catalog()
    data = json.loads(gzip.decompress(blob))
    previous = copy(base.targets)
    previous.release = 'v3.8'
    previous.checks = None
    previous.rows = {int(i): value for i, value in data['rows'].items()}
    live = base.targets.rows
    require(data['refs'] == base.targets.refs and len(live) == N and live.keys() == previous.rows.keys(),
            'Reference bodies, support or cohort changed')
    changes = dict(distances=sum(live[i][0] != previous.rows[i][0] for i in live),
                   winnerSets=sum(live[i][1] != previous.rows[i][1] for i in live),
                   primary=sum(live[i][1][0] != previous.rows[i][1][0] for i in live))
    require(all(info['changesFromV38'][k] == n for k, n in changes.items()), 'Unexpected ranking changes')
    summary = dict(release=info['release'], producer=info['producer'], baseline=BASE,
                   baselineTargetsSha256=digest(blob), submissionsPerMenu=N,
                   method='Reuse frozen votes, questions and bounded outcomes. Replay old and new edit '
                          'scores wherever the ordered nearest references changed.',
                   changesFromV38=changes, rescoredPerMenu=changes['winnerSets'],
                   q8ScoreChanges={}, inputs=hashes, outputs={})
    old, new, tables = {}, {}, {}
    for name, (study, mode) in ARMS.items():
        old[name], new[name], tables[name] = rescore(make_catalog(base, mode), previous, ROOT / 'results' / study)
        summary['q8ScoreChanges'][name] = {
            field: dict(gained=len(new[name][q, field] - prior), lost=len(prior - new[name][q, field]))
            for (q, field), prior in old[name].items() if q == BUDGET and prior != new[name][q, field]}
        print(name, tables[name][-1], flush=True)
    check_table(ROOT / 'results/studio-v38/comparison.csv', compare(old))
    tables['comparison'] = list(compare(new))
    require(hashes == verify_inputs(digest(blob)), 'Inputs changed while rescoring')
    OUT.mkdir(exist_ok=True)
    for name, rows in tables.items():
        output = OUT / f'{name}.csv'
        table(output, rows)
        summary['outputs'][output.name] = digest(output.read_bytes())
    (OUT / 'summary.json').write_text(json.dumps(summary, indent=2, sort_keys=True) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', type=Path, help=f'{TARGETS} from AOD {BASE} (default uses git show)')
    main(parser.parse_args().baseline)
