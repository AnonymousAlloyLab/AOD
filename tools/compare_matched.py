"""Paired comparison of frozen AOD and historical hidden-count recovery.

The archive scoring view uses the operator vocabulary with a target-coverage
gate. The aligned and primary views use the same deterministic token edit
scoring on two different endpoints. These two views credit bounded equivalence
independently of endpoint availability. An unrun archive path gets no credit.
"""
import argparse
from collections import Counter
import csv
import gzip
import json
from pathlib import Path
from statistics import median

from oracle import Catalog, ROOT, digest, manifest, require
from run_matched import ARMS, RESULTS, FULL, indices
from audit_experiment import replay, scores, lex
from report_oracle import pools as menu_pools, records, table
from recovery import sections
from study import score as operator_score

MENUS = ('original', 'aod', *ARMS)
VIEWS = ('archive', 'aligned', 'primary')
FIELDS = ('exact', 'locations', 'count', 'semantic')
ROUNDS = range(9)


def sha(path):
    return digest(path.read_bytes())


def inputs(folder, cat):
    plan = json.loads((FULL/'inputs.json').read_text())
    archive = json.loads((folder/'archive-inputs.json').read_text())
    runs = json.loads((folder/'runs.json').read_text())
    require(plan['hashes'] == manifest(), 'Changed AOD inputs')
    require(sha(FULL/'dialogues.jsonl.gz') == plan['dialoguesSha256'], 'Changed AOD traces')
    require(all(sha(ROOT/name) == val for name, val in archive['aod'].items()), 'Archive inputs')
    require(sha(folder/'archive.json.gz') == archive['sha256'], 'Changed archive')
    require(sha(FULL/'inputs.json') == runs['oracleInputs'] and
            sha(ROOT/'tools/run_matched.py') == runs['runner'], 'Run provenance')
    with gzip.open(folder/'archive.json.gz') as f:
        old = {int(i): x for i,x in json.load(f).items()}
    ids = set(map(int, cat.study))
    require(len(ids) == len(old) == 2236 and set(old) == ids <= cat.targets.rows.keys(), 'Cohort')
    traces = {}
    for menu in MENUS[1:]:
        path = FULL/'dialogues.jsonl.gz' if menu == 'aod' else folder/(menu+'.jsonl.gz')
        if menu in ARMS:
            require(sha(path) == runs['runs'][menu]['sha256'], menu)
        rows = [t for t in records(path) if menu != 'aod' or t['id'] in ids]
        require([t['id'] for t in rows] == sorted(ids), menu)
        traces[menu] = {t['id']: t for t in rows}
    with gzip.open(FULL/'submissions.csv.gz', 'rt') as f:
        full = {int(r['id']): r for r in csv.DictReader(f) if int(r['id']) in ids}
    require(set(full) == ids, 'AOD score join')
    return old, traces, full


def verify_subset(base, item, pick):
    """Check the two new runs against all shared pair and bank predictions."""
    i = base['id']
    for field in ('labels', 'bankSha256'):
        require(base[field] == item[field], (i, field))
    positions = {j: k for k,j in enumerate(base['use'])}
    require(item['use'] == [k for k,j in enumerate(pick) if j in positions], (i,'mask'))
    retain = [positions[pick[j]] for j in item['use']]
    def project(bits):
        return ''.join(bits[j] for j in retain)
    for field in ('before','after'):
        require(project(base[field]) == item[field], (i,field))
    for x, y in zip(base['bank'], item['bank'], strict=True):
        require(y == {**x, 'bits':project(x['bits'])}, (i,'bank votes'))
    # Once the full menu reaches bounded agreement, every surviving candidate
    # in the smaller menu must remain indistinguishable from the oracle.
    if base['terminal']['result'] == 'equivalent':
        shared = set(list(menu_pools(base))[-1]).intersection(pick)
        if shared:
            final = {pick[j] for j in list(menu_pools(item))[-1]}
            require(item['terminal']['result'] == 'equivalent' and shared == final,
                    (i,'different equivalent survivors'))


def original(old, entry):
    labels = list(old['pool'])
    pos = {k:j for j,k in enumerate(labels)}
    stages = [[pos[k] for k in pool] for pool in old['stages']]
    require(bool(stages) == old['covered'] and all(entry['label'] in s for s in old['stages']),
            old['uid'])
    if stages:
        require(set(stages[0]) == set(pos.values()) and
                all(set(y) < set(x) for x,y in zip(stages, stages[1:])), old['uid'])
    return list(old['pool'].values()), stages or [[]], 'equivalent' if stages else 'missed'


def old_scores(old, entry):
    """Reconstruct study outcomes directly from the original operator labels."""
    def sites(label):
        return tuple(int(op.split(':',1)[0]) for op in label.split('|'))
    expected = tuple(entry['sites'])
    masks = []
    for pool in old['stages']:
        locations = {sites(e) for e in pool}
        masks.append((pool == [entry['label']], locations == {expected},
                      {len(t) for t in locations} == {len(expected)}))
    return masks


