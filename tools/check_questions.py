"""Check one extra, distinct bank instance per ID, without a claim about menu splits."""
from concurrent.futures import ProcessPoolExecutor
from collections import Counter
import multiprocessing,sys,time,json,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from engine import Catalog, key, request
from validate import validate

def group(ids):
    counts=Counter()
    errors=[]
    for i in ids:
        try:
            r=catalog.case(i)
            seen={key(r['original']),key(r['edited'])}
            assert len(seen)==2
            w=next(x for x in catalog.bank(r) if key(x) not in seen)
            validate(r['schema'],w)
            result=catalog.worker.call(request(r,examples=[dict(time=r['time'],instance=w)]))['results'][0]
            assert type(result['student']) is bool and type(result['reference']) is bool, result
            counts[r['status']]+=1
        except Exception as e:errors.append((i,repr(e)))
    return counts,errors

if __name__=='__main__':
    start=time.time()
    catalog=Catalog()
    errors=[]
    checked=Counter()
    with ProcessPoolExecutor(max_workers=5,mp_context=multiprocessing.get_context('fork')) as ex:
        ids=list(range(1,len(catalog.raw)))
        for j,(stats,failed) in enumerate(ex.map(group,[ids[k:k+250] for k in range(0,len(ids),250)]),1):
            checked.update(stats);errors.extend(failed)
            if j%20==0 or failed: print(sum(checked.values()),'checked',len(errors),'errors',round(time.time()-start,1),'s',failed[:2],flush=True)
    print(checked,errors[:10])
    if errors or checked!=catalog.report['labels']:raise SystemExit(1)
    result={'additionalOutputs':sum(checked.values()),'byLabel':checked,'errors':0,
            'meaning':'One distinct legal sample per supplied pair, evaluated with Alloy. Candidate separability is not measured.',
            'examplesSha256':catalog.report['sha256']['data/examples.jsonl.gz']}
    (ROOT/'data/questions.json').write_text(json.dumps(result,indent=2)+'\n')
