"""Build one native AOD disk image from a pinned v1.1.0 Mac archive."""
import argparse
from contextlib import nullcontext
from hashlib import sha256
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory, mkdtemp
from zipfile import ZipFile

from deploy.macos import developer_id

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
INPUTS = {
    'arm64': 'a4cdc4643efb32cc2beedfe772ccc4d1b41a8baf835cf03d28e6e0b277f9a0eb',
    'x64': 'b27c70e6dbe3e08aa288124c89d05662e0d2a3bc2f79126d9d72c0d33ad12324',
}
CPU = {'arm64': 'arm64', 'x64': 'x86_64'}
MACH_HEADER = {'arm64': bytes.fromhex('cffaedfe0c000001'), 'x64': bytes.fromhex('cffaedfe07000001')}


def run(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def java_only(lib):
    """AOD uses SAT4J. Leave optional platform binaries out of the staged JAR."""
    jar = lib/'alloy.jar'
    manifest = lib/'dependencies.json'
    records = json.loads(manifest.read_bytes())
    alloy = records['alloy.jar']
    if sha256(jar.read_bytes()).hexdigest() != alloy['sha256']:
        raise ValueError('Unexpected Alloy JAR')
    trimmed = jar.with_suffix('.tmp')
    with ZipFile(jar) as src, ZipFile(trimmed, 'w') as dest:
        for entry in src.infolist():
            if not entry.filename.startswith(('native/', 'META-INF/native/')):
                dest.writestr(entry, src.read(entry))
    trimmed.replace(jar)
    alloy['beforeMacPackagingSha256'] = alloy['sha256']
    alloy['macPackaging'] = 'Omitted native/ and META-INF/native/ for Java SAT4J'
    alloy['sha256'] = sha256(jar.read_bytes()).hexdigest()
    manifest.write_text(json.dumps(records, indent=2)+'\n')


def stage(archive, app, arch):
    # Only extract the exact public release bytes. Never sign a local installation.
    data = archive.read_bytes()
    if sha256(data).hexdigest() != INPUTS[arch]:
        raise ValueError('Unexpected archive for macos-'+arch)
    contents = app/'Contents'
    resources = contents/'Resources'
    resources.mkdir(parents=True)
    run('tar', '-xzf', '-', '-C', resources, input=data)
    root = resources/'AOD'
    for script in ('run.command', 'run.sh'):
        (root/script).unlink()
    shutil.copyfile(HERE/'ReadMe.md', root/'README.md')
    java_only(root/'lib')
    (contents/'MacOS').mkdir()
    shutil.copyfile(HERE/'Info.plist', contents/'Info.plist')
    return root


def native_code(root, arch):
    """Enumerate pinned Mach-O files, including extension modules without execute bits."""
    paths = []
    for path in sorted(root.rglob('*')):
        if path.is_symlink():
            if not path.resolve(strict=True).is_relative_to(root.resolve()):
                raise ValueError('Link outside app payload')
        elif path.is_file():
            with path.open('rb') as stream:
                header = stream.read(8)
            if header[:4] == b'\xcf\xfa\xed\xfe':
                if header != MACH_HEADER[arch]:
                    raise ValueError('Unexpected Mach-O architecture in '+str(path))
                paths.append(path)
    if len(paths) != 117:
        raise ValueError('Review native runtime inventory before signing')
    return paths


def sign_app(app, root, arch, signing):
    code = native_code(root, arch)
    java = root/'runtime/java'
    jvm = java/'Contents/Home/bin/java'
    # Sign the nested JRE's main executable as part of its enclosing bundle.
    jli = java/'Contents/MacOS/libjli.dylib'
    options = ['codesign', '--force', '--options', 'runtime', *signing]
    for path in code:
        if path == jli:
            continue
        entitlements = ['--entitlements', HERE/'java.plist'] if path == jvm else []
        run(*options, *entitlements, path)
    run(*options, java)
    run(*options, app)
    # --deep verification alone doesn't walk all Mach-O files in Resources.
    for path in code:
        run('codesign', '--verify', '--strict', path)
    run('codesign', '--verify', '--strict', java)
    run('codesign', '--verify', '--strict', '--deep', app)
    print('Verified 117 native runtime files, the JRE bundle and AOD.app.', flush=True)


def test_image(image, arch, distribution):
    run('hdiutil', 'verify', image)
    run('codesign', '--verify', '--strict', image)
    # Outside the build tree so even a failed detach can't lead to recursive cleanup.
    mount = Path(mkdtemp(prefix='AOD read-only π '))
    try:
        run('hdiutil', 'attach', '-readonly', '-nobrowse', '-noautoopen', '-mountpoint', mount, image)
        app = mount/'AOD.app'
        run('codesign', '--verify', '--deep', '--strict', app)
        if distribution:
            run('spctl', '--assess', '--type', 'execute', '-vv', app)
        run(sys.executable, '-I', '-B', ROOT/'tests/macos_smoke.py', app, '--arch', arch)
    finally:
        if mount.is_mount():
            run('hdiutil', 'detach', mount)
        if mount.exists():
            mount.rmdir()


def build(archive, arch, distribution):
    credentials = developer_id.take_credentials(distribution)
    if platform.system() != 'Darwin' or platform.machine() != CPU[arch]:
        raise ValueError('Use a native macOS '+CPU[arch]+' runner')
    with TemporaryDirectory(prefix='aod-mac-') as tmp:
        work = Path(tmp)
        folder = work/'Volume'
        app = folder/'AOD.app'
        root = stage(archive, app, arch)
        run('xcrun', 'clang', '-fobjc-arc', '-framework', 'Cocoa', '-mmacosx-version-min=11.0',
            HERE/'Launcher.m', '-o', app/'Contents/MacOS/AOD')
        run('xcrun', 'swift', HERE/'Icon.swift', app/'Contents/Resources/AOD.icns', cwd=ROOT)
        (folder/'Applications').symlink_to('/Applications')
        image = work/('AOD-macos-'+arch+'.dmg')
        context = (developer_id.identity(credentials) if distribution
                   else nullcontext(['--sign', '-', '--timestamp=none']))
        with context as signing:
            sign_app(app, root, arch, signing)
            run('hdiutil', 'create', '-srcfolder', folder, '-format', 'UDZO',
                '-fs', 'HFS+', '-volname', 'AOD', image)
            run('codesign', *signing, '--identifier', 'com.anonymousalloylab.AOD.dmg', image)
        if distribution:
            developer_id.notarize(image, credentials)
        test_image(image, arch, distribution)
        if not distribution:
            print('Rehearsal passed. Discarding test image. No notarization or release.')
            return
        dest = ROOT/'dist/notarized'
        dest.mkdir(parents=True, exist_ok=True)
        digest = sha256(image.read_bytes()).hexdigest()
        shutil.copyfile(image, dest/image.name)
        (dest/(image.name+'.sha256')).write_text(digest+'  '+image.name+'\n')
        print('Verified distribution image', image.name, digest)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--arch', required=True, choices=INPUTS)
    parser.add_argument('--distribution', action='store_true')
    args = parser.parse_args()
    build(args.archive, args.arch, args.distribution)
