"""Regression tests for the learner-only AlloyStudio vocabulary adapter."""
from dataclasses import replace
import gzip
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from candidates import propose
from studio_catalog import learner_nodes, make_catalog
from studio_mutations import (apply, CATEGORIES, DEPTH, generate, lexical_scopes,
                              LIMIT, OPERATORS, SUBJECT, VOCAB)
from study import tokens

DATA = Path(__file__).resolve().parents[1]/'data'


class Grammar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        schemas = json.loads((DATA/'schemas.json').read_text())
        cls.fixtures = {}
        with gzip.open(DATA/'corpus.jsonl.gz') as rows, gzip.open(DATA/'examples.jsonl.gz') as pairs:
            for i,(source,pair) in enumerate(zip(rows,pairs,strict=True),1):
                if i in (2,6,22385,25328,52568,59861):
                    body = json.loads(source)['body']
                    schema = schemas[json.loads(pair)['schema']]
                    cls.fixtures[i] = body,learner_nodes(i,body),schema

    def test_dictionary(self):
        self.assertEqual(VOCAB['dictionary']['version'],1)
        self.assertEqual(len(CATEGORIES),13)
        self.assertEqual(len(SUBJECT),72)
        self.assertEqual(set(SUBJECT),set(OPERATORS.values()))
        self.assertEqual(SUBJECT['one->lone'],'RELATION')
        self.assertEqual(SUBJECT['triggered'],'TEMPORAL')

    def test_legacy_prefix_and_programs(self):
        depths = set()
        for body,tree,schema in self.fixtures.values():
            programs = generate(body,tree,schema)
            self.assertEqual(programs,generate(body,tree,schema))
            prefix = list(dict.fromkeys(src.strip() for src in propose(body)))
            self.assertEqual(programs[:len(prefix)],[(src,()) for src in prefix])
            self.assertLessEqual(len(programs),LIMIT)
            seen = {tokens(src) for src in prefix} | {tokens(body)}
            for src,edits in programs[len(prefix):]:
                self.assertNotIn(tokens(src),seen)
                seen.add(tokens(src))
                self.assertEqual(apply(body,edits),src)
                depths.add(len(edits))
                for edit in edits:
                    self.assertIn(edit.subject,CATEGORIES.values())
                    self.assertIn(edit.action,('CREATE','UPDATE','DELETE'))
                    if edit.operator:
                        self.assertIn(edit.operator,SUBJECT)
                        if not schema['temporal']:
                            self.assertNotEqual(SUBJECT[edit.operator],'TEMPORAL')
        self.assertEqual(depths,set(range(1,DEPTH+1)))

    def test_declarations_and_shadowing(self):
        # Nested x declarations. The inner domain reads the outer x.
        def n(kind,*children,**kw):
            return dict(kind=kind,children=children,**kw)
        ns = [n('binding',1,4),n('decl',2,3),n('variable',name='x'),n('reference'),
              n('binding',5,8),n('decl',6,7),n('variable',name='x'),n('variable'),n('variable')]
        scopes = lexical_scopes(ns)
        self.assertEqual(scopes[3],{})
        self.assertEqual(scopes[7],{'x':2})
        self.assertEqual(scopes[8],{'x':6})

    def test_stale_or_overlapping_edits_fail(self):
        body,tree,schema = self.fixtures[25328]
        with self.assertRaises(ValueError):
            learner_nodes(25328,body+' ')
        edit = next(p[0] for _,p in generate(body,tree,schema) if p and p[0].before)
        with self.assertRaises(ValueError):
            apply(body,[replace(edit,before='stale')])
        with self.assertRaises(ValueError):
            apply(body,[edit,edit])

    def test_empty_and_local(self):
        blank = self.fixtures[22385]
        self.assertFalse(blank[1])
        self.assertTrue(generate(*blank))
        self.assertTrue(all(p[0].node==-1 and p[0].action=='CREATE' for _,p in generate(*blank)))
        fresh = generate(*self.fixtures[25328])
        self.assertIn('not (no Init)',dict(fresh))

    def test_no_target_or_peer_dependencies(self):
        body,_,schema = self.fixtures[59861]
        base = SimpleNamespace(schemas=[schema],row=lambda i:dict(body=body),
                               example=lambda i:dict(schema=0))
        self.assertIs(make_catalog(base,'aod'),base)
        old = make_catalog(base,'mutations').menu(dict(id=59861))
        new = make_catalog(base,'studio').menu(dict(id=59861))
        self.assertEqual(len(old),15)
        self.assertEqual(old,new[:15])
        self.assertIn((tokens('some Trash'),'studio'),[(tokens(src),tag) for src,tag in new])
        self.assertEqual({kind for _,kind in new},{'studio','mutation'})
        with self.assertRaises(ValueError):
            make_catalog(base,'unknown')
