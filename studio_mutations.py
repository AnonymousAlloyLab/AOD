"""Executable source mutations grounded in AlloyStudio's public operator dictionary.

Only learner-side inputs enter this module. All coordinates refer to the same
immutable body. They are raw source occurrences, not canonical ASRL addresses.
The Alloy compiler decides admissibility before any candidate gets a vote.
"""
from collections import defaultdict, deque
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import random
import re

from candidates import propose
from study import tokens

VOCAB = json.loads((Path(__file__).resolve().parent/'data/studio-grammar.json').read_text())
CATEGORIES = VOCAB['categories']
OPERATORS = VOCAB['dictionary']['operators']
SUBJECT = {op:CATEGORIES[k] for op,k in VOCAB['operatorSubjects'].items()}
LIMIT = 160
DEPTH = 5
TEMPORAL = ('always','eventually','after','historically','once','before')
TIME_PAIR = ('until','releases','since','triggered')
LOGIC = ('and','or','implies','iff')
COMPARE = ('in','!in','=','!=')
ORDER = ('=','!=','<','<=','>','>=','!<','!<=','!>','!>=')
ARROWS = tuple(op for op in OPERATORS.values() if '->' in op)
QUANT = ('all','some','no','one','lone')
MULT = ('no','some','lone','one')
SETS = ('+','-','&','++')
REL = ('.','<:',':>','->')
INT_FUNCTION = {'/':'div','%':'rem','<<':'shl','>>':'sha','>>>':'shr','+':'add','-':'sub','*':'mul'}
ALIASES = {'&&':'and','||':'or','!':'not','=>':'implies','<=>':'iff','=<':'<=',
           'not in':'!in','not =':'!=','set of':'set'}
NAMES = re.compile(r"[A-Za-z_$][\w$]*\Z")


@dataclass(frozen=True,slots=True)
class Edit:
    action: str
    subject: str
    node: int
    start: int
    end: int
    before: str
    after: str
    operator: str = ''


def apply(body, changes):
    """Replay a nonoverlapping edit program without moving any later anchors."""
    parts = []
    offset = 0
    for e in changes:
        if not offset <= e.start <= e.end <= len(body) or body[e.start:e.end] != e.before:
            raise ValueError('Stale or overlapping source occurrence')
        parts.extend((body[offset:e.start],e.after))
        offset = e.end
    return (''.join(parts)+body[offset:]).strip()


def spell(op):
    if op.startswith('!') and op != '!=':
        return 'not '+op[1:]
    return op.replace('->',' -> ').strip()


def interleave(items, key):
    seats = defaultdict(deque)
    for value in items:
        seats[key(value)].append(value)
    live = deque(seats.values())
    while live:
        queue = live.popleft()
        yield queue.popleft()
        if queue:
            live.append(queue)


def lexical_scopes(nodes):
    """Slots for free replacement uses, respecting shadowing and declaration order."""
    scopes = {}
    def visit(i, bound):
        n = nodes[i]
        scopes[i] = bound
        children = n['children']
        if n['kind'] in ('binding','let'):
            local = bound.copy()
            if n['kind']=='let':
                var,value,inner = children
                visit(var,bound)
                visit(value,bound)
                local[nodes[var]['name']] = var
            else:
                for decl in children[:-1]:
                    visit(decl,local.copy())
                    for var in nodes[decl]['children'][:-1]:
                        local[nodes[var]['name']] = var
                inner = children[-1]
            visit(inner,local)
        else:
            for child in children:
                visit(child,bound)
    if nodes:
        visit(0,{})
    return scopes


