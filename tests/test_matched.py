"""Regression checks on the published matched comparison."""
import csv
import gzip
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'tools'))
from compare_matched import FIELDS, MENUS, ROUNDS, VIEWS, RESULTS
from run_matched import indices


class Matched(unittest.TestCase):
    def test_menu_provenance(self):
        menu = [('one A', 'mutation'), ('no A', 'unchanged'), ('one B', 'peer'),
                ('some B', 'constraint')]
        self.assertEqual(indices(menu,'no-peers'), [0,1,3])
        self.assertEqual(indices(menu,'mutations'), [0])

    def test_matched_scores(self):
        with gzip.open(ROOT/'data/study.json.gz') as src:
            cohort = set(json.load(src))
        with gzip.open(RESULTS/'submissions.csv.gz', 'rt') as f:
            rows = list(csv.DictReader(f))
        with (RESULTS/'rates.csv').open() as f:
            totals = {(r['menu'],r['scoring'],r['round']):r for r in csv.DictReader(f)}
        self.assertEqual(len(cohort), 2236)
        self.assertEqual(len(totals), len(MENUS)*len(VIEWS)*len(ROUNDS))
        for menu in MENUS:
            for view in VIEWS:
                part = [s for s in rows if s['menu'] == menu and s['scoring'] == view]
                self.assertEqual(len(part),len(cohort))
                self.assertEqual({s['id'] for s in part},cohort)
                for q in ROUNDS:
                    r = totals[menu,view,f'Q{q}']
                    self.assertEqual(int(r['total']),len(cohort))
                    for field in FIELDS:
                        n = sum(int(s[f'Q{q}_{field}']) for s in part)
                        self.assertEqual(int(r[field]),n)
                        self.assertAlmostEqual(float(r[field+'_pct']),100*n/len(cohort),places=5)
        for key, expected in [
            (('original','archive','Q8'),(799,814,910,2188)),
            (('aod','primary','Q8'),(3,21,21,2231)),
            (('aod','archive','Q8'),(14,18,18,2026)),
            (('no-peers','archive','Q8'),(1426,1439,1518,1919))]:
            self.assertEqual(tuple(int(totals[key][k]) for k in FIELDS),expected)


if __name__ == '__main__':
    unittest.main()
