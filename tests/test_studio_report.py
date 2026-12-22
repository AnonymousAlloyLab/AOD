"""Validate the published comparisons without invoking the solver."""
import csv
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT/'results/studio-v38'


def rows(path):
    with path.open(newline='') as src:
        return list(csv.DictReader(src))


class Recovery(unittest.TestCase):
    def test_paired_counts_and_budget(self):
        rates = rows(RUN/'rates.csv')
        self.assertEqual([r['round'] for r in rates],['Q'+str(j) for j in range(9)])
        for key,prior in [('aod','oracle-v38'),('mutations','mutations-v38')]:
            previous = rows(ROOT/'results'/prior/'rates.csv')
            pairs = rows(RUN/('aod-comparison.csv' if key=='aod' else 'comparison.csv'))
            index = {(r['round'],r['metric']):r for r in pairs}
            self.assertEqual(len(index),36)
            for q,(old,new) in enumerate(zip(previous,rates,strict=True)):
                self.assertEqual(int(new['total']),42820)
                self.assertEqual(int(new['unresolved']),0)
                for field in ('exact','locations','count','semantic'):
                    item = index[f'Q{q}',field]
                    both,gained,lost,neither = (int(item[k]) for k in ('both','gained','lost','neither'))
                    self.assertEqual(both+lost,int(old[field]))
                    self.assertEqual(both+gained,int(new[field]))
                    self.assertEqual(gained-lost,int(item['delta']))
                    self.assertEqual(both+gained+lost+neither,42820)
                    self.assertEqual(item['delta_pp'],f'{100*(gained-lost)/42820:.6f}')
                    if q:
                        self.assertGreaterEqual(int(new[field]),int(rates[q-1][field]))

    def test_coverage_and_denominators(self):
        summary = json.loads((RUN/'summary.json').read_text())
        audit = json.loads((RUN/'audit.json').read_text())
        controls = json.loads((RUN/'controls.json').read_text())
        exclusions = json.loads((RUN/'exclusions.json').read_text())
        self.assertEqual(summary['submissions']+controls['controls'],61598)
        self.assertEqual(summary['submissions'],sum(summary['terminal'].values()))
        self.assertEqual(summary['excluded_unknown'],exclusions['excludedUnknown'])
        self.assertEqual(exclusions['newLegacyExcluded'],0)
        self.assertEqual(summary['terminal'],audit['terminal'])
        self.assertEqual(summary['questions'],sum(int(r['answered']) for r in rows(RUN/'rates.csv')[1:]))
        self.assertEqual(summary['questions'],audit['totals']['questions'])
        self.assertEqual(sum(audit['pairedComparisons'].values()),108)
        hist = rows(RUN/'programs.csv')
        programs = [r for r in hist if r['dimension']=='changes']
        self.assertEqual({r['value'] for r in programs},{'legacy','1','2','3','4','5'})
        self.assertEqual(sum(int(r['proposed']) for r in programs),summary['proposed'])
        self.assertEqual(sum(int(r['usable']) for r in programs),summary['typed'])
        self.assertEqual(sum(int(r['proposed']) for r in programs if r['value']!='legacy'),
                         audit['totals']['studioPrograms'])
        self.assertEqual(len({r['value'] for r in hist if r['dimension']=='subject'}),13)
        self.assertEqual(len(rows(RUN/'archive-comparison.csv')),36)
