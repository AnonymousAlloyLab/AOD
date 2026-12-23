"""Fail-closed translator for the small, typed Python policy and its use sites."""
import ast
from pathlib import Path

# Python object, Lean object, theorem giving its independent specification.
OBJECTS = {
    'SESSION_SECONDS': ('lifetime', 'sessionLifetime'),
    'can_register': ('canRegister', 'registrationRule'),
    'can_login': ('canLogin', 'loginRule'),
    'live': ('live', 'sessionRule'),
    'quota_ok': ('quotaOK', 'quotaRule'),
    'next_use': ('nextUse', 'usageRule'),
    'permit': ('permit', 'accessRule'),
}
TYPES = {'bool':'Bool', 'int':'Nat'}


def require(test, message):
    if not test:
        raise ValueError(message)


def expr(node, names, expected):
    """No attributes, calls, implicit truthiness, effects or negative integers."""
    def emit(child, kind):
        return expr(child, names, kind)
    if isinstance(node, ast.Name) and names.get(node.id) == expected:
        return node.id
    if isinstance(node, ast.Constant) and expected == 'Nat' and type(node.value) is int and node.value >= 0:
        return str(node.value)
    if expected == 'Bool':
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            return '(!'+emit(node.operand, 'Bool')+')'
        if isinstance(node, ast.BoolOp):
            op = {ast.And:' && ', ast.Or:' || '}[type(node.op)]
            return '('+op.join(emit(x,'Bool') for x in node.values)+')'
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], ast.Lt):
            return '(decide ('+emit(node.left,'Nat')+' < '+emit(node.comparators[0],'Nat')+'))'
    if expected == 'Nat' and isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return '('+emit(node.left,'Nat')+' + '+emit(node.right,'Nat')+')'
    if isinstance(node, ast.IfExp):
        return '(if '+emit(node.test,'Bool')+' then '+emit(node.body,expected)+' else '+emit(node.orelse,expected)+')'
    raise ValueError('Unsupported policy expression at line '+str(node.lineno))


def translate(source):
    statements = ast.parse(source).body
    if statements and isinstance(statements[0], ast.Expr) and isinstance(statements[0].value, ast.Constant):
        statements = statements[1:]
    code = ['namespace AOD']
    mapping = {}
    for item in statements:
        if isinstance(item, ast.Assign) and len(item.targets)==1 and isinstance(item.targets[0], ast.Name):
            name = item.targets[0].id
            require(name == 'SESSION_SECONDS', 'Unexpected constant')
            result, args, body = 'Nat', {}, item.value
        elif isinstance(item, ast.FunctionDef):
            name = item.name
            a = item.args
            require(not (a.defaults or a.vararg or a.kwarg or a.posonlyargs or a.kwonlyargs
                         or item.decorator_list or getattr(item,'type_params',[]))
                    and len(item.body)==1 and isinstance(item.body[0],ast.Return), 'Unsupported definition')
            args = {arg.arg:TYPES[arg.annotation.id] for arg in a.args}
            require(len(args)==len(a.args), 'Duplicate argument')
            result, body = TYPES[item.returns.id], item.body[0].value
        else:
            raise ValueError('Unexpected policy statement')
        require(name in OBJECTS and name not in mapping, 'Unknown or repeated definition')
        symbol, theorem = OBJECTS[name]
        binders = ''.join(f' ({n} : {ty})' for n,ty in args.items())
        code.append(f'def {symbol}{binders} : {result} := '+expr(body,args,result))
        mapping[name] = dict(source='auth_policy.py', line=item.lineno,
                             definition='AOD.'+symbol, theorem='AOD.'+theorem)
    require(mapping.keys()==OBJECTS.keys(), 'Missing policy definition')
    return '\n'.join(code+['end AOD','']), mapping


# Separate structural evidence. Require the exact production arguments and
# rejection branches. This does not verify Python, SQL or the web framework.
SITES = {
    'Accounts.register': ('can_register(answer_ok, created.rowcount == 1)',),
    'Accounts.login': ('can_login(row is not None, password_ok)',),
    'Accounts._lookup': ('live(row is not None, now, row[1] if row else 0)',),
    'Accounts.claim': ('quota_ok(same_day, used, self.daily_limit)', 'next_use(same_day, used)'),
    'Handler.explanation': ('permit(bool(config.origin), generate, username is not None)',
                            'permit(bool(config.origin), generate, owner is not None)'),
}