def rules(body, nodes, schema):
    """Enumerate one occurrence change. Operand types prune obviously invalid choices."""
    scopes = lexical_scopes(nodes)
    temporal = schema['temporal']
    symbols = defaultdict(list)
    for sig in schema['sigs']:
        symbols['rel1'].append(sig['name'])
    for field in schema['fields']:
        _, name = field['name'].split('.')
        symbols['rel'+str(len(field['types']))].append(name)
    fresh = 'aodVar'
    while fresh in body:
        fresh += 'X'
    def text(n):
        return body[n['start']:n['end']]
    def edit(action,subject,a,b,new,op=''):
        if op and op not in SUBJECT:
            raise ValueError('Unlisted AlloyStudio operator '+op)
        if subject not in CATEGORIES.values() or action not in ('CREATE','UPDATE','DELETE'):
            raise ValueError('Unlisted repair')
        if not 0 <= a <= b <= len(body):
            raise ValueError('Unlocated occurrence')
        before = body[a:b]
        if new == before:
            return
        # Separate identifier-like tokens after replacing a symbolic operator.
        if a and body[a-1] not in ' \n\t\r([{' and new and (new[0].isalnum() or new[0]=='_'):
            new = ' '+new
        if b<len(body) and body[b] not in ' \n\t\r)]},' and new and (new[-1].isalnum() or new[-1]=='_'):
            new += ' '
        yield Edit(action,subject,i,a,b,before,new,op)

    # A missing formula can only be created at the empty body gap. Draw terms
    # from declarations, with no corpus frequency, hints or answer information.
    if not nodes:
        i = -1
        for name in dict.fromkeys(s for group in symbols.values() for s in group):
            for op in MULT:
                yield from edit('CREATE','STRUCTURE',len(body),len(body),f'{op} {name}',op)
                if temporal:
                    yield from edit('CREATE','TEMPORAL',len(body),len(body),f'always {op} {name}','always')
        return

    for i,node in enumerate(nodes):
        kind,ty = node['kind'],node['type']
        start,end = node['start'],node['end']
        lo,hi = node['lo'],node['hi']
        src = text(node)
        kids = [nodes[j] for j in node['children']]
        op = ALIASES.get(node['op'],node['op'])
        if not src.strip():
            continue

        def replace(new,subject,operator='',action='UPDATE'):
            yield from edit(action,subject,start,end,new,operator)

        def swap(choices,subject=None):
            if not start<=lo<hi<=end:
                return
            for alt in choices:
                if alt!=op:
                    yield from edit('UPDATE',subject or SUBJECT[op],lo,hi,' '+spell(alt)+' ',alt)

        if kind == 'binding':
            if op in QUANT:
                yield from swap(QUANT,'BINDING')
                # Removing a binder whose uses would escape is forbidden.
                slots = {nodes[v]['slot'] for d in kids[:-1] for v in d['children'][:-1]}
                if not any(n.get('slot') in slots and not n.get('declaration') for n in nodes):
                    yield from replace(text(kids[-1]),'BINDING',action='DELETE')

        if kind == 'decl':
            if op=='disj' and start<=lo<hi<=end:
                yield from edit('DELETE','BINDING',lo,hi,' ')
            elif not op and len(kids)>2:
                yield from edit('CREATE','BINDING',start,start,'disj ','disj')
            domain = kids[-1]
            for alt in symbols[domain['type']]:
                if alt!=text(domain).strip():
                    yield from edit('UPDATE','BINDING',domain['start'],domain['end'],alt)
            continue

        if kind in ('variable','reference') and not node.get('declaration') and NAMES.fullmatch(src):
            subject = 'VARIABLE_USE' if kind=='variable' else 'REFERENCE'
            if src in ('univ','none','iden','Int'):
                subject = 'CONSTANT'
            for name,j in scopes[i].items():
                if nodes[j]['type']==ty and name!=src:
                    yield from replace(name,subject)
            for alt in dict.fromkeys(symbols[ty]):
                if alt!=src and alt not in scopes[i]:
                    yield from replace(alt,subject)
            if ty=='rel1' and src!='none':
                yield from replace('none',subject)
            if ty=='rel2' and src!='iden':
                yield from replace('iden',subject)
            if ty=='rel1' and src not in ('none','univ','Int'):
                for field in dict.fromkeys(symbols['rel2']):
                    yield from replace(f'{src}.{field}','RELATION','.', 'CREATE')
                    yield from replace(f'{field}.{src}','RELATION','.', 'CREATE')
        elif kind=='constant':
            if re.fullmatch(r'-?\d+',src) and schema['bitwidth']>0:
                max_int = (1 << (schema['bitwidth']-1))-1
                for num in dict.fromkeys((0,1,2,int(src)-1,int(src)+1)):
                    if -(max_int+1)<=num<=max_int and str(num)!=src:
                        yield from replace(str(num),'CONSTANT')
            elif src in ('none','iden','univ'):
                for alt in symbols[ty]:
                    yield from replace(alt,'CONSTANT')
        elif kind=='call':
            name = node['name'].split('/')[-1]
            partners = {'prev':'next','next':'prev','first':'last','last':'first',
                        'prevs':'nexts','nexts':'prevs','lt':'gt','gt':'lt','lte':'gte','gte':'lte',
                        'min':'max','max':'min','smaller':'larger','larger':'smaller'}
            if name in partners and start<=lo<hi<=end and body[lo:hi].split('/')[-1]==name:
                yield from edit('UPDATE','CALL',hi-len(name),hi,partners[name])
            if len(kids)==1 and kids[0]['type']==ty:
                yield from replace(text(kids[0]),'CALL',action='DELETE')
            if len(kids)==2:
                a,b = kids
                if a['end']<=b['start']:
                    flipped = (body[start:a['start']]+text(b)+body[a['end']:b['start']]+
                               text(a)+body[b['end']:end])
                    yield from replace(flipped,'CALL')
                if name in INT_FUNCTION.values():
                    for alt,fn in INT_FUNCTION.items():
                        if fn!=name:
                            yield from replace(f'{fn}[{text(a)}, {text(b)}]','CALL',alt)
        elif kind=='ite':
            cond,yes,no = map(text,kids)
            yield from replace(f'({cond} => {no} else {yes})','CONTROL','if-then-else')
            for branch in (yes,no):
                yield from replace(branch,'STRUCTURE',action='DELETE')
        elif kind=='let':
            var,value,inner = kids
            if not any(n.get('slot')==var['slot'] and not n.get('declaration') for n in nodes):
                yield from replace(text(inner),'BINDING',action='DELETE')

        elif kind=='unary':
            child, = kids
            arg = text(child)
            if op in MULT:
                yield from swap(MULT)
                cmp = {'one':'= 1','lone':'<= 1','no':'= 0','some':'> 0'}[op]
                yield from replace(f'#({arg}) {cmp}','MULTIPLICITY','#')
            if op in TEMPORAL:
                yield from swap(TEMPORAL)
            if op in ('^','~','*'):
                yield from swap(('^','~','*'))
            if op in ('not','^','~','*',"'")+TEMPORAL:
                yield from replace(arg,SUBJECT[op],action='DELETE')
            if op=='#' and child['type']=='rel1':
                yield from replace(f'sum ({arg})','ARITHMETIC','sum')
        elif kind in ('binary','list'):
            args = [text(k) for k in kids]
            if op in LOGIC+TIME_PAIR:
                yield from swap(LOGIC+(TIME_PAIR if temporal else ()))
                for k,arg in enumerate(args):
                    yield from replace(arg,'STRUCTURE',action='DELETE')
                    if len(args)>2:
                        yield from replace((' '+op+' ').join('('+s+')' for j,s in enumerate(args)
                                                            if j!=k),'STRUCTURE',action='DELETE')
                if kind=='list' and (lo<0 or len(args)>2):
                    for alt in LOGIC:
                        if alt!=op:
                            yield from replace((' '+alt+' ').join('('+s+')' for s in args),'CONTROL',alt)
            if len(kids)==2:
                a,b = args
                lhs,rhs = kids
                if op in COMPARE+ORDER:
                    numeric = 'int' in (lhs['type'],rhs['type'])
                    yield from swap(ORDER if numeric or op not in COMPARE else COMPARE)
                    if op in ('in','!in'):
                        alt = 'no' if op=='in' else 'some'
                        yield from replace(f'{alt} (({a}) - ({b}))','STRUCTURE',alt)
                        if lhs['type']=='rel1' and 'univ' not in a:
                            q = 'all' if op=='in' else 'some'
                            pred = 'in' if op=='in' else 'not in'
                            yield from replace(f'({q} {fresh}: ({a}) | {fresh} {pred} ({b}))',
                                               'BINDING',q,'CREATE')
                    if op in ('=','!=') and not numeric:
                        join = 'and' if op=='=' else 'or'
                        test = 'in' if op=='=' else 'not in'
                        yield from replace(f'(({a}) {test} ({b}) {join} ({b}) {test} ({a}))',
                                           'STRUCTURE',join)
                    if lhs['op']=='#' and b in ('0','1'):
                        alt = {('=','0'):'no',('!=','0'):'some',('>','0'):'some',
                               ('=','1'):'one',('<=','1'):'lone',('<','1'):'no'}.get((op,b))
                        if alt:
                            yield from replace(alt+' '+text(nodes[lhs['children'][0]]),'MULTIPLICITY',alt)
                if op in SETS+REL+ARROWS:
                    choices = ARROWS if op in ARROWS else (SETS+REL if op in SETS else REL+SETS)
                    yield from swap(choices)
                    for arg,child in zip(args,kids):
                        if child['type']==ty:
                            yield from replace(arg,'STRUCTURE',action='DELETE')
                if op in ('in','!in','implies','.', '->','-','++','<:',':>')+TIME_PAIR+ORDER[2:]:
                    yield from replace(f'({b}) {spell(op)} ({a})','STRUCTURE',op)
                if op=='implies':
                    yield from replace(f'(({a}) and ({b}))','CONTROL','and')
        if node.get('declaration'):
            continue
        if ty=='bool':
            if op!='not':
                yield from replace(f'not ({src})','CONTROL','not','CREATE')
            if temporal:
                for alt in TEMPORAL:
                    if alt!=op:
                        yield from replace(f'{alt} ({src})','TEMPORAL',alt,'CREATE')
        if ty=='rel2':
            for alt in ('~','^','*'):
                if alt!=op:
                    yield from replace(alt+src if NAMES.fullmatch(src) else f'{alt}({src})',
                                       SUBJECT[alt],alt,'CREATE')
        if temporal and ty.startswith('rel') and op!="'":
            yield from replace(f"({src})'","TEMPORAL","'",'CREATE')


