"""Replay Studio dialogues and check paired results against mutation-only v3.8.

The Alloy truth values and terminal checks are recorded evidence. No solver is
invoked. The published scores never enter the reconstruction of Studio outcomes.
"""
import argparse
from collections import Counter
import csv
import gc
import gzip
import json
import multiprocessing as mp
from pathlib import Path

from audit_experiment import BUDGET, METRICS, ROOT, Catalog, anchors, file_hash, key, lex, require
from audit_mutations import check_flags, check_rates, scored
from oracle import digest
from recovery import sections
from report_oracle import pools, records
from run_matched import FULL, RESULTS as MATCHED, indices
from run_mutations import RESULTS as PRIOR
from run_studio import RESULTS, plan as studio_plan
from study import _OPS
from studio_catalog import learner_nodes, make_catalog, trees
from studio_mutations import DEPTH, LIMIT, CATEGORIES, SUBJECT

FILES = ('inputs.json', 'dialogues.jsonl.gz', 'submissions.csv.gz', 'rates.csv', 'comparison.csv')
N = 42820
SUBJECTS = frozenset(CATEGORIES.values())


def evidence(folder, diagnostics):
    frozen = json.loads((PRIOR/'audit.json').read_text())
    plan = json.loads((folder/'inputs.json').read_text())
    old = json.loads((PRIOR/'inputs.json').read_text())
    require(plan['hashes'] == old['hashes'] and all(plan[k] == v for k,v in studio_plan().items()),
            'Changed v3.8 inputs or Studio run policy')
    paths = {p: folder/p for p in (*FILES, 'aod-comparison.csv', 'archive-comparison.csv',
                                   'archive.csv.gz','summary.json')}
    for control in (FULL,MATCHED):
        paths[control.name+'/submissions.csv.gz'] = control/'submissions.csv.gz'
    if diagnostics:
        paths.update({p:folder/p for p in ('exclusions.json','exclusions.csv')})
        paths['tools/diagnose_studio.py'] = ROOT/'tools/diagnose_studio.py'
    paths.update({PRIOR.name+'/'+p: PRIOR/p for p in (*FILES, 'audit.json')})
    pins = {**plan['hashes'], **plan['scripts'], **old['scripts']}
    paths.update({p: ROOT/p for p in pins})
    for p in ('audit_studio.py','audit_mutations.py','audit_experiment.py','report_oracle.py'):
        paths['tools/'+p] = ROOT/'tools'/p
    hashes = {p:file_hash(path) for p,path in paths.items()}
    for p,v in pins.items():
        require(hashes[p] == v, 'Changed input '+p)
    for p in FILES:
        require(hashes[PRIOR.name+'/'+p] == frozen['sha256'][p], 'Changed baseline '+p)
    for control in (FULL,MATCHED):
        p = control.name+'/submissions.csv.gz'
        require(hashes[p] == frozen['sha256'][p], 'Changed control '+p)
    for p in ('tools/audit_mutations.py','tools/audit_experiment.py','tools/report_oracle.py'):
        require(hashes[p] == frozen['sha256'][p], 'Changed replay code '+p)
    require(hashes['dialogues.jsonl.gz'] == plan['dialoguesSha256'], 'Changed Studio dialogues')
    require(frozen['sha256']['dialogues.jsonl.gz'] == old['dialoguesSha256'], 'Changed prior dialogues')
    return paths, hashes, frozen


