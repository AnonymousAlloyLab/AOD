"""Checks on the paired 42,820-row comparison."""
import csv
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from report_mutations import FULL, RESULTS, METRICS, N


def read(folder, name):
    with (folder/name).open() as stream:
        return list(csv.DictReader(stream))


class Mutations(unittest.TestCase):
    def test_paired_changes(self):
        base = read(FULL,'rates.csv')
        mutations = read(RESULTS,'rates.csv')
        values = read(RESULTS,'comparison.csv')
        by_round = {(r['round'],r['metric']):r for r in values}
        self.assertEqual(len(values),36)
        self.assertEqual(len(by_round),36)
        for q,a,b in zip(range(9),base,mutations,strict=True):
            self.assertEqual(a['round'],b['round'])
            self.assertEqual(a['round'],f'Q{q}')
            self.assertEqual(int(a['total']),N)
            self.assertEqual(int(b['total']),N)
            for metric in METRICS:
                c = by_round[a['round'],metric]
                count_a, count_b = int(a[metric]),int(b[metric])
                both,gained,lost,neither = (int(c[k]) for k in ('both','gained','lost','neither'))
                self.assertEqual(both+gained+lost+neither,N)
                self.assertEqual(both+lost,count_a)
                self.assertEqual(both+gained,count_b)
                self.assertEqual(gained-lost,int(c['delta']))
                self.assertEqual(int(c['mutations']),count_b)
                self.assertEqual(int(c['aod']),count_a)
                self.assertEqual(c['delta_pp'],f'{(count_b-count_a)*100/N:.6f}')

    def test_survivor_agreement(self):
        rates = read(RESULTS,'rates.csv')
        for row in rates:
            self.assertLessEqual(int(row['exact']),int(row['locations']))
            self.assertLessEqual(int(row['locations']),int(row['count']))
        for a,b in zip(rates,rates[1:]):
            self.assertGreaterEqual(int(a['answered']),int(b['answered']))
            for key in METRICS:
                self.assertLessEqual(int(a[key]),int(b[key]))


if __name__ == '__main__':
    unittest.main()
