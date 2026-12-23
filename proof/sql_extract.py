"""Translate the exact Accounts transaction language to AOD.Sql.Op.

Each production consumes whole Python statements, including SQL text, bind
expressions and control flow. Only literal SQLite statements in the grammar
are supported. A normal exit from the checked connection context emits
commit. A guard failure or exception exits through rollback in the semantics.
"""
import ast
from contextlib import closing
import re
import sqlite3
from textwrap import dedent


def require(ok, message):
    if not ok:
        raise ValueError('SQL_CORRESPONDENCE: ' + message)


def normalized(node):
    # SQLite whitespace is insignificant in these statements (no quoted
    # literals, comments or identifiers). Preserve every other character.
    for call in ast.walk(node):
        if not isinstance(call, ast.Call):
            continue
        if isinstance(call.func, ast.Attribute) and call.func.attr in ('execute', 'executescript'):
            require(call.args and isinstance(call.args[0], ast.Constant)
                    and type(call.args[0].value) is str, 'dynamic SQL')
            literal = call.args[0]
            literal.value = re.sub(r'[ \t\r\n\f]+', ' ', literal.value).strip(' ')
        # User-facing wording is irrelevant, but status and exception type matter.
        if (isinstance(call.func, ast.Name) and call.func.id in ('AccountError', 'ValueError', 'OSError')
                and call.args):
            arg = call.args[0]
            if isinstance(arg, ast.Constant) and type(arg.value) is str:
                arg.value = ''
    return node


def sql(node):
    return [dict(line=c.lineno, text=c.args[0].value,
                 bindings=ast.unparse(c.args[1]) if len(c.args) > 1 else None)
            for c in ast.walk(node) if isinstance(c, ast.Call)
            and isinstance(c.func, ast.Attribute) and c.func.attr in ('execute', 'executescript')]


class Body:
    """A grammar consumes the entire body, with no gaps between operations."""
    def __init__(self, method, statements):
        self.method = method
        self.rest = statements
        self.steps = []

    def take(self, pattern, op=None):
        expected = normalized(ast.parse(dedent(pattern))).body
        actual, self.rest = self.rest[:len(expected)], self.rest[len(expected):]
        require(list(map(ast.dump, actual)) == list(map(ast.dump, expected)),
                f'unrecognized {self.method} statement at '
                + (str(actual[0].lineno) if actual else 'end of method'))
        if op:
            step = dict(op=op, line=actual[0].lineno)
            queries = [q for node in actual for q in sql(node)]
            if queries:
                step['sql'] = queries
            self.steps.append(step)

    def finish(self):
        require(not self.rest, 'extra statements in ' + self.method)
        return self.steps

    def writer(self, begin):
        # The write context must be the last statement. A Python return in
        # its body does not escape before the connection __exit__ succeeds.
        require(len(self.rest) == 1 and isinstance(self.rest[0], ast.With),
                'missing final transaction in ' + self.method)
        block = self.rest[0]
        expected = ast.parse('with self._db(write=True) as db: pass').body[0]
        require(list(map(ast.dump, block.items)) == list(map(ast.dump, expected.items)),
                'wrong write context in ' + self.method)
        self.rest = block.body
        self.steps.append(dict(op='beginImmediate', line=block.lineno, sql=[begin]))
        return block.end_lineno

    def commit(self, end):
        self.finish()
        self.steps.append(dict(op='commit', line=end))


