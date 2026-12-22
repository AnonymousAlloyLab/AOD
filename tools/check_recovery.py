"""Replay primary scripts and exercise exact recovery scoring on every incorrect row."""
from collections import Counter
from functools import lru_cache
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine import Catalog
from recovery import DATA, form, sections
from study import tokens


def replay(original, edits):
    """Apply forward-only edits to the two source sections without using the target."""
    output = []
    for name, stream in zip(('body', 'support'), original, strict=True):
        pos, revised = 0, []
        for edit in edits:
            if edit['section'] != name:
                continue
            at = edit['at']
            if not pos <= at <= len(stream):
                raise ValueError('Overlapping source edits')
            revised.extend(stream[pos:at])
            pos = at
            if edit['op'] in ('replace', 'delete'):
                if edit['old'] != stream[pos]:
                    raise ValueError('Incorrect removed token')
                pos += 1
            if edit['op'] in ('replace', 'insert'):
                revised.append(edit['new'])
        output.append(tuple(revised) + stream[pos:])
    return tuple(output)


def audit():
    cat = Catalog()
    t = cat.targets
    result, actions, labels = Counter(), Counter(), Counter()
    body_tokens = lru_cache(8192)(tokens)
    for i in range(1, len(cat.raw)):
        r = cat.row(i)
        if r['status'] == 'CORRECT':
            if i in t.rows:
                raise ValueError(f'Control #{i} was scored')
            result['unscoredControls'] += 1
            continue
        d, refs = t.rows[i]
        primary = t.refs[refs[0]]
        case = cat.case(i)
        source = form(r['body'], sections(r)[0])
        expected = t.keys[refs[0]]
        # Positive and negative fixtures test the scorer, not the discovery algorithm.
        attempt = {k: primary[k] for k in ('body', 'support')}
        out = t.compare(r, [(r['body'], 'unchanged')], [[], [0]], attempt)
        if (not out['edits'] or replay(source, out['edits']) != expected or
                out['distance'] != d or out['manual']['score'] !=
                dict(forms=1, exact=True, count=True, locations=True, nearestId=refs[0]) or
                any(v['exact'] or v['nearestId'] is not None for v in out['scores'])):
            raise ValueError(f'Unexpected recovery score for #{i}')
        actions.update(x['op'] for x in out['edits'])
        result['scripts'] += 1
        labels[r['status']] += 1
        result['emptyBodies'] += not source[0]
        result['changedSupport'] += source[1] != expected[1]
        # Count menu reachability before Alloy typechecking or user answers.
        menu = {(body_tokens(body), source[1]) for body, kind in cat.menu(case)}
        result['primaryInRawMenu'] += expected in menu
        result['anyMinimumInRawMenu'] += any(t.keys[j] in menu for j in refs)
        if result['scripts'] % 5000 == 0:
            print(result['scripts'], 'scripts replayed', flush=True)
    if (result['scripts'], result['unscoredControls']) != (42820, 18778):
        raise ValueError('Incorrect corpus split')
    hashes = {k: hashlib.sha256((ROOT / k).read_bytes()).hexdigest()
              for k in ('data/corpus.jsonl.gz', 'data/targets.json.gz', 'study.py',
                        'candidates.py', 'recovery.py', 'engine.py')}
    report = dict(counts=result, labels=labels, tokenEdits=actions, sha256=hashes,
                  meaning='Self-tests replay the derived targets. Menu coverage precedes typechecking and answers.')
    text = json.dumps(report, indent=2) + '\n'
    (DATA / 'recovery.json').write_text(text)
    print(text)


if __name__ == '__main__':
    audit()
