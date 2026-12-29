#!/usr/bin/env python3
"""AOD on loopback, optionally behind a trusted HTTPS reverse proxy."""
from http.cookies import SimpleCookie, CookieError
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from ipaddress import ip_address
from urllib.parse import urlsplit,parse_qs
import argparse,csv,json,threading,traceback
from engine import ROOT,Catalog
from validate import _FIELD_MULT
from explanation_data import build_evidence
from accounts import Accounts, AccountError, SESSION_SECONDS
from auth_policy import permit
from ai_config import load_config
from explanations import explain_model, instructions, ExplanationError

COOKIE = '__Host-AODSession'

FILES={'/':'index.html','/index.html':'index.html','/app.css':'app.css','/editor.css':'editor.css',
       '/recovery':'recovery.html','/recovery.js':'recovery.js','/recovery.css':'recovery.css',
       '/favicon.svg':'favicon.svg','/app.js':'app.js','/editor.js':'editor.js','/dialogue.js':'dialogue.js',
       '/explain.js':'explain.js','/explain.css':'explain.css',
       '/explanation-links.js':'explanation-links.js',
       '/explanation-preview.js':'explanation-preview.js',
       '/touch-preview.js':'touch-preview.js',
       '/diagram.js':'diagram.js','/diagram-edit.js':'diagram-edit.js','/diagram-view.js':'diagram-view.js'}

REPORTS = {'original':'oracle-v38/rates.csv','local':'mutations-v38/rates.csv',
           'expanded':'studio-v38/rates.csv','changes':'studio-v38/comparison.csv',
           'historical':'matched-2236/rates.csv','archive':'studio-v38/archive-comparison.csv',
           'original_v383':'rescored-v383/original.csv','local_v383':'rescored-v383/local.csv',
           'expanded_v383':'rescored-v383/expanded.csv','changes_v383':'rescored-v383/comparison.csv'}


def reports():
    data = {}
    for key,name in REPORTS.items():
        path = ROOT/'results'/name
        if path.is_file():
            with path.open(newline='') as src:
                data[key] = list(csv.DictReader(src))
    return data


def editor_case(case):
    """Expose declaration limits without changing the shared catalog schema."""
    schema = case['schema']
    fields = []
    for field in schema['fields']:
        mult = _FIELD_MULT.get(field['name'], 'set')
        if field['name'] == 'File.link' and (schema['group'] == 'trash_ltl' or field['variable']):
            mult = 'lone'
        fields.append(dict(field, mult=mult))
    return dict(case, schema=dict(schema, fields=fields))


class AODServer(ThreadingHTTPServer):
    def __init__(self,addr,config=None,*,small_server=False,fast_start=False):
        self.config=config or load_config()
        self.accounts=None
        if self.config.origin:
            c=self.config
            self.accounts=Accounts(c.account_db,c.question,c.answers,c.daily_limit)
        super().__init__(addr,Handler)
        self.slots=threading.BoundedSemaphore(8) if small_server else None
        self.catalog=Catalog(small_server=small_server,fast_start=fast_start)
        self.catalogs={'aod':self.catalog}
        self.catalog_lock=threading.Lock()

    def process_request(self,request,client_address):
        # Reserve capacity before spawning a thread or reading a JSON body.
        if self.slots is None:
            return super().process_request(request,client_address)
        if not self.slots.acquire(timeout=0.1):
            body=b'{"error":"Server busy. Please try again shortly."}'
            try:
                # This runs on the accept thread. Bound the write and let clients
                # read the complete error without waiting for a clean EOF.
                request.settimeout(0.05)
                request.sendall(b'HTTP/1.0 503 Service Unavailable\r\n'
                                b'Cache-Control: no-store\r\nRetry-After: 1\r\n'
                                b'Content-Type: application/json\r\nConnection: close\r\n'
                                b'Content-Length: %d\r\n\r\n' % len(body) + body)
                # Unread input can reset the connection on close. Discard at
                # most 1 MiB of queued data without waiting for more.
                request.setblocking(False)
                for _ in range(16):
                    if not request.recv(65536):
                        break
            except OSError:
                pass
            finally:
                self.shutdown_request(request)
            return
        try:
            super().process_request(request,client_address)
        except Exception:
            self.slots.release()
            raise

    def process_request_thread(self,request,client_address):
        try:
            super().process_request_thread(request,client_address)
        finally:
            if self.slots is not None:
                self.slots.release()

    def catalog_for(self,mode):
        # Candidate indices are local to each menu. Never change the shared
        # default catalog while another request is scoring or checking edits.
        if mode=='aod':return self.catalog
        if mode not in ('mutations','studio'):raise ValueError('Unknown repair menu')
        with self.catalog_lock:
            if mode not in self.catalogs:
                from server_studio import StudioCatalog
                from studio_catalog import MutationCatalog
                self.catalogs[mode]=(StudioCatalog(self.catalog) if mode=='studio'
                                     else MutationCatalog(self.catalog,mode))
            return self.catalogs[mode]

