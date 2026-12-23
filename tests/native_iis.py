"""HTTPS acceptance checks against the throwaway IIS site in native-iis.ps1."""
from contextlib import closing
from hashlib import sha256
from http.client import HTTPSConnection
import json
from pathlib import Path
import secrets
import sqlite3
import ssl
import sys
from urllib.parse import urlsplit


def require(condition, name):
    if not condition:
        raise AssertionError(name)
    print(name, flush=True)


def check(folder):
    # Trust only this test site's public certificate. Keep both certificate
    # and IP verification enabled, without changing machine trust settings.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_verify_locations(cadata=(folder/'site.cer').read_bytes())
    config = json.loads((folder/'public.json').read_bytes())
    origin = config['public_origin']
    target = urlsplit(origin)
    require(origin == 'https://127.0.0.1:18443' and not config['providers'], 'Loopback fixture without providers')

    def request(path, data=None, *, expected=(200,), cookie='', headers=None):
        conn = HTTPSConnection(target.hostname, target.port, context=context, timeout=65)
        with closing(conn):
            fields = {'Origin': origin, 'Content-Type': 'application/json', **(headers or {})}
            if cookie:
                fields['Cookie'] = cookie
            body = json.dumps(data).encode() if data is not None else None
            conn.request('POST' if body else 'GET', path, body, fields)
            response = conn.getresponse()
            raw = response.read()
            if response.status not in expected:
                raise AssertionError(f'{path} returned HTTP {response.status}, expected {expected}')
            if response.headers.get_content_type() == 'application/json':
                raw = json.loads(raw)
            return raw, response.getheader('Set-Cookie', '')

    page, _ = request('/')
    require(b'<title>AOD' in page, 'HTTPS homepage')
    meta, _ = request('/api/meta')
    require(meta['total'] == 61598 and meta['targetCount'] == 42820, 'Full study catalog')
    for path in ('/web.config', '/server.py', '/aod.config.json', '/public.json', '/state/accounts.sqlite3',
                 '/runtime/python/python.exe', '/runtime/java/bin/java.exe'):
        request(path, expected=(403, 404))
    print('Private paths unavailable')
    request('/api/meta', expected=(400, 403, 404), headers={'Host': 'other.invalid'})
    request('/api/explain/preview', {}, expected=(403,), headers={'Origin': 'https://other.invalid'})
    print('Wrong host and cross-origin request rejected')

    case, _ = request('/api/case?id=59861')
    review, _ = request('/api/review', dict(id=59861, instances=[case['original']]))
    require(case['id'] == 59861 and review == [case['accept']], 'Query string and anonymous Alloy evaluation')
    example = dict(id=59861, kind='pair', instance=case['edited'])
    send = dict(example, model='disabled')
    view, _ = request('/api/explain/preview', example)
    require(view['account']['username'] is None and view['models'] == [], 'Guest explanation preview')
    denied, _ = request('/api/explain', send, expected=(401,))
    require(isinstance(denied, dict) and 'error' in denied, 'Anonymous AI rejection preserved as HTTP 401 JSON')

    credentials = dict(username='reader', password=secrets.token_urlsafe(24))
    register = '/api/auth/register'
    request(register, dict(credentials, answer='wrong'), expected=(400,))
    spoof = '192.0.2.33'
    user, cookie = request(register, dict(credentials, answer='white'), headers={'X-Real-IP': spoof})
    require(user['username'] == 'reader' and all(flag in cookie for flag in (
        '__Host-AODSession=', 'Path=/', 'Secure', 'HttpOnly', 'SameSite=Strict', 'Max-Age=43200'
    )), 'Registration and secure session cookie')
    # Check the per-IP throttle row actually written by the backend.
    db = folder/config['account_db']
    with closing(sqlite3.connect(db.as_uri()+'?mode=ro', uri=True)) as conn:
        def attempts(address):
            bucket = sha256(('ip:'+address).encode()).digest()
            return conn.execute('SELECT count FROM attempts WHERE bucket=?', (bucket,)).fetchone()
        require(attempts('127.0.0.1') == (2,) and attempts(spoof) is None,
                'Client IP replaced with the IIS peer address')

    session = cookie.split(';')[0]
    view, _ = request('/api/explain/preview', example, cookie=session)
    require(view['account']['username'] == 'reader', 'Signed-in preview')
    request('/api/explain', send, cookie=session, expected=(400,))
    _, cleared = request('/api/auth/logout', {}, cookie=session)
    request('/api/explain', send, cookie=session, expected=(401,))
    require('Max-Age=0' in cleared, 'Logout and session revocation')
    _, fresh = request('/api/auth/login', credentials)
    replacement = fresh.split(';')[0]
    view, _ = request('/api/explain/preview', example, cookie=replacement)
    require(replacement != session and view['account']['username'] == 'reader', 'Password sign-in and new session')
    request('/api/auth/logout', {}, cookie=replacement)


if __name__ == '__main__':
    check(Path(sys.argv[1]).resolve())
