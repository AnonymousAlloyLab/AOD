"""Exercise a clean, unpacked AOD package from outside its installation directory."""
import argparse
from contextlib import nullcontext
import csv
from http.client import HTTPConnection
from io import StringIO
import json
import os
import platform
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import time
import zipfile


def require(condition, detail):
    if not condition:
        raise AssertionError(detail)


def check_files(root):
    for name in ('README.md', 'docs/iis.md', 'docs/ai-setup.md'):
        require((root/name).is_file(), 'Missing guide: '+name)
    with zipfile.ZipFile(root/'lib/aod-evaluator.jar') as jar:
        require({'Evaluate.class', 'Concrete.class', 'World.class'} <= set(jar.namelist()),
                'Incomplete evaluator JAR')
    require(not (root/'src').exists() and not (root/'.cache').exists(), 'Development tree in ZIP')
    for path in root.rglob('*'):
        name = path.name.lower()
        if path == root/'aod.config.example.json':
            continue
        # pip ships the public CA bundle inside the pinned CPython distribution.
        if path.is_relative_to(root/'runtime/python') and path.as_posix().endswith(
                '/pip/_vendor/certifi/cacert.pem') and b'PRIVATE KEY' not in path.read_bytes():
            continue
        require(not name.endswith(('.class', '.java', '.key', '.pem', '.pfx', '.db', '.sqlite', '.sqlite3',
                                   '-journal', '-shm', '-wal'))
                and not name.startswith(('.env', 'aod.config.')) and 'api_keys' not in name,
                'Private or development file in ZIP')
    config = json.loads((root/'aod.config.example.json').read_bytes())
    require(config['deployment'] == 'local' and all(not (p.get('token') or p.get('token_file'))
            for p in config['providers'].values()), 'The example must be a blank local configuration')


def exercise(port):
    def request(path, data=None, kind='application/json'):
        conn = HTTPConnection('127.0.0.1', port, timeout=60)
        try:
            headers = {'Origin': f'http://127.0.0.1:{port}', 'Content-Type': 'application/json'}
            body = None if data is None else json.dumps(data).encode()
            conn.request('GET' if body is None else 'POST', path, body, headers)
            response = conn.getresponse()
            raw = response.read()
            require(response.status == 200 and response.headers.get_content_type() == kind and raw,
                    f'{path} returned HTTP {response.status} or unexpected content')
            return json.loads(raw) if kind == 'application/json' else raw.decode('utf-8')
        finally:
            conn.close()

    request('/', kind='text/html')
    meta = request('/api/meta')
    require(meta['total'] == 61598 and meta['targetCount'] == 42820, 'Incomplete catalog')
    reports = request('/api/reports')
    # The macOS rehearsal also exercises the pinned v1.1.0 downloads.
    if 'acgnRelease' in meta:
        require(meta['acgnRelease'] == 'v3.8.3' and len(reports) == 10, 'Unexpected CanDis reports')
        require(reports['original_v383'][-1]['count'] == '534' and
                reports['original'][-1]['count'] == '535', 'Mixed study versions')
        result = request('/api/recovery', dict(id=337, rounds=[[0]]))['v38']
        require(result['release'] == meta['acgnRelease'] and result['distance'] == 12 and
                result['primary']['id'] == 253 and [r['id'] for r in result['nearest']] == [253, 262, 263]
                and all(r['bounded'] == 'ok' for r in result['nearest']), 'Wrong or unchecked target data')
    else:
        require(len(reports) == 6, 'Incomplete historical report set')
    for name, rows in reports.items():
        text = request('/api/download?report='+name, kind='text/csv')
        require(rows and list(csv.DictReader(StringIO(text))) == rows, 'CSV mismatch in '+name)
    case = request('/api/case?id=59861')
    view = request('/api/explain/preview', dict(id=case['id'], kind='pair', instance=case['edited']))
    require(view['account'] is None and view['defaultModel'] == 'gpt-6.2-sol' and view['models']
            and not any(m['managed'] for m in view['models']), 'Expected local BYOK preview')
    for mode in ('aod', 'mutations', 'studio'):
        args = dict(id=case['id'], mode=mode)
        analysis = request('/api/analyze', dict(args, edited=case['edited']))
        require(analysis['mode'] == mode and analysis['options'], 'No options in '+mode)
        labels = request('/api/review', dict(args, instances=[case['original'], case['edited']]))
        require(labels == [case['accept'], not case['accept']], 'Unexpected labels in '+mode)
        index = analysis['options'][0]['index']
        result = request('/api/check', dict(args, indices=[index]))
        require(result['result'] in ('equivalent', 'different'), 'Missing solver result in '+mode)
        print('Passed Alloy analysis, review and solver check in', mode)


