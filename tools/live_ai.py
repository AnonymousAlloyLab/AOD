#!/usr/bin/env python3
"""Opt-in, at most four billed calls. Never edit an installed AOD configuration."""
from argparse import ArgumentParser
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
from http.cookiejar import CookieJar
import json
from pathlib import Path
import secrets
import ssl
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import time
from urllib.error import HTTPError
from urllib.request import build_opener, HTTPHandler, HTTPRedirectHandler, HTTPCookieProcessor, HTTPSHandler, ProxyHandler, Request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import explanations
from ai_config import load_config
from server import AODServer

MODELS = {'openai': 'gpt-6.2-sol', 'gemini': 'gemini-helium'}
HOSTS = {'openai': 'api.openai.com', 'gemini': 'generativelanguage.googleapis.com'}


def check(ok, reason):
    if not ok:
        raise RuntimeError(reason)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


@contextmanager
def instance(folder, providers, public):
    # Terminate HTTPS on the ephemeral loopback listener itself. Validate
    # the temporary certificate only for this client, never for a provider.
    context = None
    settings = dict(deployment='local', providers=providers)
    if public:
        pem, key = str(folder/'cert.pem'), str(folder/'private.pem')
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes',
                        '-subj','/CN=127.0.0.1','-addext','subjectAltName=IP:127.0.0.1',
                        '-days','1','-keyout',key,'-out',pem], check=True, capture_output=True)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(pem, key)
        context = ssl.create_default_context(cafile=pem)
        settings.update(deployment='public', public_origin='https://127.0.0.1',
                        account_db='test.sqlite3',daily_ai_limit=2,
                        verification=dict(question='Which color is snow?',answers=['white']))
    path = folder/'test.json'
    path.write_text(json.dumps(settings))
    with AODServer(('127.0.0.1',0), load_config(path)) as server:
        origin = ('https' if public else 'http')+'://127.0.0.1:'+str(server.server_port)
        if public:
            settings['public_origin'] = origin
            path.write_text(json.dumps(settings))
            server.config = load_config(path)
            server.socket = tls.wrap_socket(server.socket, server_side=True)
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval':0.05}, daemon=True)
        thread.start()
        try:
            yield origin, context, server.catalog.case(6)['edited']
        finally:
            server.shutdown()
            thread.join()


def exercise(folder, providers, public, send):
    mode = 'public' if public else 'local'
    jar = CookieJar()
    with instance(folder, providers, public) as (origin, context, edited):
        client = build_opener(ProxyHandler({}), NoRedirect(), HTTPHandler(),
                              HTTPSHandler(context=context), HTTPCookieProcessor(jar))
        def post(route, data):
            req = Request(origin+'/api/'+route, json.dumps(data).encode(),
                          {'Content-Type':'application/json','Origin':origin})
            try:
                response = client.open(req, timeout=65)
            except HTTPError as error:
                response = error
            with response:
                return response.status, json.load(response)

        case = dict(id=6,kind='pair',instance=edited)
        status, result = post('explain/preview',case)
        check(status == 200 and result['defaultModel'] == MODELS['openai'], 'preview failed')
        check({m['id'] for m in result['models'] if m['managed']} == set(MODELS.values()), 'model menu')
        report = dict(mode=mode, preview=status, calls=[])
        probe = dict(case,model=MODELS['openai'])
        if public:
            user = dict(username='reader',password=secrets.token_urlsafe(24))
            report['guest'] = post('explain',probe)[0]
            report['wrongAnswer'] = post('auth/register',dict(user,answer='wrong'))[0]
            report['registered'] = post('auth/register',dict(user,answer='white'))[0]
            check((report['guest'],report['wrongAnswer'],report['registered']) == (401,400,200),
                  'registration checks failed')
            check(len(jar)==1 and next(iter(jar)).secure, 'missing secure cookie')
        else:
            check(result['account'] is None and not jar, 'expected registration-free local mode')

        # Observe the unmodified HTTPS transport. Deny any extra sends, including
        # a provider call triggered by a negative probe or by a preview.
        for provider, model in MODELS.items():
            started = time.monotonic()
            entry = dict(provider=provider,model=model)
            send['allow'] = (HOSTS[provider], entry)
            try:
                status, data = post('explain',dict(case,model=model))
            finally:
                send.pop('allow',None)
            entry.update(http=status, elapsedMs=round(1000*(time.monotonic()-started)))
            prose = data.get('explanation',{})
            entry['validated'] = (status == 200 and data.get('model') == model
                                  and set(prose)=={'scene','details','check'}
                                  and all(isinstance(v,str) and v.strip() for v in prose.values()))
            if entry['validated']:
                entry['links'] = len(data.get('links',[]))
                entry['replySha256'] = sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()
            report['calls'].append(entry)
            if public and provider == 'openai':
                report['logout'] = post('auth/logout',{})[0]
                report['signedOut'] = post('explain',probe)[0]
                report['login'] = post('auth/login',user)[0]
                check((report['logout'],report['signedOut'],report['login']) == (200,401,200),
                      'logout or sign-in failed')
        if public:
            report['quota'] = post('explain',probe)[0]
            check(report['quota']==429, 'expected daily limit')
            check(post('auth/logout',{})[0]==200 and not jar, 'sign-out failed')
        return report


def main():
    parser = ArgumentParser(description=__doc__)
    for name in MODELS:
        parser.add_argument('--'+name+'-file',type=Path,required=True)
    parser.add_argument('--send',action='store_true',help='Make four real API requests using submission 6.')
    args = parser.parse_args()
    if not args.send:
        parser.error('Explicit --send is required.')
    providers = {k:dict(token_file=str(getattr(args,k+'_file').resolve()),models=[v])
                 for k,v in MODELS.items()}
    files = [ROOT/name for name in ('aod.config.json','aod.config.example.json')]
    def snapshot():
        return [sha256(p.read_bytes()).digest() if p.is_file() else None for p in files]
    before = snapshot()
    report = dict(utc=datetime.now(timezone.utc).isoformat(timespec='seconds'),submission=6, runs=[])
    guard = {}
    original = explanations._post
    def observe(host, path, headers, body):
        allowed = guard.pop('allow',None)
        if not allowed or allowed[0]!=host:
            guard['unexpected'] = True
            raise RuntimeError('Unexpected provider request blocked.')
        entry = allowed[1]
        entry['attempted'] = True
        response = original(host,path,headers,body)
        # The adapter returns only for a verified HTTPS 200 and valid JSON.
        entry['providerHttp'] = 200
        return response

    explanations._post = observe
    try:
        for public in (False,True):
            with TemporaryDirectory(prefix='aod-live-') as directory:
                report['runs'].append(exercise(Path(directory),providers,public,guard))
            check(not Path(directory).exists(),'temporary directory remains')
    finally:
        explanations._post = original
        report['configsUnchanged'] = snapshot() == before
        report['unexpectedSend'] = bool(guard.get('unexpected'))
        print(json.dumps(report,indent=2),flush=True)
    check(report['configsUnchanged'] and not report['unexpectedSend'],'isolation check failed')
    check(all(e.get('providerHttp')==200 and e['validated'] for run in report['runs']
              for e in run['calls']), 'a provider call or explanation validation failed')


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        # Never emit request headers, a private filename, provider body or cookie.
        sys.exit('AI check failed: '+(str(error) if type(error) is RuntimeError else type(error).__name__))
