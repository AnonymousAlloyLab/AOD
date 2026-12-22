"""Small, deterministic Alloy mutation menu. The caller typechecks the proposals."""

from itertools import combinations
import re

LIMIT = 36

# Longest operators first. Keep spans into the original body, including its
# whitespace, so a mutation never rewrites text in a comment or string.
_TOKEN = re.compile(
    r'(?P<comment>//[^\r\n]*|--[^\r\n]*|/\*.*?(?:\*/|\Z))'
    r'|"(?:\\.|[^"\\])*(?:"|\Z)'
    r'|(?P<comparison>(?:\bnot\b|!)\s*(?:in\b|<=|>=|[=<>]))'
    r'|<=>|=>|<=|>=|->|<:|:>|\+\+|&&|\|\||[\w$]+|\S', re.S
)
_MULT = ("no", "one", "lone", "some")
_DECL = ("one", "lone", "some", "set")
_NUM = ("=", "!=", "<", "<=", ">", ">=")
_CMP = {
    "in": ("!in", "=", "!="), "!in": ("in", "!=", "="),
    "=": ("in", "!=", "!in"), "!=": ("=", "!in", "in"),
}
_FAMILIES = (
    ("and", "or", "implies", "iff"), ("&&", "||", "=>", "<=>"),
    ("always", "eventually", "after", "historically", "once", "before"),
    ("until", "releases", "since", "triggered"),
    ("^", "*", "~"), ("-", "+", "&", "->"), (".", "<:", ":>"),
)
_PEERS = {op: group for group in _FAMILIES for op in group}


def _binder(tokens, i):
    """Does a multiplicity introduce a binding, as in some disj x,y: X?"""
    j = i + 1
    if tokens[j] == "disj":
        j += 1
    while j + 1 < len(tokens) and tokens[j + 1] == ",":
        j += 2
    return j + 1 < len(tokens) and tokens[j + 1] == ":"


def _options(ts, i):
    op, prev, nxt = ts[i], ts[i - 1], ts[i + 1]
    if op == "all" or op in _MULT or op == "set":
        if op == "all" or (op != "set" and _binder(ts, i)):
            return ("all", "some", "no", "one", "lone")
        if op == "set" or (op != "no" and (prev in (":", "->") or nxt == "->")):
            return _DECL
        return _MULT
    if op in _CMP or op in _NUM:
        if prev in ("not", "!") or (op == "=" and ts[i - 2] == "let"):
            return ()
        if op not in _CMP or prev.isdecimal() or nxt.isdecimal() or nxt == "#":
            return _NUM
        return _CMP[op]
    if op == "->" and (prev in _DECL or nxt in _DECL):
        return ()  # Multiplicity-qualified arrows cannot become set operators.
    if op == "-" and nxt.isdecimal():
        return ()
    if op in ("=>", "implies") and "else" in ts:
        return ()
    return _PEERS.get(op, ())


def _replace(body, changes):
    for span, replacement in reversed(changes):
        a, b = span
        # A symbolic comparison can be adjacent to names, e.g. x=y.
        if a and replacement[-1].isalpha() and (
                body[a-1].isalnum() or body[a-1] in "_$"):
            replacement = " " + replacement
        if b < len(body) and replacement[-1].isalpha() and (
                body[b].isalnum() or body[b] in "_$"):
            replacement += " "
        body = body[:a] + replacement + body[b:]
    return body


def propose(body: str) -> list[str]:
    """Enumerate source-only one- and two-site changes, up to LIMIT proposals."""
    tokens = [m for m in _TOKEN.finditer(body) if m.lastgroup != "comment"]
    # Pad both ends for local context, and normalize compound comparisons only
    # for looking up alternatives. Unchanged tokens retain their original spelling.
    ts = ["", ""] + ["".join(m.group().split()).replace("not", "!", 1)
                     if m.lastgroup == "comparison" else m.group()
                     for m in tokens] + [""]
    sites = []
    for i, m in enumerate(tokens, 2):
        choices = [v for v in _options(ts, i) if v != ts[i]]
        if choices:
            sites.append((m.span(), choices))

    # Prefer logical and comparison edits to arity-changing relational edits.
    # Rotate through sites before trying more alternatives at the same site.
    sites.sort(key=lambda s: body[s[0][0]:s[0][1]] in {".", "->", "<:", ":>"})
    depth = max((len(v) for _, v in sites), default=0)
    singles = [(span, vs[k]) for k in range(depth) for span, vs in sites if k < len(vs)]
    picked = [_replace(body, [s]) for s in singles[:2 * LIMIT // 3]]
    # Reserve at least a third of the menu for simultaneous changes. Mix sites
    # before exhausting one Cartesian product. Keep the work bounded on long input.
    for k in range(depth * depth):
        for (a, av), (b, bv) in combinations(sites, 2):
            if k < len(av) * len(bv):
                x, y = divmod(k, len(bv))
                picked.append(_replace(body, sorted([(a, av[x]), (b, bv[y])])))
                if len(picked) == LIMIT:
                    return picked
    return picked
