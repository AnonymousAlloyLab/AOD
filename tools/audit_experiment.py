"""Replay the frozen oracle dialogues and independently recompute Q0–Q8 totals.

No Java worker is used. Oracle truth values and bounded solver verdicts are
input evidence. This audit checks the votes, split choices, survivor sets,
terminal consistency, v3.8 edit scores and aggregate CSV, without re-solving.
"""
import argparse
import csv
import gzip
import hashlib
import json
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine import Catalog, key
from study import tokens
from validate import validate

BUDGET = 8
METRICS = ('exact', 'locations', 'count', 'semantic')
lex = lru_cache(maxsize=8192)(tokens)


def require(ok, message):
    if not ok:
        raise ValueError(message)


@lru_cache(maxsize=8192)
def anchors(source, destination):
    """Independent Wagner–Fischer pass over reversed tokens.

    Trace back from the original start. A copy wins ties, then a replacement,
    a deletion, and an insertion. Token i is encoded as 2i+1 and gap i as 2i.
    """
    if source == destination:
        return ()
    n, m = len(source), len(destination)
    rev = destination[::-1]
    costs = [list(range(m + 1))]
    for a in reversed(source):
        prev = costs[-1]
        line = [len(costs)]
        for j, b in enumerate(rev):
            line.append(prev[j] if a == b else 1 + min(prev[j], prev[j+1], line[j]))
        costs.append(line)

    i, j = n, m
    out = []
    while i or j:
        if i and j and source[n-i] == destination[m-j]:
            i -= 1
            j -= 1
            continue
        remaining = costs[i][j] - 1
        if i and j and costs[i-1][j-1] == remaining:
            out.append(2 * (n-i) + 1)
            i -= 1
            j -= 1
        elif i and costs[i-1][j] == remaining:
            out.append(2 * (n-i) + 1)
            i -= 1
        else:
            out.append(2 * (n-i))
            j -= 1
    require(len(out) == costs[n][m], 'alignment length mismatch')
    return tuple(out)


def scores(row, primary, options, stages, stop):
    """Check every survivor. A menu candidate always leaves support unchanged."""
    before = lex(row['body'])
    wanted = lex(primary['body'])
    body_sites = anchors(before, wanted)
    helper_sites = anchors(lex(row['suffix'][1:]), lex(primary['support']))
    size = len(body_sites) + len(helper_sites)
    # Walk back through nested pools. A failing survivor at Qk must also fail
    # every earlier budget, so each candidate needs at most one alignment.
    exact = locations = count = bool(stages[-1])
    seen = set()
    states = []
    for pool in reversed(stages):
        for k in pool:
            if not count:
                break
            if k in seen:
                continue
            seen.add(k)
            candidate = lex(options[k])
            # A normalized endpoint uniquely determines its deterministic script.
            sites = anchors(before, candidate)
            exact &= not helper_sites and candidate == wanted
            locations &= not helper_sites and sites == body_sites
            count &= len(sites) == size
        require(exact <= locations <= count, 'inconsistent score implications')
        states.append((exact, locations, count))

    last = len(stages) - 1
    for q in range(BUDGET + 1):
        # A question at the next budget witnesses semantic disagreement now.
        # Only a positive terminal check earns semantic credit.
        yield (*states[max(last-q, 0)], q >= last and stop == 'equivalent')


def votes(bits, size):
    require(isinstance(bits, str) and len(bits) == size and set(bits) <= {'0', '1'},
            'invalid candidate vote vector')
    return bits


def best(bank, pool, used):
    """Maximize the minority vote and choose the earliest row on ties."""
    winner = None
    highest = 0
    for j, item in enumerate(bank):
        if j in used:
            continue
        positive = sum(item['bits'][k] == '1' for k in pool)
        balance = min(positive, len(pool) - positive)
        if balance > highest:
            highest, winner = balance, j
    return winner


