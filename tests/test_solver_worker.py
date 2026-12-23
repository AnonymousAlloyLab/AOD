"""Use actual subprocess pipes to exercise the cross-platform worker protocol."""
import os
import subprocess
import sys
import unittest
from unittest.mock import patch

from engine import Worker


ECHO = r"""
import sys
for line in sys.stdin.buffer:
    sys.stdout.buffer.write(line.rstrip(b'\n') + b'\r\n')
"""


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.worker = Worker()
        self.addCleanup(self.worker.stop)
        self.launch = subprocess.Popen

    def child(self, script):
        def start(command, **kwargs):
            self.assertEqual(command[command.index('-cp') + 1].split(os.pathsep),
                             ['lib/*', '.cache/classes'])
            self.assertIn('-Dfile.encoding=UTF-8', command)
            return self.launch([sys.executable, '-I', '-u', '-c', script], **kwargs)
        return patch('engine.subprocess.Popen', side_effect=start)

    def test_utf8_and_crlf_on_reused_pipes(self):
        with self.child(ECHO) as start:
            for text in ['π and ☀', 'abc\ndef', '語' * 50000]:
                request = {'source': text}
                self.assertEqual(self.worker.call(request), request)
            start.assert_called_once()

    def check_timeout(self, pause, data):
        # Warm up the interpreter before starting a short deadline. The second
        # request either stalls on its input write or receives an incomplete line.
        script = r"""
import sys, time
sys.stdout.buffer.write(sys.stdin.buffer.readline())
""" + pause + '\ntime.sleep(5)'
        with self.child(script):
            self.assertEqual(self.worker.call({'ready': True}), {'ready': True})
            proc = self.worker.proc
            with self.assertRaisesRegex(TimeoutError, 'time limit'):
                self.worker.call(data, limit=0.25)
            self.assertIsNone(self.worker.proc)
            self.assertIsNotNone(proc.poll())
            self.assertTrue(proc.stdin.closed and proc.stdout.closed)
        with self.child(ECHO):
            self.assertEqual(self.worker.call({'new': True}), {'new': True})

    def test_partial_response_times_out_and_restarts(self):
        self.check_timeout("sys.stdin.buffer.readline()\nsys.stdout.buffer.write(b'{')", {})

    def test_blocked_write_times_out_and_restarts(self):
        self.check_timeout('', {'input': 'x' * 2_000_000})

    def test_truncated_line_does_not_count_as_an_answer(self):
        with self.child("import sys\nsys.stdin.buffer.readline()\nsys.stdout.buffer.write(b'{}')"):
            with self.assertRaisesRegex(ValueError, 'complete response'):
                self.worker.call({})
        self.assertIsNone(self.worker.proc)
