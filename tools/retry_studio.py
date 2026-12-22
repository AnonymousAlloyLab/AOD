"""Evaluate large products separately, merge and continue unresolved Studio queries."""
import argparse
import json
from pathlib import Path
import subprocess

import oracle
from oracle import ROOT, inventory, pack, require
from run_studio import CACHE, catalog, plan, UNIV
from univ_cases import CLASSPATH, SCRATCH
import tempfile
import time


class GuardWorker(oracle.Worker):
    def call(self, payload, seconds):
        if self.proc is None:
            self.temp = tempfile.TemporaryDirectory(dir=SCRATCH)
            self.proc = subprocess.Popen(
                ['java','-Xmx480m','-XX:+UseSerialGC','-XX:ActiveProcessorCount=2',
                 '-Djava.io.tmpdir='+self.temp.name, '-Dfile.encoding=UTF-8',
                 '-Dorg.slf4j.simpleLogger.defaultLogLevel=error',
                 '-cp',CLASSPATH,'StudioUniv'],
                cwd=ROOT,stdin=subprocess.PIPE,stdout=subprocess.PIPE)
        start=time.monotonic()
        out=super().call(payload, seconds)
        print(payload.get('active','menu'), out.get('result','evaluated'),
              round(time.monotonic()-start,2), flush=True)
        return out


def replay(args):
    oracle.cat = catalog()
    oracle.args = argparse.Namespace(evaluate=30, solve=15)
    SCRATCH.mkdir(parents=True, exist_ok=True)
    subprocess.run(['javac', '-cp', 'lib/*:.cache/classes', '-d', str(SCRATCH),
                    'tools/StudioUniv.java'], cwd=ROOT, check=True)
    worker = GuardWorker()
    try:
        for i in UNIV:
            dest = args.folder/f'{i}.special'
            if dest.exists():
                continue
            case = oracle.cat.case(i)
            print('Replaying', i, flush=True)
            oracle.args.solve = 15
            trace = oracle.dialogue(case, worker)
            if trace['terminal']['result'] == 'timeout':
                previous = trace
                oracle.args.solve = 300
                trace = oracle.dialogue(case, worker)
                n = len(previous['steps'])
                require(trace['steps'][:n] == previous['steps'], i)
                require(all(trace[k] == v for k,v in previous.items()
                            if k not in ('terminal','steps')), i)
                trace['attempts'] = [dict(round=n, **previous['terminal'])]
            require(trace['excludedUnknown'] == 0, i)
            print('Result', i, len(trace['steps']), trace['terminal']['result'], flush=True)
            tmp = dest.with_suffix('.tmp')
            tmp.write_text(pack(trace)+'\n')
            tmp.replace(dest)
    finally:
        worker.close()


def merge(folder):
    seen = inventory(folder)
    with (folder/'quantified.jsonl').open('a') as out:
        for i in UNIV:
            if i in seen:
                continue
            item = json.loads((folder/f'{i}.special').read_text())
            require(item['id'] == i, i)
            out.write(pack(item)+'\n')
            print('Added',i)


def resume(folder):
    """Continue only unresolved checks, retaining each preceding answer."""
    from audit_experiment import replay as audit
    from report_oracle import records
    from resume_oracle import solve
    import re

    cat = catalog()
    dest = folder/'glucose.retry'
    done = {r['id'] for r in records(dest)} if dest.exists() else set()
    with dest.open('a') as out:
        for path in sorted(folder.glob('*.jsonl')):
            with path.open('rb') as source:
                for line in source:
                    if not line.endswith(b'\n') or b'"timeout"' not in line:
                        continue
                    rec = json.loads(line)
                    i = rec['id']
                    if i in done or rec['terminal']['result'] != 'timeout':
                        continue
                    case = cat.case(i)
                    menu = cat.menu(case)
                    stages,_,_ = audit(rec,case,menu)
                    active = [rec['use'][j] for j in stages[-1]]
                    rec.setdefault('attempts',[]).append(dict(round=len(rec['steps']), **rec['terminal']))
                    while True:
                        try:
                            value = solve(case, active, menu, 'glucose', 30)
                        except json.JSONDecodeError as e:
                            # The native solver sometimes writes restart counters at shutdown.
                            value,end = json.JSONDecoder().raw_decode(e.doc)
                            tail = e.doc[end:].strip().splitlines()
                            require(tail and all(re.fullmatch(r'c last restart ## conflicts\s*:\s*\d+\s+\d+',
                                                              s.strip()) for s in tail), 'Solver output')
                            if 'instance' in value:
                                oracle.validate(case['schema'],value['instance'])
                        value['backend'] = 'glucose'
                        if value['result'] != 'split' or len(rec['steps']) == 8:
                            rec['terminal'] = value
                            break
                        rec['steps'].append(dict(solver=value))
                        active = [k for k,b in zip(active,value['bits'],strict=True)
                                  if (b=='1') == value['answer']]
                    audit(rec,case,menu)
                    out.write(pack(rec)+'\n')
                    out.flush()
                    done.add(i)
                    print('Retried',i,len(rec['steps']),rec['terminal']['result'])


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--folder', type=Path, default=CACHE)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument('--merge', action='store_true', help='Merge missing cases while regular workers are stopped')
    mode.add_argument('--resume', action='store_true', help='Retry regular solver timeouts on Glucose')
    args = p.parse_args()
    args.folder.mkdir(exist_ok=True, parents=True)
    meta = args.folder/'inputs.json'
    expected = plan()
    if not meta.exists():
        require(not any(args.folder.iterdir()), 'Unidentified data')
        meta.write_text(json.dumps(expected, indent=2)+'\n')
    require(json.loads(meta.read_text()) == expected, 'Run plan changed')
    if args.resume:
        resume(args.folder)
    elif args.merge:
        merge(args.folder)
    else:
        replay(args)
