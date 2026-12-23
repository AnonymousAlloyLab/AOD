"""Public AI accounts. The local app never opens this database."""

from contextlib import closing, contextmanager
import hashlib
import os
import re
import secrets
import sqlite3
import threading
import time

from auth_policy import SESSION_SECONDS, can_register, can_login, live, quota_ok, next_use

_HASH_SLOTS = threading.BoundedSemaphore(2)
_BAD_LOGIN = 'Check your username and password.'


class AccountError(Exception):
    """A fixed message safe to show in the account form."""

    def __init__(self, message, status):
        super().__init__(message)
        self.status = status


def _password_hash(password, salt):
    # OWASP's 32 MiB scrypt profile. Bound both memory and waiting time.
    if not _HASH_SLOTS.acquire(timeout=1):
        raise AccountError('The sign-in service is busy. Try again shortly.', 503)
    try:
        return hashlib.scrypt(password, salt=salt, n=2**15, r=8, p=3, maxmem=64*1024**2, dklen=32)
    finally:
        _HASH_SLOTS.release()


def _session_hash(token):
    if isinstance(token, str) and re.fullmatch(r'[A-Za-z0-9_-]{43}', token):
        return hashlib.sha256(token.encode()).digest()
    return None


class Accounts:
    def __init__(self, path, question, answers, daily_limit):
        if (not isinstance(question, str) or not question.strip()
                or not isinstance(answers, (list, tuple)) or not answers
                or any(not isinstance(a, str) or not a.strip() for a in answers)
                or type(daily_limit) is not int or not 1 <= daily_limit < 2**63):
            raise ValueError('Set a registration question, accepted answers and a positive daily limit.')
        self.question = question.strip()
        self._answers = {a.strip().casefold() for a in answers}
        self.daily_limit = daily_limit
        self.path = path
        # Use a private directory and create the file before SQLite opens it.
        fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            os.fchmod(fd, 0o600)
            if os.fstat(fd).st_mode & 0o077:
                raise OSError('Store the account database on a filesystem supporting private permissions.')
        finally:
            os.close(fd)
        with self._db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS users (
                    name TEXT PRIMARY KEY, salt BLOB NOT NULL, password_hash BLOB NOT NULL,
                    day INTEGER DEFAULT -1, used INTEGER DEFAULT 0);
                CREATE TABLE IF NOT EXISTS sessions (
                    digest BLOB PRIMARY KEY, name TEXT REFERENCES users(name) ON DELETE CASCADE,
                    expires INTEGER NOT NULL);
                CREATE INDEX IF NOT EXISTS session_expiry ON sessions(expires);
                CREATE TABLE IF NOT EXISTS attempts (
                    bucket BLOB PRIMARY KEY, count INTEGER NOT NULL, expires INTEGER NOT NULL);
                CREATE INDEX IF NOT EXISTS attempt_expiry ON attempts(expires);
            """)

    @contextmanager
    def _db(self, write=False):
        # Each HTTP thread gets a short transaction. Never hold a database
        # lock during password hashing or while waiting for an AI provider.
        try:
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute('PRAGMA foreign_keys=ON')
                if write:
                    db.execute('BEGIN IMMEDIATE')
                yield db
        except sqlite3.Error:
            raise AccountError('The account service is temporarily unavailable.', 503) from None

    def _credentials(self, username, password, ip, *, registering=False):
        name = username.strip() if isinstance(username, str) else ''
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{2,31}', name):
            if not registering:
                raise AccountError(_BAD_LOGIN, 401)
            raise AccountError('Use 3–32 letters, digits, underscores or hyphens. Start with a letter or digit.', 400)
        name = name.lower()
        if (not isinstance(password, str) or not 15 <= len(password) <= 128
                or re.search(r'[\ud800-\udfff]', password)):
            if not registering:
                raise AccountError(_BAD_LOGIN, 401)
            raise AccountError('Use a password with 15–128 characters.', 400)

        # Commit this reservation before checking the answer or password.
        # Separate registration and login so repeated signups cannot lock a user out.
        action = 'register' if registering else 'login'
        with self._db(write=True) as db:
            now = int(time.time())
            db.execute('DELETE FROM attempts WHERE expires<=?', (now,))
            for label, limit in [('ip:'+ip, 30), (action+':'+name, 8)]:
                bucket = hashlib.sha256(label.encode()).digest()
                changed = db.execute("""
                    INSERT INTO attempts VALUES (?,1,?)
                    ON CONFLICT(bucket) DO UPDATE SET count=count+1 WHERE count<?
                """, (bucket, now+600, limit))
                if not changed.rowcount:
                    raise AccountError('Too many attempts. Try again in 10 minutes.', 429)
        return name, password.encode()

    def _issue(self, db, name):
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        db.execute('DELETE FROM sessions WHERE expires<=?', (now,))
        db.execute('INSERT INTO sessions VALUES (?,?,?)', (_session_hash(token), name, now+SESSION_SECONDS))
        return name, token

    def register(self, username, password, answer, ip):
        """Verify the configured question, create an account and sign it in."""
        name, password = self._credentials(username, password, ip, registering=True)
        answer_ok = isinstance(answer, str) and answer.strip().casefold() in self._answers
        if not answer_ok:  # Reject cheaply before hashing or touching the users table.
            raise AccountError('Check your answer to the registration question.', 400)
        salt = secrets.token_bytes(16)
        digest = _password_hash(password, salt)
        with self._db(write=True) as db:
            created = db.execute('INSERT INTO users(name,salt,password_hash) VALUES (?,?,?) '
                                 'ON CONFLICT(name) DO NOTHING', (name, salt, digest))
            if not can_register(answer_ok, created.rowcount == 1):
                raise AccountError('That username is unavailable. Choose another or sign in.', 409)
            return self._issue(db, name)

    def login(self, username, password, ip):
        """Issue a fresh session and use the same password work for unknown names."""
        name, password = self._credentials(username, password, ip)
        with self._db() as db:
            row = db.execute('SELECT salt,password_hash FROM users WHERE name=?', (name,)).fetchone()
        salt, expected = row or (bytes(16), bytes(32))
        password_ok = secrets.compare_digest(_password_hash(password, salt), expected)
        if not can_login(row is not None, password_ok):
            raise AccountError(_BAD_LOGIN, 401)
        with self._db(write=True) as db:
            return self._issue(db, name)

    def logout(self, token):
        """Revoke the presented session, even if the browser keeps its cookie."""
        with self._db(write=True) as db:
            db.execute('DELETE FROM sessions WHERE digest=?', (_session_hash(token),))

    def _lookup(self, db, token, now):
        row = db.execute('SELECT name,expires FROM sessions WHERE digest=?',
                         (_session_hash(token),)).fetchone()
        if live(row is not None, now, row[1] if row else 0):
            return row[0]
        return None

    def user(self, token):
        """Return the signed-in name or None without consuming an AI request."""
        with self._db() as db:
            return self._lookup(db, token, int(time.time()))

    def claim(self, token):
        """Reserve one send per account across all sessions, resetting at UTC midnight."""
        with self._db(write=True) as db:
            now = int(time.time())
            name = self._lookup(db, token, now)
            if not name:
                raise AccountError('Sign in to request an AI explanation.', 401)
            day = now // 86400
            # BEGIN IMMEDIATE serializes the read, decision and write across sessions.
            row = db.execute('SELECT day,used FROM users WHERE name=?', (name,)).fetchone()
            if not row:
                raise AccountError('Sign in to request an AI explanation.', 401)
            same_day, used = row[0] == day, row[1]
            if not quota_ok(same_day, used, self.daily_limit):
                raise AccountError('Daily AI limit reached. Try again after midnight UTC.', 429)
            db.execute('UPDATE users SET day=?, used=? WHERE name=?',
                       (day, next_use(same_day, used), name))
            return name