def combinations(edits, body, depth, budget):
    """Sample bounded, non-overlapping programs, mixing feasible lengths fairly."""
    if depth<2:
        return
    sites = defaultdict(list)
    for e in edits:
        sites[e.start,e.end].append(e)
    end, feasible = -1, 0
    for a,b in sorted(sites,key=lambda p:p[1]):
        if a>=end:
            feasible += 1
            end = max(a+1,b)
    if feasible<2:
        return
    rng = random.Random(sha256(body.encode()).digest())
    spans = list(sites)
    for k in range(budget*3):
        size = 2 + k % (min(depth,feasible)-1)
        rng.shuffle(spans)
        chosen = []
        for a,b in spans:
            if all(b<=e.start or a>=e.end for e in chosen):
                chosen.append(rng.choice(sites[a,b]))
                if len(chosen)==size:
                    yield tuple(sorted(chosen,key=lambda e:(e.start,e.end)))
                    break


def legacy(body):
    return list(dict.fromkeys(c.strip() for c in propose(body) if c.strip()!=body.strip()))


def generate(body, nodes, schema):
    """Preserve the original proposal order. Reserve a third of new slots for groups."""
    out = [(src,()) for src in legacy(body)]
    seen = {tokens(src) for src,_ in out}
    seen.add(tokens(body))
    edits = list(dict.fromkeys(rules(body,nodes,schema)))
    singles = iter(interleave(interleave(edits,lambda e:e.node),lambda e:e.subject))
    def add(program):
        src = apply(body,program)
        key = tokens(src)
        if key and key not in seen:
            out.append((src,program))
            seen.add(key)
    target = LIMIT - (LIMIT-len(out))//3
    for edit in singles:
        add((edit,))
        if len(out)>=target:
            break
    for program in combinations(edits,body,DEPTH,LIMIT-len(out)):
        add(program)
        if len(out)==LIMIT:
            return out
    for edit in singles:
        add((edit,))
        if len(out)==LIMIT:
            break
    return out