def methods(tree):
    # Pin the names the transaction grammar resolves. In particular, do not
    # permit module-level rebinding of sqlite3, context managers or methods.
    module = Body('accounts', tree.body[1:] if ast.get_docstring(tree) is not None else tree.body)
    module.take('''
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
    ''')
    # Credential primitives and exception construction are trusted. No
    # additional statements, decorators or SQL are part of their contract.
    expected = [(ast.ClassDef, 'AccountError'), (ast.FunctionDef, '_password_hash'),
                (ast.FunctionDef, '_session_hash'), (ast.ClassDef, 'Accounts')]
    require(len(module.rest) == len(expected) and all(
        isinstance(node, kind) and node.name == name and not node.decorator_list
        for node, (kind, name) in zip(module.rest, expected)), 'module bindings')
    require(not any(sql(n) for n in module.rest[:-1]), 'SQL in credential primitives')
    cls = module.rest[-1]
    require(not (cls.bases or cls.keywords or cls.decorator_list or getattr(cls, 'type_params', [])),
            'unexpected class modifiers')
    signatures = [
        '__init__(self, path, question, answers, daily_limit)',
        '_db(self, write=False)',
        '_credentials(self, username, password, ip, *, registering=False)',
        '_issue(self, db, name)', '_lookup(self, db, token, now)',
        'register(self, username, password, answer, ip)', 'login(self, username, password, ip)',
        'logout(self, token)', 'user(self, token)', 'claim(self, token)',
    ]
    found = {m.name:m for m in cls.body if isinstance(m, ast.FunctionDef)}
    require(len(cls.body) == len(found) == len(signatures), 'unknown or duplicate method')
    for sig in signatures:
        expected = ast.parse('def ' + sig + ': pass').body[0]
        m = found.get(expected.name)
        require(m and ast.dump(m.args) == ast.dump(expected.args) and not m.returns
                and not getattr(m, 'type_params', [])
                and [ast.unparse(d) for d in m.decorator_list] ==
                    (['contextmanager'] if m.name == '_db' else []), 'method signature ' + sig)
    return found


