"""Score the Studio arm on frozen dialogues. Compare matched rows with both controls."""
import argparse
from collections import Counter, defaultdict
import csv
import gc
import gzip
import json
import multiprocessing as mp
from pathlib import Path

from oracle import digest, require
from report_mutations import summarize, METRICS, N
from report_oracle import BUDGET, collect, pools, records, row_scores, table
from run_matched import RESULTS as MATCHED
from run_mutations import RESULTS as LOCAL
from run_studio import CACHE, RESULTS, FULL, catalog, plan
from study import score as operator_score, tokens
from studio_mutations import LIMIT, DEPTH

KEYS = ('id','path','label','basis','scope','bitwidth','time','reference','minima','distance','target_edits')
STAGES = ('proposed','usable','pair','final','bounded','exact')


def archive(row, source, menu, stages):
    """Repeat the original archive gate separately from the primary v3.8 scores."""
    entry = cat.study.get(str(row['id']))
    if not entry:
        return None
    hits = {j for j in stages[0] if tokens(menu[j][0]) == tokens(entry['body'])}
    covered = bool(hits)
    require(covered == bool(hits.intersection(stages[-1])), 'Archived repair lost')
    result = dict(id=row['id'],available=int(covered))
    flags = [operator_score(source['body'], [menu[k][0] for k in pool],entry) for pool in stages]
    for q in range(BUDGET+1):
        for field in METRICS:
            key = f'Q{q}_{field}'
            value = row[key] if field=='semantic' else flags[min(q,len(flags)-1)][field]
            result[key] = int(covered and value)
    return result


def score_trace(trace):
    i = trace['id']
    source = cat.case(i)
    row = row_scores(cat,source,trace)
    menu = cat.programs(i)
    stages = list(pools(trace))
    typed, pair, last = map(set,(trace['use'],stages[0],stages[-1]))
    row.update(excluded_unknown=trace['excludedUnknown'],
               legacy_final=sum(not menu[j][1] for j in last),
               expanded_final=sum(bool(menu[j][1]) for j in last))
    counts = defaultdict(lambda:[0]*len(STAGES))
    for j,(_,program) in enumerate(menu):
        labels = [('changes',str(len(program)) if program else 'legacy')]
        if program:
            labels.extend({('action',e.action) for e in program})
            labels.extend({('subject',e.subject) for e in program})
            labels.extend({('operator',e.operator) for e in program if e.operator})
        level = 1 + (j in typed) + (j in pair) + (j in last)
        for label in labels:
            bag = counts[label]
            for k in range(level):
                bag[k] += 1
            if j in last:
                bag[4] += row['Q8_semantic']
                bag[5] += row['Q8_exact']
    return row,archive(row,source,menu,stages),[(k,v,h) for (k,v),h in sorted(counts.items())]


def score(folder,jobs):
    global cat
    meta = json.loads((folder/'inputs.json').read_text())
    require(all(meta[k] == v for k,v in plan().items()), 'Unexpected menu or run inputs')
    traces = folder/'dialogues.jsonl.gz'
    require(digest(traces.read_bytes()) == meta['dialoguesSha256'], 'Changed traces')
    cat = catalog()
    gc.collect()
    gc.freeze()
    rows, historical = [], []
    totals = defaultdict(Counter)
    with mp.get_context('fork').Pool(jobs) as pool:
        for row,old,hist in pool.imap(score_trace,records(traces),chunksize=48):
            rows.append(row)
            if old:
                historical.append(old)
            for dim,label,counts in hist:
                totals[dim,label].update(dict(zip(STAGES,counts,strict=True)))
            if len(rows)%5000 == 0:
                print(len(rows),'scored',flush=True)
    require([x['id'] for x in rows] == sorted(cat.targets.rows), 'Cohort drift')
    require([x['id'] for x in historical] == sorted(map(int,cat.study)), 'Changed archive')
    histogram = [dict(dimension=k,value=v,**totals[k,v]) for k,v in sorted(totals)]
    for key,field in zip(STAGES[:4],('proposed','typed','Q0_survivors','Q8_survivors'),strict=True):
        require(sum(t[key] for t in histogram if t['dimension']=='changes')==sum(r[field] for r in rows), key)
    return rows,historical,histogram


def compare(name, baseline, rows):
    """Gains and losses are within the same submission at each question budget."""
    n = len(rows)
    out = []
    for j in range(BUDGET+1):
        q = f'Q{j}'
        for key in METRICS:
            col = f'{q}_{key}'
            counts = Counter((int(x[col]),y[col]) for x,y in zip(baseline,rows,strict=True))
            both,lost,gained,neither = (counts[p] for p in ((1,1),(1,0),(0,1),(0,0)))
            a,b = both+lost,both+gained
            require(both+lost+gained+neither == n, 'Invalid recovery flag')
            out.append(dict(round=q,metric=key,total=n,
                       **{name:a,name+'_pct':f'{100*a/n:.6f}'},studio=b,studio_pct=f'{100*b/n:.6f}',
                       delta=b-a,delta_pp=f'{100*(b-a)/n:.6f}',both=both,gained=gained,lost=lost,neither=neither))
    return out


