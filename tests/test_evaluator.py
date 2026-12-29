"""Exercise the actual Alloy parser and solver on a small, long-lived worker."""
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from engine import CLASSPATH, JAVA, ROOT, _exchange


@unittest.skipUnless((ROOT / '.cache/classes/Evaluate.class').is_file(), 'Run ./compile.sh first')
class EvaluatorTests(unittest.TestCase):
    def test_ordered_and_temporal_menus_in_memory(self):
        ordered = dict(source="""open util/ordering[Grade]
            sig Grade {}
            pred inv { some Grade }
            pred invc { no Grade }
            check correct { inv <=> invc }
        """, examples=[dict(instance=dict(loop=0, frames=[dict(Grade=['Grade$0', 'Grade$1'])]))])
        temporal = dict(source="""sig File {}
            var sig Trash in File {}
            pred inv { some Trash }
            pred invc { no Trash }
            check correct { inv <=> invc }
        """, examples=[dict(time=1, instance=dict(loop=1, frames=[
            dict(File=['File$0'], Trash=[]), dict(File=['File$0'], Trash=['File$0'])]))])

        with TemporaryDirectory() as tmp, subprocess.Popen(
                [JAVA, '-Xmx256m', '-XX:ActiveProcessorCount=1', f'-Djava.io.tmpdir={tmp}',
                 '-Dorg.slf4j.simpleLogger.defaultLogLevel=error', '-cp', CLASSPATH, 'Evaluate'],
                cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
            def evaluate(**fields):
                req = dict(predicate='inv', scope=2, bitwidth=4, **fields)
                return _exchange(proc, json.dumps(req).encode() + b'\n', 20)

            def expected(indices, bits):
                return dict(use=indices, results=[dict(student=True, reference=False, bits=bits)])

            # Preserve source indices, including after syntax, temporal and type exclusions.
            mixed = ['ordering/first != ordering/last', 'some', 'always some Grade',
                     'no Grade', 'Unknown', 'some Grade', 'Grade']
            self.assertEqual(evaluate(**ordered, bodies=mixed), expected([0, 3, 5], '101'))
            self.assertEqual(evaluate(**ordered, bodies=['some', 'Unknown']), expected([], ''))
            self.assertEqual(evaluate(**ordered), expected([], ''))
            clean = ['some Trash', 'always some Trash', 'before no Trash', 'historically some Trash']
            self.assertEqual(evaluate(**temporal, bodies=clean), expected([0, 1, 2, 3], '1110'))
            self.assertEqual(evaluate(**temporal, bodies=['no Trash'], check=True, time=1),
                             dict(result='equivalent'))
            # Inspect before JVM exit, when deleteOnExit would hide per-parse files.
            self.assertFalse(list(Path(tmp).glob('*.als')))
