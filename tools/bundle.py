"""Combine the public AOD.zip with verified platform runtimes, without installing them."""
import argparse
from gzip import GzipFile
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import posixpath
import tarfile
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit
from urllib.request import urlopen
from zipfile import ZipFile

from package import ROOT, RUNTIME, add, check_template, public_names

DIST = ROOT/'dist'
CACHE = ROOT/'.cache/runtimes'
RUNTIMES = json.loads((ROOT/'tools/runtimes.json').read_bytes())


def fetch(spec):
    """Use the cache only after checking it against the committed release digest."""
    url = urlsplit(spec['url'])
    name = unquote(posixpath.basename(url.path))
    if url.scheme != 'https' or url.hostname != 'github.com' or Path(name).name != name:
        raise ValueError('Invalid release URL')
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE/name
    if not path.exists():
        print('Downloading', name, flush=True)
        with urlopen(spec['url'], timeout=120) as response:
            data = response.read()
        if sha256(data).hexdigest() != spec['sha256']:
            raise ValueError('Unexpected download digest: '+name)
        with TemporaryDirectory(dir=CACHE) as tmp:
            pending = Path(tmp)/name
            pending.write_bytes(data)
            pending.replace(path)
    if sha256(path.read_bytes()).hexdigest() != spec['sha256']:
        raise ValueError('Unexpected cached digest: '+name)
    return path


def relative(name):
    """Strip the upstream archive's root. Never extract into the build tree."""
    parts = name.split('/')
    if len(parts) < 2 or any(p in ('', '.', '..') or '\\' in p or ':' in p for p in parts):
        raise ValueError('Invalid runtime path: '+name)
    return '/'.join(parts[1:])


def runtime_entries(path, kind):
    prefix = 'runtime/'+kind+'/'
    if path.suffix == '.zip':
        with ZipFile(path) as archive:
            for entry in archive.infolist():
                if not entry.is_dir():
                    yield prefix+relative(entry.filename), archive.read(entry), False, ''
        return
    with tarfile.open(path, 'r:gz') as archive:
        for entry in archive:
            if entry.isdir():
                continue
            name = relative(entry.name)
            if entry.issym():
                dest = posixpath.normpath(posixpath.join(posixpath.dirname(name), entry.linkname))
                if dest.startswith('/') or '..' in PurePosixPath(dest).parts or '\\' in entry.linkname:
                    raise ValueError('External runtime link: '+name)
                yield prefix+name, b'', False, entry.linkname
            elif entry.isfile():
                yield prefix+name, archive.extractfile(entry).read(), bool(entry.mode & 0o111), ''
            else:
                raise ValueError('Unsupported runtime entry: '+name)


def entries(target):
    path = DIST/'AOD.zip'
    if sha256(path.read_bytes()).hexdigest() != (DIST/'AOD.zip.sha256').read_text().split()[0]:
        raise ValueError('Rebuild the shared ZIP with tools/package.py')
    jars = json.loads((ROOT/'lib/dependencies.json').read_bytes())
    files = [*public_names(jars), 'README.md', RUNTIME]
    with ZipFile(path) as app:
        if sorted(app.namelist()) != sorted('AOD/'+f for f in files):
            raise ValueError('Unexpected files in shared ZIP')
        check_template(app.read('AOD/aod.config.example.json'))
        for name in files:
            if name not in ('run.cmd', 'run.sh', 'README.md'):
                yield name, app.read('AOD/'+name), False, ''

    intro = (ROOT/'docs/standalone.md').read_bytes()
    for guide in (b'ai-setup.md', b'iis.md'):
        intro = intro.replace(b']('+guide+b')', b'](docs/'+guide+b')')
    yield 'README.md', intro, False, ''
    launcher = 'run.cmd' if target.startswith('windows') else 'run.sh'
    script = (ROOT/'deploy/standalone'/launcher).read_bytes()
    yield launcher, script, True, ''
    if target.startswith('macos'):
        yield 'run.command', script, True, ''
    if target.startswith('windows'):
        yield 'windows_runtime.py', (ROOT/'deploy/standalone/windows_runtime.py').read_bytes(), False, ''

    specs = RUNTIMES[target]
    metadata = json.dumps(dict(target=target, **specs), indent=2)+'\n'
    yield 'runtime/versions.json', metadata.encode(), False, ''
    notices = ROOT/'tools/python-licenses'
    for file in [notices/'SOURCES.txt', *sorted(notices.glob('LICENSE.*.txt'))]:
        yield 'runtime/licenses/'+file.name, file.read_bytes(), False, ''
    for kind in ('python', 'java'):
        yield from runtime_entries(fetch(specs[kind]), kind)


def write_archive(path, target):
    if path.suffix == '.zip':
        with ZipFile(path, 'w') as out:
            for name, data, _, link in entries(target):
                if link:
                    raise ValueError('Windows ZIP cannot carry symlink: '+name)
                add(out, 'AOD/'+name, data)
    else:
        # Fixed owner, mode and timestamp. Preserve the Mac JRE's Contents tree
        # and relative links inside Python and the Linux JRE.
        with GzipFile(str(path), 'wb', compresslevel=6, mtime=0) as gz, \
                tarfile.open(fileobj=gz, mode='w') as out:
            for name, data, executable, link in entries(target):
                info = tarfile.TarInfo('AOD/'+name)
                info.mode = 0o755 if executable else 0o644
                info.size = len(data)
                if link:
                    info.type = tarfile.SYMTYPE
                    info.linkname = link
                    info.mode = 0o777
                out.addfile(info, BytesIO(data))


def build(target):
    name = 'AOD-'+target+('.zip' if target.startswith('windows') else '.tar.gz')
    with TemporaryDirectory(dir=DIST) as tmp:
        pending = Path(tmp)/name
        write_archive(pending, target)
        checksum = sha256(pending.read_bytes()).hexdigest()+'  '+name+'\n'
        pending.replace(DIST/name)
        (DIST/(name+'.sha256')).write_bytes(checksum.encode('ascii'))
    print(checksum, end='')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--target', choices=RUNTIMES, required=True)
    build(parser.parse_args().target)
