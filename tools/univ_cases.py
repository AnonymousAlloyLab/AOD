"""Replay high-arity univ queries with bit-parallel concrete evaluation.

After ./compile.sh, run python3 -B tools/univ_cases.py from the repository root.
This uses the same menu, examples, oracle, and bounded checks as tools/oracle.py.
Only the concrete votes for the large quantified predicates have a faster evaluator.
A retry is accepted only if every completed answer and vote is unchanged.
"""
import argparse
from pathlib import Path
import subprocess
import tempfile
import time

import oracle

ROOT = oracle.ROOT
SCRATCH = ROOT / '.cache/hard'
CLASSPATH = 'lib/*:.cache/classes:.cache/hard'


class GuardWorker(oracle.Worker):
    def call(self, payload, seconds):
        if self.proc is None:
            self.temp = tempfile.TemporaryDirectory(dir=SCRATCH)
            self.proc = subprocess.Popen(
                ['java','-Xmx280m','-XX:+UseSerialGC','-XX:ActiveProcessorCount=2',
                 '-Djava.io.tmpdir='+self.temp.name, '-Dfile.encoding=UTF-8',
                 '-Dorg.slf4j.simpleLogger.defaultLogLevel=error',
                 '-cp',CLASSPATH,'UnivExperiment'],
                cwd=ROOT,stdin=subprocess.PIPE,stdout=subprocess.PIPE)
        start=time.monotonic()
        out=super().call(payload, seconds)
        print(payload.get('active','menu'), out.get('result','evaluated'),
              round(time.monotonic()-start,2), flush=True)
        return out


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ids',type=int,nargs='*',
                        default=[13355,15552,20853,34997,36465,33973,34538,35494,36612])
    parser.add_argument('--output',type=Path,default=SCRATCH/'resolved.jsonl')
    parser.add_argument('--solve',type=int,default=15)
    parser.add_argument('--retry-limit',type=int,default=120)
    parser.add_argument('--evaluate',type=int,default=30)
    opts=parser.parse_args()
    oracle.require(len(opts.ids)==len(set(opts.ids)), "Duplicate ID")
    SCRATCH.mkdir(parents=True,exist_ok=True)
    subprocess.run(['javac','-J-Xmx180m','-cp','lib/*:.cache/classes','-d',str(SCRATCH),
                    'tools/UnivExperiment.java'],cwd=ROOT,check=True)
    oracle.args=argparse.Namespace(**vars(opts))
    oracle.cat=oracle.Catalog()
    worker=GuardWorker()
    temp=opts.output.with_suffix('.tmp')
    try:
        with temp.open('w',encoding='utf-8') as out:
            for n in opts.ids:
                print('Case',n,flush=True)
                case=oracle.cat.case(n)
                oracle.args.solve=opts.solve
                trace=oracle.dialogue(case,worker)
                if trace['terminal']['result']=='timeout' and opts.retry_limit>opts.solve:
                    previous=trace
                    oracle.args.solve=opts.retry_limit
                    trace=oracle.dialogue(case,worker)
                    completed=len(previous['steps'])
                    oracle.require(trace['steps'][:completed]==previous['steps'], 'Changed replay prefix')
                    oracle.require(all(trace[k]==v for k,v in previous.items() if k not in ('terminal','steps')),
                                   'Changed replay votes')
                    trace['attempts']=[dict(round=completed, **previous['terminal'])]
                oracle.require(trace['excludedUnknown']==0,'Unknown truth values')
                print(oracle.pack(trace),file=out,flush=True)
                print('Terminal',n,len(trace['steps']),trace['terminal']['result'],flush=True)
    finally:
        worker.close()
    temp.replace(opts.output)