def check_exclusions(folder, hashes, totals):
    """Verify the legacy and Studio counts per submission and all excluded raw indices."""
    summary = json.loads((folder/'exclusions.json').read_text())
    for p in ('inputs.json','dialogues.jsonl.gz','exclusions.csv','tools/diagnose_studio.py','src/Experiment.java'):
        require(summary['sha256'][p] == hashes[p], 'Changed diagnostic input '+p)
    for p in ('inputs.json','dialogues.jsonl.gz'):
        require(summary['sha256'][f'results/{PRIOR.name}/{p}'] == hashes[f'{PRIOR.name}/{p}'],
                'Changed diagnostic control '+p)
    require(summary['mode'] == 'complete' and summary['rows'] == N and summary['newLegacyExcluded'] == 0,
            'Incomplete exclusion diagnostics')
    require(all(summary[k] == totals[k] for k in ('excludedUnknown','withUnknown','legacyExcluded','studioExcluded')),
            'Exclusion totals differ from dialogues')
    require(summary['legacyWithUnknown'] == totals['legacyAffected'] and
            summary['studioWithUnknown'] == totals['studioAffected'], 'Incorrect exclusion cohort sizes')
    legacy_classes, studio_classes = Counter(), Counter()
    with (folder/'exclusions.csv').open(newline='') as stream:
        rows = csv.DictReader(stream)
        before,after = (records(p/'dialogues.jsonl.gz') for p in (PRIOR,folder))
        for old,new in zip(before,after,strict=True):
            last, legacy = -1, 0
            for _ in range(new['excludedUnknown']):
                row = next(rows,None)
                require(row and int(row['id']) == new['id'], 'Missing or misordered exclusion')
                index = int(row['candidateIndex'])
                require(last < index < new['proposed'] and index not in new['use'],
                        'Duplicate, usable or invalid excluded candidate')
                last = index
                legacy += int(index < old['proposed'])
                classes = legacy_classes if index < old['proposed'] else studio_classes
                classes[row['exceptionClass']] += 1
            require(legacy == old['excludedUnknown'], 'Legacy exclusions changed')
        require(next(rows,None) is None and legacy_classes == summary['legacyByClass'] and
                studio_classes == summary['studioByClass'] and legacy_classes+studio_classes == summary['byClass'],
                'Exclusion table mismatch')
    return legacy_classes+studio_classes


def source_catalog(catalog):
    """Give the generator only the submitted body, schema and learner tree."""
    require(len(trees()) == len(catalog.raw), 'Incomplete syntax inventory')
    view = make_catalog(catalog,'studio')
    view.__dict__ = dict(mode='studio', schemas=catalog.schemas,
                         row=lambda i: {'body':catalog.row(i)['body']},
                         example=lambda i: {'schema':catalog.example(i)['schema']})
    return view


def check_programs(row, menu, n):
    """Rebuild each new body by applying the edits in reverse offset order."""
    body = row['body']
    nodes = learner_nodes(row['id'],body)
    programs = studio.programs(row['id'])
    require(len(programs) == len(menu) <= LIMIT, 'Proposal budget')
    for j,((source,changes),(candidate,kind)) in enumerate(zip(programs,menu,strict=True)):
        require(source == candidate and (j < n) == (not changes), 'Program alignment')
        if j < n:
            continue
        require(kind == 'studio' and 1 <= len(changes) <= DEPTH, 'Program depth')
        result, end = body, len(body)
        for edit in reversed(changes):
            a,b = edit.start,edit.end
            require(0 <= a <= b <= end and body[a:b] == edit.before, 'Overlapping or stale edit')
            require(edit.action in ('CREATE','UPDATE','DELETE') and edit.subject in SUBJECTS and
                    (not edit.operator or edit.operator in SUBJECT), 'Invalid operation')
            if nodes:
                require(0 <= edit.node < len(nodes), 'Unknown syntax node')
                node = nodes[edit.node]
                require(node['start'] <= a <= b <= node['end'], 'Edit outside source occurrence')
            else:
                require(edit.node == -1 and a == b == len(body) and not body.strip(), 'Empty-body edit')
            result, end = result[:a]+edit.after+result[b:], a
        require(result.strip() == source, 'Source replay mismatch')


def check_prefix(row, menu, old, new):
    """Project the expanded arm onto the original prefix, before pair filtering."""
    full = Catalog.menu(base, row)
    prior = [full[j] for j in indices(full, 'mutations')]
    n = len(prior)
    require(menu[:n] == prior and all(k == 'studio' for _,k in menu[n:]), 'Wrong menu provenance')
    require(len({s for s,_ in menu}) == len(menu), 'Repeated proposal')
    require(new['proposed'] == len(menu) and old['proposed'] == n, 'Menu size')
    unused = len(menu)-n-(len(new['use'])-len(old['use']))
    require(type(new['excludedUnknown']) is int and
            0 <= new['excludedUnknown']-old['excludedUnknown'] <= unused, 'Invalid excluded prediction count')
    require(new['labels'] == old['labels'] and new['bankSha256'] == old['bankSha256'], 'Labels or bank')
    require([j for j in new['use'] if j < n] == old['use'], 'Changed shared type mask')
    width = len(old['use'])
    for k in ('before','after'):
        require(new[k][:width] == old[k], 'Changed pair votes '+k)
    for x,y in zip(new['bank'], old['bank'], strict=True):
        require(y == {**x, 'bits':x['bits'][:width]}, 'Changed bank indices, labels or shared votes')
    return n