def compare(row, entry, old, primary, full, pools, options, stop, kinds, method, size, available):
    archive = dict(body=entry['body'], support=row['suffix'][1:])
    historical = method == 'original'
    target = lex(archive['body'])
    q0, final = pools[0], pools[-1]
    hits = {k for k,x in enumerate(options) if lex(x) == target}
    primary_hits = {k for k,x in enumerate(options) if lex(x) == lex(primary['body'])}
    covered = bool(hits)
    require(covered == bool(hits.intersection(final)), (row['id'],method,'lost archive'))
    if historical:
        require(covered == old['covered'], old['uid'])
    else:
        require(bool(primary_hits) == bool(primary_hits.intersection(final)), row['id'])
    other = {kinds[k] for k in final if k not in hits}
    summary = dict(id=row['id'], menu=method, usable=size, terminal=stop,
                   questions=len(pools)-1, initial=len(q0), final=len(final),
                   final_forms=len({lex(options[k]) for k in final}),
                   archive_available=int(covered), primary_available=int(available),
                   primary_final=int(bool(primary_hits.intersection(final))),
                   alternatives=' '.join(sorted(other)))
    labels = old_scores(old, entry) if historical else None
    projected = []
    for j,pool in enumerate(pools):
        state = operator_score(row['body'], [options[k] for k in pool], entry)
        measures = tuple(state[f] for f in FIELDS[:3])
        if historical and covered:
            require(measures == labels[j], (row['id'],j,'operator projection'))
        projected.append(measures)
    results = {}
    for view, ref in [('aligned',archive), ('primary',primary)]:
        results[view] = list(scores(row, ref, options, pools, stop))
    for q in ROUNDS:
        semantic = results['aligned'][q][3]
        state = projected[min(q,len(projected)-1)]+(semantic,)
        gated = state if covered else (False,)*4
        results.setdefault('archive',[]).append(gated)
        if historical:
            require(results['aligned'][q] == gated, (row['id'],q,'original aligned'))
        if method == 'aod':
            require(results['primary'][q] == tuple(bool(int(full[f'Q{q}_{k}'])) for k in FIELDS),
                    (row['id'],q,'frozen scores'))
            require(int(full[f'Q{q}_survivors']) == len(pools[min(q,len(pools)-1)]), row['id'])
        for view in VIEWS:
            exact, location, count, _ = results[view][q]
            require(exact <= location <= count, (row['id'],view,q))
    return summary, results


def cases(cat, old, traces, full):
    cohort, menus, rows = [], [], []
    for i in sorted(old):
        prior, entry, row, published = old[i], cat.study[str(i)], cat.case(i), full[i]
        require(prior['uid'] == entry['uid'] and row['path'] == published['path'], i)
        refs = cat.targets.rows[i][1]
        primary = cat.targets.refs[refs[0]]
        require(not lex(sections(row)[0]) and not lex(primary['support']), i)
        same = lex(entry['body']) == lex(primary['body'])
        tied = any(lex(entry['body']) == lex(cat.targets.refs[j]['body']) for j in refs)
        require((row['scope'], row['bitwidth'], row['time']) == (3,4,0), i)
        context = prior['bounds'].startswith('for 3 ') and prior['envSame'] and prior['oracleSame']
        cohort.append(dict(id=i, path=row['path'], archived_line=prior['line'], archived_path=prior['path'],
                           uid=entry['uid'], task=row['group']+'/'+row['predicate'], label=row['status'],
                           archived_edits=len(entry['sites']), primary_edits=int(published['target_edits']),
                           primary_id=primary['id'], same_primary=int(same), any_nearest=int(tied),
                           old_bounds=prior['bounds'], same_environment=int(prior['envSame']),
                           same_oracle_text=int(prior['oracleSame']), same_context=int(context),
                           same_pair=int(prior['initialPairSame']), old_labels=prior['desired'],
                           aod_labels='10' if row['accept'] else '01'))
        menu = cat.menu(row)
        for method in MENUS:
            if method == 'original':
                opts, stages, stop = original(prior,entry)
                kinds = ['operator'] * len(opts)
                size, available = prior['menu'], prior['primaryAvailable']
            else:
                trace = traces[method][i]
                raw = menu
                if method in ARMS:
                    pick = indices(menu,method)
                    verify_subset(traces['aod'][i],trace,pick)
                    raw = [menu[j] for j in pick]
                require(trace['proposed'] == len(raw), i)
                stages, _, stop = replay(trace,row,raw)
                opts = [raw[j][0] for j in trace['use']]
                kinds = [raw[j][1] for j in trace['use']]
                size = len(opts)
                available = any(lex(b) == lex(primary['body']) for b in opts)
            summary, runs = compare(row,entry,prior,primary,published,stages,opts,stop,kinds,
                                    method,size,available)
            menus.append(summary)
            for view in VIEWS:
                scores_by_round = {f'Q{q}_{k}':int(value) for q,state in enumerate(runs[view])
                                   for k,value in zip(FIELDS,state,strict=True)}
                rows.append(dict(id=i, menu=method, scoring=view, **scores_by_round))
        if len(cohort)%500 == 0:
            print(len(cohort),'matched submissions checked', flush=True)
    return cohort, menus, rows

