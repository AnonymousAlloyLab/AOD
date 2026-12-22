"""Recovery requires unanimity across all remaining formulas."""
import unittest

from study import score


class StudyTests(unittest.TestCase):
    source = 'lone File - Trash'
    target = {'sites': [0, 2], 'body': 'some  File  &  Trash'}

    def test_ambiguous_replacements(self):
        actual = score(self.source, ['some File & Trash', 'one File & Trash'], self.target)
        self.assertEqual(actual, dict(count=True, locations=True, exact=False))

    def test_formatted_replacement(self):
        actual = score(self.source, ['some /* any */ File & Trash'], self.target)
        self.assertEqual(actual, dict(count=True, locations=True, exact=True))

    def test_empty_pool_does_not_recover(self):
        actual = score(self.source, [], self.target)
        self.assertEqual(actual, dict(count=False, locations=False, exact=False))

    def test_missing_archive_is_unscored(self):
        self.assertEqual(score(self.source, [self.source], None),
                         dict(count=None, locations=None, exact=None))

    def test_one_different_operand_invalidates_score(self):
        actual = score(self.source, [self.target['body'], 'some File & Protected'], self.target)
        self.assertEqual(actual, dict(count=False, locations=False, exact=False))

    def test_same_number_at_other_sites(self):
        actual = score(self.source, ['lone File & Trash'], {'sites': [0], 'body': 'no File - Trash'})
        self.assertEqual(actual, dict(count=True, locations=False, exact=False))