class Handler(BaseHTTPRequestHandler):
    timeout=30

    def send(self,body,status=200,kind='application/json',cookie=None):
        if not isinstance(body,bytes):body=json.dumps(body,ensure_ascii=False,separators=(',',':')).encode()
        self.send_response(status)
        self.send_header('Content-Type',kind+'; charset=utf-8')
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store')
        if cookie is not None:
            age=SESSION_SECONDS if cookie else 0
            self.send_header('Set-Cookie',f'{COOKIE}={cookie}; Max-Age={age}; Path=/; HttpOnly; Secure; SameSite=Strict')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        self.end_headers()
        self.wfile.write(body)

    def session_token(self):
        try:
            cookie=SimpleCookie(self.headers.get('Cookie','')).get(COOKIE)
            return cookie.value if cookie else None
        except CookieError:
            return None

    def account(self,action,obj):
        accounts=self.server.accounts
        fields={'login':{'username','password'},'register':{'username','password','answer'},'logout':set()}
        if not accounts or action not in fields:
            return self.send({'error':'Unknown endpoint'},404)
        if obj.keys()!=fields[action]:
            return self.send({'error':'Check the sign-in fields.'},400)
        if action=='logout':
            accounts.logout(self.session_token())
            return self.send({'username':None},cookie='')
        # The HTTPS proxy must replace X-Real-IP with its actual peer.
        try:
            ip=str(ip_address(self.headers.get('X-Real-IP', self.client_address[0])))
        except ValueError:
            return self.send({'error':'Invalid proxy address.'},400)
        if action=='register':
            name,token=accounts.register(obj['username'],obj['password'],obj['answer'],ip)
        else:
            name,token=accounts.login(obj['username'],obj['password'],ip)
        return self.send({'username':name},cookie=token)

    def explanation(self,obj,generate):
        config,accounts=self.server.config,self.server.accounts
        token=self.session_token() if accounts else None
        # Guests can inspect the complete preview and use every non-provider API.
        username=accounts.user(token) if token else None
        if not permit(bool(config.origin),generate,username is not None):
            raise AccountError('Sign in to request an AI explanation.',401)
        expected={'id','kind','instance'} | ({'model'} if generate else set())
        if obj.keys()!=expected or type(obj['id']) is not int:
            return self.send({'error':'Expected a submission and a single example.'},400)
        evidence=build_evidence(self.server.catalog.case(obj['id']),obj['kind'],obj['instance'])
        if not generate:
            kind=evidence['kind']
            return self.send({
                'evidence':evidence,'instructions':instructions(kind),
                'compatibleInstructions':instructions(kind,'compatible'),
                'models':[m.menu_item() for m in config.models.values()],
                'defaultModel':config.default_model,
                'account':{'username':username,'question':accounts.question,
                           'dailyLimit':accounts.daily_limit} if accounts else None,
            })
        choice=obj['model']
        if not isinstance(choice,str) or choice not in config.models:
            raise ExplanationError('Select one of the listed models.',400)
        model=config.models[choice]
        key=model.credential(self.headers.get('X-AOD-Key'))
        # Session status may change while we validate the example. Only a
        # fresh, committed reservation can authorize a public provider call.
        owner=accounts.claim(token) if accounts else None
        if not permit(bool(config.origin),generate,owner is not None):
            raise AccountError('Sign in to request an AI explanation.',401)
        return self.send(explain_model(evidence,choice,key,protocol=model.protocol,
                                       upstream=model.upstream,base_url=model.base_url))

    def process(self):
        cat=self.server.catalog
        port=self.server.server_port
        public=self.server.config.origin
        hosts=(urlsplit(public).netloc,) if public else (f'127.0.0.1:{port}',f'localhost:{port}')
        if len(self.headers.get_all('Host',[]))!=1 or self.headers['Host'] not in hosts:
            return self.send({'error':'Unexpected host'},403)
        origin=public or 'http://'+self.headers['Host']
        path=urlsplit(self.path)
        if self.command=='GET':
            params={k:v[-1] for k,v in parse_qs(path.query).items()}
            if path.path in FILES:
                f=ROOT/'web'/FILES[path.path]
                return self.send(f.read_bytes(),kind={'.html':'text/html','.css':'text/css','.js':'text/javascript','.svg':'image/svg+xml'}[f.suffix])
            if path.path=='/api/reports':
                return self.send(reports())
            if path.path=='/api/download' and params.get('report') in REPORTS:
                report=ROOT/'results'/REPORTS[params['report']]
                if report.is_file():
                    return self.send(report.read_bytes(),kind='text/csv')
            if path.path=='/api/meta':return self.send(cat.meta)
            if path.path=='/api/case':return self.send(editor_case(cat.case(int(params['id']))))
            if path.path=='/api/search':
                return self.send(cat.search(page=max(0,int(params.get('page',0))),**{k:params.get(k,'') for k in
                        ('q','group','predicate','status','basis')}))
        if self.command=='POST':
            if (self.headers.get_all('Origin',[]) not in ([],[origin])
                    or self.headers.get_content_type()!='application/json'):
                return self.send({'error':'Same-origin JSON required'},403)
            sensitive=path.path.startswith(('/api/auth/','/api/explain'))
            if sensitive and (path.query or self.headers.get('Origin')!=origin):
                return self.send({'error':'Open this page on the configured AOD site.'},403)
            n=int(self.headers.get('Content-Length',0))
            limit=8192 if path.path.startswith('/api/auth/') else 1_000_000
            if not 0<n<limit:return self.send({'error':'Request too large or empty'},413)
            obj=json.loads(self.rfile.read(n))
            if not isinstance(obj,dict):raise ValueError('Expected a JSON object')
            if path.path.startswith('/api/auth/'):
                return self.account(path.path.removeprefix('/api/auth/'),obj)
            if path.path in ('/api/explain/preview','/api/explain'):
                return self.explanation(obj,path.path=='/api/explain')
            mode=obj.get('mode','aod')
            cat=self.server.catalog_for(mode)
            if path.path=='/api/analyze':
                result=cat.analyze(obj['id'],json.dumps(obj['edited'],sort_keys=True))
                return self.send({**result,'mode':mode})
            if path.path=='/api/review':
                return self.send(cat.review(obj['id'],obj['instances']))
            if path.path=='/api/recovery':
                return self.send(cat.recovery(obj['id'],obj['rounds'],obj.get('proposal')))
            if path.path=='/api/target':
                return self.send(cat.targets.detail(cat.case(obj['id']),obj['ref']))
            if path.path=='/api/check':
                return self.send(cat.check(obj['id'],obj['indices']))
        self.send({'error':'Unknown endpoint'},404)

    def do_GET(self):
        try:self.process()
        except (BrokenPipeError,ConnectionResetError):return
        except (AccountError,ExplanationError) as e:self.send({'error':str(e)},e.status)
        except TimeoutError as e:self.send({'error':str(e)},503)
        except (ValueError,TypeError,KeyError,IndexError) as e:self.send({'error':str(e)},400)
        except Exception:
            traceback.print_exc()
            self.send({'error':'Could not complete the request. Check the local server log.'},500)
    do_POST=do_GET
    def log_message(self,*args):pass

