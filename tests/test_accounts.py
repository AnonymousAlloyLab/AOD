"""Local SQLite and synthetic credentials only."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from accounts import AccountError, Accounts


QUESTION = 'Which number follows 6?'
PASSWORD = ' this is a test passphrase ☀ '
IP = '192.0.2.1'


class AccountTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'accounts.db'
        self.accounts = self.reopen()

    def reopen(self):
        return Accounts(self.path, QUESTION, ['seven', '7'], 3)

    def rejected(self, status, method, *args):
        with self.assertRaises(AccountError) as caught:
            method(*args)
        self.assertEqual(caught.exception.status, status)
        self.assertNotIn(PASSWORD, str(caught.exception))
        return str(caught.exception)

    def test_invalid_registration_and_configuration(self):
        for answers in [None, [], [None], [''], ['7', '  '], 'seven']:
            with self.assertRaises(ValueError):
                Accounts(self.path, QUESTION, answers, 3)
        for name in [None, [], '', '-aod', 'foo bar', 'a'*33]:
            self.rejected(400, self.accounts.register, name, PASSWORD, '7', IP)
        for password in [None, 'a'*14, 'a'*129, 'x'*15+'\ud800']:
            self.rejected(400, self.accounts.register, 'aod', password, '7', IP)
        for answer in [None, [], 'six']:
            self.rejected(400, self.accounts.register, 'aod', PASSWORD, answer, IP)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM users').fetchone(), (0,))

    def test_private_credentials_and_case_insensitive_names(self):
        name, token = self.accounts.register(' Learner-1 ', PASSWORD, ' SeVeN ', IP)
        self.assertEqual(name, 'learner-1')
        self.accounts.register('OTHER', PASSWORD, '7', IP)
        self.rejected(409, self.accounts.register, 'LEARNER-1', PASSWORD, '7', IP)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        with closing(sqlite3.connect(self.path)) as db:
            first, second = db.execute('SELECT salt,password_hash FROM users').fetchall()
            self.assertNotEqual(first[0], second[0])
            self.assertNotEqual(first[1], second[1])
            self.assertEqual(len(first[1]), 32)
        for secret in [PASSWORD, token, 'seven', IP]:
            self.assertNotIn(secret.encode(), self.path.read_bytes())

    def test_generic_login_errors_and_password_work(self):
        self.accounts.register('reader', PASSWORD, '7', IP)
        with patch('accounts.hashlib.scrypt', wraps=hashlib.scrypt) as scrypt:
            wrong = self.rejected(401, self.accounts.login, 'reader', PASSWORD.strip(), IP)
            unknown = self.rejected(401, self.accounts.login, 'unknown', PASSWORD, IP)
            self.assertEqual(wrong, unknown)
            self.assertEqual(scrypt.call_count, 2)
        with patch('accounts._HASH_SLOTS') as slots:
            slots.acquire.return_value = False
            self.rejected(503, self.accounts.login, 'reader', PASSWORD, IP)

    def test_sessions_persist_expire_and_revoke_independently(self):
        with patch('accounts.time.time', return_value=1000) as clock:
            name, token = self.accounts.register('Reader', PASSWORD, '7', IP)
            other = self.reopen()
            _, new = other.login('READER', PASSWORD, IP)
            self.assertNotEqual(token, new)
            self.assertEqual(other.user(token), name)
            self.accounts.logout(token)
            for invalid in [token, None, 'a'*43, 42, '☀', token+' ']:
                self.assertIsNone(other.user(invalid))
                self.rejected(401, other.claim, invalid)
            clock.return_value += 12*3600-1
            self.assertEqual(self.accounts.user(new), name)
            clock.return_value += 1
            self.assertIsNone(self.accounts.user(new))
            self.rejected(401, self.accounts.claim, new)

    def test_daily_budget_is_atomic_per_user_and_resets_at_utc_midnight(self):
        with patch('accounts.time.time', return_value=86399) as clock:
            name, first = self.accounts.register('reader', PASSWORD, '7', IP)
            _, second = self.accounts.login(name, PASSWORD, IP)
            other = self.reopen()

            def reserve(i):
                try:
                    return other.claim(first) if i % 2 else self.accounts.claim(second)
                except AccountError as error:
                    return error.status

            with ThreadPoolExecutor(max_workers=8) as pool:
                results = list(pool.map(reserve, range(16)))
            self.assertCountEqual(results, [name]*3+[429]*13)
            _, own = other.register('another', PASSWORD, '7', IP)
            self.assertEqual(self.accounts.claim(own), 'another')
            self.rejected(429, self.reopen().claim, first)
            clock.return_value += 1
            self.assertEqual(other.claim(first), name)

    def test_throttle_across_usernames_and_addresses(self):
        with patch('accounts.time.time', return_value=1000) as clock:
            for i in range(30):
                self.rejected(400, self.accounts.register, 'u_%d'%i, PASSWORD, 'six', IP)
            self.rejected(429, self.reopen().register, 'reader', PASSWORD, '7', IP)
            with patch('accounts._password_hash', return_value=bytes(32)):
                for i in range(8):
                    self.rejected(401, self.accounts.login, 'reader', PASSWORD, '192.0.2.%d'%(i+2))
            self.rejected(429, self.reopen().login, 'Reader', PASSWORD, '192.0.2.100')
            clock.return_value += 600
            self.accounts.register('reader', PASSWORD, '7', IP)
            self.assertEqual(self.accounts.login('reader', PASSWORD, IP)[0], 'reader')
