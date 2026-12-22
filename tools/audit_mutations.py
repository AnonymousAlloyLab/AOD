"""Independently replay the 42,820 mutation-only dialogues and cross-check both prior runs.

Reuses the independent token alignment and question replay from the AOD audit.
Checks stored labels and solver verdicts without issuing fresh Alloy queries.
"""
import argparse
from collections import Counter
import csv
import gzip
import json
from pathlib import Path

from audit_experiment import BUDGET, METRICS, ROOT, Catalog, file_hash, replay, require, scores
from compare_matched import verify_subset
from report_oracle import records
from run_matched import FULL, RESULTS as MATCHED, indices
from run_mutations import RESULTS, catalog, plan


def paths(folder):
    files = {name: folder/name for name in ('inputs.json', 'dialogues.jsonl.gz',
                                             'submissions.csv.gz', 'rates.csv', 'comparison.csv')}
    for base, names in ((FULL, ('inputs.json', 'dialogues.jsonl.gz', 'banks.json',
                                'audit.json', 'submissions.csv.gz')),
                        (MATCHED, ('runs.json', 'mutations.jsonl.gz', 'submissions.csv.gz'))):
        for name in names:
            files[f'{base.name}/{name}'] = base/name
    for name in ('audit_mutations.py', 'audit_experiment.py', 'compare_matched.py',
                 'report_oracle.py', 'run_matched.py', 'run_mutations.py'):
        files['tools/'+name] = ROOT/'tools'/name
    return files


def prior_evidence(folder, hashes, cat):
    run = json.loads((folder/'inputs.json').read_text())
    require(all(run[k] == v for k, v in plan().items()), 'Mutation-only run inputs changed')
    require(run['dialoguesSha256'] == hashes['dialogues.jsonl.gz'], 'New dialogue hash mismatch')
    banks = json.loads((FULL/'banks.json').read_text())
    require(run['baselineDialogues'] == hashes['oracle-v38/dialogues.jsonl.gz'] == banks['dialoguesSha256'],
            'Baseline dialogues differ from bank replay')
    prior = json.loads((MATCHED/'runs.json').read_text())
    require(prior['oracleInputs'] == hashes['oracle-v38/inputs.json'] and
            prior['runner'] == hashes['tools/run_matched.py'] and
            prior['runs']['mutations']['sha256'] == hashes['matched-2236/mutations.jsonl.gz'],
            'Previous mutation-only experiment changed')
    trials = list(records(MATCHED/'mutations.jsonl.gz'))
    with gzip.open(MATCHED/'submissions.csv.gz', 'rt') as stream:
        published = [r for r in csv.DictReader(stream)
                     if r['menu'] == 'mutations' and r['scoring'] == 'primary']
    ids = sorted(map(int, cat.study))
    require(len(ids) == 2236 and [t['id'] for t in trials] == [int(p['id']) for p in published] == ids,
            'Unexpected archived cohort')
    return {t['id']: (t, p) for t,p in zip(trials, published, strict=True)}, banks['evaluated']


def shared_evidence(cat, row, base, trace):
    """The indices in each trace refer to that arm's own menu."""
    full = Catalog.menu(cat, row)
    menu = cat.menu(row)
    pick = indices(full, 'mutations')
    require(base['proposed'] == len(full) and trace['proposed'] == len(menu) and
            menu == [full[k] for k in pick] and all(kind == 'mutation' for _,kind in menu),
            'Incorrect mutation menu')
    verify_subset(base, trace, pick)
    return menu


def scored(row, menu, primary, trace):
    stages, bank, stop = replay(trace, row, menu)
    bodies = [menu[k][0] for k in trace['use']]
    outcomes = list(scores(row, primary, bodies, stages, stop))
    return stages, bank, stop, outcomes


def check_flags(published, outcomes):
    for q, state in enumerate(outcomes):
        for k, hit in zip(METRICS, state, strict=True):
            require(published[f'Q{q}_{k}'] == str(int(hit)), f'Incorrect Q{q} {k} flag')


