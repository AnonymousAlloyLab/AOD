"""Catalog and contention checks for a resource-limited AOD server."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import gzip
from http.client import HTTPConnection
import json
import threading
from time import monotonic, sleep
import unittest
from unittest.mock import patch

from ai_config import load_config
from engine import DATA, ROOT, PackedLines, Worker, short
from server import AODServer
from studio_mutations import generate


class StorageTests(unittest.TestCase):
    def test_block_boundaries_and_eviction(self):
        lines = [f'["π", {i}]\r\n'.encode() for i in range(20 * PackedLines.BLOCK + 1)]
        lines[-1] = lines[-1].rstrip()
        packed = PackedLines(iter(lines))
        self.assertEqual(len(packed), len(lines) + 1)
        for i in [*range(1, len(packed)), 1, len(lines)]:
            self.assertEqual(packed[i], lines[i-1])
        for i in (-1, 0, len(packed)):
            with self.assertRaises(IndexError):
                packed[i]

    def test_busy_worker_does_not_cancel_the_current_call(self):
        worker = Worker(small_server=True)
        with worker.lock, patch('engine.subprocess.Popen') as launch, patch.object(worker, 'stop') as stop:
            with self.assertRaisesRegex(TimeoutError, 'busy'):
                worker.call({}, limit=0.01)
            launch.assert_not_called()
            stop.assert_not_called()


class SmallServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = AODServer(('127.0.0.1', 0), load_config(ROOT/'aod.config.example.json'),
                               small_server=True)
        cls.catalog = cls.server.catalog
        cls.addClassCleanup(cls.catalog.worker.stop)
        cls.addClassCleanup(cls.server.server_close)
        threading.Thread(target=cls.server.serve_forever, args=(0.02,), daemon=True).start()
        cls.addClassCleanup(cls.server.shutdown)

    def test_shared_worker_and_packed_studio_programs(self):
        cat = self.catalog
        self.assertIs(cat.worker, cat.verifier)
        self.assertIn('-Xmx256m', cat.worker.vm_args)
        self.assertIn('-XX:ActiveProcessorCount=1', cat.worker.vm_args)
        self.assertNotIn('-XX:TieredStopAtLevel=1', cat.worker.vm_args)
        burst = Worker(small_server=True, fast_start=True)
        self.assertEqual(burst.vm_args, [*cat.worker.vm_args, '-XX:TieredStopAtLevel=1'])
        with ThreadPoolExecutor(3) as pool:
            views = list(pool.map(self.server.catalog_for, ['studio', 'mutations', 'studio']))
        studio, local, again = views
        self.assertIs(again, studio)
        self.assertIsNot(studio, local)
        for view in views:
            self.assertIs(view.jobs, cat.jobs)
            self.assertIs(view.worker, cat.worker)
            self.assertIs(view.verifier, cat.worker)
            self.assertIs(view.raw, cat.raw)
        with gzip.open(DATA/'studio-trees.jsonl.gz') as source:
            for i, line in enumerate(source, 1):
                if i in (6, 22385, 52568, 59861, 61598):
                    case = cat.case(i)
                    expected = generate(case['body'], json.loads(line)['nodes'], case['schema'])
                    self.assertEqual(studio.programs(i), expected)

    def test_one_failed_job_reaches_all_waiters_and_leaves_browsing_open(self):
        cat = self.catalog
        release = threading.Event()

        def blocked(*args, **kwargs):
            release.wait(5)
            raise TimeoutError('test deadline')

        def send(path, body=None):
            with closing(HTTPConnection(*self.server.server_address, timeout=8)) as conn:
                conn.request('POST' if body else 'GET', '/api/'+path,
                             json.dumps(body) if body else None, {'Content-Type':'application/json'})
                response = conn.getresponse()
                return response.status, json.loads(response.read())

        check = dict(id=59861, indices=[13,14])
        with patch.object(cat.worker, 'call', side_effect=blocked) as solve, ThreadPoolExecutor(4) as pool:
            pending = [pool.submit(send, 'check', check) for _ in range(4)]
            try:
                deadline = monotonic()+3
                while cat.jobs.clients < 4 and monotonic() < deadline:
                    sleep(0.01)
                self.assertEqual(cat.jobs.clients, 4)
                self.assertEqual(send('meta'), (200, cat.meta))
                status, response = send('analyze', dict(id=6, edited=cat.case(6)['edited']))
                self.assertEqual(status, 503)
                self.assertIn('busy', response['error'])
            finally:
                release.set()
            for job in pending:
                self.assertEqual(job.result(), (503, {'error':'test deadline'}))
            solve.assert_called_once()
        self.assertEqual(cat.jobs.pending, {})
        self.assertEqual(cat.jobs.clients, 0)
        with patch.object(cat.worker, 'call', return_value={'result':'equivalent'}) as retry:
            self.assertEqual(send('check', check), (200, {'result':'equivalent'}))
            retry.assert_called_once()

    def test_completed_checks_preserve_selection_order_and_menu_identity(self):
        cat = self.catalog
        local = self.server.catalog_for('mutations')
        with patch.object(cat.worker, 'call', return_value={'result':'equivalent'}) as solve:
            for _ in range(2):
                cat.check(59861, [0,1])
            cat.check(59861, [1,0])
            local.check(59861, [0,1])
            for indices in ([False,1], [0,1.0], [0,0], [0,9000]):
                with self.assertRaises(ValueError):
                    cat.check(59861, indices)
            self.assertEqual(solve.call_count, 3)
        with patch.object(cat.worker, 'call', side_effect=[{'result':'timeout'}, {'result':'equivalent'}]):
            with self.assertRaisesRegex(ValueError, 'completed check'):
                cat.check(59861, [1])
            self.assertEqual(cat.check(59861, [1]), {'result':'equivalent'})

    def test_search_filters_pages_and_numeric_substrings(self):
        cat = self.catalog
        for query in ({}, dict(q='6'), dict(q='#6'), dict(q='##59861'), dict(q='06'),
                      dict(predicate='inv3'), dict(q='  SOME  Trash ', group='trash_rl'),
                      dict(group='trash_rl', predicate='inv3', status='FAULT'),
                      dict(group='missing'), dict(basis='REVISED'), dict(status='CORRECT'),
                      dict(group='trash_rl', basis='REVISED'), dict(predicate='inv3', status='FAULT'),
                      dict(q='File', status='UNDERCONSTRAINED', basis='DEFAULT')):
            with self.subTest(query=query):
                q = short(query.get('q', '')).lower()
                group, pred, status, basis = (query.get(k) for k in ('group','predicate','status','basis'))
                ids = [i for i,(g,p,s,b,text) in enumerate(cat.index, 1)
                       if (not group or g == group) and (not pred or p == pred)
                       and (not status or s == status or (status == 'FAULT' and s != 'CORRECT'))
                       and (not basis or b == basis or (basis == 'REVISED' and b != 'DEFAULT'))
                       and (not q or q in text or str(i) == q.lstrip('#'))]
                for page in (0, 1, len(ids)//24):
                    result = cat.search(**query, page=page)
                    self.assertEqual(result['total'], len(ids))
                    self.assertEqual([x['id'] for x in result['items']], ids[24*page:24*(page+1)])
        self.assertEqual(cat.search()['items'][0]['id'], 1)
        with self.assertRaises(ValueError):
            cat.case(True)

    def test_handler_limit_rejects_excess_then_recovers(self):
        def request(path='/api/meta', data=None):
            with closing(HTTPConnection(*self.server.server_address, timeout=5)) as conn:
                conn.request('GET' if data is None else 'POST', path, data,
                             {'Content-Type':'application/json'})
                response = conn.getresponse()
                if response.status == 503:
                    self.assertEqual(response.getheader('Retry-After'), '1')
                    self.assertIsNotNone(response.getheader('Content-Length'))
                body = response.read()
                self.assertEqual(response.getheader('Content-Length'), str(len(body)))
                return response.status, json.loads(body)

        entered, release = threading.Semaphore(0), threading.Event()

        def hold(**params):
            entered.release()
            release.wait(5)
            return {}

        with patch.object(self.catalog, 'search', hold), ThreadPoolExecutor(8) as clients:
            active = []
            try:
                for _ in range(8):
                    active.append(clients.submit(request, '/api/search'))
                    self.assertTrue(entered.acquire(timeout=2))
                for args in ((), ('/api/check', json.dumps({'padding':'x'*65536}))):
                    status, body = request(*args)
                    self.assertEqual(status, 503)
                    self.assertIn('busy', body['error'])
            finally:
                release.set()
            for future in active:
                self.assertEqual(future.result(), (200, {}))
        for _ in range(10):
            self.assertEqual(request(), (200, self.catalog.meta))