def witnesses(trace, stages):
    """Align solver votes by concrete instance and original raw candidate index."""
    for step,stage in zip([*trace['steps'],trace['terminal']], stages, strict=True):
        obj = step.get('solver',step)
        if 'instance' in obj:
            yield key(obj['instance']), (obj.get('answer', obj.get('reference')),
                                         dict(zip(stage, obj['bits'], strict=True)))


def shared_evidence(old, new, stages, n):
    previous = list(pools(old))
    current = [[new['use'][k] for k in pool] for pool in stages]
    require(previous[0] == [k for k in current[0] if k < n], 'Changed pair survivors')
    before, after = old['terminal']['result'], new['terminal']['result']
    # An unresolved split at Q8 may leave extra survivors in either arm.
    original = set(previous[-1])
    common = {k for k in current[-1] if k < n}
    if before == 'equivalent':
        require(original <= common, 'Eliminated a previously equivalent mutation')
    if after == 'equivalent':
        require(common <= original, 'New agreement contradicts prior elimination')
        require(not common or before not in ('empty','different'), 'Contradictory verdicts')
    if after == 'different':
        require(before != 'equivalent', 'Counterexample contradicts prior agreement')
    shared = Counter(submissions=1, usable=len(old['use']), pairLabels=2,
                     pairVotes=2*len(old['use']), bankLabels=len(old['bank']),
                     bankVotes=len(previous[0])*len(old['bank']))
    prior = dict(witnesses(old,previous))
    for instance,(answer,votes) in witnesses(new,current):
        if instance in prior:
            label, other = prior[instance]
            overlap = votes.keys() & other.keys()
            require(label == answer and all(votes[k] == other[k] for k in overlap),
                    'Changed solver label or shared witness votes')
            shared.update(commonSolverLabels=1, commonSolverVotes=len(overlap))
    return shared


def archive_scores(row, menu, use, stages, outcomes):
    """Historical score: require the archived repair at Q0, then operator-only alternatives."""
    entry = base.study.get(str(row['id']))
    if entry is None:
        return None
    source, target = lex(row['body']), lex(entry['body'])
    expected = tuple(entry['sites'])
    candidates = {k:lex(menu[use[k]][0]) for k in stages[0]}
    available = target in candidates.values()
    require(available == any(candidates[k] == target for k in stages[-1]), 'Archive repair eliminated')

    def sites(actual):
        if actual == target:
            return expected
        if len(actual) != len(source):
            return None
        changed = tuple(j for j,t in enumerate(source) if t != actual[j])
        if any(source[j] not in _OPS or actual[j] not in _OPS for j in changed):
            return None
        return changed

    locations = {k:sites(t) for k,t in candidates.items()}
    scores = []
    for q,state in enumerate(outcomes):
        live = stages[min(q,len(stages)-1)]
        positions = {locations[k] for k in live}
        scores.append((available and all(candidates[k] == target for k in live),
                       available and positions == {expected},
                       available and None not in positions and all(len(p)==len(expected) for p in positions),
                       available and state[3]))
    return available, scores