def replay(rec, row, menu):
    use = rec['use']
    require(isinstance(use, list) and all(type(k) is int and 0 <= k < len(menu) for k in use)
            and use == sorted(set(use)), 'invalid raw candidate indices or order')
    labels = rec['labels']
    require(all(type(x) is bool for x in labels) and labels == [row['accept'], not row['accept']],
            'starting labels disagree with the checked example pair')
    before = votes(rec['before'], len(use))
    after = votes(rec['after'], len(use))
    live = tuple(i for i, (left, right) in enumerate(zip(before, after))
                 if [left == '1', right == '1'] == labels)
    stages = [live]
    bank = rec['bank']
    index = -1
    for question in bank:
        require(type(question['index']) is int and question['index'] > index,
                'bank indices must be unique and ordered')
        index = question['index']
        require(type(question['answer']) is bool, 'nonboolean bank answer')
        # An eliminated candidate may have been skipped by the batch worker.
        # Every later pool is a subset of this pair-filtered pool.
        bits = question['bits']
        require(isinstance(bits, str) and len(bits) == len(use) and set(bits) <= {'0', '1', '-'}
                and all(bits[k] != '-' for k in live), 'missing or invalid bank prediction')

    known = {key(row['original']), key(row['edited'])}

    def witness(item):
        validate(row['schema'], item['instance'])
        ident = key(item['instance'])
        require(ident not in known, 'repeated solver instance')
        known.add(ident)

    def split(item):
        witness(item)
        bits = votes(item['bits'], len(live))
        require(set(bits) == {'0', '1'} and type(item['answer']) is bool,
                'solver question is not a labeled split')
        return bits, item['answer']

    steps = rec['steps']
    require(len(steps) <= BUDGET, 'question budget exceeded')
    used = set()
    for q, step in enumerate(steps, 1):
        winner = best(bank, live, used)
        if winner is None:
            require('solver' in step and 'bank' not in step, f'Q{q} lacks a solver split')
            bits, answer = split(step['solver'])
        else:
            require('solver' not in step and type(step.get('bank')) is int and step['bank'] == winner,
                    f'Q{q} bank choice violates balance or tie order')
            used.add(winner)
            chosen = bank[winner]
            bits = [chosen['bits'][k] for k in live]
            answer = chosen['answer']
        live = tuple(k for k, bit in zip(live, bits, strict=True) if (bit == '1') == answer)
        require(0 < len(live) < len(stages[-1]), f'Q{q} did not split the pool')
        stages.append(live)

    terminal = rec['terminal']
    status = terminal['result']
    winner = best(bank, live, used)
    if not live:
        require(status == 'empty', 'empty pool lacks empty verdict')
    elif winner is not None:
        require(len(steps) == BUDGET and status == 'bank' and
                type(terminal['bank']) is int and terminal['bank'] == winner,
                'terminal bank split missing or incorrect')
    elif status == 'split':
        require(len(steps) == BUDGET, 'a solver split was available before Q8')
        split(terminal)
    elif status == 'equivalent':
        if terminal.get('method') == 'individual':
            require([x['index'] for x in terminal['checks'] if x['status'] == 'ok']
                    == [use[k] for k in live], 'missing per-survivor agreement')
        require(all((x['bits'][k] == '1') == x['answer'] for x in bank for k in live),
                'equivalence contradicted by a stored oracle answer')
    elif status == 'different':
        require(type(terminal['reference']) is bool, 'counterexample missing oracle label')
        bits = votes(terminal['bits'], len(live))
        require(set(bits) == {str(int(not terminal['reference']))},
                'terminal counterexample does not refute every survivor')
        witness(terminal)
    else:
        require(status == 'timeout', f'inconsistent terminal status {status!r}')
    return stages, len(used), status


def file_hash(path):
    digest = hashlib.sha256()
    with path.open('rb') as f:
        for part in iter(lambda: f.read(1 << 20), b''):
            digest.update(part)
    return digest.hexdigest()