def sites(folder):
    found = {}
    for file, cls in [('accounts.py','Accounts'),('server.py','Handler')]:
        tree = ast.parse((folder/file).read_text())
        imported = [n for n in tree.body if isinstance(n,ast.ImportFrom) and n.module=='auth_policy']
        require(len(imported)==1 and all(not a.asname for a in imported[0].names), 'Policy import')
        imports = {a.name for a in imported[0].names}
        require(imports == (OBJECTS.keys()-{'permit'} if cls=='Accounts' else {'permit'}), 'Missing guard imports')
        methods = [m for c in tree.body if isinstance(c,ast.ClassDef) and c.name==cls
                   for m in c.body if isinstance(m,ast.FunctionDef)]
        for method in methods:
            name = cls+'.'+method.name
            if name == 'Accounts._issue':
                expiry = [n for n in ast.walk(method) if isinstance(n,ast.BinOp)
                          and ast.unparse(n)=='now + SESSION_SECONDS']
                require(len(expiry)==1, 'Session duration mismatch')
                found[name] = [dict(line=expiry[0].lineno,guard='SESSION_SECONDS')]
            calls = sorted([c for c in ast.walk(method) if isinstance(c,ast.Call)
                            and isinstance(c.func,ast.Name) and c.func.id in OBJECTS], key=lambda n:n.lineno)
            require(tuple(ast.unparse(c) for c in calls) == SITES.get(name,()), 'Changed guards in '+name)
            if not calls:
                continue
            require(name not in found, 'Duplicate method')
            found[name] = [dict(line=c.lineno, guard=c.func.id) for c in calls]
            if name in ('Accounts.register','Accounts.login'):
                require(ast.unparse(method.body[-1].body[-1])=='return self._issue(db, name)'
                        and method.body[-1].body[-1].lineno>calls[0].lineno,'Session issuance order')
            if name=='Accounts._lookup':
                require(method.body[-2].test is calls[0] and ast.unparse(method.body[-2].body[0])=='return row[0]'
                        and ast.unparse(method.body[-1])=='return None','Session lookup guard')
            if name=='Accounts.claim':
                transaction=method.body[-1]
                body=transaction.body
                require(ast.unparse(transaction.items[0].context_expr)=='self._db(write=True)'
                        and ast.unparse(body[1])=='name = self._lookup(db, token, now)'
                        and ast.unparse(body[2].test)=='not name' and isinstance(body[2].body[0],ast.Raise)
                        and ast.unparse(body[3])=='day = now // 86400'
                        and body[-3].test.operand is calls[0]
                        and calls[1] in list(ast.walk(body[-2])) and ast.unparse(body[-1])=='return name',
                        'Claim reservation order')
            for c in calls:
                if c.func.id in ('live','next_use'):
                    continue
                checks = [node for node in ast.walk(method) if isinstance(node,ast.If)
                          and isinstance(node.test,ast.UnaryOp) and isinstance(node.test.op,ast.Not)
                          and node.test.operand is c and isinstance(node.body[0],ast.Raise)]
                require(len(checks)==1, 'Missing rejection branch in '+name)
            if name=='Handler.explanation':
                dispatch = [x for x in ast.walk(tree) if isinstance(x,ast.Call)
                            and isinstance(x.func,ast.Name) and x.func.id=='explain_model']
                require(len(dispatch)==1 and dispatch[0] in list(ast.walk(method.body[-1]))
                        and isinstance(method.body[-1],ast.Return)
                        and method.body[-2].test.operand is calls[-1]
                        and ast.unparse(method.body[-3])=='owner = accounts.claim(token) if accounts else None',
                        'Dispatch must follow a fresh claim and the final guard')
                require(any(isinstance(n,ast.If) and ast.unparse(n.test)=='not generate'
                            and isinstance(n.body[-1],ast.Return) for n in method.body[:-3]), 'Preview path')
    require(found.keys()==SITES.keys() | {'Accounts._issue'}, 'Missing guard sites')
    return found
