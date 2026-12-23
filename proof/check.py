#!/usr/bin/env python3
"""Check the frozen AOD policy proof without a network, server or credentials."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
from extract import require, sites, translate
import routes
import sql_extract

FILES = ['auth_policy.py','accounts.py','server.py','ai_config.py','explanations.py',
         'account_storage.py','run.py',
         'proof/claims.json','proof/check.py','proof/extract.py','proof/lean-toolchain',
         'proof/Enforcement.lean','proof/AuthTrace.lean','proof/Quota.lean',
         'proof/routes.py','proof/sql_extract.py','proof/Routes.lean',
         'proof/Transactions.lean','proof/Concurrent.lean']
LOCK = HERE/'manifest.json'


def digest(data):
    return sha256(data).hexdigest()


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(',',':')).encode()


def snapshot():
    return {file:(ROOT/file).read_bytes() for file in sorted(FILES)}


def manifest(inputs):
    return {'schema_version':'1.0','closure_id':json.loads(inputs['proof/claims.json'])['closure_id'],
            'files':[{'path':k,'sha256':digest(v)} for k,v in inputs.items()]}


def command(args, folder):
    env = dict(PATH=str(args[0].parent)+os.pathsep+os.defpath, LEAN_PATH=str(folder), HOME=str(folder), LANG='C.UTF-8')
    result = subprocess.run(args, cwd=folder, env=env, capture_output=True, text=True, timeout=120)
    output = result.stdout + result.stderr
    if result.returncode < 0:
        raise OSError('Verifier terminated by a signal')
    if result.returncode or 'warning:' in output or result.stderr:
        raise ValueError('VERIFIER_FAILURE: '+output[:2000])
    return output.strip()


def build(folder, inputs, spec, tools):
    for file, data in inputs.items():
        target = folder/file
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(data)
    code, mapping = translate((folder/'auth_policy.py').read_text())
    calls = sites(folder)
    http, handlers = routes.extract(folder)
    sql, programs = sql_extract.extract(folder)
    sql_run = sql_extract.check_sql(folder)
    for name, program in programs.items():
        program['theorem'] = spec['transaction_links'][name]
    require(programs.keys()==spec['transaction_links'].keys(), 'Missing transaction program')
    work = folder/'proof'
    generated = {'AuthPolicy':code, 'HttpPolicy':http, 'SqlPolicy':sql}
    for mod, text in generated.items():
        (work/(mod+'.lean')).write_text(text)
    symbols = {}
    modules = [*generated, *spec['proofs']]
    for mod in modules:
        src = (work/(mod+'.lean')).read_text()
        if mod not in generated:
            ids = spec['proofs'][mod]
            declarations = re.findall(r'^theorem (\w+)',src,re.M)
            require([i.split('.')[-1] for i in ids]==declarations, 'UNMAPPED_IMPLEMENTATION_OBJECT')
            for name in ids:
                require(name not in symbols,'AMBIGUOUS_CORRESPONDENCE')
                symbols[name] = mod
        require(not re.search(r'\b(sorry|admit|axiom|native_decide|unsafe)\b',src), 'Forbidden proof shortcut')
        command([tools/'lean','-j1','-DwarningAsError=true','-o',mod+'.olean',mod+'.lean'],work)
    replay = command([tools/'leanchecker','-v',*modules],work)
    require(sorted(replay.splitlines())==sorted('replaying '+m for m in modules), 'Incomplete kernel replay')
    inventory = 'import Concurrent\n'+''.join('#print axioms '+k+'\n' for k in symbols)
    (work/'Inventory.lean').write_text(inventory)
    lines = command([tools/'lean','-j1','-DwarningAsError=true','Inventory.lean'],work).splitlines()
    require(len(lines)==len(symbols), 'VERIFIER_NOT_RUN')
    records = {}
    for (name,mod),line in zip(symbols.items(),lines):
        matched = re.fullmatch("'"+re.escape(name)+"' (?:does not depend on any axioms|depends on axioms: \\[(.*)\\])",line)
        require(matched is not None,'Missing axiom inventory: '+line)
        axioms = sorted((matched[1] or '').split(', ')) if matched[1] else []
        require(set(axioms)<=set(spec['allowed_axioms']), 'UNDECLARED_DEPENDENCY: '+line)
        if name in spec['witnesses']:
            require(not axioms, 'WITNESS_INVALID: '+name)
        records[name] = dict(module=mod, axioms=axioms)
    require(set(spec['witnesses']) <= symbols.keys(),'MISSING_WITNESS')
    links = {'python.guards':mapping, 'http.routes':handlers, 'sqlite.programs':programs}
    require({k:len(v) for k,v in links.items()}==spec['object_counts'], 'UNMAPPED_IMPLEMENTATION_OBJECT')
    require(all(m['theorem'] in records and m['source'] in inputs and m['line'] > 0
                for group in links.values() for m in group.values()), 'UNMAPPED_IMPLEMENTATION_OBJECT')
    # Check that every generated symbol referenced by a link actually exists.
    names = sorted({m['definition'] for group in links.values() for m in group.values()})
    (work/'Links.lean').write_text('import Concurrent\n' + ''.join('#check '+k+'\n' for k in names))
    command([tools/'lean','-j1','-DwarningAsError=true','Links.lean'],work)
    records.update(links)
    records['python.sites'] = calls
    records['sqlite.execution'] = sql_run
    provenance = spec['public_claims']
    require(all(provenance.values()) and set(sum(provenance.values(),[]))==records.keys(), 'ORPHAN_CLAIM')
    return dict(evidence=records, provenance=provenance, generated=generated, replay=sorted(modules),
                artifacts={m:digest((work/(m+'.olean')).read_bytes()) for m in modules})


def verify(report, inputs, spec, tools):
    require(manifest(inputs)==json.loads(LOCK.read_bytes()), 'INPUT_MUTATION')
    required = spec['required_clean_builds']
    require(required==2 and spec['trusted'] and spec['excluded'], 'UNDECLARED_DEPENDENCY')
    registry = {}
    for key, verifier in spec['verifiers'].items():
        files = {name:digest(inputs[name]) for name in verifier['sources']}
        for binary,expected in verifier.get('binaries',{}).items():
            files[binary]=digest((tools/binary).read_bytes())
            require(files[binary]==expected, 'UNDECLARED_DEPENDENCY: '+binary)
        registry[key]=digest(canonical(files))
    report['verifier_hashes']=registry
    report['build_policy']=dict(required_clean_builds=required,determinism=spec['determinism'])
    expected=None
    for label in ('verifier','clean-A','clean-B'):
        with TemporaryDirectory(prefix='aod-proof-') as directory:
            folder=Path(directory)
            version=command([tools/'lean','--version'],folder)
            require('4.37.1,' in version, 'Unexpected toolchain')
            report['environment']['lean']=version
            raw=build(folder,inputs,spec,tools)
            if expected is None:
                expected=raw
            require(raw==expected,'NONDETERMINISM')
            report['builds'][label]=dict(status='PASS',digest=digest(canonical(raw)))
    require(inputs==snapshot() and manifest(inputs)==json.loads(LOCK.read_bytes()),'INPUT_MUTATION')
    # Evidence records share the report's closure ID, input root and environment.
    for name, result in raw.pop('evidence').items():
        verifier='V-LEAN' if name.startswith('AOD.') else spec['checks'][name]
        require(verifier in registry, 'UNDECLARED_DEPENDENCY: '+verifier)
        report['evidence'][name]=dict(verifier=verifier,exit_code=0,status='PASS',raw_result=result)
    total=len(report['evidence'])
    report.update(raw)
    report['provenance_counts']=dict(public_claims=len(raw['provenance']),
                                     fully_bound=len(raw['provenance']),orphan_claims=0)
    counts = spec['object_counts']
    report.update(status='VERIFIED', determinism='PASS', claims=dict(total=total,passed=total,blocked=0,unresolved=0),
                  correspondence=dict(required_objects=sum(counts.values()),by_group=counts,
                                      mapped_objects=sum(len(report['evidence'][k]['raw_result']) for k in counts),
                                      unmapped_objects=0,ambiguous_objects=0),
                  witnesses=dict(required=len(spec['witnesses']),valid=len(spec['witnesses']),invalid=0),
                  dependencies=dict(verified=list(report['evidence']),trusted=spec['trusted'],undeclared=[]))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bin',type=Path,help='Pinned Linux Lean bin directory')
    parser.add_argument('--freeze',action='store_true',help='Write a new manifest only, after changing the closure ID')
    parser.add_argument('--report',type=Path,default=ROOT/'.cache/auth/verification.json')
    args=parser.parse_args()
    inputs=snapshot()
    spec=json.loads(inputs['proof/claims.json'])
    lock=manifest(inputs)
    if args.freeze:
        if LOCK.exists():
            old=json.loads(LOCK.read_text())
            if old!=lock and old.get('closure_id')==spec['closure_id']:
                sys.exit('Change the closure ID before replacing this manifest.')
        LOCK.write_text(json.dumps(lock,indent=2)+'\n')
        print('Frozen',digest(canonical(lock)))
        return 0
    pin=inputs['proof/lean-toolchain'].decode().strip().replace('/', '--').replace(':','---')
    tools=args.bin or Path(os.getenv('ELAN_HOME',Path.home()/'.elan'))/'toolchains'/pin/'bin'
    report=dict(schema_version='1.0',closure_id=spec['closure_id'],input_root_hash=digest(canonical(lock)),
                timestamp=datetime.now(timezone.utc).isoformat(timespec='seconds'),
                environment=dict(os=platform.system(),architecture=platform.machine(),python=platform.python_version(),
                                 sqlite=sqlite3.sqlite_version),
                builds={},evidence={},blocking_reasons=[],infrastructure_errors=[],
                decision=dict(valid_states=['VERIFIED','BLOCKED','INFRASTRUCTURE_FAILURE'],manual_override_allowed=False),
                closure_boundary=dict(verified_surface=list(spec['public_claims']),trusted_surface=list(spec['trusted']),
                                      excluded_surface=spec['excluded'],interpretation='Only the frozen finite claims under the declared trusted computing base.'))
    try:
        verify(report, inputs, spec, tools.resolve())
    except (ValueError,KeyError,SyntaxError,AttributeError,TypeError,IndexError) as error:
        report.update(status='BLOCKED',blocking_reasons=[str(error)])
    except (OSError,subprocess.TimeoutExpired) as error:
        report.update(status='INFRASTRUCTURE_FAILURE',infrastructure_errors=[str(error)])
    args.report.parent.mkdir(parents=True,exist_ok=True)
    args.report.write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
    print(report['status'],report['closure_id'],report['input_root_hash'],report.get('claims',''))
    for message in report['blocking_reasons']+report['infrastructure_errors']:
        print(message,file=sys.stderr)
    return report['decision']['valid_states'].index(report['status'])


if __name__=='__main__':
    sys.exit(main())