def groups(name,rows,ids):
    for label,in_archive in [('archived',True),('remaining',False)]:
        group = [x for x in rows if (int(x['id']) in ids)==in_archive]
        item = dict(menu=name,cohort=label,total=len(group))
        for key in ('primary_available','any_nearest_available',*METRICS):
            item[key] = sum(int(r['Q8_'+key if key in METRICS else key]) for r in group)
            item[key+'_pct'] = f'{100*item[key]/len(group):.6f}'
        yield item


def compare_full(folder,rows,ids,rates,summary):
    subgroups = []
    for name,control,out in (('aod',FULL,'aod-comparison.csv'),('mutations',LOCAL,'comparison.csv')):
        with gzip.open(control/'submissions.csv.gz','rt') as stream:
            baseline = list(csv.DictReader(stream))
        for x,y in zip(baseline,rows,strict=True):
            require(all(x[k]==str(y[k]) for k in KEYS), ('Mismatched controls',y['id']))
            if name=='mutations':
                for k in ('proposed','typed','primary_available','any_nearest_available','Q0_survivors'):
                    require(int(x[k]) <= y[k], ('Missing prefix',k,y['id']))
        result = compare(name,baseline,rows)
        with (control/'rates.csv').open() as stream:
            prior = list(csv.DictReader(stream))
        for item in result:
            j,k = int(item['round'][1:]),item['metric']
            require(item[name]==int(prior[j][k]) and item['studio']==rates[j][k], (name,j,k))
        table(folder/out,result)
        subgroups.extend(groups(name,baseline,ids))
        if name=='mutations':
            changes = Counter()
            for x,y in zip(baseline,rows,strict=True):
                if not int(x['Q8_semantic']) and y['Q8_semantic']:
                    changes['semantic_gained_with_legacy' if y['legacy_final'] else 'semantic_gained_new_only'] += 1
                if int(x['Q8_exact']) and not y['Q8_exact']:
                    changes['exact_lost_'+y['terminal']] += 1
                if not int(x['Q8_exact']) and y['Q8_exact']:
                    changes['exact_gained_prior_target' if int(x['primary_available']) else 'exact_gained_new_target'] += 1
            summary['changes_from_local'] = dict(changes)
        del baseline
    subgroups.extend(groups('studio',rows,ids))
    table(folder/'subsets.csv',subgroups)


def run(args):
    folder = args.results
    if args.collect:
        require(json.loads((args.folder/'inputs.json').read_text()) == plan(), 'Worker inputs changed')
        collect(args.folder,folder)
    rows,historical,hist = score(folder,args.jobs)
    rates, summary = summarize(folder,rows)
    require(len(historical)==2236 and len(rows)==N, 'Cohort size')
    with gzip.open(MATCHED/'submissions.csv.gz','rt') as stream:
        old = [r for r in csv.DictReader(stream) if r['menu']=='mutations' and r['scoring']=='archive']
    require([r['id'] for r in historical] == [int(r['id']) for r in old], 'Mismatched archive')
    table(folder/'archive.csv.gz',historical)
    table(folder/'archive-comparison.csv',compare('mutations',old,historical))
    summary.update(archive_available=sum(r['available'] for r in historical),
                   menu_limit=LIMIT, max_changes=DEPTH, at_limit=sum(r['proposed']==LIMIT for r in rows),
                   excluded_unknown=sum(r['excluded_unknown'] for r in rows),
                   rows_with_exclusions=sum(bool(r['excluded_unknown']) for r in rows),
                   primary_available_ambiguous_bounded=sum(r['primary_available'] and r['Q8_semantic']
                                                          and not r['Q8_exact'] for r in rows))
    compare_full(folder,rows,set(map(int,cat.study)),rates,summary)
    table(folder/'programs.csv',hist)
    table(folder/'submissions.csv.gz',rows)
    table(folder/'rates.csv',rates)
    (folder/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    print(json.dumps(summary,indent=2))
    print((folder/'rates.csv').read_text())


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--collect',action='store_true',help='Collect all 42,820 traces before scoring')
    p.add_argument('--folder',type=Path,default=CACHE)
    p.add_argument('--results',type=Path,default=RESULTS)
    p.add_argument('-j','--jobs',type=int,default=8)
    run(p.parse_args())