def extract(folder):
    tree = normalized(ast.parse((folder/'accounts.py').read_bytes()))
    definitions = methods(tree)

    def body(name):
        m = definitions[name]
        return Body(name, m.body[1:] if ast.get_docstring(m) is not None else m.body)

    # The initial schema is required to be fresh or identical to the DDL.
    # Match setup too, so the database, limit and answer bindings cannot
    # diverge from the constructor arguments.
    init = definitions['__init__']
    b = body('__init__')
    b.take('''
        if (not isinstance(question, str) or not question.strip()
                or not isinstance(answers, (list, tuple)) or not answers
                or any(not isinstance(a, str) or not a.strip() for a in answers)
                or type(daily_limit) is not int or not 1 <= daily_limit < 2**63):
            raise ValueError("")
        self.question = question.strip()
        self._answers = {a.strip().casefold() for a in answers}
        self.daily_limit = daily_limit
        self.path = path
        fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            os.fchmod(fd, 0o600)
            if os.fstat(fd).st_mode & 0o077:
                raise OSError("")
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
    ''')
    b.finish()
    db = body('_db')
    db.take('''
        try:
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute("PRAGMA foreign_keys=ON")
                if write:
                    db.execute("BEGIN IMMEDIATE")
                yield db
        except sqlite3.Error:
            raise AccountError("", 503) from None
    ''')
    db.finish()
    pragma, begin = sql(definitions['_db'])
    # Credential validation and throttling can only deny or proceed. The
    # throttle has a separate transaction affecting only the attempts table.
    prelude = definitions['_credentials']
    b = body('_credentials')
    b.take(r'''
        name = username.strip() if isinstance(username, str) else ''
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{2,31}', name):
            if not registering:
                raise AccountError(_BAD_LOGIN, 401)
            raise AccountError("", 400)
        name = name.lower()
        if (not isinstance(password, str) or not 15 <= len(password) <= 128
                or re.search(r'[\ud800-\udfff]', password)):
            if not registering:
                raise AccountError(_BAD_LOGIN, 401)
            raise AccountError("", 400)
        action = 'register' if registering else 'login'
        with self._db(write=True) as db:
            now = int(time.time())
            db.execute("DELETE FROM attempts WHERE expires<=?", (now,))
            for label, limit in [("ip:"+ip, 30), (action+":"+name, 8)]:
                bucket = hashlib.sha256(label.encode()).digest()
                changed = db.execute("""
                    INSERT INTO attempts VALUES (?,1,?)
                    ON CONFLICT(bucket) DO UPDATE SET count=count+1 WHERE count<?
                """, (bucket, now+600, limit))
                if not changed.rowcount:
                    raise AccountError("", 429)
        return name, password.encode()
    ''')
    b.finish()

    issue = body('_issue')
    issue.take('token = secrets.token_urlsafe(32)')
    issue.take('now = int(time.time())', 'clock')
    issue.take('db.execute("DELETE FROM sessions WHERE expires<=?", (now,))', 'deleteExpired')
    issue.take('''db.execute("INSERT INTO sessions VALUES (?,?,?)",
                            (_session_hash(token), name, now+SESSION_SECONDS))''', 'insertSession')
    issue.take('return name, token')
    lookup = body('_lookup')
    lookup.take('''row = db.execute("SELECT name,expires FROM sessions WHERE digest=?",
                                   (_session_hash(token),)).fetchone()''', 'readSession')
    lookup.take('''
        if live(row is not None, now, row[1] if row else 0):
            return row[0]
        return None
    ''', 'requireLive')

    register = body('register')
    register.take('name, password = self._credentials(username, password, ip, registering=True)')
    register.take('''
        answer_ok = isinstance(answer, str) and answer.strip().casefold() in self._answers
        if not answer_ok:
            raise AccountError("", 400)
    ''', 'requireAnswer')
    register.take('''
        salt = secrets.token_bytes(16)
        digest = _password_hash(password, salt)
    ''')
    end = register.writer(begin)
    register.take('''created = db.execute("INSERT INTO users(name,salt,password_hash) VALUES (?,?,?) "
                                         "ON CONFLICT(name) DO NOTHING", (name, salt, digest))''', 'insertUser')
    register.take('''
        if not can_register(answer_ok, created.rowcount == 1):
            raise AccountError("", 409)
    ''', 'requireRegistration')
    register.take('return self._issue(db, name)')
    register.steps.extend(issue.finish())
    register.commit(end)

    login = body('login')
    login.take('name, password = self._credentials(username, password, ip)')
    login.take('''
        with self._db() as db:
            row = db.execute("SELECT salt,password_hash FROM users WHERE name=?", (name,)).fetchone()
    ''', 'readPassword')
    login.take('''
        salt, expected = row or (bytes(16), bytes(32))
        password_ok = secrets.compare_digest(_password_hash(password, salt), expected)
        if not can_login(row is not None, password_ok):
            raise AccountError(_BAD_LOGIN, 401)
    ''', 'requireLogin')
    end = login.writer(begin)
    login.take('return self._issue(db, name)')
    login.steps.extend(issue.finish())
    login.commit(end)

    logout = body('logout')
    end = logout.writer(begin)
    logout.take('db.execute("DELETE FROM sessions WHERE digest=?", (_session_hash(token),))', 'deleteSession')
    logout.commit(end)
    user = body('user')
    user.take('''
        with self._db() as db:
            return self._lookup(db, token, int(time.time()))
    ''', 'clock')
    user.steps.extend(lookup.finish())
    claim = body('claim')
    end = claim.writer(begin)
    claim.take('now = int(time.time())', 'clock')
    claim.take('''
        name = self._lookup(db, token, now)
        if not name:
            raise AccountError("", 401)
    ''')
    claim.steps.extend(lookup.finish())
    claim.take('''
        day = now // 86400
        row = db.execute("SELECT day,used FROM users WHERE name=?", (name,)).fetchone()
    ''', 'readQuota')
    claim.take('''
        if not row:
            raise AccountError("", 401)
        same_day, used = row[0] == day, row[1]
        if not quota_ok(same_day, used, self.daily_limit):
            raise AccountError("", 429)
    ''', 'requireQuota')
    claim.take('''db.execute("UPDATE users SET day=?, used=? WHERE name=?",
                            (day, next_use(same_day, used), name))''', 'updateQuota')
    claim.take('return name')
    claim.commit(end)

    mapping = {}
    constructors = set()
    programs = []
    for program in [claim, logout, register, login, user]:
        name = program.method
        steps = program.finish()
        definition = name + 'Ops'
        ops = [step['op'] for step in steps]
        constructors.update(ops)
        programs.append(f'def {definition} : List Op := [' + ', '.join('.'+op for op in ops) + ']')
        entry = dict(source='accounts.py', line=definitions[name].lineno,
                     definition='AOD.Sql.' + definition, ops=steps)
        if name in ('register', 'login'):
            entry['attempts'] = sql(prelude)
        mapping['Accounts.' + name] = entry
    mapping['Accounts.register'].update(schema=sql(init), foreign_keys=pragma)
    code = ['namespace AOD.Sql', 'inductive Op where']
    code += ['  | ' + name for name in sorted(constructors)]
    return '\n'.join(code + ['  deriving DecidableEq, Repr', *programs, 'end AOD.Sql', '']), mapping


