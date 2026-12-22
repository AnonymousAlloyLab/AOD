"""AOD repair-menu views sharing one immutable catalog and its evaluation workers."""
from dataclasses import asdict
from functools import lru_cache
import gzip
from hashlib import sha256
import json

from engine import Catalog, DATA
from studio_mutations import DEPTH, LIMIT, VOCAB, generate, legacy


@lru_cache(1)
def trees():
    with gzip.open(DATA/'studio-trees.jsonl.gz') as f:
        return [None, *f]


def learner_nodes(i,body):
    tree = json.loads(trees()[i])
    if tree['id']!=i or tree['sha256']!=sha256(body.encode()).hexdigest():
        raise ValueError('The learner tree and submission differ')
    return tree['nodes']


class MutationCatalog(Catalog):
    def __init__(self,base,mode):
        self.__dict__ = base.__dict__.copy()
        self.mode = mode
        self.peers = None

    @lru_cache(64)
    def programs(self,i):
        row = self.row(i)
        body = row['body']
        if self.mode=='mutations':
            return [(src,()) for src in legacy(body)]
        return generate(body,learner_nodes(i,body),self.schemas[self.example(i)['schema']])

    def menu(self,r):
        return [(src,'studio' if edits else 'mutation') for src,edits in self.programs(r['id'])]

    def analyze(self,i,encoded):
        result = super().analyze(i,encoded)
        if self.mode=='mutations':
            return result
        programs = self.programs(i)
        options = [dict(o,edits=[asdict(e) for e in programs[o['index']][1]]) for o in result['options']]
        return dict(result,options=options,grammar=dict(name=VOCAB['project'],
                    version=VOCAB['dictionary']['version'],limit=LIMIT,depth=DEPTH,
                    snapshot=VOCAB['commit']))


def make_catalog(base_catalog, mode):
    if mode=='aod':
        return base_catalog
    if mode not in ('mutations','studio'):
        raise ValueError('Unknown menu')
    return MutationCatalog(base_catalog,mode)
