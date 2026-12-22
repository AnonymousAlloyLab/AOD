"""Regenerate the supplied AOD question banks and verify their identities and order."""
import argparse
from collections import Counter
import gc
import gzip
import json
import multiprocessing as mp
from pathlib import Path

from oracle import Catalog, ROOT, digest, key, manifest, pack, require


def regenerate(i):
    row = cat.case(i)
    excluded = {key(row['original']), key(row['edited'])}
    bank = [x for x in cat.bank(row) if key(x) not in excluded]
    require(len(bank) == len(set(map(key, bank))), f'Duplicate bank instance #{i}')
    return i, (len(bank), digest(pack(bank).encode()))


def run(args):
    global cat
    cat = Catalog()
    gc.collect()
    gc.freeze()
    with mp.get_context('fork').Pool(args.jobs) as pool:
        banks = dict(pool.imap_unordered(regenerate, sorted(cat.targets.rows), chunksize=48))
    folder = args.results
    plan = json.loads((folder/'inputs.json').read_text())
    require(plan['hashes'] == manifest(), 'Pinned run inputs changed')
    frozen = folder/'dialogues.jsonl.gz'
    require(plan['dialoguesSha256'] == digest(frozen.read_bytes()), 'Dialogue hash mismatch')
    cases = json.loads((folder/'api-comparison.json').read_text())['casesById']
    sample = len(cases)
    totals = Counter()
    with gzip.open(frozen) as stream:
        for trace in map(json.loads, stream):
            i = trace['id']
            size, checksum = banks.pop(i)
            entries = trace['bank']
            require(checksum == trace['bankSha256'], f'Bank digest mismatch #{i}')
            indices = [x['index'] for x in entries]
            require(indices == sorted(set(indices)) and set(indices) <= set(range(size)), i)
            if str(i) in cases:
                match = cases.pop(str(i))
                require(match['evidenceSha256'] == digest(pack(trace).encode()), f'API sample changed #{i}')
            totals.update(submissions=1, generated=size, evaluated=len(entries),
                          oracleLabels=2+len(entries), excludedUnknown=trace['excludedUnknown'],
                          withUnknown=int(trace['excludedUnknown'] > 0))
    require(not banks and not cases, 'Incomplete cohort or live sample')
    report = dict(totals, apiSampleMatches=sample, dialoguesSha256=plan['dialoguesSha256'],
                  checkerSha256=digest(Path(__file__).read_bytes()),
                  evidence='Regenerated the ordered banks from the corpus, excluded both starting '
                           'examples and checked each bank digest. Live sample traces match the frozen file.')
    (folder/'banks.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--results', type=Path, default=ROOT/'results/oracle-v38')
    parser.add_argument('-j', '--jobs', type=int, default=5)
    run(parser.parse_args())
