"""Exercise both deployment policies over loopback. No real provider calls."""
from http.client import HTTPConnection
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from ai_config import load_config
from server import AODServer, Catalog, FILES, REPORTS, ROOT


SOL = 'gpt-6.2-sol'
SERVER_KEY = 'sk-' + 'server-test-placeholder'
USER_KEY = 'AIza' + 'local-test-placeholder'
ANSWER = 'fixture-answer'
LOGIN = {'username': 'learner', 'password': 'an offline passphrase'}
PREVIEW, SEND = '/api/explain/preview', '/api/explain'
REGISTER, SIGN_IN, SIGN_OUT = '/api/auth/register', '/api/auth/login', '/api/auth/logout'
PROSE = json.dumps({'scene': 'Look at the class.', 'details': 'Follow the arrow.', 'check': 'Who teaches it?'})


class AIHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)

        def start(mode, **settings):
            providers = {
                'gemini': {'models': ['gemini-helium']},
                'openai': {'token': SERVER_KEY, 'models': [
                    'gpt-6.1-terra', SOL, {'id': 'disabled', 'enabled': False}]},
            }
            path = Path(directory.name) / (mode+'.json')
            path.write_text(json.dumps(dict(deployment=mode, providers=providers, **settings)))
            path.chmod(0o600)
            server = AODServer(('127.0.0.1', 0), load_config(path))
            cls.addClassCleanup(server.server_close)
            threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
            cls.addClassCleanup(server.shutdown)
            return server

        with patch('server.Catalog', return_value=Catalog()):
            cls.local = start('local')
            cls.public = start('public', public_origin='https://aod.test', account_db='users.db',
                               daily_ai_limit=1, verification={'question': 'Test question?', 'answers': [ANSWER]})
        cls.example = {'id': 6, 'kind': 'pair', 'instance': cls.local.catalog.case(6)['edited']}
        cls.generate = dict(cls.example, model=SOL)

    def setUp(self):
        mock = patch('explanations._post', return_value={'status': 'completed', 'output': [
            {'type': 'message', 'content': [{'type': 'output_text', 'text': PROSE}]}]})
        self.provider = mock.start()
        self.addCleanup(mock.stop)

    def request(self, server, path, data=None, status=200, **extra):
        origin = server.config.origin or 'http://127.0.0.1:'+str(server.server_port)
        headers = {'Host': origin.split('://')[1], 'Origin': origin, 'Content-Type': 'application/json', **extra}
        connection = HTTPConnection(*server.server_address, timeout=30)
        try:
            connection.request('POST' if data is not None else 'GET', path,
                               json.dumps(data) if data is not None else None,
                               {k: v for k, v in headers.items() if v is not None})
            response = connection.getresponse()
            raw = response.read().decode()
            self.assertEqual(response.status, status, path)
            for secret in [SERVER_KEY, USER_KEY, LOGIN['password'], ANSWER]:
                self.assertNotIn(secret, raw)
                self.assertNotIn(secret, str(response.headers))
            self.assertEqual(response.getheader('Cache-Control'), 'no-store')
            body = json.loads(raw) if response.headers.get_content_type() == 'application/json' else raw
            return body, response.getheader('Set-Cookie')
        finally:
            connection.close()

    def test_public_guest_browsing_and_preview(self):
        case, _ = self.request(self.public, '/api/case?id=6')
        self.assertEqual(case['edited'], self.example['instance'])
        scores, _ = self.request(self.public, '/api/recovery', {'id': 6, 'rounds': [[0]]})
        primary = scores['v38']['primary']
        target, _ = self.request(self.public, '/api/target', {'id': 6, 'ref': primary['id']})
        self.assertEqual(target['reference'], primary)
        view, cookie = self.request(self.public, PREVIEW, self.example)
        self.assertIsNone(cookie)
        self.assertEqual(view['account'], {'username': None, 'question': 'Test question?', 'dailyLimit': 1})
        self.assertEqual(view['defaultModel'], SOL)
        self.assertCountEqual([m['id'] for m in view['models']], [SOL, 'gpt-6.1-terra'])
        for headers in [{}, {'X-AOD-Key': USER_KEY}, {'Cookie': '__Host-AODSession='+'a'*43}]:
            self.request(self.public, SEND, self.generate, 401, **headers)
        for path in ['/aod.config.json', '/users.db', SEND]:
            self.request(self.public, path, status=404)
        self.request(self.public, SEND+'/', self.generate, 404)
        self.provider.assert_not_called()

    def test_public_guest_assets_reports_and_study(self):
        for path in [*FILES, *('/api/download?report='+key for key in REPORTS)]:
            with self.subTest(path=path):
                body, cookie = self.request(self.public, path)
                self.assertTrue(body)
                self.assertIsNone(cookie)
        reports, _ = self.request(self.public, '/api/reports')
        self.assertCountEqual(reports, REPORTS)
        meta, _ = self.request(self.public, '/api/meta')
        found, _ = self.request(self.public, '/api/search')
        self.assertEqual(found['total'], meta['total'])
        # An existing session is optional even on the sign-out endpoint.
        self.request(self.public, SIGN_OUT, {})
        self.provider.assert_not_called()

    @unittest.skipUnless((ROOT / '.cache/classes/Evaluate.class').is_file(), 'Run ./compile.sh first')
    def test_public_guest_solver_routes(self):
        self.addCleanup(self.public.catalog.worker.stop)
        self.addCleanup(self.public.catalog.verifier.stop)
        case, _ = self.request(self.public, '/api/case?id=59861')
        analysis, _ = self.request(self.public, '/api/analyze', {'id': 59861, 'edited': case['edited']})
        labels, _ = self.request(self.public, '/api/review', {'id': 59861, 'instances': [case['original']]})
        self.assertEqual(labels, [case['accept']])
        selection = [analysis['options'][0]['index']]
        result, _ = self.request(self.public, '/api/check', {'id': 59861, 'indices': selection})
        self.assertIn(result['result'], ('different', 'equivalent'))
        self.provider.assert_not_called()

    def test_public_origin_and_host_are_required(self):
        for path in [REGISTER, SIGN_IN, SIGN_OUT, PREVIEW, SEND]:
            for headers in [{'Host': 'other.test'}, {'Origin': None}, {'Origin': 'null'}, {'Origin': 'http://aod.test'},
                            {'Origin': 'https://other.test'}, {'Content-Type': 'text/plain'}]:
                self.request(self.public, path, {}, 403, **headers)
            self.request(self.public, path+'?extra=value', {}, 403)
        self.provider.assert_not_called()

    @patch('accounts.time')
    def test_public_authentication_logout_and_daily_limit(self, clock):
        clock.time.return_value = 1000  # Keep the requests in one UTC day.
        self.request(self.public, REGISTER, dict(LOGIN, answer='wrong'), 400)
        user, cookie = self.request(self.public, REGISTER, dict(LOGIN, answer=ANSWER))
        self.assertEqual(user, {'username': 'learner'})
        for flag in ['__Host-AODSession=', 'Path=/', 'Secure', 'HttpOnly', 'SameSite=Strict', 'Max-Age=43200']:
            self.assertIn(flag, cookie)
        token = cookie.split(';')[0]
        view, _ = self.request(self.public, PREVIEW, self.example, Cookie=token)
        self.assertEqual(view['account']['username'], 'learner')
        for model in ['disabled', 'gemini-helium', 'unlisted']:
            self.request(self.public, SEND, dict(self.generate, model=model), 400, Cookie=token)
        self.request(self.public, SEND, self.generate, 400, Cookie=token, **{'X-AOD-Key': USER_KEY})
        self.provider.assert_not_called()
        result, _ = self.request(self.public, SEND, self.generate, Cookie=token)
        self.assertEqual(result['explanation'], json.loads(PROSE))
        self.assertEqual(self.provider.call_args.args[2], {'Authorization': 'Bearer '+SERVER_KEY})
        _, clear = self.request(self.public, SIGN_OUT, {}, Cookie=token)
        self.assertIn('Max-Age=0', clear)
        self.request(self.public, SEND, self.generate, 401, Cookie=token)
        _, fresh = self.request(self.public, SIGN_IN, LOGIN)
        self.assertNotEqual(fresh.split(';')[0], token)
        self.request(self.public, SEND, self.generate, 429, Cookie=fresh.split(';')[0])
        self.provider.assert_called_once()

    def test_local_server_and_browser_keys_without_login(self):
        view, cookie = self.request(self.local, PREVIEW, self.example)
        self.assertIsNone(cookie)
        self.assertIsNone(view['account'])
        self.assertEqual(view['defaultModel'], SOL)
        self.assertEqual({m['id']: m['managed'] for m in view['models']},
                         {'gpt-6.1-terra': True, SOL: True, 'gemini-helium': False})
        self.request(self.local, SIGN_IN, LOGIN, 404)
        self.request(self.local, SEND, dict(self.generate, model='disabled'), 400)
        gemini = dict(self.generate, model='gemini-helium')
        self.request(self.local, SEND, gemini, 400)
        self.provider.assert_not_called()
        self.request(self.local, SEND, self.generate)
        self.assertEqual(self.provider.call_args.args[2], {'Authorization': 'Bearer '+SERVER_KEY})
        self.provider.return_value = {'candidates': [{'finishReason': 'STOP', 'content': {'parts': [{'text': PROSE}]}}]}
        self.request(self.local, SEND, gemini, **{'X-AOD-Key': USER_KEY})
        self.assertEqual(self.provider.call_args.args[2], {'x-goog-api-key': USER_KEY})
        self.assertEqual(self.provider.call_count, 2)