def rates(rows, ids, budgets):
    selection = {(m,v):[] for m in MENUS for v in VIEWS}
    for item in rows:
        if item['id'] in ids:
            selection[item['menu'],item['scoring']].append(item)
    for (method,view), group in selection.items():
        require(len(group) == len(ids), (method,view))
        for q in budgets:
            result = dict(menu=method, scoring=view, round='Q'+str(q), total=len(group))
            for field in FIELDS:
                n = sum(r[f'Q{q}_{field}'] for r in group)
                result[field] = n
                result[field+'_pct'] = f'{100*n/len(group):.6f}'
            yield result


def summarize(folder, cohort, menus, rows):
    table(folder/'cohort.csv.gz',cohort)
    table(folder/'menus.csv.gz',menus)
    table(folder/'submissions.csv.gz',rows)
    ids = {r['id'] for r in cohort}
    by_method = {(s['id'], s['menu']):s for s in menus}
    measures = {(s['id'],s['menu'],s['scoring']):s for s in rows}
    def hits(m, field='exact', view='archive'):
        return {i for i in ids if measures[i,m,view]['Q8_'+field]}
    def covered(m):
        return {i for i in ids if by_method[i,m]['archive_available']}
    samples = dict(same_context={r['id'] for r in cohort if r['same_context']},
                   same_primary={r['id'] for r in cohort if r['same_primary']},
                   both_cover=covered('original') & covered('aod'),
                   all_cover=set.intersection(*(covered(m) for m in MENUS)),
                   single_edit={r['id'] for r in cohort if r['archived_edits']==1},
                   multiple_edits={r['id'] for r in cohort if r['archived_edits']>1})
    table(folder/'rates.csv',list(rates(rows,ids,ROUNDS)))
    table(folder/'subsets.csv',[dict(subset=k,**s) for k,subset in samples.items()
                                for s in rates(rows,subset,[8])])
    transitions = []
    for field in FIELDS:
        old = hits('original',field)
        new = hits('aod',field)
        reduced = hits('no-peers',field)
        lost = old-new
        transitions.append(dict(metric=field, both=len(old & new), lost=len(lost),
                                gained=len(new-old), neither=len(ids-(old|new)),
                                lost_target_missing=len(lost-covered('aod')),
                                lost_target_present=len(lost & covered('aod')),
                                lost_restored_without_peers=len(lost & reduced)))
    table(folder/'transitions.csv',transitions)
    groups = {}
    for method in MENUS:
        data = [r for r in menus if r['menu']==method]
        observed = [r for r in data if r['terminal'] != 'missed']
        groups[method] = dict(terminal=Counter(r['terminal'] for r in data),
                              archive_available=len(covered(method)),
                              primary_available=sum(r['primary_available'] for r in data),
                              questions=sum(r['questions'] for r in data),
                              median_menu=median(r['usable'] for r in data),
                              median_initial=median(r['initial'] for r in observed),
                              median_final=median(r['final'] for r in observed),
                              median_final_forms=median(r['final_forms'] for r in observed))
    ambiguous = (hits('original') - hits('aod')) & covered('aod')
    summary = dict(submissions=len(ids), tasks=len({r['task'] for r in cohort}),
                   groups=len({r['uid'] for r in cohort}),
                   menus=groups, subsets={k:len(v) for k,v in samples.items()},
                   same_pair=sum(r['same_pair'] for r in cohort),
                   different_labels=sum(r['old_labels']!=r['aod_labels'] for r in cohort),
                   different_scope=sum(not r['old_bounds'].startswith('for 3 ') for r in cohort),
                   different_environment=sum(not r['same_environment'] for r in cohort),
                   different_oracle_text=sum(not r['same_oracle_text'] for r in cohort),
                   archived_among_nearest=sum(r['any_nearest'] for r in cohort),
                   median_archived_count=median(r['archived_edits'] for r in cohort),
                   median_primary_count=median(r['primary_edits'] for r in cohort),
                   same_edit_count=sum(r['archived_edits']==r['primary_edits'] for r in cohort),
                   alternatives_among_lost_exact=Counter(by_method[i,'aod']['alternatives'] for i in ambiguous),
                   archive_exact_preserved_when_retargeted=len(hits('original') & hits('original','exact','primary')),
                   archive_hits_lost_removing_peers=len(covered('aod')-covered('no-peers')),
                   exact_gained_removing_peers=len(hits('no-peers')-hits('aod')),
                   exact_lost_removing_peers=len(hits('aod')-hits('no-peers')))
    (folder/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    for r in rates(rows,ids,[8]):
        print(r['menu'], r['scoring'], *(r[k] for k in FIELDS))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--folder', type=Path, default=RESULTS)
    args = parser.parse_args()
    cat = Catalog()
    summarize(args.folder, *cases(cat,*inputs(args.folder,cat)))
