"""Public HTTP interleavings and actual SQLite commits and rollbacks."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.client import HTTPConnection
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch

from accounts import SESSION_SECONDS, _password_hash
from ai_config import load_config
from server import AODServer


PROSE = dict(scene='Here is a class.', details='Look at its teacher.', check='Who teaches it?')
REPLY = {'status': 'completed', 'output': [{'type': 'message', 'content': [
    {'type': 'output_text', 'text': json.dumps(PROSE)}]}]}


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

    def exchange(self, path, data, cookie=None):
        headers = {'Host': 'aod.test', 'Origin': 'https://aod.test', 'Content-Type': 'application/json'}
        if cookie:
            headers['Cookie'] = cookie
        connection = HTTPConnection(*self.server.server_address, timeout=15)
        try:
            connection.request('POST', '/api/'+path, json.dumps(data), headers)
            response = connection.getresponse()
            body = json.loads(response.read())
            return response.status, body, response.getheader('Set-Cookie', '').split(';')[0]
        finally:
            connection.close()

    def post(self, path, data, cookie=None, status=200):
        actual, body, new_cookie = self.exchange(path, data, cookie)
        self.assertEqual(actual, status, path)
        return body, new_cookie

    @patch('explanations._post')
    def test_two_registrations_for_one_name(self, provider):
        ready = threading.Barrier(2, timeout=10)

        def simultaneous_hash(password, salt):
            digest = _password_hash(password, salt)
            ready.wait()
            return digest

        attempts = [dict(username=name, password='offline password '+name, answer='fixture')
                    for name in ('Race', 'RACE')]
        with patch('accounts._password_hash', simultaneous_hash), ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda data: self.exchange('auth/register', data), attempts))
        self.assertCountEqual([status for status, _, _ in results], [200, 409])
        for attempt, (status, _, cookie) in zip(attempts, results):
            self.assertEqual(bool(cookie), status == 200)
            if status == 409:
                self.post('auth/login', dict(username='race', password=attempt['password']), status=401)
        with closing(sqlite3.connect(self.server.accounts.path)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM sessions WHERE name='race'").fetchone(), (1,))
        provider.assert_not_called()

    @patch('explanations._post', return_value=REPLY)
    def test_logout_while_login_is_checking_password(self, provider):
        login = dict(username='renew', password='an offline passphrase')
        _, old = self.post('auth/register', dict(login, answer='fixture'))
        reading, resume = threading.Event(), threading.Event()

        def paused_hash(password, salt):
            reading.set()  # Login has read the stored password hash and salt.
            if not resume.wait(10):
                raise TimeoutError('Login did not resume.')
            return _password_hash(password, salt)

        with patch('accounts._password_hash', paused_hash), ThreadPoolExecutor(1) as pool:
            pending = pool.submit(self.post, 'auth/login', login)
            try:
                self.assertTrue(reading.wait(10))
                self.post('auth/logout', {}, old)
            finally:
                resume.set()
            _, fresh = pending.result(timeout=10)
        self.assertNotEqual(old, fresh)
        self.post('explain', self.send, old, 401)
        provider.assert_not_called()
        self.post('explain', self.send, fresh)
        provider.assert_called_once()

    @patch('explanations._post')
    @patch('accounts.time')
    def test_concurrent_sessions_share_one_committed_slot(self, clock, provider):
        clock.time.return_value = 1000
        login = dict(username='shared', password='an offline passphrase')
        _, first = self.post('auth/register', dict(login, answer='fixture'))
        _, second = self.post('auth/login', login)
        self.assertNotEqual(first, second)
        accounts = self.server.accounts
        claim = accounts.claim
        ready = threading.Barrier(4, timeout=10)

        def simultaneous_claim(token):
            # All four handlers have passed the initial cookie check.
            ready.wait()
            return claim(token)

        def observed_send(*args):
            # A separate connection must see the committed update at dispatch.
            with closing(sqlite3.connect(accounts.path)) as db:
                row = db.execute("SELECT day,used FROM users WHERE name='shared'").fetchone()
                self.assertEqual(row, (0, 1))
            return REPLY

        def send(cookie):
            return self.exchange('explain', self.send, cookie)[0]

        provider.side_effect = observed_send
        with patch.object(accounts, 'claim', simultaneous_claim), ThreadPoolExecutor(4) as pool:
            self.assertCountEqual(pool.map(send, [first, second]*2), [200, 429, 429, 429])
            provider.assert_called_once()

    @patch('explanations._post', return_value=REPLY)
    @patch('accounts.time')
    def test_committed_send_can_cross_utc_midnight(self, clock, provider):
        clock.time.return_value = 86399
        user = dict(username='midnight', password='an offline passphrase', answer='fixture')
        _, cookie = self.post('auth/register', user)
        accounts = self.server.accounts
        claim = accounts.claim
        charged, resume = threading.Event(), threading.Event()

        def first_claim(token):
            owner = claim(token)
            charged.set()
            if not resume.wait(10):
                raise TimeoutError('Previous day request did not resume.')
            return owner

        with ThreadPoolExecutor(1) as pool:
            with patch.object(accounts, 'claim', first_claim):
                pending = pool.submit(self.post, 'explain', self.send, cookie)
                self.assertTrue(charged.wait(10))
            try:
                provider.assert_not_called()
                clock.time.return_value = 86400
                self.post('explain', self.send, cookie)
                self.post('explain', self.send, cookie, 429)
            finally:
                resume.set()
            pending.result(timeout=10)
        self.assertEqual(provider.call_count, 2)
        with closing(sqlite3.connect(accounts.path)) as db:
            self.assertEqual(db.execute("SELECT day,used FROM users WHERE name='midnight'").fetchone(), (1, 1))

    @patch('explanations._post', return_value=REPLY)
    def test_failed_commit_cannot_issue_session_or_dispatch(self, provider):
        login = dict(username='rollback', password='an offline passphrase')
        _, original = self.post('auth/register', dict(login, answer='fixture'))
        with closing(sqlite3.connect(self.server.accounts.path)) as db:
            # Statements succeed, then COMMIT checks the deferred foreign key.
            db.executescript("""
                CREATE TABLE deferred_failure (
                    owner TEXT REFERENCES users(name) DEFERRABLE INITIALLY DEFERRED);
                CREATE TRIGGER reject_issue AFTER INSERT ON sessions WHEN NEW.name LIKE 'rollback%'
                BEGIN INSERT INTO deferred_failure VALUES ('missing'); END;
                CREATE TRIGGER reject_logout AFTER DELETE ON sessions WHEN OLD.name='rollback'
                BEGIN INSERT INTO deferred_failure VALUES ('missing'); END;
                CREATE TRIGGER reject_claim AFTER UPDATE OF used ON users WHEN NEW.name='rollback'
                BEGIN INSERT INTO deferred_failure VALUES ('missing'); END;
            """)
            new = dict(login, username='rollback_new', answer='fixture')
            _, cookie = self.post('auth/register', new, status=503)
            self.assertFalse(cookie)
            self.assertIsNone(db.execute("SELECT name FROM users WHERE name='rollback_new'").fetchone())
            _, cookie = self.post('auth/login', login, status=503)
            self.assertFalse(cookie)
            _, cookie = self.post('auth/logout', {}, original, 503)
            self.assertFalse(cookie)
            self.assertEqual(db.execute("SELECT count(*) FROM sessions WHERE name='rollback'").fetchone(), (1,))
            self.post('explain', self.send, original, 503)
            provider.assert_not_called()
            self.assertEqual(db.execute("SELECT day,used FROM users WHERE name='rollback'").fetchone(), (-1, 0))
            self.assertIsNone(db.execute("SELECT owner FROM deferred_failure").fetchone())
            db.executescript("""
                DROP TRIGGER reject_issue;
                DROP TRIGGER reject_logout;
                DROP TRIGGER reject_claim;
                DROP TABLE deferred_failure;
            """)
            self.post('explain', self.send, original)
            provider.assert_called_once()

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

        login = {'username': name, 'password': 'an offline passphrase'}
        with patch('accounts.time') as clock, patch('explanations._post', return_value=REPLY) as provider:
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
