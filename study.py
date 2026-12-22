"""Score survivors in the archived operator-replacement vocabulary only."""
import re

# Mirror output/full2095/grammar.py. Qualified arrows and negated membership
# occupy a single token. Keep grouping, delimiters and operand names intact.
_TOKEN = re.compile(
    r'/\*.*?\*/|//[^\n]*|--[^\n]*|'
    r'(?:\b(?:set|one|some|lone)\b\s*)?->(?:\s*\b(?:set|one|some|lone)\b)?|'
    r'\bnot\s+in\b|!\s*in\b|<=>|=>|!=|<=|=<|>=|&&|\|\||<:|:>|\w+|\S', re.S)
_ALIASES = {'&&':'and', '||':'or', '=>':'implies', '<=>':'iff', '=<':'<='}
_OPS = set('all no some one lone in !in = != < <= > >= and or implies iff '
           '+ - & . <: :> ~ ^ * always eventually after historically once before '
           'until releases since triggered'.split())
_OPS |= {left + '->' + right for left in ('','one','lone','some')
                          for right in ('','one','lone','some')}


def spans(body):
    for m in _TOKEN.finditer(body):
        token = m[0]
        if token.startswith(('/*', '//', '--')):
            continue
        if '->' in token:
            token = ''.join(token.split()).replace('set', '')
        elif token.startswith(('not ', 'not\t', 'not\n', 'not\r', '!')) and token.endswith('in'):
            token = '!in'
        yield m.start(), m.end(), _ALIASES.get(token, token)


def tokens(body):
    return tuple(t for _, _, t in spans(body))


def score(body: str, survivors: list[str], entry: dict | None) -> dict:
    """Require unanimous recovery of the archived count, positions and edits.

    Extra operands, grouping or changes to names cannot be credited as
    same-length operator substitutions. An exact match to the archived body
    takes priority because the original edits can require parentheses or move
    a prefix closure operator into a postfix prime.
    """
    if not entry:
        return dict(count=None, locations=None, exact=None)
    target = tokens(entry['body'])
    source = tokens(body)
    expected = tuple(entry['sites'])
    count = locations = exact = bool(survivors)
    for candidate in survivors:
        actual = tokens(candidate)
        if actual == target:
            continue
        exact = False
        if len(source) != len(actual):
            return dict(count=False, locations=False, exact=False)
        changed = tuple(i for i, (a, b) in enumerate(zip(source, actual)) if a != b)
        if any(source[i] not in _OPS or actual[i] not in _OPS for i in changed):
            return dict(count=False, locations=False, exact=False)
        count &= len(changed) == len(expected)
        locations &= changed == expected
    return dict(count=count, locations=locations, exact=exact)
