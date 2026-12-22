"""Link five terminal timeout pools to the supplementary finite-graph proof."""
import argparse
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from audit_experiment import ROOT, Catalog, file_hash, replay, require
from recovery import sections

CASES = {28254: 2, 28284: 4, 28378: 3, 28421: 3, 28445: 3}
TOOLCHAIN = 'leanprover/lean4:v4.37.1'
# Pin the manually matched theorem statements, including their definitions.
PROOF = '589fdb410f649675fe6d85505325d3bf99f4863ac3895b04b5cb0023de050cc9'
HEADER = """sig Workstation {
    workers : set Worker,
    succ : set Workstation
}
one sig begin, end in Workstation {}
sig Worker {}
sig Human, Robot extends Worker {}
abstract sig Product {
    parts : set Product
}
sig Material extends Product {}
sig Component extends Product {
    workstation : set Workstation
}
sig Dangerous in Product {}
pred inv9 {"""
ORACLE = """all w : Workstation - end | one w.succ
no end.succ
Workstation in begin.*succ"""
GRADING = """pred inv9c {
""" + ORACLE + """
}
check correct { inv9 <=> inv9c}
pred under { inv9 and !inv9c}
pred over { !inv9 and inv9c}
run over
run under"""
BODIES = {
    2043: """no (iden & ^succ)
Workstation in begin.*succ
no end.succ
no succ.begin
all ws : Workstation | lone ws.succ""",
    2046: """all b, w : Workstation | b in begin and b != w implies w in b.^succ
all w : Workstation | w not in w.^succ
all w : Workstation | w not in end implies one w.succ""",
    2047: """all w : Workstation | w not in w.^succ
all w : Workstation | no w.succ => w in end
all w : Workstation | no succ.w => w in begin
all w : Workstation | (w not in end) => one w.succ""",
}


def check_lean():
    path = ROOT / 'tools/Station.lean'
    require(file_hash(path) == PROOF, 'The reviewed Lean transcription changed')
    command = ['lean']
    if shutil.which('elan'):
        tools = subprocess.check_output(['elan', 'toolchain', 'list'], text=True)
        require(TOOLCHAIN in tools.split(), f'Install {TOOLCHAIN} to replay this supplement')
        command.append('+' + TOOLCHAIN)
    with tempfile.TemporaryDirectory() as cwd:
        version = subprocess.check_output(command + ['--version'], text=True, cwd=cwd).strip()
        require('version 4.37.1,' in version, f'Unexpected compiler {version}')
        messages = subprocess.check_output(command + [str(path)], text=True, cwd=cwd,
                                           stderr=subprocess.STDOUT)
    expected = [f"'Station.ref{i}_iff' does not depend on any axioms" for i in BODIES]
    require(messages.strip().splitlines() == expected, messages)
    return dict(version=version, checks=expected)


def link(cat, record):
    i = record['id']
    row = cat.case(i)
    require((row['group'], row['predicate'], row['scope'], row['bitwidth'], row['time']) ==
            ('productionLineNew', 'inv9', 19, 4, 0) and not row['schema']['temporal'], i)
    support, grading = sections(row)
    require(row['source'].startswith(row['prefix'] + row['body']) and not support.strip()
            and row['prefix'].split() == HEADER.split() and grading.split() == GRADING.split()
            and row['oracle'].split() == ORACLE.split(), f'Unexpected module at #{i}')
    menu = cat.menu(row)
    pools, _, status = replay(record, row, menu)
    require(status == 'timeout' and len(pools) - 1 == CASES[i], f'Unexpected terminal at #{i}')
    indices = [record['use'][k] for k in pools[-1]]
    candidates = [menu[k][0] for k in indices]
    # Use literal bodies including names, punctuation and line breaks. Exclude
    # other semantically similar formulas from the supplemental credit.
    require(candidates == list(BODIES.values()), f'Unexpected survivor(s) at #{i}')
    for rid, body in BODIES.items():
        ref = cat.targets.refs[rid]
        require(ref['id'] == rid and ref['group'] == [row['group'], row['predicate']]
                and ref['kind'] == 'correct-student' and not ref['support'].strip()
                and ref['body'].strip() == body, f'Unexpected v3.8 reference #{rid}')
    return dict(id=i, round=len(pools)-1, terminal=status, sourceSha256=row['sha256'],
                rawMenuIndices=indices, referenceIds=list(BODIES))