def main(prepare=None):
    parser=argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=8791)
    parser.add_argument('--config',help='Path to the private AOD JSON configuration')
    parser.add_argument('--small-server',nargs='?',const='steady',choices=('steady','burst'),
                        help='Share a 256 MiB Alloy heap. Use steady (default when set) for sustained '
                             'work or burst to reduce CPU during JVM warmup.')
    parser.add_argument('--require-public-origin',metavar='HTTPS_ORIGIN',
                        help='Refuse to start unless the public profile has exactly this origin')
    args=parser.parse_args()
    try:
        config=load_config(args.config)
        if args.require_public_origin is not None and (
                not config.origin or config.origin != args.require_public_origin):
            parser.error('Expected public mode with the specified HTTPS origin.')
        if not 1 <= args.port <= 65535:
            parser.error('Choose a port between 1 and 65535.')
        if prepare:
            prepare()
    except ValueError as e:
        parser.error(str(e))
    try:
        server = AODServer(('127.0.0.1',args.port),config,small_server=bool(args.small_server),
                           fast_start=args.small_server=='burst')
    except OSError as e:
        parser.error(str(e))
    with server:
        origin=config.origin or f'http://127.0.0.1:{server.server_port}'
        print(f'Loaded {len(server.catalog.index):,} submissions. Open {origin}/',flush=True)
        try:server.serve_forever()
        except KeyboardInterrupt:pass


if __name__=='__main__':
    main()
