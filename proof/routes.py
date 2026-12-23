"""Extract the HTTP access projection, without importing or running the server.

The recognized fragment has two method arms, ordered path tests, and two
session guards. Ordinary response data and non-session validation failures
are erased. A rejected input or a failed transaction cannot continue to
dispatch. Dependencies of the erased computations are trusted to be free of
session gates and provider effects.
"""

import ast
import json
import re

from extract import require


def same(node, source):
    """Check a complete statement using the host parser, ignoring formatting."""
    expected, = ast.parse(source).body
    require(ast.dump(node) == ast.dump(expected), f'Unexpected HTTP control at line {node.lineno}')


def branch(node):
    require(isinstance(node, ast.If) and not node.orelse, 'Unexpected route branch')
    return node.body


def literal(node):
    value = ast.literal_eval(node)
    require(type(value) is str and re.fullmatch('[a-zA-Z0-9./_-]+', value), 'Nonliteral route')
    return value


def equality(test, name):
    require(isinstance(test, ast.Compare) and ast.unparse(test.left) == name
            and len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq), 'Unexpected route predicate')
    return literal(test.comparators[0])


def keys(node):
    require(isinstance(node, ast.Dict), 'Expected literal endpoint table')
    names = [literal(k) for k in node.keys]
    require(len(set(names)) == len(names), 'Duplicate endpoint')
    return names


def ordinary(node, *, envelope=False, preview=False):
    """Validate erased expressions and keep route and guard inputs immutable."""
    reserved = {'accounts', 'session_token', 'account', 'explanation', 'permit', 'AccountError',
                'explain_model', 'explain', '_post', 'claim', 'login', 'logout', 'register',
                'request', 'HTTPSConnection', 'getattr', 'eval', 'exec', 'headers',
                'token', 'username', 'owner'}
    protected = reserved | {'self','path','command','generate','server','config','origin','FILES','fields'}
    exceptions = set()
    if envelope:
        # Permit only these concrete accesses to the request headers.
        for n in ast.walk(node):
            if isinstance(n, ast.Call) and ast.unparse(n) in {
                    "self.headers.get_all('Host', [])", "self.headers.get_all('Origin', [])",
                    'self.headers.get_content_type()', "self.headers.get('Origin')",
                    "self.headers.get('Content-Length', 0)"}:
                exceptions.add(n.func.value)
            if isinstance(n, ast.Subscript) and ast.unparse(n) == "self.headers['Host']":
                exceptions.add(n.value)
    if preview:
        # Preview may display the login name and public account settings.
        for n in ast.walk(node):
            if isinstance(n, ast.Name) and n.id in {'username', 'accounts'}:
                exceptions.add(n)
    for n in ast.walk(node):
        if isinstance(n, (ast.Attribute, ast.Name)):
            name = n.attr if isinstance(n, ast.Attribute) else n.id
            require(name not in reserved or n in exceptions, f'Untranslated HTTP effect {name} at line {n.lineno}')
            require(isinstance(n.ctx, ast.Load) or name not in protected,
                    f'Unexpected write to {name} at line {n.lineno}')
        if isinstance(n, ast.Constant):
            require(n.value != 401, 'Untranslated session rejection')
        require(not isinstance(n, (ast.Import, ast.ImportFrom)), 'Unexpected handler import')


def transport(folder):
    """Check the sole static provider transport reachable via explain_model."""
    tree = ast.parse((folder/'explanations.py').read_text())
    model, = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'explain_model']
    post, = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == '_post']
    adapter, = [n for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id == '_post']
    request, = [n for n in ast.walk(tree) if isinstance(n, ast.Attribute) and n.attr == 'request']
    call = model.body[2].body[0]
    require(isinstance(model.body[2], ast.Try) and isinstance(post.body[1], ast.Try),
            'Unexpected provider control flow')
    same(call, 'response = _post(*_request(protocol, upstream, key, evidence, base_url))')
    send = post.body[1].body[0]
    require(call.value.func is adapter and send.value.func is request and
            ast.unparse(request) == 'connection.request' and literal(send.value.args[0]) == 'POST',
            'Changed AI transport')
    return dict(source='explanations.py', line=adapter.lineno, send=request.lineno,
                definition='AOD.Http.Effect.provider', theorem='AOD.Http.providerIff')


