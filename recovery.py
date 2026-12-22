"""Post-dialogue scoring against derived source edits from the frozen v3.8 ranking."""
import gzip
import hashlib
import json
from pathlib import Path

from study import tokens

DATA = Path(__file__).resolve().parent / 'data'


def sections(row):
    """Split at the submitted body and oracle boundaries checked by the importer."""
    suffix = row['source'][len(row['prefix']) + len(row['body']):]
    support, marker, grading = suffix.partition('pred ' + row['predicate'] + 'c {')
    if not marker or not support.startswith('}') or support.strip() != row['suffix'].strip():
        raise ValueError('Invalid grading boundary in ' + row['path'])
    return support[1:], marker + grading


def patch_source(row, ref):
    """Transfer the body and its helper declarations together. Freeze the exercise."""
    _, grading = sections(row)
    return row['prefix'] + ref['body'] + '}' + ref['support'] + grading


class Targets:
    def __init__(self):
        info = json.loads((DATA / 'targets.json').read_text())
        blob = (DATA / 'targets.json.gz').read_bytes()
        if hashlib.sha256(blob).hexdigest() != info['targetsSha256']:
            raise ValueError('v3.8 target file differs from its manifest')
        if info['corpusSha256'] != hashlib.sha256((DATA / 'corpus.jsonl.gz').read_bytes()).hexdigest():
            raise ValueError('v3.8 targets belong to a different corpus')
        table = json.loads(gzip.decompress(blob))
        self.rows = {int(i): value for i, value in table['rows'].items()}
        self.refs = table['refs']
        if len(self.rows) != 42820 or len(self.refs) != 4323:
            raise ValueError('Incomplete v3.8 rankings')
        # Tokenize only the small reference table up front. Keep these keys out of
        # candidate generation and the question policy.
        self.keys = [form(ref['body'], ref['support']) for ref in self.refs]

        self.checks = self._load_checks()

    @staticmethod
    def _load_checks():
        # A rebuild may have new inputs while a fresh solver replay is pending.
        path = DATA / 'targets-replay.json'
        if not path.exists():
            return None
        report = json.loads(path.read_text())
        for name in ('targets.json.gz', 'corpus.jsonl.gz', 'examples.jsonl.gz'):
            if report['sha256']['data/' + name] != hashlib.sha256((DATA / name).read_bytes()).hexdigest():
                return None
        if (report['endpoints'] != 85640 or report['minimumPairs'] != 1106192 or
                report['allByContext'].get('ok', 0) + len(report['diagnostics']) != report['allContexts']):
            return None
        return {(i, item['scope'], item['bitwidth'], item['time']): item['result']['status']
                for item in report['diagnostics'] for i in item['referenceIds']}

    def _status(self, row, ref_id):
        if self.checks is None or 'time' not in row:
            return 'unchecked'
        return self.checks.get((ref_id, row['scope'], row['bitwidth'], row['time']), 'ok')

    def detail(self, row, ref_id):
        entry = self.rows.get(row['id'])
        if not entry or type(ref_id) is not int or ref_id not in entry[1]:
            raise ValueError('Select a nearest reference for this submission.')
        ref = self.refs[ref_id]
        original = form(row['body'], sections(row)[0])
        return dict(reference=ref, bounded=self._status(row, ref_id), edits=script(original, self.keys[ref_id]),
                    source=patch_source(row, ref))

    def compare(self, row, menu, rounds, proposal=None):
        """Score frozen predictions. A manual proposal never joins the candidate pool."""
        if row['id'] not in self.rows:
            return None
        distance, ids = self.rows[row['id']]
        support = sections(row)[0]
        original = form(row['body'], support)
        labels = {self.keys[i]: i for i in ids}
        wanted = script(original, self.keys[ids[0]])
        answers = [form(body, support) for body, _ in menu]
        used = {answers[k] for pool in rounds for k in pool}
        edits = {key: script(original, key) for key in used}
        scores = [assess(wanted, labels, {answers[k] for k in pool}, edits) for pool in rounds]
        result = dict(distance=distance, primary=self.refs[ids[0]], edits=wanted, scores=scores,
                      matches=[dict(index=k, ref=labels[key]) for k, key in enumerate(answers) if key in labels],
                      nearest=[dict(id=i, name=self.refs[i]['name'], bounded=self._status(row, i)) for i in ids])
        if proposal is not None:
            if not isinstance(proposal, dict) or set(proposal) != {'body', 'support'} or any(
                    not isinstance(v, str) or len(v) > 8192 for v in proposal.values()):
                raise ValueError('Enter a predicate body and optional helpers, up to 8192 characters each.')
            attempt = form(proposal['body'], proposal['support'])
            if sum(map(len, attempt)) > 512:
                raise ValueError('Keep the proposed repair within 512 tokens.')
            changes = script(original, attempt)
            result['manual'] = dict(proposal=proposal, edits=changes,
                                    score=assess(wanted, labels, {attempt}, {attempt: changes}))
        return result


def form(body, support):
    """Keep names and grouping, using the study's operator and whitespace normalization."""
    return tokens(body), tokens(support)


def alignment(before, after, section):
    """Minimum unit-cost token edits, anchored in the original zero-based coordinates.

    Fill suffix costs and walk left to right. For ties prefer copying a token,
    then replacement, deletion, insertion. Repeated insertions keep target order.
    """
    if before == after:
        return
    n, m = len(before), len(after)
    cost = [[0] * (m + 1) for _ in range(n + 1)]
    cost[n] = list(range(m, -1, -1))
    for i in range(n - 1, -1, -1):
        here, below = cost[i], cost[i + 1]
        here[m] = n - i
        for j in range(m - 1, -1, -1):
            here[j] = below[j + 1] if before[i] == after[j] else 1 + min(
                below[j + 1], below[j], here[j + 1])
    i = j = 0
    while i < n or j < m:
        if i < n and j < m and before[i] == after[j]:
            i += 1
            j += 1
            continue
        if i < n and j < m and cost[i][j] == 1 + cost[i + 1][j + 1]:
            yield dict(section=section, at=i, op='replace', old=before[i], new=after[j])
            i += 1
            j += 1
        elif i < n and cost[i][j] == 1 + cost[i + 1][j]:
            yield dict(section=section, at=i, op='delete', old=before[i], new=None)
            i += 1
        else:
            yield dict(section=section, at=i, op='insert', old=None, new=after[j])
            j += 1


def script(original, revised):
    return [change for a, b, name in zip(original, revised, ('body', 'support'), strict=True)
            for change in alignment(a, b, name)]


def anchors(edits):
    # Gaps are distinct from tokens even when they share an index.
    return [(op['section'], op['at'], op['op'] == 'insert') for op in edits]


def assess(wanted, labels, forms, edits):
    """Score the primary script unanimously. Also report a unique co-minimum match."""
    locations = anchors(wanted)
    return dict(forms=len(forms),
                count=bool(forms) and all(len(edits[k]) == len(wanted) for k in forms),
                locations=bool(forms) and all(anchors(edits[k]) == locations for k in forms),
                exact=bool(forms) and all(edits[k] == wanted for k in forms),
                nearestId=labels.get(next(iter(forms))) if len(forms) == 1 else None)