def verify(item):
    i,old,trace,reported = item
    try:
        require(i == old['id'] == trace['id'] == int(reported['id']), 'Cohort mismatch')
        row = base.case(i)
        require(row['source'].startswith(row['prefix']+row['body']) and
                digest(row['source'].encode()) == row['sha256'], 'Changed learner source')
        support = lex(sections(row)[0])
        menu = studio.menu({'id':i})
        n = check_prefix(row, menu, old, trace)
        check_programs(row, menu, n)
        distance,ids = base.targets.rows[i]
        primary = base.targets.refs[ids[0]]
        stages,bank,stop,outcomes = scored(row, menu, primary, trace)
        shared = shared_evidence(old, trace, stages, n)
        check_flags(reported, outcomes)
        questions = len(stages)-1
        labels = {base.targets.keys[j]:j for j in ids}
        matches = [labels.get((lex(body),support)) for body,_ in menu]
        nearest = [matches[j] for j in trace['use']]
        edits = len(anchors(lex(row['body']), lex(primary['body']))) + len(
            anchors(support, lex(primary['support'])))
        legacy = sum(trace['use'][k] < n for k in stages[-1])
        fields = dict(path=row['path'], label=row['status'], basis=row['basis'], scope=row['scope'],
                      bitwidth=row['bitwidth'], time=row['time'], reference=primary['id'],
                      minima=len(ids), distance=distance, target_edits=edits, proposed=len(menu),
                      typed=len(nearest), primary_proposed=int(ids[0] in matches),
                      primary_available=int(ids[0] in nearest),
                      any_nearest_available=int(any(x is not None for x in nearest)),
                      questions=questions, bank_questions=bank, terminal=stop,
                      legacy_final=legacy, expanded_final=len(stages[-1])-legacy,
                      excluded_unknown=trace['excludedUnknown'])
        for k,v in fields.items():
            require(reported[k] == str(v), 'Incorrect '+k)
        require((ids[0] in nearest) == any(nearest[k] == ids[0] for k in stages[0]),
                'Available primary lost at pair filter')
        nearest_flags = []
        for q in range(BUDGET+1):
            pool = stages[min(q,questions)]
            choices = {nearest[j] for j in pool}
            hit = len(choices) == 1 and None not in choices
            nearest_flags.append(hit)
            require(reported[f'Q{q}_survivors'] == str(len(pool)), f'Q{q} survivors')
            require(reported[f'Q{q}_any_nearest'] == str(int(hit)), f'Q{q} nearest')
        fields.update(excludedUnknown=trace['excludedUnknown'], withUnknown=int(trace['excludedUnknown']>0),
                      legacyExcluded=old['excludedUnknown'], legacyAffected=int(old['excludedUnknown']>0),
                      studioExcluded=trace['excludedUnknown']-old['excludedUnknown'],
                      studioAffected=int(trace['excludedUnknown']>old['excludedUnknown']),
                      studioPrograms=len(menu)-n)
        return fields, shared, outcomes, nearest_flags, archive_scores(row,menu,trace['use'],stages,outcomes)
    except Exception as exc:
        raise ValueError(f'Submission #{i}: {exc}') from exc


def compare(path, arm, previous, published, size):
    """Zip verified per-row scores before computing paired changes, including losses."""
    counts = Counter()
    columns = [f'Q{q}_{k}' for q in range(BUDGET+1) for k in METRICS]
    n = 0
    for old,new in zip(previous,published,strict=True):
        require(old['id'] == new['id'], 'Unpaired comparison '+arm)
        n += 1
        for col in columns:
            counts[col,old[col],new[col]] += 1
    require(n == size, 'Wrong comparison cohort')
    with path.open(newline='') as f:
        rows = list(csv.DictReader(f))
    paired = {(r['round'],r['metric']):r for r in rows}
    require(len(paired) == len(rows) == len(columns), 'Missing or duplicate comparisons')
    for col in columns:
        q,k = col.split('_')
        both,lost,gained,neither = (counts[col,x,y] for x,y in ('11','10','01','00'))
        require(both+lost+gained+neither == n, 'Invalid comparison flags')
        a,b = both+lost,both+gained
        expected = {arm:a, arm+'_pct':f'{100*a/n:.6f}', 'total':n, 'studio':b,
                    'studio_pct':f'{100*b/n:.6f}', 'delta':b-a, 'delta_pp':f'{100*(b-a)/n:.6f}',
                    'both':both, 'gained':gained, 'lost':lost, 'neither':neither}
        for name,value in expected.items():
            require(paired[q,k][name] == str(value), f'Incorrect {arm} {q} {k} comparison {name}')
    return len(paired)


def comparisons(folder,archive):
    verified = {}
    for arm,control,filename in (('mutations',PRIOR,'comparison.csv'),('aod',FULL,'aod-comparison.csv')):
        with gzip.open(control/'submissions.csv.gz','rt') as old, gzip.open(folder/'submissions.csv.gz','rt') as new:
            verified[arm] = compare(folder/filename, arm, csv.DictReader(old), csv.DictReader(new), N)
    with gzip.open(MATCHED/'submissions.csv.gz','rt') as src, gzip.open(folder/'archive.csv.gz','rt') as dst:
        old = [r for r in csv.DictReader(src) if r['menu']=='mutations' and r['scoring']=='archive']
        new = list(csv.DictReader(dst))
    require(len(archive) == len(new) == 2236, 'Incomplete archive')
    for i,r in zip(sorted(archive),new,strict=True):
        available, scores = archive[i]
        require(int(r['id']) == i and r['available'] == str(int(available)), 'Incorrect archive gate')
        check_flags(r,scores)
    verified['archive'] = compare(folder/'archive-comparison.csv','mutations',old,new,len(archive))
    return verified


