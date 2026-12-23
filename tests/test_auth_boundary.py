"""Interleave real public HTTP requests on either side of a SQLite claim."""
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from accounts import SESSION_SECONDS
from ai_config import load_config
from server import AODServer


class AuthorizationBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        path = Path(directory.name) / 'public.json'
        path.write_text(json.dumps({
            'deployment': 'public', 'public_origin': 'https://aod.test',
            'account_db': 'users.db', 'daily_ai_limit': 1,
            'verification': {'question': 'Test?', 'answers': ['fixture']},
            'providers': {'openai': {'token': 'offline-placeholder', 'models': ['gpt-6.2-sol']}},
        }))
        cls.server = AODServer(('127.0.0.1', 0), load_config(path))
        cls.addClassCleanup(cls.server.server_close)
        threading.Thread(target=cls.server.serve_forever, args=(0.02,), daemon=True).start()
        cls.addClassCleanup(cls.server.shutdown)
        cls.example = dict(id=6, kind='pair', instance=cls.server.catalog.case(6)['edited'])
        cls.send = dict(cls.example, model='gpt-6.2-sol')

    def post(self, path, data, cookie=None, status=200):
        headers = {'Host': 'aod.test', 'Origin': 'https://aod.test', 'Content-Type': 'application/json'}
        if cookie:
            headers['Cookie'] = cookie
        connection = HTTPConnection(*self.server.server_address, timeout=15)
        try:
            connection.request('POST', '/api/'+path, json.dumps(data), headers)
            response = connection.getresponse()
            body = json.loads(response.read())
            self.assertEqual(response.status, status, path)
            return body, response.getheader('Set-Cookie', '').split(';')[0]
        finally:
            connection.close()

    def exercise(self, name, *, expires=False, committed=False):
        accounts = self.server.accounts
        reserve = accounts.claim
        paused, resume = threading.Event(), threading.Event()

        def interleaved_claim(token):
            if committed:
                owner = reserve(token)
            paused.set()
            if not resume.wait(10):
                raise TimeoutError('Test did not release the pending claim.')
            return owner if committed else reserve(token)

        prose = dict(scene='Here is a class.', details='Look at its teacher.', check='Who teaches it?')
        reply = {'status': 'completed', 'output': [{'type': 'message', 'content': [
            {'type': 'output_text', 'text': json.dumps(prose)}]}]}
        login = {'username': name, 'password': 'an offline passphrase'}
        with patch('accounts.time') as clock, patch('explanations._post', return_value=reply) as provider:
            clock.time.return_value = 1000
            _, cookie = self.post('auth/register', dict(login, answer='fixture'))
            view, _ = self.post('explain/preview', self.example, cookie)
            self.assertEqual(view['account']['username'], name)
            with patch.object(accounts, 'claim', interleaved_claim), ThreadPoolExecutor(max_workers=1) as pool:
                sending = pool.submit(self.post, 'explain', self.send, cookie, 200 if committed else 401)
                try:
                    self.assertTrue(paused.wait(10), 'Send did not reach the claim boundary.')
                    provider.assert_not_called()
                    if expires:
                        clock.time.return_value += SESSION_SECONDS
                    else:
                        self.post('auth/logout', {}, cookie)
                finally:
                    resume.set()
                sending.result(timeout=10)

            self.assertEqual(provider.call_count, int(committed))
            self.post('explain', self.send, cookie, 401)
            # A fresh session on the same UTC day can use the single slot
            # exactly when the interrupted request never reserved it.
            _, new_cookie = self.post('auth/login', login)
            self.post('explain', self.send, new_cookie, 429 if committed else 200)
            provider.assert_called_once()

    def test_logout_before_claim_denies_dispatch(self):
        self.exercise('revoked')

    def test_expiry_at_claim_denies_dispatch(self):
        self.exercise('expired', expires=True)

    def test_logout_after_claim_preserves_one_authorized_send(self):
        self.exercise('reserved', committed=True)
