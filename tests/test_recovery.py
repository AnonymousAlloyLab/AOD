"""Derived CanDis source edits and tie-aware scoring, independent of the live app."""
import gzip
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from recovery import DATA, Targets, anchors, assess, form, script, sections


class ScriptTests(unittest.TestCase):
    def test_empty_source_and_repeated_insertion(self):
        edits = script(form('', ''), form('some File', ''))
        self.assertEqual(edits, [
            dict(section='body', at=0, op='insert', old=None, new='some'),
            dict(section='body', at=0, op='insert', old=None, new='File'),
        ])
        reverse = script(form('some File', ''), form('', ''))
        self.assertEqual(reverse, [
            dict(section='body', at=0, op='delete', old='some', new=None),
            dict(section='body', at=1, op='delete', old='File', new=None),
        ])

    def test_tie_breaks_are_stable_and_use_original_positions(self):
        cases = [
            ('x x', 'x', [('delete', 1)]),
            ('a b x c', 'a b y c', [('replace', 2)]),
            ('a b c', 'a b x c', [('insert', 2)]),
            ('a b x c', 'a b c', [('delete', 2)]),
            ('start x y', 'start y y y', [('replace', 1), ('insert', 3)]),
            ('a b', 'b a', [('replace', 0), ('replace', 1)]),
            ('a b a b', 'b a b a', [('delete', 0), ('insert', 4)]),
        ]
        for before, after, expected in cases:
            with self.subTest(before=before):
                edits = script(form(before, ''), form(after, ''))
                self.assertEqual([(e['op'], e['at']) for e in edits], expected)
                self.assertEqual(edits, script(form(before, ''), form(after, '')))

    def test_distinct_gap_token_and_support_anchors(self):
        original = form('x', 'x')
        variants = [form('y x', 'x'), form('y', 'x'), form('x', 'y')]
        self.assertEqual([anchors(script(original, v)) for v in variants], [
            [('body', 0, True)], [('body', 0, False)], [('support', 0, False)]])

    def test_normalization_keeps_names_and_parentheses(self):
        a = form('x not in X && y in Y', 'pred p { x => y }')
        b = form(' x !in X /* note */ and y in Y', 'pred p{x implies y}')
        self.assertEqual(script(a, b), [])
        self.assertNotEqual(form('(some X)', ''), form('some X', ''))
        self.assertNotEqual(form('some X', ''), form('some x', ''))

    def test_count_and_location_do_not_imply_exact_recovery(self):
        original = form('some X', '')
        target, same_site, other_site = (form(s, '') for s in ('no X', 'one X', 'some Y'))
        changes = {k: script(original, k) for k in (target, same_site, other_site)}
        for alternative, same_location in [(same_site, True), (other_site, False)]:
            result = assess(changes[target], {target: 1}, {target, alternative}, changes)
            self.assertEqual(result, dict(forms=2, count=True, locations=same_location,
                                          exact=False, nearestId=None))


class TargetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.targets = Targets()
        ids = {3, 6, 337, 515, 1697, 25030, 59861}
        with gzip.open(DATA / 'corpus.jsonl.gz') as f:
            cls.rows = {i: json.loads(line) for i, line in enumerate(f, 1) if i in ids}

    def test_v383_changes_a_unique_primary_into_a_tie(self):
        # v3.8 selected 263 alone at distance 11. It remains a nearest
        # reference but can no longer earn primary exact edit credit.
        row = self.rows[337]
        menu = [(self.targets.refs[i]['body'], 'peer') for i in (263, 253)]
        result = self.targets.compare(row, menu, [[0], [1]])
        self.assertEqual(result['release'], 'v3.8.3')
        self.assertEqual(result['distance'], 12)
        self.assertEqual(result['primary']['id'], 253)
        self.assertEqual([r['id'] for r in result['nearest']], [253, 262, 263])
        self.assertEqual(result['scores'][0]['nearestId'], 263)
        self.assertFalse(result['scores'][0]['exact'])
        self.assertTrue(result['scores'][1]['exact'])

    def test_rejects_a_ranking_from_a_different_run(self):
        info = json.loads((DATA / 'targets.json').read_bytes())
        self.assertEqual(info['acgnCommit'], '0c0347d5884d7441ea826b8cc4c85345d6b01478')
        self.assertEqual(info['producer'], '4806008e6eebc2dea9cad349f6bde258850dd7e6')
        with TemporaryDirectory() as root, patch('recovery.DATA', Path(root)):
            (Path(root) / 'provenance.json').write_bytes((DATA / 'provenance.json').read_bytes())
            (Path(root) / 'targets.json').write_text(json.dumps(dict(info, runId='other')))
            with self.assertRaisesRegex(ValueError, 'provenance disagree'):
                Targets()

    def test_replay_matches_active_minima(self):
        self.assertEqual(self.targets.minimum_pairs, 1106735)
        self.assertEqual(sum(len(ids) == 1 for _, ids in self.targets.rows.values()), 5481)
        self.assertIsNotNone(self.targets.checks)
        with patch.object(self.targets, 'minimum_pairs', 1106192):
            self.assertIsNone(self.targets._load_checks())

    def test_rescored_results_match_the_live_targets(self):
        folder = DATA.parent / 'results/rescored-v383'
        summary = json.loads((folder / 'summary.json').read_bytes())
        info = json.loads((DATA / 'targets.json').read_bytes())
        self.assertEqual(summary['release'], self.targets.release)
        self.assertEqual(summary['producer'], info['producer'])
        self.assertEqual(summary['rescoredPerMenu'], 318)
        self.assertEqual(summary['changesFromV38']['primary'], 206)
        audit = json.loads((folder / 'original-audit.json').read_bytes())
        self.assertEqual(audit['sha256']['data/targets.json.gz'], info['targetsSha256'])
        self.assertEqual(audit['sha256']['rates.csv'], summary['outputs']['original.csv'])
        for base, hashes in [(DATA.parent, summary['inputs']), (folder, summary['outputs'])]:
            for name, expected in hashes.items():
                with self.subTest(name=name):
                    self.assertEqual(hashlib.sha256((base / name).read_bytes()).hexdigest(), expected)

    def test_rank_order_survives_ties_and_normalization(self):
        row = self.rows[6]
        primary = self.targets.refs[70]['body']
        menu = [(primary, 'peer'), (primary.replace('implies', '=>'), 'peer'), (row['oracle'], 'peer')]
        result = self.targets.compare(row, menu, [[0, 1, 2], [0, 1], [2], []])
        self.assertEqual(result['distance'], 36)
        self.assertEqual(result['primary']['id'], 70)
        self.assertEqual(len(result['nearest']), 24)
        self.assertEqual([r['id'] for r in result['nearest'][:3]], [70, 71, 80])
        ambiguous, exact, other, empty = result['scores']
        self.assertEqual(ambiguous['forms'], 2)
        self.assertFalse(ambiguous['exact'])
        self.assertIsNone(ambiguous['nearestId'])
        self.assertEqual(exact, dict(forms=1, count=True, locations=True, exact=True, nearestId=70))
        self.assertFalse(other['exact'])
        self.assertEqual(other['nearestId'], 69)
        self.assertEqual(empty, dict(forms=0, count=False, locations=False, exact=False, nearestId=None))

    def test_rounds_align_only_needed_forms_and_reuse_their_scripts(self):
        row = self.rows[59861]
        menu = [(row['body'], 'unchanged'), ('some (File & Trash)', 'mutation'),
                ('some File -> Trash', 'mutation'), ('some   File -> Trash', 'peer')]
        rounds = [[0, 1, 2, 3], [0, 1], [2, 3], [2]]
        proposal = dict(body=menu[2][0], support='')
        with patch('recovery.script', wraps=script) as align:
            result = self.targets.compare(row, menu, rounds, proposal)
        # The unchanged form rules out unanimous recovery for the first
        # two rounds. The last two rounds and proposal share one alignment.
        self.assertEqual([call.args[1] for call in align.call_args_list],
                         [self.targets.keys[4183], form(row['body'], ''), form(menu[2][0], '')])
        self.assertEqual([s['forms'] for s in result['scores']], [3, 2, 1, 1])
        self.assertEqual(result['scores'][-1]['nearestId'], 4187)
        self.assertEqual(result['manual']['score'], result['scores'][-1])
        self.assertEqual([m['index'] for m in result['matches']], [1, 2, 3])

    def test_manual_proposal_keeps_generated_rounds_unchanged(self):
        row = self.rows[59861]
        menu = [('some File & Trash', 'mutation'), ('some File -> Trash', 'mutation')]
        rounds = [[0, 1], [1]]
        baseline = self.targets.compare(row, menu, rounds)
        result = self.targets.compare(row, menu, rounds, dict(body='some f: File | f in Trash', support=''))
        manual = result.pop('manual')
        self.assertEqual(result, baseline)
        self.assertEqual(manual['edits'], result['edits'])
        self.assertTrue(manual['score']['exact'])
        self.assertEqual(manual['score']['nearestId'], 4183)
        self.assertIsNone(result['scores'][0]['nearestId'])
        self.assertEqual(result['scores'][1]['nearestId'], 4187)
        self.assertFalse(result['scores'][1]['exact'])

    def test_helper_is_required_and_preserved_by_patch(self):
        row = self.rows[25030]
        detail = self.targets.detail(row, 1752)
        ref = detail['reference']
        self.assertIn('fun onlyStates', ref['support'])
        self.assertEqual(hashlib.sha256(detail['source'].encode()).hexdigest(), ref['sha'])
        self.assertTrue(detail['source'].startswith(row['prefix']))
        self.assertTrue(detail['source'].endswith(sections(row)[1]))
        self.assertEqual({e['section'] for e in detail['edits']}, {'body', 'support'})
        menu = [(ref['body'], 'peer')]
        proposal = dict(body=ref['body'], support=ref['support'])
        result = self.targets.compare(row, menu, [[0]], proposal)
        self.assertFalse(result['scores'][0]['exact'])
        self.assertIsNone(result['scores'][0]['nearestId'])
        self.assertTrue(result['manual']['score']['exact'])
        proposal['support'] = self.targets.refs[1755]['support']
        wrong = self.targets.compare(row, [], [], proposal)['manual']['score']
        self.assertFalse(wrong['exact'])
        self.assertIsNone(wrong['nearestId'])

    def test_zero_is_a_valid_reference_id(self):
        row = self.rows[515]
        result = self.targets.compare(row, [(row['oracle'], 'peer')], [[0]])
        self.assertEqual(result['scores'][0]['nearestId'], 0)
        self.assertEqual(self.targets.detail(row, 0)['reference']['kind'], 'oracle')
        with self.assertRaises(ValueError):
            self.targets.detail(row, False)

    def test_unranked_and_unrelated_references(self):
        self.assertIsNone(self.targets.compare(self.rows[1697], [], []))
        self.assertEqual(self.targets.rows[3][1], [88])
        for i, ref in [(1697, 0), (3, 70), (3, '88'), (3, -1)]:
            with self.subTest(i=i, ref=ref), self.assertRaises(ValueError):
                self.targets.detail(self.rows[i], ref)

    def test_invalid_proposals(self):
        for proposal in ['x', {}, dict(body='x'), dict(body='x', support='', id=70),
                         dict(body=1, support=''), dict(body='x', support=None),
                         dict(body='x' * 8193, support=''), dict(body='', support='x' * 8193),
                         dict(body='x ' * 256, support='y ' * 257)]:
            with self.subTest(proposal=str(proposal)[:40]), self.assertRaises(ValueError):
                self.targets.compare(self.rows[6], [], [], proposal)
