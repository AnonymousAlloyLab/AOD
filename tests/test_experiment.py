"""Small fixtures for selection, carried scores and independent evidence replay."""
import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
from audit_experiment import replay, scores
from oracle import best
from report_oracle import pools


class OracleExperiment(unittest.TestCase):
    def setUp(self):
        self.row = dict(accept=False, body='some A', suffix='}',
                        original=dict(loop=0, frames=[{'A': ['A$0']}]),
                        edited=dict(loop=0, frames=[{'A': []}]))
        self.menu = [('no A','mutation'), ('one A','mutation'), ('some B','mutation')]
        self.trace = dict(use=[0, 1, 2], labels=[False, True], before='000', after='111',
                          bank=[dict(index=0, bits='100', answer=True),
                                dict(index=1, bits='010', answer=False)],
                          steps=[dict(bank=0)], terminal=dict(result='equivalent'))

    def test_split_order_uses_only_predictions(self):
        self.assertEqual(best(['0000', '1000', '1100', '1010'], [0, 1, 2, 3]), 2)
        self.assertIsNone(best(['1010','1111'], [0, 2]))
        replay(self.trace, self.row, self.menu)
        changed = copy.deepcopy(self.trace)
        changed['steps'][0]['bank'] = 1
        with self.assertRaisesRegex(ValueError, 'tie order'):
            replay(changed, self.row, self.menu)

    def test_full_pool_and_carried_scores(self):
        stages, used, result = replay(self.trace, self.row, self.menu)
        self.assertEqual(used, 1)
        self.assertEqual(list(pools(self.trace)), [list(pool) for pool in stages])
        answers = [x[0] for x in self.menu]
        primary = dict(body='no A', support='')
        rates = list(scores(self.row, primary, answers, stages, result))
        self.assertEqual(rates, [(False, False, True, False)] + [(True, True, True, True)] * 8)
        missing = dict(body='lone A', support='')
        self.assertEqual(list(scores(self.row, missing, answers, stages, result))[-1],
                         (False, True, True, True))
        self.assertEqual(list(scores(self.row, primary, answers, stages, 'timeout'))[-1],
                         (True, True, True, False))

    def test_empty_pool_and_conflicting_evidence(self):
        self.assertEqual(list(scores(self.row, dict(body='no A', support=''), [], [()], 'empty')),
                         [(False,) * 4] * 9)
        self.trace['bank'][1]['answer'] = True
        with self.assertRaisesRegex(ValueError, 'contradicted'):
            replay(self.trace, self.row, self.menu)


if __name__ == '__main__':
    unittest.main()
