"""Memory-bounded tree access for the server's expanded repair menu."""
from functools import lru_cache
import gzip
from hashlib import sha256
import json

from engine import DATA, PackedLines
from studio_catalog import MutationCatalog
from studio_mutations import generate


class StudioCatalog(MutationCatalog):
    """Keep the batch study's menu and scoring, but pack its 114 MiB of trees."""

    def __init__(self, base):
        super().__init__(base, 'studio')
        # The server creates one view under catalog_lock on first use.
        with gzip.open(DATA/'studio-trees.jsonl.gz') as lines:
            self.trees = PackedLines(lines)
        if len(self.trees) != len(self.raw):
            raise ValueError('Incomplete tree inventory')

    @lru_cache(64)
    def programs(self, i):
        body = self.row(i)['body']
        tree = json.loads(self.trees[i])
        if tree['id'] != i or tree['sha256'] != sha256(body.encode()).hexdigest():
            raise ValueError('The learner tree and submission differ')
        return generate(body, tree['nodes'], self.schemas[self.example(i)['schema']])