def check_prior(row, menu, primary, trace, outcomes, prior, changes):
    """Report any witness variation separately from changes in primary recovery."""
    old, published = prior
    if old == trace:
        previous = outcomes
    else:
        verify_subset(old, trace, list(range(len(menu))))
        previous = scored(row, menu, primary, old)[-1]
        changes['traces'][row['id']] = sorted(k for k in old.keys() | trace.keys()
                                            if old.get(k) != trace.get(k))
    check_flags(published, previous)
    if previous != outcomes:
        changes['scores'][row['id']] = {
            f'Q{q}_{k}': dict(previous=int(a), current=int(b))
            for q, (before, after) in enumerate(zip(previous, outcomes, strict=True))
            for k, a, b in zip(METRICS, before, after, strict=True) if a != b}


def check_rates(folder, tally):
    with (folder/'rates.csv').open(encoding='utf-8', newline='') as stream:
        for expected, actual in zip(tally, csv.DictReader(stream), strict=True):
            for k in METRICS:
                expected[k + '_pct'] = f"{100*expected[k]/expected['total']:.6f}"
            for k, v in expected.items():
                require(str(v) == actual[k], f"{expected['round']} {k} expected {v}, found {actual[k]}")


def check_changes(folder, tally, overlap):
    """Derive paired gains and losses from the intersection and two independent audits."""
    previous = json.loads((FULL/'audit.json').read_text())
    require(previous['sha256']['dialogues.jsonl.gz'] == file_hash(FULL/'dialogues.jsonl.gz'),
            'Previous audit differs from frozen AOD evidence')
    with (folder/'comparison.csv').open(encoding='utf-8', newline='') as stream:
        rows = list(csv.DictReader(stream))
    data = {(r['round'],r['metric']): r for r in rows}
    require(len(data) == len(rows) == len(tally)*len(METRICS), 'Incomplete comparison')
    for old, new in zip(previous['rounds'], tally, strict=True):
        q, n = new['round'], new['total']
        require(q == old['round'] and n == old['total'], 'AOD audit has different budgets or cohort')
        for k in METRICS:
            a, b = old[k], new[k]
            both = overlap[q,k]
            require(overlap[q,k,'aod'] == a, f'AOD row count differs from audit at {q} {k}')
            expected = dict(total=n, aod=a, mutations=b, delta=b-a, both=both,
                            lost=a-both, gained=b-both, neither=n-a-b+both,
                            aod_pct=f'{100*a/n:.6f}', mutations_pct=f'{100*b/n:.6f}',
                            delta_pp=f'{100*(b-a)/n:.6f}')
            for name, value in expected.items():
                require(data[q,k][name] == str(value), f'Invalid {q} {k} comparison {name}')
    return len(data)


