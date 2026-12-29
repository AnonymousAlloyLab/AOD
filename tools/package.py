"""Assemble the runnable, source-independent AOD ZIP from explicit public inputs."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from run import compile_java, RUNTIME
from server import FILES, REPORTS


# No directory recursion. In particular never package a working copy's config,
# account state, build cache, private key files or user-generated experiments.
FILES_TO_COPY = """
run.py run.cmd run.sh server.py account_storage.py accounts.py ai_config.py
auth_policy.py candidates.py engine.py explanation_data.py explanations.py
recovery.py server_studio.py studio_catalog.py studio_mutations.py study.py validate.py
aod.config.example.json
lib/ACGN-LICENSE.txt lib/AlloyStudio-LICENSE.txt lib/dependencies.json
data/corpus.jsonl.gz data/examples.jsonl.gz data/directional.jsonl.gz
data/provenance.json data/replay.json data/schemas.json data/study.json.gz
data/targets.json data/targets.json.gz data/targets-replay.json
data/studio-grammar.json data/studio-trees.jsonl.gz data/studio-trees.json
deploy/iis/New-AodSiteRoot.ps1 deploy/iis/web.config.template
docs/ai-setup.md docs/iis.md docs/screenshots/ai-register.png
""".split()


def add(archive, name, data):
    # Fix timestamps and modes across build hosts. Keep Windows batches CRLF.
    entry = ZipInfo(name)
    entry.create_system = 3
    entry.external_attr = (0o100755 if name.endswith('.sh') else 0o100644) << 16
    if name.endswith('.cmd'):
        data = data.replace(b'\r\n', b'\n').replace(b'\n', b'\r\n')
    archive.writestr(entry, data, compress_type=ZIP_DEFLATED)


def evaluator():
    stream = BytesIO()
    with TemporaryDirectory() as tmp, ZipFile(stream,'w') as jar:
        compile_java(Path(tmp))
        for name in ('Concrete.class','Evaluate.class','World.class'):
            add(jar, name, (Path(tmp)/name).read_bytes())
    return stream.getvalue()


def check_template(data):
    config = json.loads(data)
    if (config.get('deployment') != 'local' or config.get('public_origin')
            or config.get('verification') != {'question':'', 'answers':[]}
            or any(p.get('token') or 'token_file' in p for p in config['providers'].values())):
        raise ValueError('Package requires a blank local configuration template.')


def public_names(jars):
    return sorted([*FILES_TO_COPY, *('web/'+f for f in set(FILES.values())),
                   *('results/'+f for f in REPORTS.values()), *('lib/'+f for f in jars)])


def build():
    jars = json.loads((ROOT/'lib/dependencies.json').read_bytes())
    out = ROOT/'dist'
    out.mkdir(exist_ok=True)
    archive = out/'AOD.zip'
    with TemporaryDirectory(dir=out) as tmp:
        pending = Path(tmp)/archive.name
        with ZipFile(pending,'w') as package:
            for name in public_names(jars):
                path = ROOT/name
                if path.is_symlink() or not path.resolve().is_relative_to(ROOT):
                    raise ValueError('Expected a regular file inside AOD: '+name)
                data = path.read_bytes()
                if name == 'aod.config.example.json':
                    check_template(data)
                if name.endswith('.jar') and sha256(data).hexdigest() != jars[path.name]['sha256']:
                    raise ValueError('Unexpected library digest: '+name)
                add(package, 'AOD/'+name, data)
            intro = (ROOT/'docs/portable.md').read_bytes()
            add(package,'AOD/README.md',intro.replace(b'](ai-setup.md)',b'](docs/ai-setup.md)')
                .replace(b'](iis.md)',b'](docs/iis.md)'))
            add(package,'AOD/'+RUNTIME,evaluator())
        pending.replace(archive)
    checksum = sha256(archive.read_bytes()).hexdigest()+'  '+archive.name+'\n'
    (out/'AOD.zip.sha256').write_bytes(checksum.encode('ascii'))
    print(checksum, end='')


if __name__ == '__main__':
    build()
