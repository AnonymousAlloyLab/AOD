"""Extract the versioned operator vocabulary from the pinned AlloyStudio release."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
REV = 'e94c53f24bbf451bf976a62c677b2e203f37be9d'
FILES = ('repair_grammar.py','repair_language.py','docs/canonical-repair-language.md',
         'docs/canonical-repair-language.ebnf','docs/repair-operation-grammar.md','LICENSE')


def extract(repo):
    contents = {f:subprocess.check_output(['git','show',REV+':'+f],cwd=repo) for f in FILES}
    hashes = {f:hashlib.sha256(data).hexdigest() for f,data in contents.items()}
    if hashes['repair_grammar.py'] != '063cfc97b15bd43fbe15de38ebffe382358b2085e5045edb8b3f50e206120776':
        raise ValueError('Unexpected AlloyStudio grammar module')
    if contents['LICENSE'] != (ROOT/'lib/AlloyStudio-LICENSE.txt').read_bytes():
        raise ValueError('License mismatch')
    module = {}
    exec(compile(contents['repair_grammar.py'],'repair_grammar.py','exec'),module)
    categories = next(ast.literal_eval(node.value) for node in ast.parse(contents['repair_language.py']).body
                      if isinstance(node,ast.Assign) and getattr(node.targets[0],'id',None)=='CATEGORIES')
    vocab = module['dictionary']()
    operators = module['_OPERATOR_SUBJECTS']
    if set(operators) != set(vocab['operators'].values()) or len(operators) != 72 or len(categories) != 13:
        raise ValueError('Incomplete operator or category dictionary')
    return dict(project='AlloyStudio',release='v0.0.10-alpha',commit=REV,sha256=hashes,
                dictionary=vocab,categories=categories,operatorSubjects=operators)


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('repository',type=Path)
    config=extract(parser.parse_args().repository)
    (ROOT/'data/studio-grammar.json').write_text(json.dumps(config,indent=2)+'\n')