def extract(folder):
    tree = ast.parse((folder/'server.py').read_text())
    for module, expected in [('auth_policy', 'permit'), ('explanations', 'explain_model, instructions, ExplanationError'),
                             ('accounts', 'Accounts, AccountError, SESSION_SECONDS')]:
        use, = [n for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module == module]
        same(use, f'from {module} import {expected}')
    server, = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'AODServer']
    ctor, = [n for n in server.body if isinstance(n, ast.FunctionDef) and n.name == '__init__']
    same(ctor.body[0], 'self.config=config or load_config()')
    same(ctor.body[1], 'self.accounts=None')
    same(ctor.body[2], """if self.config.origin:
 c=self.config
 c.account_db.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
 self.accounts=Accounts(c.account_db,c.question,c.answers,c.daily_limit)""")
    same(ctor.body[3], 'super().__init__(addr,Handler)')
    handler, = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'Handler']
    require(ast.unparse(handler.bases[0]) == 'BaseHTTPRequestHandler', 'Unexpected HTTP handler')
    funcs = [f for f in handler.body if isinstance(f, ast.FunctionDef)]
    methods = {f.name: f for f in funcs}
    require(len(funcs) == len(methods) and len(handler.body) == len(funcs)+2 and set(methods) ==
            {'send', 'session_token', 'account', 'explanation', 'process', 'do_GET', 'log_message'}
            and not any(f.decorator_list for f in funcs), 'HTTP entry point changed')
    for name, args in [('process','self'), ('account','self, action, obj'), ('explanation','self, obj, generate')]:
        require(ast.unparse(methods[name].args) == args, 'Changed HTTP arguments in '+name)
    same(handler.body[0], 'timeout = 30')
    same(handler.body[-2], 'do_POST = do_GET')
    entry, = methods['do_GET'].body
    require(isinstance(entry, ast.Try) and len(entry.body) == 1, 'Changed method dispatch')
    same(entry.body[0], 'self.process()')
    ordinary(methods['send'])
    ordinary(methods['log_message'])
    for handler in entry.handlers:
        for stmt in handler.body:
            ordinary(stmt)
    read_cookie, = methods['session_token'].body
    same(read_cookie, """try:
 cookie=SimpleCookie(self.headers.get('Cookie','')).get(COOKIE)
 return cookie.value if cookie else None
except CookieError:
 return None""")
    require(not entry.orelse and not entry.finalbody, 'Unexpected dispatch continuation')
    records = {'explain_model → _post': transport(folder)}

    def record(key, node, definition='route', theorem='guestIff', **fields):
        require(key not in records, 'Duplicate route or effect: '+key)
        records[key] = dict(source='server.py', line=node.lineno,
                            definition='AOD.Http.'+definition, theorem='AOD.Http.'+theorem, **fields)

    # Host/JSON/origin/size checks are independent of login. Only the parsed
    # method and URL path survive in the route selector.
    process = methods['process'].body
    *pre, origin, parsed, get, post, unknown = process
    same(origin, "origin = public or 'http://' + self.headers['Host']")
    same(parsed, 'path = urlsplit(self.path)')
    same(unknown, "self.send({'error':'Unknown endpoint'},404)")
    gm, pm = (equality(m.test, 'self.command') for m in (get, post))
    require((gm, pm) == ('GET', 'POST'), 'Unexpected HTTP methods')
    record('Handler.process', parsed, theorem='generationIff', methods=[gm, pm],
           deployment=ctor.body[2].lineno, cookie=read_cookie.lineno)
    params, files, *reads = branch(get)
    ordinary(params)
    ordinary(files)
    require(ast.unparse(files.test) == 'path.path in FILES', 'Unexpected file selector')
    table, = [n for n in tree.body if isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) == 'FILES']
    public_get = keys(table.value)
    for path, node in zip(public_get, table.value.keys):
        record(gm+' '+path, node, kind='asset')

    def ordinary_paths(method, arms):
        paths = []
        for arm in arms:
            ordinary(arm)
            branch(arm)
            test = arm.test
            if isinstance(test, ast.BoolOp):
                require(isinstance(test.op, ast.And) and len(test.values) == 2 and
                        ast.unparse(test.values[1]) == "params.get('report') in REPORTS",
                        'Unexpected conditional selector')
                test = test.values[0]
            name = equality(test, 'path.path')
            record(method+' '+name, arm, kind='study')
            paths.append(name)
        return paths

    public_get += ordinary_paths(gm, reads)
    body = branch(post)
    auth, explanation, mode, catalog, *study = body[8:]
    same(mode, "mode = obj.get('mode','aod')")
    same(catalog, 'cat = self.server.catalog_for(mode)')
    public_post = ordinary_paths(pm, study)
    # Check that no session access hides in the envelope validation. The
    # only request headers examined here concern transport and origin.
    for stmt in pre + body[:8]:
        ordinary(stmt, envelope=True)

    # Account management never requires an existing session. Logout passes
    # the optional token to a revoke operation without testing the outcome.
    account_call, = branch(auth)
    require(ast.unparse(auth.test.func) == 'path.path.startswith' and len(auth.test.args) == 1
            and not auth.test.keywords,
            'Changed account prefix')
    prefix = literal(auth.test.args[0])
    same(account_call, f'return self.account(path.path.removeprefix({prefix!r}),obj)')
    db, fields, available, valid, logout, peer, create, success = methods['account'].body
    same(db, 'accounts=self.server.accounts')
    actions = keys(fields.value)
    ordinary(fields.value)
    require(ast.unparse(fields.targets[0]) == 'fields' and set(actions) == {'register','login','logout'},
            'Account actions changed')
    same(available, "if not accounts or action not in fields: return self.send({'error':'Unknown endpoint'},404)")
    ordinary(valid)
    same(logout, "if action=='logout':\n accounts.logout(self.session_token())\n return self.send({'username':None},cookie='')")
    same(create, """if action=='register':
 name,token=accounts.register(obj['username'],obj['password'],obj['answer'],ip)
else:
 name,token=accounts.login(obj['username'],obj['password'],ip)""")
    same(success, "return self.send({'username':name},cookie=token)")
    same(peer.body[0], "ip=str(ip_address(self.headers.get('X-Real-IP', self.client_address[0])))")
    require(len(peer.body) == 1 and not peer.orelse and not peer.finalbody, 'Unexpected IP check')
    for exception in peer.handlers:
        ordinary(exception)
    accounts = [prefix+action for action in actions]
    for path, node in zip(accounts, fields.value.keys):
        record(pm+' '+path, node, kind='account', selector=auth.lineno)

    # Translate both path tests, including the actual Boolean passed as
    # the generate argument. No user-supplied model or body controls it.
    invoke, = branch(explanation)
    test = explanation.test
    require(ast.unparse(test.left) == 'path.path' and len(test.ops) == 1 and
            isinstance(test.ops[0], ast.In) and isinstance(test.comparators[0], ast.Tuple),
            'Unexpected explanation selector')
    paths = [literal(n) for n in test.comparators[0].elts]
    target = equality(invoke.value.args[1], 'path.path')
    same(invoke, f'return self.explanation(obj,path.path=={target!r})')
    for path in paths:
        record(pm+' '+path, invoke, kind='generate' if path == target else 'preview',
               theorem='generationIff', selector=explanation.lineno)

    (config, token, user, first, schema, valid, evidence, preview, choice,
     model_ok, model, key, claim, last, send) = methods['explanation'].body
    same(config, 'config,accounts=self.server.config,self.server.accounts')
    same(token, 'token=self.session_token() if accounts else None')
    same(user, 'username=accounts.user(token) if token else None')
    same(key, "key=model.credential(self.headers.get('X-AOD-Key'))")
    same(claim, 'owner=accounts.claim(token) if accounts else None')
    same(send, 'return self.send(explain_model(evidence,choice,key,protocol=model.protocol,upstream=model.upstream,base_url=model.base_url))')
    for stmt in (schema, valid, evidence, choice, model_ok, model):
        ordinary(stmt)
    require(ast.unparse(preview.test) == 'not generate' and len(branch(preview)) == 2
            and isinstance(preview.body[-1], ast.Return),
            'Preview must return before the reservation')
    ordinary(preview, preview=True)
    require(all(ast.unparse(n.func) in {'self.send','instructions','m.menu_item','config.models.values'}
                for n in ast.walk(preview) if isinstance(n, ast.Call)), 'Unexpected preview effect')
    for guard, value in ((first,'username'), (last,'owner')):
        same(guard, f"""if not permit(bool(config.origin),generate,{value} is not None):
 raise AccountError('Sign in to request an AI explanation.',401)""")
    record('Handler.explanation', first, 'gate', 'providerIff', preview=preview.lineno,
           claim=claim.lineno, final=last.lineno, dispatch=send.lineno)
    # Require a single static use of every sensitive call site in server.py.
    for name, count in [('self.process',1), ('self.account',1), ('self.explanation',1),
                        ('self.session_token',2), ('accounts.user',1), ('accounts.claim',1),
                        ('permit',2), ('explain_model',1)]:
        calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and ast.unparse(n.func)==name]
        require(len(calls) == count, 'Unexpected use of '+name)

    q = json.dumps
    code = f'''import AuthPolicy
namespace AOD.Http

inductive Route where
  | ordinary | account | missing | explanation (generate : Bool)
  deriving DecidableEq

inductive Effect where
  | ungated | denied | provider
  deriving DecidableEq

def oneOf (path : String) : List String → Bool
  | [] => false
  | p :: rest => decide (path = p) || oneOf path rest

def route (method path : String) : Route :=
  if method = {q(gm)} then
    if oneOf path {q(public_get)} then .ordinary else .missing
  else if method = {q(pm)} then
    if path.toUTF8.data.toList.take {len(prefix)} = {q(prefix)}.toUTF8.data.toList then
      if oneOf path {q(accounts)} then .account else .missing
    else if oneOf path {q(paths)} then .explanation (decide (path = {q(target)}))
    else if oneOf path {q(public_post)} then .ordinary else .missing
  else .missing

def isGeneration (method path : String) : Bool :=
  match route method path with
  | .explanation generate => generate
  | .ordinary | .missing | .account => false

def gate (r : Route) (hosted known claimed : Bool) : Effect :=
  match r with
  | .explanation generate =>
    if !permit hosted generate known then .denied
    else if !generate then .ungated
    else if !permit hosted generate claimed then .denied
    else .provider
  | .ordinary | .missing | .account => .ungated

def flow (method path : String) (hosted known claimed : Bool) : Effect :=
  gate (route method path) hosted known claimed

end AOD.Http
'''
    return code, records