def check_sql(folder):
    """Execute every source SQL site on synthetic rows, independent of Lean."""
    _, programs = extract(folder)
    raw = sql(ast.parse((folder/'accounts.py').read_bytes()))
    by_line = {q['line']:q['text'] for q in raw}
    require(len(raw) == len(by_line), 'multiple SQL statements at one site')
    setup = programs['Accounts.register']
    statements = dict(schema=setup['schema'][0], foreignKeys=setup['foreign_keys'])
    statements['clearAttempts'], statements['tryAttempt'] = setup['attempts']
    for program in programs.values():
        for step in program['ops']:
            if 'sql' in step:
                query, = step['sql']
                require(statements.setdefault(step['op'], query) == query, 'ambiguous SQL operation')
    tested = {}

    def run(op, *values):
        line = statements[op]['line']
        tested[op] = line
        if op == 'schema':
            return db.executescript(by_line[line])
        return db.execute(by_line[line], values)

    try:
        with closing(sqlite3.connect(':memory:')) as db:
            run('foreignKeys')
            run('schema')
            with db:
                run('beginImmediate')
                require(db.in_transaction, 'missing write transaction')
                require(run('tryAttempt', b'bucket', 600, 1).rowcount == 1, 'new attempt')
                require(run('tryAttempt', b'bucket', 600, 1).rowcount == 0, 'limited attempt')
                require(run('clearAttempts', 600).rowcount == 1, 'attempt expiry')
            for name, token, deadline in [('one', b'first', 10), ('two', b'other', 11)]:
                with db:
                    run('beginImmediate')
                    require(run('insertUser', name, b'salt', token).rowcount == 1, 'insert user')
                    run('insertSession', token, name, deadline)
                require(not db.in_transaction, 'commit did not release transaction')
                require(run('readQuota', name).fetchone() == (-1, 0), 'initial quota')
                require(run('readSession', token).fetchone() == (name, deadline), 'session owner')
            with db:
                run('beginImmediate')
                require(run('insertUser', 'one', b'new', b'changed').rowcount == 0, 'name conflict')
                require(run('updateQuota', 0, 1, 'one').rowcount == 1, 'reserve')
            require(run('readPassword', 'one').fetchone() == (b'salt', b'first'), 'password changed')
            require(run('readPassword', 'missing').fetchone() is None, 'unknown account')
            require(run('readQuota', 'two').fetchone() == (-1, 0), 'reservation crossed accounts')
            # A failed session insert must discard every change in this write
            # transaction. Check both the token primary key and the owner FK.
            for token, owner in [(b'other', 'one'), (b'new', 'missing')]:
                try:
                    with db:
                        run('beginImmediate')
                        run('updateQuota', 0, 2, 'one')
                        run('insertUser', 'new', b'salt', b'new')
                        require(run('deleteExpired', 10).rowcount == 1, 'expiry at deadline')
                        run('insertSession', token, owner, 12)
                except sqlite3.IntegrityError:
                    require(not db.in_transaction, 'rollback did not release transaction')
                else:
                    raise ValueError('SQL_CORRESPONDENCE: expected constraint failure')
                require(run('readQuota', 'one').fetchone() == (0, 1), 'rollback of reservation')
                require(run('readPassword', 'new').fetchone() is None, 'rollback of registration')
                require(run('readSession', b'first').fetchone() == ('one', 10), 'rollback of cleanup')
            with db:
                run('beginImmediate')
                require(run('deleteExpired', 10).rowcount == 1, 'delete expired')
                run('insertSession', b'third', 'one', 12)
            require(run('readSession', b'first').fetchone() is None, 'expiry did not delete session')
            with db:
                run('beginImmediate')
                require(run('deleteSession', b'third').rowcount == 1, 'logout')
            require(run('readSession', b'third').fetchone() is None, 'logout did not delete session')
            require(run('readSession', b'other').fetchone() == ('two', 11), 'other session changed')
    except sqlite3.Error as exc:
        raise ValueError('SQL_CORRESPONDENCE: failed SQLite replay') from exc
    require(tested.keys() == statements.keys() and set(tested.values()) == by_line.keys(),
            'unexecuted SQL statement')
    return dict(source='accounts.py', sites=tested, total=len(raw), database=':memory:',
                checks=['attemptLimit', 'nameConflict', 'credentialLookup', 'sessionOwner',
                        'commit', 'accountIsolation', 'duplicateTokenRollback',
                        'unknownOwnerRollback', 'expiryBoundary', 'logout'])
