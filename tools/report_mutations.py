"""Score an independent mutations-only run and compare it with the frozen AOD run."""
import argparse
from collections import Counter
import csv
import gc
import gzip
import json
import multiprocessing as mp
from pathlib import Path

from oracle import digest, require
from report_oracle import BUDGET, FIELDS, collect, records, row_scores, table
from run_mutations import CACHE, FULL, RESULTS, catalog, plan

METRICS = ('exact','locations','count','semantic')
N = 42820


def score_trace(trace):
    return row_scores(cat,cat.case(trace['id']),trace)


def score(folder,jobs):
    global cat
    meta = json.loads((folder/'inputs.json').read_text())
    require(all(meta[k] == v for k,v in plan().items()), 'Unexpected menu or run inputs')
    traces = folder/'dialogues.jsonl.gz'
    require(digest(traces.read_bytes()) == meta['dialoguesSha256'], 'Changed traces')
    cat = catalog()
    gc.collect()
    gc.freeze()
    rows = []
    with mp.get_context('fork').Pool(jobs) as pool:
        for row in pool.imap(score_trace,records(traces),chunksize=120):
            rows.append(row)
            if len(rows)%5000 == 0:
                print(len(rows),'scored',flush=True)
    require([x['id'] for x in rows] == sorted(cat.targets.rows), 'Cohort drift')
    return rows


def summarize(folder,rows):
    require(len(rows) == N, 'Missing submissions')
    out = []
    for q in range(BUDGET+1):
        item = dict(round='Q'+str(q),total=N)
        for key in FIELDS:
            n = sum(x[f'Q{q}_{key}'] for x in rows)
            item[key] = n
            item[key+'_pct'] = f'{100*n/N:.6f}'
        item['answered'] = sum(x['questions'] >= q for x in rows)
        item['unresolved'] = sum(x['questions'] <= q and x['terminal']=='timeout' for x in rows)
        out.append(item)
    def group(field):
        return dict(sorted(Counter(r[field] for r in rows).items()))
    report = dict(submissions=N, labels=group('label'), basis=group('basis'), terminal=group('terminal'),
                  rounds=group('questions'), unresolved=[x['id'] for x in rows if x['terminal']=='timeout'])
    for field in ('proposed','typed','primary_proposed','primary_available','any_nearest_available',
                  'questions','bank_questions'):
        report[field] = sum(x[field] for x in rows)
    report['solver_questions'] = report['questions'] - report['bank_questions']
    report['no_proposals'] = sum(not x['proposed'] for x in rows)
    report['no_usable_mutations'] = sum(not x['typed'] for x in rows)
    report['no_pair_match'] = sum(not x['Q0_survivors'] for x in rows)
    report['q8_semantic_with_target'] = sum(x['Q8_semantic'] and x['primary_available'] for x in rows)
    report['q8_semantic_without_target'] = out[-1]['semantic']-report['q8_semantic_with_target']
    report['q8_exact_without_semantic'] = sum(x['Q8_exact'] and not x['Q8_semantic'] for x in rows)
    return out, report


def subsets(baseline, rows, archived):
    require(len(archived) == 2236, 'Changed archive')
    results = []
    for name,source in [('aod',baseline),('mutations',rows)]:
        for label,flag in [('archived',True),('remaining',False)]:
            sub = [x for x in source if (int(x['id']) in archived) == flag]
            item = dict(menu=name, cohort=label, total=len(sub),
                        primary_available=sum(int(r['primary_available']) for r in sub),
                        primary_edits_le_two=sum(int(r['target_edits']) <= 2 for r in sub))
            for k in METRICS:
                item[k] = sum(int(r[f'Q8_{k}']) for r in sub)
                item[k+'_pct'] = f'{100*item[k]/len(sub):.6f}'
            results.append(item)
    return results


def compare(rows,rates,archived):
    """Pair by verified source identity. Gains/losses compare the same question budget."""
    with gzip.open(FULL/'submissions.csv.gz','rt') as f:
        baseline = list(csv.DictReader(f))
    with (FULL/'rates.csv').open() as f:
        previous = list(csv.DictReader(f))
    pairing = ('id','path','label','basis','scope','bitwidth','time','reference','minima',
               'distance','target_edits')
    for old,new in zip(baseline,rows,strict=True):
        require(all(old[k] == str(new[k]) for k in pairing), (new['id'],'input mismatch'))
        require(int(old['primary_available']) >= new['primary_available'], 'Unexpected primary')
        require(int(old['typed']) >= new['typed'], 'Unexpected candidate')
    comparison = []
    for a,b in zip(previous,rates,strict=True):
        q = b['round']
        require(a['round'] == q and int(a['total']) == b['total'] == N, 'Misaligned rounds')
        for key in METRICS:
            col = f'{q}_{key}'
            tally = Counter((int(old[col]),new[col]) for old,new in zip(baseline,rows,strict=True))
            n, m = int(a[key]), b[key]
            both, lost, gained, neither = (tally[t] for t in ((1,1),(1,0),(0,1),(0,0)))
            require((both+lost,both+gained,both+lost+gained+neither)==(n,m,N), (q,key))
            comparison.append(dict(round=q,metric=key,total=N,
                                   aod=n,aod_pct=a[key+'_pct'],mutations=m,mutations_pct=b[key+'_pct'],
                                   delta=m-n,delta_pp=f'{100*(m-n)/N:.6f}',
                                   both=both,gained=gained,lost=lost,neither=neither))
    return comparison, subsets(baseline,rows,archived)


def run(args):
    folder = args.results
    if args.collect:
        require(json.loads((args.folder/'inputs.json').read_text()) == plan(), 'Worker plan changed')
        collect(args.folder,folder)
    rows = score(folder,args.jobs)
    rates, report = summarize(folder,rows)
    comparisons, groups = compare(rows,rates,set(map(int,cat.study)))
    table(folder/'subsets.csv',groups)
    table(folder/'submissions.csv.gz',rows)
    table(folder/'rates.csv',rates)
    table(folder/'comparison.csv',comparisons)
    (folder/'summary.json').write_text(json.dumps(report,indent=2)+'\n')
    print((folder/'summary.json').read_text())
    print((folder/'rates.csv').read_text())


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--collect',action='store_true',help='Freeze complete worker traces before scoring')
    p.add_argument('--folder',type=Path,default=CACHE)
    p.add_argument('--results',type=Path,default=RESULTS)
    p.add_argument('-j','--jobs',type=int,default=5)
    run(p.parse_args())