def audit(folder,jobs,diagnostics=False):
    global base, studio
    paths,hashes,frozen = evidence(folder,diagnostics)
    base = Catalog()
    studio = source_catalog(base)
    ids = sorted(base.targets.rows)
    require(len(ids) == N, 'Incorrect cohort')
    rounds = [dict(round=f'Q{q}', total=0, answered=0, unresolved=0, any_nearest=0,
                   **dict.fromkeys(METRICS,0)) for q in range(BUDGET+1)]
    shared,totals,labels,stops = (Counter() for _ in range(4))
    archive = {}
    gc.collect()
    gc.freeze()
    with gzip.open(folder/'submissions.csv.gz','rt') as fresh, \
            mp.get_context('fork').Pool(jobs) as pool:
        items = zip(ids,records(PRIOR/'dialogues.jsonl.gz'),records(folder/'dialogues.jsonl.gz'),
                    csv.DictReader(fresh), strict=True)
        checked = pool.imap(verify,items,chunksize=64)
        for i,(fields,common,outcomes,nearest_flags,archived) in zip(ids,checked,strict=True):
            if archived is not None:
                archive[i] = archived
            shared.update(common)
            totals.update({k:fields[k] for k in ('proposed','typed','primary_proposed','primary_available',
                           'any_nearest_available','questions','bank_questions','excludedUnknown',
                           'withUnknown','studioPrograms','legacyExcluded','legacyAffected',
                           'studioExcluded','studioAffected')})
            labels[fields['label']] += 1
            stops[fields['terminal']] += 1
            for q,(r,state) in enumerate(zip(rounds,outcomes,strict=True)):
                r['total'] += 1
                r['any_nearest'] += int(nearest_flags[q])
                r['answered'] += int(q <= fields['questions'])
                r['unresolved'] += int(q >= fields['questions'] and fields['terminal'] == 'timeout')
                for k,hit in zip(METRICS,state,strict=True):
                    r[k] += int(hit)
            if shared['submissions'] % 5000 == 0:
                print(f"{shared['submissions']:,} checked",flush=True)
    require(labels == frozen['labels'] and rounds[-1]['semantic'] == stops['equivalent'], 'Label or stop count')
    require(all(shared[k] == v for k,v in frozen['sharedWithAOD'].items()), 'Missing shared evidence')
    for r in rounds:
        r['any_nearest_pct'] = f"{100*r['any_nearest']/N:.6f}"
    check_rates(folder,rounds)
    checks = comparisons(folder,archive)
    summary = json.loads((folder/'summary.json').read_text())
    available = sum(item[0] for item in archive.values())
    require(available == summary['archive_available'] and totals['excludedUnknown'] == summary['excluded_unknown']
            and totals['withUnknown'] == summary['rows_with_exclusions'], 'Incorrect coverage summary')
    require(all(summary[k] == totals[k] for k in ('proposed','typed','primary_proposed','primary_available',
                'any_nearest_available','questions','bank_questions')), 'Incorrect summary totals')
    exclusions = check_exclusions(folder,hashes,totals) if diagnostics else None
    require(all(file_hash(path) == hashes[p] for p,path in paths.items()), 'Audit input changed')
    report = dict(submissions=N, labels=labels, terminal=stops, totals=totals, rounds=rounds,
                  sharedWithMutations=shared, pairedComparisons=checks, sha256=hashes,
                  archive=dict(submissions=len(archive),available=available),
                  checkedExclusionsByClass=exclusions,
                  evidence='Replayed recorded votes and bounded verdicts without re-solving. '
                           'Rebuilt learner-only menus and replayed source edits. Checked the original '
                           'prefix, usable mask, pair votes, ordered bank digests, '
                           'labels, shared bank votes and coincident solver witnesses. Recomputed '
                           'survivors, primary scores, nearest matches, archive gate and paired gains and losses.')
    tmp = folder/'audit.json.tmp'
    tmp.write_text(json.dumps(report,indent=2)+'\n')
    tmp.replace(folder/'audit.json')
    print(f"Verified {N:,} submissions, {totals['questions']:,} questions and {sum(checks.values())} comparisons.")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',nargs='?',type=Path,default=RESULTS)
    parser.add_argument('-j','--jobs',type=int,default=4)
    parser.add_argument('--check-exclusions', action='store_true', help='Require the separate exclusion diagnostics')
    args = parser.parse_args()
    audit(args.folder,args.jobs,args.check_exclusions)