def bundled_env(root, cwd):
    """Check the native interpreters, then leave only a fresh empty directory on PATH."""
    env = dict(os.environ, PATH=str(cwd), PYTHONHOME=str(cwd), JAVA_HOME=str(cwd))
    for key in ('JAVA_TOOL_OPTIONS', 'JDK_JAVA_OPTIONS', '_JAVA_OPTIONS', 'PYTHONPATH'):
        env.pop(key, None)
    info = json.loads((root/'runtime/versions.json').read_bytes())
    windows = os.name == 'nt'
    mac = sys.platform == 'darwin'
    system = 'windows' if windows else 'macos' if mac else 'linux'
    machine = platform.machine().lower()
    arch = {'arm64':'arm64', 'x86_64':'x64', 'amd64':'x64'}[machine]
    require(info['target'] == system+'-'+arch, 'Wrong bundle for host')
    python = root/'runtime/python'/('python.exe' if windows else 'bin/python3')
    java_home = root/'runtime/java'
    if mac:
        java_home = java_home/'Contents/Home'
    probe = """import hashlib, platform, sqlite3, ssl
hashlib.scrypt(b'fixture', salt=b'test', n=1024, r=8, p=1)
sqlite3.connect(':memory:').execute('select 1')
ssl.create_default_context()
print(platform.python_version(), platform.machine().lower())"""
    version, cpu = subprocess.check_output([python, '-I', '-B', '-c', probe],
                                            cwd=cwd, env=env, text=True).strip().split()
    require(version == info['python']['version'] and cpu == machine, 'Wrong bundled Python')
    runtime = nullcontext(java_home)
    if windows:
        import runpy
        runtime = runpy.run_path(str(root/'windows_runtime.py'))['java_home']()
    with runtime as home:
        java = home/'bin'/('java.exe' if windows else 'java')
        require(home.samefile(java_home), 'Java must come from this package')
        check = subprocess.run([java, '-XshowSettings:properties', '-version'],
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, cwd=cwd, env=env)
        props = check.stdout.decode(errors='replace')
        require(check.returncode == 0, 'Bundled Java failed to start: '+props)
    data = dict(line.lstrip().split(' = ', 1) for line in props.splitlines() if ' = ' in line)
    require(data['java.version'] == info['java']['version'].split('+')[0], 'Wrong Java version')
    require(data['os.arch'] in (('aarch64',) if arch == 'arm64' else ('x86_64', 'amd64')),
            'Wrong Java architecture')
    print('Bundled', info['target'], 'Python', version, cpu, 'Java', data['java.version'],
          data['os.arch'], 'SQLite, scrypt and TLS available. No system runtimes on PATH.')
    return env


def run(root, cwd, bundled):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    windows = os.name == 'nt'
    env = bundled_env(root, cwd) if bundled else None
    command = ([os.environ['COMSPEC'], '/d', '/c', 'call', root/'run.cmd']
               if windows else ['/bin/sh', root/'run.sh'])
    guard = subprocess.run([*command, '--port', str(port), '--require-public-origin', 'https://aod.example.org'],
                           cwd=cwd, env=env, capture_output=True, timeout=30)
    require(guard.returncode == 2 and b'Expected public mode' in guard.stderr,
            'The public launch guard did not reject a local configuration')
    if bundled and sys.platform == 'darwin':
        command = [root/'run.command']
    with subprocess.Popen([*command, '--port', str(port)], cwd=cwd, env=env, start_new_session=not windows) as app:
        try:
            end = time.monotonic() + 90
            while True:
                require(app.poll() is None and time.monotonic() < end, 'Packaged app failed to start')
                try:
                    with socket.create_connection(('127.0.0.1', port), timeout=2):
                        break
                except (ConnectionRefusedError, TimeoutError):
                    time.sleep(0.2)
            exercise(port)
        finally:
            if app.poll() is None:
                if windows:
                    subprocess.run(['taskkill.exe', '/PID', str(app.pid), '/T', '/F'], check=True)
                else:
                    os.killpg(app.pid, signal.SIGINT)
                    try:
                        app.wait(10)
                    except subprocess.TimeoutExpired:
                        os.killpg(app.pid, signal.SIGKILL)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundled', action='store_true')
    parser.add_argument('root', type=Path)
    args = parser.parse_args()
    package = args.root.resolve()
    require((package/'runtime').exists() == args.bundled, 'Use --bundled for self-contained packages')
    check_files(package)
    with tempfile.TemporaryDirectory() as work:
        run(package, work, args.bundled)
    check_files(package)
    print('Portable package checks passed.')