def audit(folder):
    inputs = {name: folder / name for name in ('dialogues.jsonl.gz', 'rates.csv')}
    for name in ('data/corpus.jsonl.gz', 'data/examples.jsonl.gz', 'data/schemas.json',
                 'data/targets.json.gz', 'data/targets.json', 'engine.py', 'study.py',
                 'candidates.py', 'validate.py', 'tools/audit_experiment.py'):
        inputs[name] = ROOT / name
    digests = {k: file_hash(v) for k, v in inputs.items()}
    catalog = Catalog()
    targets = catalog.targets
    unseen = set(targets.rows)
    tally = [dict(round=f'Q{q}', total=0, **dict.fromkeys(METRICS, 0)) for q in range(BUDGET + 1)]
    gaps = [Counter() for _ in tally]
    stops, labels = Counter(), Counter()
    nbank = nsolver = 0
    with gzip.open(inputs['dialogues.jsonl.gz'], 'rt', encoding='utf-8') as stream:
        for line, text in enumerate(stream, 1):
            rec = json.loads(text)
            i = rec['id']
            require(type(i) is int and i in unseen, f'line {line}: duplicate or ineligible id {i!r}')
            unseen.remove(i)
            row = catalog.case(i)
            try:
                menu = catalog.menu(row)
                stages, bank, stop = replay(rec, row, menu)
                primary = targets.refs[targets.rows[i][1][0]]
                options = [menu[k][0] for k in rec['use']]
                states = scores(row, primary, options, stages, stop)
                for q, (counters, state) in enumerate(zip(tally, states, strict=True)):
                    if state[3]:
                        if state[0]:
                            gaps[q]['exact'] += 1
                        else:
                            pool = stages[min(q, len(stages) - 1)]
                            present = (lex(row['suffix'][1:]) == lex(primary['support']) and
                                       any(lex(options[k]) == lex(primary['body']) for k in pool))
                            gaps[q]['ambiguous' if present else 'absent'] += 1
                    counters['total'] += 1
                    for name, success in zip(METRICS, state, strict=True):
                        counters[name] += int(success)
            except Exception as exc:
                raise ValueError(f'Dialogue #{i} at line {line}: {exc}') from exc
            stops[stop] += 1
            labels[row['status']] += 1
            nbank += bank
            nsolver += len(stages) - 1 - bank
            if line % 5000 == 0:
                print(f'{line:,} dialogues replayed', flush=True)
    require(not unseen, f'{len(unseen)} missing submissions, e.g. {sorted(unseen)[:5]}')
    require(labels == {'BOTH': 21857, 'UNDERCONSTRAINED': 12733, 'OVERCONSTRAINED': 8230},
            'incorrect v3.8 status counts')
    with inputs['rates.csv'].open(encoding='utf-8', newline='') as f:
        for expected, actual in zip(tally, csv.DictReader(f), strict=True):
            for field, value in expected.items():
                require(str(value) == actual[field], f"{expected['round']} {field} expected "
                        f"{value}, found {actual[field]}")
    for row, counts in zip(tally, gaps, strict=True):
        require(row['semantic'] == sum(counts.values()), 'semantic partition mismatch')
    require(tally[-1]['semantic'] == stops['equivalent'], 'semantic totals disagree')
    require(all(file_hash(path) == digests[k] for k, path in inputs.items()), 'audit input changed')
    summary = dict(submissions=sum(labels.values()), labels=labels, terminal=stops,
                   questions=dict(total=nbank+nsolver, bank=nbank, solver=nsolver),
                   rounds=tally, sha256=digests,
                   semanticByPrimary=[dict(round=f'Q{i}', **{k: v[k] for k in ('exact', 'ambiguous', 'absent')})
                                      for i, v in enumerate(gaps)],
                   evidence='Replayed stored votes, oracle answers, solver statuses and script scores. '
                            'No independent Alloy solve or question bank regeneration.')
    temporary = folder / 'audit.json.tmp'
    temporary.write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
    temporary.replace(folder / 'audit.json')
    print(f"Verified {summary['submissions']:,} submissions and {nbank+nsolver:,} follow-ups at Q0–Q8.")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', nargs='?', type=Path, default=ROOT / 'results/oracle-v38')
    audit(parser.parse_args().folder)