def sensitivity(path, additional):
    """Credit a proved pool only from its timeout round onward."""
    stream = io.StringIO(newline='')
    writer = csv.writer(stream, lineterminator='\n')
    writer.writerow(('round', 'total', 'alloy_semantic', 'additional_semantic', 'semantic', 'semantic_pct'))
    with path.open(newline='', encoding='utf-8') as f:
        for q, item in zip(range(9), csv.DictReader(f), strict=True):
            label = f'Q{q}'
            total, alloy, unresolved = (int(item[k]) for k in ('total', 'semantic', 'unresolved'))
            credit = additional[label]
            require(item['round'] == label and total == 42820 and 0 <= alloy <= total
                    and 0 <= credit <= unresolved <= total - alloy, f'Invalid evidence at {label}')
            combined = alloy + credit
            writer.writerow((label, total, alloy, credit, combined, f'{100*combined/total:.6f}'))
    return stream.getvalue().encode()


def run(folder):
    dialogues = folder / 'dialogues.jsonl.gz'
    inputs = folder / 'inputs.json'
    plan = json.loads(inputs.read_text())
    names = ('data/corpus.jsonl.gz', 'data/targets.json.gz', 'data/examples.jsonl.gz',
             'data/schemas.json', 'engine.py', 'candidates.py', 'validate.py', 'recovery.py')
    hashes = {name: file_hash(ROOT / name) for name in names}
    require(all(plan['hashes'][name] == hashes[name] for name in names), 'Run inputs changed')
    hashes['inputs.json'] = file_hash(inputs)
    hashes['dialogues.jsonl.gz'] = file_hash(dialogues)
    hashes['rates.csv'] = file_hash(folder / 'rates.csv')
    require(plan['dialoguesSha256'] == hashes['dialogues.jsonl.gz'], 'Run output changed')
    for name in ('tools/Station.lean', 'tools/station_proof.py', 'tools/audit_experiment.py'):
        hashes[name] = file_hash(ROOT / name)
    lean = check_lean()
    cat = Catalog()
    expected = sorted(cat.targets.rows)
    cases = []
    with gzip.open(dialogues, 'rt', encoding='utf-8') as f:
        for i, line in zip(expected, f, strict=True):
            record = json.loads(line)
            require(record['id'] == i, f'Missing or reordered dialogue at #{i}')
            if i in CASES:
                cases.append(link(cat, record))
    require([x['id'] for x in cases] == sorted(CASES), 'Incomplete station cohort')
    additional = {f'Q{q}': sum(x['round'] <= q for x in cases) for q in range(9)}
    table = sensitivity(folder / 'rates.csv', additional)
    hashes['with-graph-proof.csv'] = hashlib.sha256(table).hexdigest()
    result = dict(
        scope='Supplemental semantic credit for the five listed timeouts only. Alloy verdicts are unchanged.',
        limitation='The Alloy-to-Lean mapping is manual. Lean checks the graph equivalences. '
                   'Python checks the declarations, oracle, survivor texts and v3.8 reference IDs.',
        lean=lean, sha256=hashes, cases=cases,
        bodySha256={i: hashlib.sha256(b.encode()).hexdigest() for i, b in BODIES.items()},
        additionalSemantic=additional)
    tmp = folder / 'with-graph-proof.tmp'
    tmp.write_bytes(table)
    tmp.replace(folder / 'with-graph-proof.csv')
    tmp = folder / 'station-proof.tmp'
    tmp.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    tmp.replace(folder / 'station-proof.json')
    print(*lean['checks'], sep='\n')
    print('Additional semantic recoveries', result['additionalSemantic'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path, nargs='?', default=ROOT / 'results/oracle-v38')
    run(parser.parse_args().folder)