def audit(folder):
    files = paths(folder)
    hashes = {k: file_hash(v) for k,v in files.items()}
    cat = catalog()
    prior, bank_size = prior_evidence(folder, hashes, cat)
    changes = dict(traces={}, scores={})
    tally = [dict(round=f'Q{q}', total=0, answered=0, unresolved=0, **dict.fromkeys(METRICS, 0))
             for q in range(BUDGET+1)]
    shared, counts, labels, stops, overlap = (Counter() for _ in range(5))
    ids = sorted(cat.targets.rows)
    baseline = records(FULL/'dialogues.jsonl.gz')
    fresh = records(folder/'dialogues.jsonl.gz')
    with gzip.open(folder/'submissions.csv.gz', 'rt') as stream, gzip.open(FULL/'submissions.csv.gz', 'rt') as aod:
        rows = zip(ids, baseline, fresh, csv.DictReader(stream), csv.DictReader(aod), strict=True)
        for n, (i, base, trace, published, old) in enumerate(rows, 1):
            require(i == base['id'] == trace['id'] == int(published['id']) == int(old['id']),
                    f'Cohort mismatch at row {n}')
            row = cat.case(i)
            primary = cat.targets.refs[cat.targets.rows[i][1][0]]
            try:
                menu = shared_evidence(cat, row, base, trace)
                stages, bank, stop, outcomes = scored(row, menu, primary, trace)
                questions = len(stages)-1
                fields = dict(path=row['path'], label=row['status'], reference=primary['id'],
                              scope=row['scope'], bitwidth=row['bitwidth'], time=row['time'],
                              proposed=len(menu), typed=len(trace['use']), terminal=stop,
                              questions=questions, bank_questions=bank)
                require(all(str(v) == published[k] for k,v in fields.items()), 'Submission metadata mismatch')
                check_flags(published, outcomes)
                for q, (total, state) in enumerate(zip(tally, outcomes, strict=True)):
                    require(int(published[f'Q{q}_survivors']) == len(stages[min(q, questions)]),
                            f'Q{q} survivor count')
                    total['total'] += 1
                    total['answered'] += int(q <= questions)
                    total['unresolved'] += int(q >= questions and stop == 'timeout')
                    for k, hit in zip(METRICS, state, strict=True):
                        total[k] += int(hit)
                        prior_hit = old[f'Q{q}_{k}']
                        require(prior_hit in ('0','1'), 'Invalid AOD score flag')
                        if prior_hit == '1':
                            overlap[total['round'],k,'aod'] += 1
                            overlap[total['round'],k] += int(hit)
                if i in prior:
                    check_prior(row, menu, primary, trace, outcomes, prior.pop(i), changes)
            except Exception as exc:
                raise ValueError(f'Dialogue #{i} at row {n}: {exc}') from exc
            shared.update(submissions=1, usable=len(trace['use']), pairLabels=2, pairVotes=2*len(trace['use']),
                          bankLabels=len(trace['bank']), bankVotes=len(stages[0])*len(trace['bank']))
            counts.update(total=questions, bank=bank, solver=questions-bank)
            labels[row['status']] += 1
            stops[stop] += 1
            if n % 5000 == 0:
                print(f'{n:,} submissions checked', flush=True)
    require(not prior and shared['bankLabels'] == bank_size, 'Incomplete shared evidence')
    require(labels == {'BOTH':21857, 'UNDERCONSTRAINED':12733, 'OVERCONSTRAINED':8230}, 'Label counts')
    require(tally[-1]['semantic'] == stops['equivalent'], 'Semantic terminal count')
    check_rates(folder, tally)
    comparisons = check_changes(folder, tally, overlap)
    require(all(file_hash(v) == hashes[k] for k,v in files.items()), 'Audit input changed')
    matched = dict(submissions=len(cat.study), identicalTraces=len(cat.study)-len(changes['traces']),
                   identicalScores=len(cat.study)-len(changes['scores']), differences=changes)
    report = dict(submissions=len(ids), labels=labels, terminal=stops, questions=counts, rounds=tally,
                  sharedWithAOD=shared, previousMutationRun=matched, pairedComparisons=comparisons, sha256=hashes,
                  evidence='Replayed stored votes and verdicts. Checked the baseline candidate masks, '
                           'pair votes, ordered bank digests, labels and shared votes. Recomputed primary '
                           'scores independently, without a new solver run.')
    tmp = folder/'audit.json.tmp'
    tmp.write_text(json.dumps(report,indent=2)+'\n')
    tmp.replace(folder/'audit.json')
    print(f"Verified {len(ids):,} rows, {counts['total']:,} answers and all Q0–Q8 rates. "
          f"Of {len(cat.study):,} prior trials, {matched['identicalTraces']:,} traces and "
          f"{matched['identicalScores']:,} score vectors matched.")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', nargs='?', type=Path, default=RESULTS)
    audit(parser.parse_args().folder)
