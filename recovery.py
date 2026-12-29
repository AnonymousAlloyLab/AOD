"""Post-dialogue scoring against derived source edits from the imported CanDis ranking."""
import gzip
import hashlib
import json
from functools import lru_cache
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
        provenance = json.loads((DATA / 'provenance.json').read_bytes())
        self.release = info['release']
        if (self.release != provenance['acgnRelease'] or
                any(info[k] != provenance[k] for k in ('acgnCommit', 'producer', 'producerJarSha256', 'runId'))):
            raise ValueError('CanDis ranking and corpus provenance disagree')
        blob = (DATA / 'targets.json.gz').read_bytes()
        if hashlib.sha256(blob).hexdigest() != info['targetsSha256']:
            raise ValueError('CanDis target file differs from its manifest')
        if info['corpusSha256'] != hashlib.sha256((DATA / 'corpus.jsonl.gz').read_bytes()).hexdigest():
            raise ValueError('CanDis targets belong to a different corpus')
        # Over a million nearest-reference IDs use just 4,323 integers and
        # a few hundred distinct ordered lists. Share them within this read-only table.
        table = json.loads(gzip.decompress(blob), parse_int=lru_cache(8192)(int))
        rankings = {}
        self.rows = {int(i): [distance, rankings.setdefault(tuple(ids), ids)]
                     for i, (distance, ids) in table.pop('rows').items()}
        self.refs = table['refs']
        self.minimum_pairs = sum(len(ids) for _, ids in self.rows.values())
        if (len(self.rows) != 42820 or len(self.refs) != 4323 or
                self.minimum_pairs != info['counts']['minimizers']):
            raise ValueError('Incomplete CanDis rankings')
        # Tokenize only the small reference table up front. Keep these keys out of
        # candidate generation and the question policy.
        self.keys = [form(ref['body'], ref['support']) for ref in self.refs]

        self.checks = self._load_checks()

    def _load_checks(self):
        # A rebuild may have new inputs while a fresh solver replay is pending.
        path = DATA / 'targets-replay.json'
        if not path.exists():
            return None
        report = json.loads(path.read_text())
        for name in ('targets.json.gz', 'corpus.jsonl.gz', 'examples.jsonl.gz'):
            if report['sha256']['data/' + name] != hashlib.sha256((DATA / name).read_bytes()).hexdigest():
                return None
        if (report['endpoints'] != 85640 or report['minimumPairs'] != self.minimum_pairs or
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
        edits = _Scripts(original)
        wanted = edits[self.keys[ids[0]]]
        answers = [(tokens(body), original[1]) for body, _ in menu]
        # Deduplicate in menu selection order so each round visits the same
        # candidates first, independent of the process's string hash seed.
        scores = [assess(wanted, labels, dict.fromkeys(answers[k] for k in pool), edits) for pool in rounds]
        result = dict(release=self.release, distance=distance, primary=self.refs[ids[0]], edits=wanted, scores=scores,
                      matches=[dict(index=k, ref=labels[key]) for k, key in enumerate(answers) if key in labels],
                      nearest=[dict(id=i, name=self.refs[i]['name'], bounded=self._status(row, i)) for i in ids])
        if proposal is not None:
            if not isinstance(proposal, dict) or set(proposal) != {'body', 'support'} or any(
                    not isinstance(v, str) or len(v) > 8192 for v in proposal.values()):
                raise ValueError('Enter a predicate body and optional helpers, up to 8192 characters each.')
            attempt = form(proposal['body'], proposal['support'])
            if sum(map(len, attempt)) > 512:
                raise ValueError('Keep the proposed repair within 512 tokens.')
            changes = edits[attempt]
            result['manual'] = dict(proposal=proposal, edits=changes,
                                    score=assess(wanted, labels, {attempt}, edits))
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
    # The tie rule always copies a common prefix. A common suffix can
    # contain repeated tokens whose choice of anchor still matters.
    offset = 0
    while offset < len(before) and offset < len(after) and before[offset] == after[offset]:
        offset += 1
    before, after = before[offset:], after[offset:]
    n, m = len(before), len(after)
    # Single-token mutations need no cost matrix.
    if n == m and before[1:] == after[1:]:
        yield dict(section=section, at=offset, op='replace', old=before[0], new=after[0])
        return
    if n == m + 1 and before[1:] == after:
        yield dict(section=section, at=offset, op='delete', old=before[0], new=None)
        return
    if m == n + 1 and before == after[1:]:
        yield dict(section=section, at=offset, op='insert', old=None, new=after[0])
        return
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
            yield dict(section=section, at=offset + i, op='replace', old=before[i], new=after[j])
            i += 1
            j += 1
        elif i < n and cost[i][j] == 1 + cost[i + 1][j]:
            yield dict(section=section, at=offset + i, op='delete', old=before[i], new=None)
            i += 1
        else:
            yield dict(section=section, at=offset + i, op='insert', old=None, new=after[j])
            j += 1


def script(original, revised):
    return [change for a, b, name in zip(original, revised, ('body', 'support'), strict=True)
            for change in alignment(a, b, name)]


class _Scripts(dict):
    """Share only the alignments needed across one request's scoring rounds."""
    def __init__(self, original):
        super().__init__()
        self.original = original

    def __missing__(self, key):
        self[key] = script(self.original, key)
        return self[key]


def anchors(edits):
    # Gaps are distinct from tokens even when they share an index.
    return [(op['section'], op['at'], op['op'] == 'insert') for op in edits]


def assess(wanted, labels, forms, edits):
    """Score the primary script unanimously. Also report a unique co-minimum match."""
    sites = anchors(wanted)
    count = locations = exact = bool(forms)
    for key in forms:
        changes = edits[key]
        if len(changes) != len(wanted):
            # Different lengths rule out all three unanimous scores.
            count = locations = exact = False
            break
        if changes != wanted:
            exact = False
            locations = locations and anchors(changes) == sites
    return dict(forms=len(forms), count=count, locations=locations, exact=exact,
                nearestId=labels.get(next(iter(forms))) if len(forms) == 1 else None)
